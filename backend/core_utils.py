from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Annotated, Any, Dict, Optional, Union
from pydantic import BeforeValidator
import bcrypt
import hashlib
import re
import logging
import uuid
from permissions_config import DEFAULT_PERMISSIONS

_log = logging.getLogger(__name__)

# SEC-2 — umur session (jam): KF-T7 (#68) kini pengaturan `keamanan.umur_sesi_jam` (bawaan 24), dibaca saat login
# (`routers/auth.py`) dan disimpan di sesi (`ttl_hours`); sliding renewal saat sisa < setengah umur sesi itu.


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


async def next_doc_number(collection: str, field: str, prefix: str, width: int = 5,
                          entity_id: Optional[str] = None,
                          scheme: str = "per_entity_prefix", *, kind: str = "", at: Any = None) -> str:
    """Satu-satunya pembuat nomor dokumen (deletion-safe, sequence atomik `number_sequences`).

    KP-T5 (KP-12) — format dibaca dari tabel Penomoran Dokumen (`services/doc_numbering_service.effective_format`:
    baris PT → baris grup → bawaan katalog `doc_number_kinds.py`). Langkah:
      1. jenis = `kind`, atau dikenali dari (koleksi, field, awalan) lewat `doc_number_kinds.lookup`. Tidak dikenal →
         perilaku lama dengan argumen apa adanya (`_legacy_next_doc_number`) + catatan log; nomor turunan
         (`INV-<nomor SO>-`) juga jalur lama;
      2. format = `effective_format(jenis, PT)`;
      3. cara: `scope = per_pt` dan PT terisi (bukan `None`/`"all"`) → per PT; selain itu bersama. Selama grup belum
         memilih cara, titik panggil ber-`scheme="shared"` tetap bersama;
      4. kunci deret = kunci hari ini (awalan identitas, bukan awalan tercetak) → semai sekali → `$inc` → rakit.
    Tanpa baris format (keadaan saat dipasang) hasilnya identik dengan jalur lama — `tests_mem/test_KPT5a_setara.py`.
    `at` = waktu untuk sisipan tanggal (bawaan sekarang; penyemai data demo memberi tanggal dokumennya).
    """
    import doc_number_kinds as _dnk
    hit = _dnk.lookup(collection, field, prefix, scheme, kind)
    if hit is None or hit[0]["derived"]:
        if hit is None:
            _log.info("[next_doc_number] jenis nomor tidak dikenal katalog: %s.%s %r (kind=%r) — jalur lama",
                      collection, field, prefix, kind)
        return await _legacy_next_doc_number(collection, field, prefix, width, entity_id, scheme)
    from db import db
    from pymongo import ReturnDocument
    from services import doc_numbering_service as _dns
    plan = await _dns.plan(hit[0], entity_id, scheme=scheme, stamp=hit[1], at=at)
    key = plan["key"]
    if not await db.number_sequences.find_one(key, {"_id": 1}):
        seed_no = await _dns.seed_number(plan)
        await db.number_sequences.update_one(
            key, {"$setOnInsert": {**key, "prefix": plan["seed_patterns"][0], "last_no": seed_no,
                                   "created_at": now_iso()}}, upsert=True)
    seq = await db.number_sequences.find_one_and_update(
        key, {"$inc": {"last_no": 1}, "$set": {"updated_at": now_iso()}},
        return_document=ReturnDocument.AFTER)
    code = await entity_code(entity_id) if plan["per_pt"] else ""
    return _dns.render(plan, seq["last_no"], code)


