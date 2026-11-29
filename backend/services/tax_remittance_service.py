"""G1-B (TAX-S, 14-RB-04) — dokumen Setor pajak: PPN, PPh 23, PPh 4(2), dan jenis tambahan per PT.

Keputusan pemilik O5-3 (29 Nov 2026): dibuat sekarang, tidak menunggu paket pajak TX-T3. Sebelum ini setor pajak lewat
kas manual jatuh ke beban 6-4000 (hutang pajak tidak pernah turun, beban terlalu besar).

Jenis setoran = pengaturan `tax.setor_pajak_jenis` (bisa ditambah baris); tiap jenis menunjuk satu kunci Pemetaan Akun
`pajak.*` yang berbawaan KOSONG (titik henti H4: akun tidak ditebak). Kunci kosong untuk PT itu → posting ditolak.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

KUNCI_JENIS = "tax.setor_pajak_jenis"


class SetorPajakError(ValueError):
    """Ditolak di langkah PERIKSA (router → 400). Pesan siap tampil."""


class SetorPajakConflict(ValueError):
    """Keadaan dokumen/pengaturan menahan aksi (router → 409). Pesan siap tampil."""


def _label_akun(akun_key: str) -> str:
    from services import gl_mapping_registry as reg
    try:
        return reg.require(akun_key)["label"]
    except KeyError:
        return akun_key


async def daftar_jenis(entity_id: Optional[str], *, semua: bool = False) -> List[Dict[str, Any]]:
    """Jenis setoran yang berlaku untuk PT `entity_id` (lapisan PT → grup → bawaan registry). `semua=False` = aktif
    saja. → `[{kode, nama, akun_key, akun_label, aktif}]` (urutan = urutan baris pengaturan)."""
    from services.config_resolver import value_of
    ctx = {"entity_id": entity_id} if entity_id and entity_id != "all" else {}
    baris = await value_of(KUNCI_JENIS, ctx)
    if not isinstance(baris, list):   # nilai lama rusak: bawaan registry (KF-06), bukan cadangan lain
        import config_registry as registry
        baris = registry.default_of(KUNCI_JENIS)
    out: List[Dict[str, Any]] = []
    for r in baris:
        if not isinstance(r, dict) or not r.get("kode"):
            continue
        aktif = r.get("aktif", True) is not False
        if not aktif and not semua:
            continue
        akun_key = str(r.get("akun") or "")
        out.append({"kode": str(r["kode"]), "nama": str(r.get("nama") or r["kode"]), "akun_key": akun_key,
                    "akun_label": _label_akun(akun_key), "aktif": aktif})
    return out


async def jenis_untuk_layar(entity_id: Optional[str]) -> List[Dict[str, Any]]:
    """Jenis aktif + akun hutang yang SEDANG dipetakan untuk PT itu (`akun_kode` kosong = belum diatur → posting
    ditolak). Mode Semua PT: akun per PT tidak dibaca (`akun_siap` None)."""
    from services import gl_mapping_service as glm
    from services.gl_service import effective_accounts
    satu_pt = bool(entity_id) and entity_id != "all"
    accs = await effective_accounts(None, entity_id) if satu_pt else {}
    out = []
    for j in await daftar_jenis(entity_id):
        kode = await glm.account_for(j["akun_key"], entity_id) if satu_pt else ""
        out.append({**j, "akun_kode": kode, "akun_nama": (accs.get(kode) or {}).get("name", "") if kode else "",
                    "akun_siap": bool(kode) if satu_pt else None})
    return out


async def jenis_dari_kode(entity_id: str, kode: str) -> Dict[str, Any]:
    """Jenis AKTIF ber-`kode` untuk PT itu; tidak ada → `SetorPajakError` berpesan pilihan yang tersedia."""
    kode = (kode or "").strip().lower()
    jenis = await daftar_jenis(entity_id)
    for j in jenis:
        if j["kode"] == kode:
            return j
    pilihan = ", ".join(j["nama"] for j in jenis) or "—"
    raise SetorPajakError(f"Jenis setor pajak tidak dikenal atau tidak aktif. Pilihan: {pilihan}.")


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════════
# Dokumen `tax_remittances` (`trm_`, nomor `STP-` per PT). Status: `draf` → `memposting` (niat; kas/jurnal sedang dibuat
# atau jurnalnya gagal) → `diposting`; `diposting` → `membatalkan` → `batal` (jurnal balik); `draf` → `batal` (tanpa
# jurnal). Kolom uang: `nominal` (Rp, dua desimal).
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════════
COLL = "tax_remittances"
REF_TYPE = "tax_remittance"
EPS = 0.005
STATUS_LABEL = {"draf": "Draf", "memposting": "Sedang diposting", "diposting": "Diposting",
                "membatalkan": "Sedang dibatalkan", "batal": "Dibatalkan"}
#: Status yang dihitung "sudah disetor" (niat yang sedang diposting ikut, supaya dua setoran bersamaan terlihat).
STATUS_DISETOR = ("memposting", "diposting", "membatalkan")
_MAKS_NTPN, _MAKS_CATATAN = 40, 500


def _r(v: Any) -> float:
    return round(float(v or 0), 2)


def setoran_id(entity_id: str, idem_key: str = "") -> str:
    """Id tetap dari kunci idempotensi (kirim ulang = draf yang sama); tanpa kunci = id baru."""
    import hashlib
    from core_utils import new_id
    if idem_key:
        return "trm_" + hashlib.sha1(f"{entity_id}|{idem_key}".encode("utf-8")).hexdigest()[:20]
    return new_id("trm")


def _masa(nilai: Any) -> str:
    from services import periodic_posting as pp
    masa = str(nilai or "").strip()
    try:
        pp.akhir_periode(masa)
    except ValueError as exc:
        raise SetorPajakError("Masa pajak harus berbentuk TTTT-BB, mis. 2026-10.") from exc
    return masa


def _nominal(nilai: Any) -> float:
    from core_utils import parse_decimal
    try:
        n = round(float(parse_decimal(nilai, 2)), 2)
    except (TypeError, ValueError) as exc:
        raise SetorPajakError("Nominal setoran harus angka.") from exc
    if not n > EPS:
        raise SetorPajakError("Nominal setoran harus lebih dari 0.")
    return n


def _tanggal(nilai: Any) -> str:
    from services.book_date import tanggal_buku
    try:
        return tanggal_buku(str(nilai or "").strip() or None)
    except ValueError as exc:
        raise SetorPajakError("Tanggal setor tidak dikenali (TTTT-BB-HH).") from exc


async def _rekening(entity_id: str, account_id: str, cash_type: str) -> Dict[str, Any]:
    """Rekening kas/bank sumber: aktif milik PT itu (atau rekening tunggal jenis kasnya). → `{account_id, cash_type,
    account_name}`. Ditolak → `SetorPajakError` berpesan dari pembuat kas."""
    from services import cash_ledger
    ct = cash_type if cash_type in ("kas_besar", "kas_kecil", "kas_kasir") else "kas_besar"
    try:
        rek = await cash_ledger.periksa_rekening(entity_id, account_id or "", ct)
    except cash_ledger.CashRejected as exc:
        raise SetorPajakError(str(exc.detail)) from exc
    return {"account_id": rek["account_id"], "cash_type": rek["cash_type"],
            "account_name": (rek.get("account") or {}).get("name") or ""}


def _teks(nilai: Any, maks: int) -> str:
    return str(nilai or "").strip()[:maks]


async def _isian_draf(entity_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """PERIKSA isian draf (tanpa tulisan): jenis aktif, masa, nominal, tanggal setor, rekening, NTPN, catatan."""
    jenis = await jenis_dari_kode(entity_id, str(payload.get("jenis") or ""))
    masa, nominal = _masa(payload.get("masa")), _nominal(payload.get("nominal"))
    tanggal = _tanggal(payload.get("tanggal_setor"))
    rek = await _rekening(entity_id, str(payload.get("account_id") or ""), str(payload.get("cash_type") or ""))
    return {"jenis": jenis["kode"], "jenis_nama": jenis["nama"], "akun_key": jenis["akun_key"], "masa": masa,
            "nominal": nominal, "tanggal_setor": tanggal, **rek,
            "ntpn": _teks(payload.get("ntpn"), _MAKS_NTPN), "catatan": _teks(payload.get("catatan"), _MAKS_CATATAN)}


async def ambil(sid: str) -> Dict[str, Any]:
    from db import db
    doc = await db[COLL].find_one({"id": sid or "__none__"}, {"_id": 0})
    if not doc:
        raise SetorPajakError("Setor pajak tidak ditemukan.")
    return doc


def _nomor(doc: Dict[str, Any]) -> str:
    return doc.get("number") or doc.get("id") or ""


def _tolak_status(doc: Dict[str, Any], aksi: str) -> SetorPajakConflict:
    lbl = STATUS_LABEL.get(doc.get("status") or "", doc.get("status") or "")
    return SetorPajakConflict(f"Setor pajak {_nomor(doc)} berstatus {lbl}, jadi tidak bisa {aksi}.")


async def buat_draf(entity_id: str, payload: Dict[str, Any], actor: Dict[str, Any], *,
                    idem_key: str = "") -> Dict[str, Any]:
    """Draf setor pajak (tanpa kas, tanpa jurnal). Kirim ulang berkunci sama → draf yang sama. Galat isian →
    `SetorPajakError` (400)."""
    from core_utils import next_doc_number, now_iso, safe_doc
    from db import db
    sid = setoran_id(entity_id, idem_key)
    lama = await db[COLL].find_one({"id": sid}, {"_id": 0})
    if lama:
        return safe_doc(lama)
    isi = await _isian_draf(entity_id, payload)
    now = now_iso()
    doc = {"id": sid, "number": await next_doc_number(COLL, "number", "STP-", entity_id=entity_id),
           "entity_id": entity_id, **isi, "status": "draf", "gl_status": "", "gl_error": "",
           "contra_account_code": "", "cash_txn_id": "", "cash_txn_number": "", "journal_entry_id": "",
           "journal_entry_number": "", "attachments": [],
           "created_by": actor.get("name", "system"), "created_by_id": actor.get("id", ""), "created_at": now,
           "updated_at": now}
    await db[COLL].update_one({"id": sid}, {"$setOnInsert": doc}, upsert=True)
    return safe_doc(await db[COLL].find_one({"id": sid}, {"_id": 0}))


#: Isian yang boleh diubah sesudah diposting: hanya nomor bukti setor (NTPN biasanya terbit sesudah bayar) — tidak
#: mengubah uang maupun jurnal.
UBAH_SESUDAH_POSTING = ("ntpn",)
_ISIAN = ("jenis", "masa", "nominal", "tanggal_setor", "account_id", "cash_type", "ntpn", "catatan")


async def ubah(sid: str, payload: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Draf: semua isian (diperiksa ulang). Diposting: NTPN saja. Status lain → `SetorPajakConflict` (409)."""
    from core_utils import now_iso, safe_doc
    from db import db
    doc = await ambil(sid)
    st = doc.get("status")
    isian = {k: v for k, v in (payload or {}).items() if k in _ISIAN and v is not None}
    if st == "diposting":
        lain = sorted(k for k in isian if k not in UBAH_SESUDAH_POSTING)
        if lain:
            raise SetorPajakConflict(f"Setor pajak {_nomor(doc)} sudah diposting: hanya nomor bukti setor (NTPN) yang "
                                     "bisa diubah. Batalkan setoran untuk mengubah isian lain.")
        perubahan = {"ntpn": _teks(isian.get("ntpn"), _MAKS_NTPN)}
    elif st == "draf":
        perubahan = await _isian_draf(doc["entity_id"], {**{k: doc.get(k) for k in _ISIAN}, **isian})
    else:
        raise _tolak_status(doc, "diubah")
    res = await db[COLL].update_one({"id": sid, "status": st}, {"$set": {
        **perubahan, "updated_at": now_iso(), "updated_by": actor.get("name", "")}})
    if not res.matched_count:
        raise SetorPajakConflict(f"Setor pajak {_nomor(doc)} baru saja diubah proses lain. Muat ulang lalu ulangi.")
    return safe_doc(await ambil(sid))


async def daftar(scope: Dict[str, Any], *, masa: str = "", jenis: str = "", status: str = "", page: int = 1,
                 page_size: int = 20) -> Dict[str, Any]:
    """Daftar berhalaman (+ `total`), terbaru dulu (tanggal setor, lalu waktu buat)."""
    from core_utils import safe_doc
    from db import db
    q: Dict[str, Any] = dict(scope or {})
    if masa:
        q["masa"] = _masa(masa)
    if jenis:
        q["jenis"] = str(jenis).strip().lower()
    if status:
        if status not in STATUS_LABEL:
            raise SetorPajakError("Status setor pajak tidak dikenal.")
        q["status"] = status
    page = max(1, int(page or 1))
    page_size = max(1, min(int(page_size or 20), 200))
    total = await db[COLL].count_documents(q)
    rows = await db[COLL].find(q, {"_id": 0}).sort([("tanggal_setor", -1), ("created_at", -1)]) \
        .skip((page - 1) * page_size).limit(page_size).to_list(page_size)
    return {"items": [safe_doc(r) for r in rows], "total": total, "page": page, "page_size": page_size}