async def _legacy_next_doc_number(collection: str, field: str, prefix: str, width: int = 5,
                                  entity_id: Optional[str] = None,
                                  scheme: str = "per_entity_prefix") -> str:
    """Jalur lama (sebelum KP-T5) untuk awalan yang tidak dikenal katalog dan nomor turunan.

    Dua mode:
    - **Legacy/shared** (`entity_id=None` atau `scheme="shared"`): pindai nomor
      tertinggi untuk `prefix` lalu +1. Format `PREFIX-NNNNN` (kompatibel data lama).
    - **Per-entitas** (`entity_id` di-set, `scheme="per_entity_prefix"`): sequence
      atomik per (entity_id, doc_type) di koleksi `number_sequences`
      (`find_one_and_update($inc)` → anti-duplikat & hemat scan). Format
      `{CODE}/{PREFIX}NNNNN`, mis. `KSC/SO-00001`, `KANDA/SO-00001`.

    Contoh: next_doc_number("purchase_orders","po_number","PO-",entity_id="ent_ksc") -> "KSC/PO-00010".
    """
    from db import db
    from pymongo import ReturnDocument
    if entity_id is None or entity_id == "all" or scheme == "shared":
        # D-01 (audit 2026-09-02) — dulu "pindai nomor tertinggi lalu +1" TANPA kunci:
        # dua permintaan serempak membaca maks yang sama → nomor kembar. Kini sequence
        # atomik bersama (`entity_id="__shared__"`), disemai SEKALI dari nomor tertinggi.
        key = {"entity_id": "__shared__", "doc_type": f"{collection}:{field}:{prefix}"}
        if not await db.number_sequences.find_one(key, {"_id": 1}):
            pat = re.compile(r"(\d+)\s*$")
            n = 0
            async for d in db[collection].find(
                {field: {"$regex": f"^{re.escape(prefix)}"}}, {"_id": 0, field: 1}
            ):
                val = d.get(field)
                if isinstance(val, str):
                    m = pat.search(val)
                    if m:
                        n = max(n, int(m.group(1)))
            await db.number_sequences.update_one(
                key, {"$setOnInsert": {**key, "prefix": prefix, "last_no": n,
                                       "created_at": now_iso()}}, upsert=True)
        seq = await db.number_sequences.find_one_and_update(
            key, {"$inc": {"last_no": 1}, "$set": {"updated_at": now_iso()}},
            return_document=ReturnDocument.AFTER)
        return f"{prefix}{seq['last_no']:0{width}d}"

    # ── Mode per-entitas: sequence atomik ──────────────────────────────────
    doc_type = prefix.rstrip("-/").upper() or prefix
    code = await entity_code(entity_id)
    key = {"entity_id": entity_id, "doc_type": doc_type}
    # Inisialisasi sekali dari nomor tertinggi existing (legacy & baru) agar tak tabrakan.
    if not await db.number_sequences.find_one(key):
        seed_no = await _max_existing_number(collection, field, prefix, entity_id)
        await db.number_sequences.update_one(
            key,
            {"$setOnInsert": {**key, "prefix": prefix, "last_no": seed_no,
                              "created_at": now_iso()}},
            upsert=True,
        )
    seq = await db.number_sequences.find_one_and_update(
        key,
        {"$inc": {"last_no": 1}, "$set": {"updated_at": now_iso()}},
        return_document=ReturnDocument.AFTER,
    )
    return f"{code}/{prefix}{seq['last_no']:0{width}d}"


_ENTITY_CODE_CACHE: Dict[str, str] = {}


async def entity_code(entity_id: str) -> str:
    """Kode pendek entitas untuk nomor dokumen (doc_prefix → short_name → upper id)."""
    if entity_id in _ENTITY_CODE_CACHE:
        return _ENTITY_CODE_CACHE[entity_id]
    from db import db
    ent = await db.business_entities.find_one(
        {"id": entity_id}, {"_id": 0, "doc_prefix": 1, "short_name": 1, "code": 1}) or {}
    code = (ent.get("doc_prefix") or ent.get("code") or ent.get("short_name")
            or (entity_id or "").replace("ent_", "").upper() or "ENT")
    _ENTITY_CODE_CACHE[entity_id] = code
    return code


def invalidate_entity_code(entity_id: str = "") -> None:
    """FASE E-1 (E1.4) — buang cache kode entitas setelah entitas dibuat/diubah.

    Tanpa ini, mengubah `doc_prefix` tidak berpengaruh sampai backend di-restart:
    `entity_code()` menyimpan hasil di memori proses, sehingga dokumen baru masih
    memakai kode LAMA sementara layar sudah menampilkan kode BARU — nomor dokumen
    dan tampilan jadi tidak sinkron. Panggil dari router entities (create/update/
    arsip/aktifkan-kembali). Tanpa argumen = kosongkan seluruh cache.
    """
    if entity_id:
        _ENTITY_CODE_CACHE.pop(entity_id, None)
    else:
        _ENTITY_CODE_CACHE.clear()


async def _max_existing_number(collection: str, field: str, prefix: str,
                               entity_id: str, scope_field: str = "entity_id") -> int:
    """Nomor seri tertinggi existing utk (entitas, prefix) — match legacy & baru."""
    from db import db
    pat = re.compile(r"(\d+)\s*$")
    n = 0
    q = {field: {"$regex": re.escape(prefix)}, scope_field: entity_id}
    async for d in db[collection].find(q, {"_id": 0, field: 1}):
        val = d.get(field)
        if isinstance(val, str):
            m = pat.search(val)
            if m:
                n = max(n, int(m.group(1)))
    return n


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


# ── Fase A · PS-15 / R5 — input desimal seragam ───────────────────────────────
# Aturan tunggal (KN_18 §0 R5): qty maksimum 3 desimal, uang 2 desimal, dan
# input pengguna WAJIB menerima koma-desimal Indonesia ("10,5") maupun titik
# ("10.5") serta pemisah ribuan ("1.234,5" / "1.400"). Pembulatan HANYA di
# titik simpan akhir. Dipakai lewat tipe `QtyDecimal` / `MoneyDecimal` di schema
# agar tidak ada parsing ad-hoc di router (R4-style single path).
QTY_PLACES = 3
MONEY_PLACES = 2
FACTOR_PLACES = 8   # faktor konversi satuan (0,9144); dibulatkan dua desimal seperti uang = stok salah


_KELOMPOK = {t: re.compile(rf"[1-9]\d{{0,2}}(?:{re.escape(t)}\d{{3}})+") for t in ".,"}


def baca_angka(teks: Any, *, uang: bool = False) -> float:
    """Satu arti teks angka, sama dengan layar (`frontend/src/utils/decimalInput.js::bacaAngka`; tabel contoh bersama
    `contohAngka.json`, INV-UI-16). `ValueError` bila bukan angka.

    Titik = ribuan bila pengelompokan tiga angkanya sah ("1.400" = 1400, "1.250.000"); selain itu titik terakhir = koma ("60.5",
    "1400.5", "1.400.5"). Koma = desimal ("1.400,5"); berulang dan berkelompok sah = ribuan. `uang`: "1,400" = 1400."""
    t = re.sub(r"[\u00a0\u202f]", " ", str(teks)).replace("\u2212", "-").strip()
    neg = False
    for _ in range(2):   # tanda boleh sebelum atau sesudah "Rp"
        if t[:1] in ("+", "-"):
            neg, t = neg or t[0] == "-", t[1:].strip()
        t = re.sub(r"(?i)^(?:rp|idr)\.?\s*", "", t)
    t = re.sub(r"[.,]-$", "", t)
    if re.fullmatch(r"\d{1,3}(?: \d{3})+(?:[.,]\d*)?", t):
        t = t.replace(" ", "")
    t = re.sub(r"[.,]$", "", t)
    if not re.fullmatch(r"[\d.,]*\d[\d.,]*", t, flags=re.ASCII):
        raise ValueError(f"'{teks}' bukan angka yang sah")
    bulat, pecahan = t, ""
    titik, koma = t.count("."), t.count(",")
    if titik or koma:
        tanda = max(".,", key=t.rfind)
        kelompok = not (titik and koma) and _KELOMPOK[tanda].fullmatch(t)
        if not (kelompok and (tanda == "." or uang or koma > 1)):
            bulat, _, pecahan = t.rpartition(tanda)
            if tanda == "," and "," in bulat:
                raise ValueError(f"'{teks}' bukan angka yang sah")
    if not (bulat.isdigit() or bulat == "" or any(p.fullmatch(bulat) for p in _KELOMPOK.values())):
        raise ValueError(f"'{teks}' bukan angka yang sah")
    nilai = float(f"{re.sub(r'[.,]', '', bulat) or 0}.{pecahan or 0}")
    return -nilai if neg and nilai else nilai


def teks_angka(n: Any) -> str:
    """Angka → teks yang tidak bisa salah dibaca: titik desimal, dan pecahan tepat tiga angka diberi satu nol di belakang
    ("1.2340"), karena "1.234" berarti seribu dua ratus tiga puluh empat. Dipakai saat angka menjadi teks (impor, ekspor)."""
    s = repr(n) if isinstance(n, int) else repr(float(n))
    if "e" in s:
        s = format(Decimal(s), "f")
    s = s[:-2] if s.endswith(".0") else s
    return s + "0" if len(s.partition(".")[2]) == 3 else s


def parse_decimal(value: Any, places: int = QTY_PLACES, default: float = 0.0) -> float:
    """Ubah input pengguna menjadi float desimal (mendukung koma-desimal).

    Contoh: `"10,5"` → 10.5 · `"1.234,56"` → 1234.56 · `"1.400"` → 1400 · `"60.5"` → 60.5
    · `" 12 "` → 12.0 · `None`/`""` → `default`. Arti teksnya: `baca_angka`; paling banyak dua desimal = nilai uang.
    Angka (JSON) tidak ditafsirkan ulang. Melempar `ValueError` bila jelas bukan angka (mis. `"abc"`).
    """
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        raise ValueError("Nilai angka tidak boleh boolean")
    if isinstance(value, (int, float)):
        return round(float(value), places)
    if not str(value).strip():
        return default
    return round(baca_angka(value, uang=places <= MONEY_PLACES), places)


def _qty_validator(value: Any) -> Any:
    try:
        return parse_decimal(value, QTY_PLACES)
    except ValueError as exc:
        raise ValueError(str(exc))


def _money_validator(value: Any) -> Any:
    try:
        return parse_decimal(value, MONEY_PLACES)
    except ValueError as exc:
        raise ValueError(str(exc))


def _factor_validator(value: Any) -> Any:
    return parse_decimal(value, FACTOR_PLACES)


QtyDecimal = Annotated[float, BeforeValidator(_qty_validator)]
FactorDecimal = Annotated[float, BeforeValidator(_factor_validator)]
MoneyDecimal = Annotated[float, BeforeValidator(_money_validator)]


def _ppn_tidak_negatif(v: Any) -> Any:
    from pydantic_core import PydanticCustomError
    try:
        negatif = float(parse_decimal(v)) < 0
    except (TypeError, ValueError):
        return v   # bukan angka: ditolak pemeriksa angkanya
    if negatif:
        raise PydanticCustomError("ppn_negatif", "PPN tidak boleh negatif. Tulis seperti di fakturnya, atau kosongkan bila tanpa PPN.")
    return v


#: PP-12 — PPN yang tertulis di faktur pemasok: di bawah nol ditolak dengan kalimat yang sama di semua pintu.
PpnFaktur = Annotated[MoneyDecimal, BeforeValidator(_ppn_tidak_negatif)]
OptQtyDecimal = Annotated[Optional[float], BeforeValidator(
    lambda v: None if v in (None, "") else _qty_validator(v))]
OptMoneyDecimal = Annotated[Optional[float], BeforeValidator(
    lambda v: None if v in (None, "") else _money_validator(v))]


#: G3-C — isian lebar kain: angka, atau teks bersatuan ("1,5 m", "60 inci"). Dibaca dan ditolak `uom_service.lebar_isian`.
IsianLebar = Union[float, str]


def to_cents(value: Any) -> int:
    """Nominal rupiah → SEN BULAT (int, pembulatan setengah-ke-atas).

    KENAPA ADA (gap iterasi 256/257): nilai persediaan dijumlahkan sebagai `float`,
    dan Σ ribuan roll meninggalkan residu sen (nyata: subledger
    582.368.600,007068 → dilaporkan 582.368.600,01 sementara GL 582.368.600,00).
    Uang tidak boleh dijumlahkan dalam biner: satu-satunya cara residu itu HILANG
    adalah menjumlahkannya sebagai bilangan bulat sen. Nilai per baris dibulatkan
    SEKALI (di sini), lalu penjumlahannya eksak.
    """
    try:
        d = Decimal(str(value if value not in (None, "") else 0))
    except (InvalidOperation, TypeError, ValueError):
        return 0
    return int((d * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def from_cents(cents: Any) -> float:
    """SEN BULAT → rupiah berdesimal dua (pasangan `to_cents`)."""
    try:
        return float(Decimal(int(cents)) / 100)
    except (InvalidOperation, TypeError, ValueError):
        return 0.0


def total_dokumen(dok: Dict[str, Any], bawaan: Any = 0) -> float:
    """Nilai dokumen (termasuk PPN): `grand_total`; dokumen lama yang tidak mengisinya → `total_amount`, lalu `total`, lalu `bawaan`. Nol tetap
    nol: pesanan yang seluruhnya gratis tidak jatuh ke jumlah sebelum diskonnya (dulu `grand_total or total_amount`)."""
    return float(next((v for k in ("grand_total", "total_amount", "total") if (v := dok.get(k)) not in (None, "")), bawaan) or 0)


def rupiah(value: Any) -> str:
    """Format nominal ke gaya Indonesia: `rupiah(5131200)` → `"Rp 5.131.200"`.

    KENAPA HELPER BERSAMA (temuan penutupan FASE G-9):
      Pesan yang dibaca pengguna dibangun di 40+ berkas dengan tiga gaya berbeda:
      `f"Rp {x:,.0f}"` (gaya INGGRIS → `Rp 5,131,200`), `f"Rp {x:,.0f}".replace(",", ".")`,
      dan helper `_rp()` lokal yang disalin ulang di beberapa service. Gaya Inggris itu
      tidak pernah kelihatan selama bug **KN-G9-ERR-SILENT** masih hidup (bilah error
      tidak dirender sama sekali). Begitu error ditampilkan, pengguna langsung melihat
      "Σ alokasi Rp 999,000,000" di antarmuka yang seluruhnya Bahasa Indonesia.
      Dijaga oleh `scripts/audit_i18n_id.py` aturan [7] (angka gaya Inggris).

    Negatif ditulis dengan tanda minus di depan: `-Rp 1.000`.
    """
    try:
        # Latihan Keuangan 17 Nov — bulat setengah ke atas (menjauhi nol), sama dengan layar (Intl `formatCurrency`).
        # Dulu `round()` (pembulatan bankir): Rp 3.484.012,5 tertulis "Rp 3.484.012" di pesan server tetapi
        # "Rp 3.484.013" di layar — dua angka berbeda untuk tagihan yang sama di satu dialog.
        from decimal import ROUND_HALF_UP, Decimal
        n = int(Decimal(str(float(value or 0))).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    except (TypeError, ValueError, ArithmeticError):
        return "Rp 0"
    sign = "-" if n < 0 else ""
    return f"{sign}Rp {abs(n):,}".replace(",", ".")


# ═════════════════════════════════════════════════════════════════════════════
# FASE U — DUA SATUAN (jumlah roll + ukuran) dalam SATU kalimat
# ═════════════════════════════════════════════════════════════════════════════
def qty_num_id(value: Any, places: int = 2) -> str:
    """Angka gaya Indonesia: `540.5` → `"540,5"` · `12.0` → `"12"`.

    Dijaga `scripts/audit_i18n_id.py` aturan [7]: angka gaya Inggris (`540.5`) di
    antarmuka Bahasa Indonesia adalah cacat yang tak pernah memicu galat.
    """
    try:
        n = float(value or 0)
    except (TypeError, ValueError):
        return "0"
    s = f"{n:,.{places}f}"
    s = s.replace(",", "_").replace(".", ",").replace("_", ".")
    if "," in s:
        s = s.rstrip("0").rstrip(",")
    return s or "0"


def qty_dual(rolls: Any, measure: Any, unit: str = "", *, places: int = 2) -> str:
    """Satu kalimat untuk DUA satuan: `qty_dual(12, 540.5, "yard")` →
    `"12 roll · 540,5 yard"`.

    KENAPA SATU HELPER (permintaan pemilik: *"catat roll dan yard/kg dan panel — jadi
    ada 2 satuan yang ditulis... dan ini seharusnya sudah ada di semuanya"*):
    kalimat ini muncul di **enam tampilan** untuk satu fakta (layar, PDF surat jalan,
    PDF faktur, CSV, papan PO, kartu stok). Kalau tiap tempat merangkainya sendiri,
    satu perubahan aturan (mis. dokumen lama tanpa jumlah roll) harus dikejar di enam
    tempat, dan yang tertinggal akan **berbohong dengan tenang** — persis kelas bug
    "tiga angka untuk satu pertanyaan" yang ditutup di FASE F-6.

    Aturan yang dipaksakan di sini (dan diuji POC U4):
      * `rolls` kosong/None (dokumen LAMA) → jumlah roll TIDAK ditulis "0 roll"
        (menyesatkan: 0 roll berarti "tidak ada gulungan"), melainkan **dihilangkan**;
        bila ukurannya pun tak ada, hasilnya "—".
      * `rolls = 0` yang memang disengaja tetap ditulis `0 roll` — bedanya dengan
        "belum diisi" dijaga di lapisan data (`None` vs `0`), bukan di layar.
    """
    bagian = []
    if rolls is not None and str(rolls) != "":
        try:
            bagian.append(f"{int(float(rolls))} roll")
        except (TypeError, ValueError):
            pass
    if measure is not None and str(measure) != "":
        try:
            if float(measure) != 0 or not bagian:
                bagian.append(f"{qty_num_id(measure, places)} {unit}".strip())
        except (TypeError, ValueError):
            pass
    return " · ".join(bagian) if bagian else "—"



def timeline_entry(event: str, label: str, actor: str = "", note: str = "") -> Dict[str, Any]:
    """Entri riwayat/timeline standar (dipakai PO approval history, dll)."""
    return {"event": event, "label": label, "actor": actor or "Sistem",
            "at": now_iso(), "note": note or ""}


def _coerce(value: Any) -> Any:
    """Recursively make a MongoDB document JSON-serializable."""
    try:
        from bson import ObjectId
        if isinstance(value, ObjectId):
            return str(value)
    except ImportError:
        pass
    if isinstance(value, dict):
        return {k: _coerce(v) for k, v in value.items() if k != "_id"}
    if isinstance(value, list):
        return [_coerce(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    # datetime, etc.
    try:
        return str(value)
    except Exception:
        return None


def safe_doc(doc: Optional[Any]) -> Optional[Any]:
    """Recursively remove _id fields and convert ObjectId to str."""
    if doc is None:
        return None
    return _coerce(doc)


def hash_password(password: str) -> str:
    """SEC-1 — bcrypt (salt otomatis per-hash)."""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def legacy_hash_password(password: str) -> str:
    """Skema lama SHA256+pepper — hanya untuk verifikasi migrasi (rehash saat login)."""
    return hashlib.sha256(f"kain-nusantara::{password}".encode()).hexdigest()


def is_legacy_hash(hashed: str) -> bool:
    return not (hashed or "").startswith("$2")


def verify_password(plain: str, hashed: str) -> bool:
    if not hashed:
        return False
    if is_legacy_hash(hashed):
        return hashed == legacy_hash_password(plain)
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:
        return False


# ── S-10: redaksi field biaya/HPP untuk role non-cost ────────────────────────
# G3-C — daftar kunci kini di registri nominal satu sumber (kelompok harga pokok; 12-NM-07), isinya tidak berubah.
from nominal_registry import KUNCI_HPP_GLOBAL as _KUNCI_HPP_GLOBAL  # noqa: E402
COST_FIELDS = set(_KUNCI_HPP_GLOBAL)
#: PR-T2 — peran pemegang izin `costing.view` (HPP & Margin Produk). Himpunan ini DIISI ULANG DI TEMPAT dari matriks
#: izin oleh `custom_role_service.sync_registry` (pola `role_registry.CROSS_ENTITY_ROLES`) supaya semua modul yang
#: mengimpornya ikut berubah; nilai awal = bawaan.
COST_SAFE_ROLES = {r for r, p in DEFAULT_PERMISSIONS.items() if "view" in (p.get("costing") or [])}


def refresh_cost_safe_roles(matrix: Dict[str, Dict[str, Any]]) -> None:
    """G3-C (M41 b) — + syarat `nominal.harga_pokok` (izin lihat HPP tetap terpisah, ditambah syarat kelompok)."""
    from nominal_registry import prasyarat_terpenuhi
    COST_SAFE_ROLES.clear()
    COST_SAFE_ROLES.update(r for r, p in (matrix or {}).items()
                           if {"view", "*"} & set((p or {}).get("costing") or [])
                           and prasyarat_terpenuhi(p or {}, "costing", "view"))


def strip_cost_fields(data: Any, role: Optional[str]) -> Any:
    """S-10 — hapus field biaya (HPP/margin) dari respons bila peran tidak memegang `costing.view` (PR-T2)."""
    if (role or "") in COST_SAFE_ROLES:
        return data
    if isinstance(data, dict):
        return {k: strip_cost_fields(v, role) for k, v in data.items() if k not in COST_FIELDS}
    if isinstance(data, list):
        return [strip_cost_fields(v, role) for v in data]
    return data


# ── Multi-Entity (Fase 0) ─────────────────────────────────────────────────────
# Entitas legal utama grup. Dipakai sebagai default entity_id untuk data lama
# (backfill) & transaksi baru bila konteks entitas belum dipilih.
DEFAULT_ENTITY_ID = "ent_ksc"  # PT Kain Suka Cita
