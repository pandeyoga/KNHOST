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


class SetorPajakNotFound(SetorPajakError):
    """Dokumen / lampiran tidak ada (router → 404)."""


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
                    "akun_siap": bool(kode) if satu_pt else None,
                    "akun_masalah": await masalah_akun(entity_id, j, kode) if kode else ""})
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
        raise SetorPajakNotFound("Setor pajak tidak ditemukan.")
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
    rows = await db[COLL].find(q, {"_id": 0}).sort([("tanggal_setor", -1), ("created_at", -1), ("id", -1)]) \
        .skip((page - 1) * page_size).limit(page_size).to_list(page_size)
    return {"items": [safe_doc(r) for r in rows], "total": total, "page": page, "page_size": page_size}


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════════
# Kewajiban per masa dari buku besar (bantuan isi nominal; selisih boleh)
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════════
JURNAL_KAS = ("cash_transaction", "cash_transaction_void")


async def kas_setor_pajak_ids(entity_q: Dict[str, Any]) -> set:
    """Id kas setor pajak dalam cakupan PT `entity_q` (`{}` / `{"entity_id": x}` / `{"entity_id": {"$in": …}}`).
    Jurnalnya (dan pembaliknya) = `source_type` di `JURNAL_KAS` + `source_id` id kas ini — dikecualikan dari angka
    "kewajiban lahir di masa" dan dari pembanding buku besar rekap PPN (`input_tax_service._gl_ppn_masa`)."""
    from db import db
    return set(await db.cash_transactions.distinct("id", {**(entity_q or {}), "ref_type": REF_TYPE}))


def jurnal_setor(je: Dict[str, Any], kas_ids: set) -> bool:
    return (je.get("source_type") or "") in JURNAL_KAS and (je.get("source_id") or "") in kas_ids


async def _mutasi_per_akun(entity_id: str, kode_key: Dict[str, str], masa: str,
                           kas_ids: set) -> Dict[str, float]:
    """Kredit − debit per AKUN HUTANG (kode hasil pemetaan kini) PT itu pada jurnal bukan `void` bertanggal buku di masa
    itu, tanpa jurnal setor pajak. `kode_key` = {kunci pemetaan: kode akun kini} (kunci belum dipetakan tidak ikut).

    G1-fix U-I1 — satu kode akun dihitung SEKALI, untuk satu kelompok: kode kini sebuah kunci milik kelompok kode itu;
    kode lama dari riwayat pemetaan (`known_codes`: jurnal lama yang masih di akun lama) milik kelompok kunci itu,
    KECUALI kode itu kini akun kunci lain (dulu kunci yang pernah salah dipetakan ke akun jenis lain ikut menjumlah akun
    itu: kewajiban PPh 23 menelan PPN). Kode lama yang muncul di riwayat dua kunci → kelompok kunci pertama (urutan
    jenis)."""
    from db import db
    from services import gl_mapping_service as glm
    from services import periodic_posting as pp
    milik: Dict[str, str] = {k: k for k in kode_key.values()}   # kode buku → kode kelompok
    for key, kode in kode_key.items():
        for c in await glm.known_codes(key, entity_id):
            if c and c not in milik:
                milik[c] = kode
    total = {k: 0.0 for k in kode_key.values()}
    if not milik:
        return total
    akhir = pp.akhir_periode(masa)
    q = {"entity_id": entity_id, "status": {"$ne": "void"}, "lines.account_code": {"$in": sorted(milik)},
         "date": {"$gte": f"{masa}-01", "$lte": f"{akhir}T23:59:59.999999"}}   # batas sama dengan laporan
    async for je in db.journal_entries.find(q, {"_id": 0, "lines": 1, "source_type": 1, "source_id": 1}):
        if jurnal_setor(je, kas_ids):
            continue
        for ln in je.get("lines") or []:
            grup = milik.get(ln.get("account_code") or "")
            if grup:
                total[grup] += float(ln.get("credit") or 0) - float(ln.get("debit") or 0)
    return {k: _r(v) for k, v in total.items()}


async def kewajiban(entity_id: str, masa: str) -> Dict[str, Any]:
    """Per jenis aktif PT itu untuk masa `masa`: `kewajiban` (mutasi kredit − debit AKUN hutangnya di masa itu menurut
    buku besar, tanpa jurnal setor pajak), `disetor` (Σ setoran jenis itu masa itu yang sedang/sudah diposting),
    `sisa` (= kewajiban akun − Σ setoran SEMUA jenis yang kini memakai akun yang sama; `akun_bersama` menandainya).

    G1-fix U-I1 — dikelompokkan per KODE AKUN hasil pemetaan (`account_for`), bukan per kunci pemetaan: PPh 23 dan
    PPh 4(2) yang sama-sama dipetakan ke 2-1300 = satu kewajiban akun (dulu dua kartu masing-masing menjumlah seluruh
    akun, tampil dua kali lipat, dan sisa kartu PPh 4(2) tidak turun saat PPh 23 disetor). Akun belum dipetakan →
    `akun_siap` False dan angka buku besar None (posting jenis itu ditolak)."""
    from db import db
    from services import gl_mapping_service as glm
    from services import periodic_posting as pp
    masa = _masa(masa)
    jenis = await daftar_jenis(entity_id)
    kas_ids = await kas_setor_pajak_ids({"entity_id": entity_id})
    disetor: Dict[str, float] = {}
    async for d in db[COLL].find({"entity_id": entity_id, "masa": masa, "status": {"$in": list(STATUS_DISETOR)}},
                                 {"_id": 0, "jenis": 1, "nominal": 1}):
        disetor[d.get("jenis") or ""] = disetor.get(d.get("jenis") or "", 0.0) + float(d.get("nominal") or 0)
    kode_of: Dict[str, str] = {}
    for key in dict.fromkeys(j["akun_key"] for j in jenis):
        kode_of[key] = await glm.account_for(key, entity_id) if key else ""
    buku = await _mutasi_per_akun(entity_id, {k: c for k, c in kode_of.items() if c}, masa, kas_ids)
    items = []
    for j in jenis:
        kode = kode_of.get(j["akun_key"]) or ""
        sekelompok = [x["kode"] for x in jenis if kode and kode_of.get(x["akun_key"]) == kode]
        dis_akun = _r(sum(disetor.get(k, 0.0) for k in sekelompok))
        kew = buku.get(kode) if kode else None
        items.append({"jenis": j["kode"], "nama": j["nama"], "akun_key": j["akun_key"], "akun_label": j["akun_label"],
                      "akun_siap": bool(kode), "akun_kode": kode,
                      "akun_masalah": await masalah_akun(entity_id, j, kode) if kode else "",
                      "akun_bersama": len(sekelompok) > 1,
                      "kewajiban": kew, "disetor": _r(disetor.get(j["kode"], 0.0)),
                      "disetor_akun": dis_akun, "sisa": _r(kew - dis_akun) if kew is not None else None})
    return {"entity_id": entity_id, "masa": masa, "masa_label": pp.label_periode(masa), "items": items}


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════════
# Posting — kontrak `02_STANDAR.md` §1 (PERIKSA → NIAT → EFEK+JURNAL → SELESAI; ULANG meneruskan)
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════════
PESAN_AKUN_BELUM = ('Akun "{label}" untuk setor {jenis} belum diatur untuk {pt}. Isi di Pengaturan › Keuangan & Pajak › '
                    'Pemetaan Akun, lalu posting lagi.')


async def _nama_pt(entity_id: str) -> str:
    from db import db
    e = await db.business_entities.find_one({"id": entity_id}, {"_id": 0, "short_name": 1, "legal_name": 1,
                                                                "name": 1}) or {}
    return e.get("short_name") or e.get("legal_name") or e.get("name") or "PT ini"


async def akun_hutang(entity_id: str, jenis: Dict[str, Any]) -> str:
    """Akun hutang pajak jenis itu dari Pemetaan Akun PT (PT → grup → bawaan registri yang KOSONG). Kosong → ditolak
    (H4: tidak ditebak)."""
    from services import gl_mapping_service as glm
    kode = await glm.account_for(jenis["akun_key"], entity_id)
    if not kode:
        raise SetorPajakConflict(PESAN_AKUN_BELUM.format(label=jenis["akun_label"], jenis=jenis["nama"],
                                                         pt=await _nama_pt(entity_id)))
    return kode


async def masalah_akun(entity_id: str, jenis: Dict[str, Any], kode: str) -> str:
    """Putaran 1 — akun hutang terpetakan yang TIDAK boleh dipakai jurnal setor ("" = boleh):

    * I-2 (`02` §1 P10): akun kontrol buku pembantu (hutang usaha, utang antar-PT, …) — setor pajak bukan pemiliknya;
    * I-1 (P9): kode itu juga bawaan kebutuhan lain yang di PT ini dipetakan ke akun lain, sehingga pemetaan ulang
      otomatis jurnal (`gl_mapping_service.remap_lines`, sumber `cash_transaction`) akan memindahkan baris setor ke akun
      yang tidak disebut dokumen dan tidak dibaca kartu kewajiban. Dihitung dengan fungsi yang SAMA dengan jurnalnya."""
    from services import gl_mapping_registry as reg
    from services import gl_mapping_service as glm
    ledger = (await glm.control_accounts(entity_id)).get(kode)
    if ledger:
        lbl = reg.CONTROL_LEDGERS.get(ledger, {}).get("label", ledger)
        return (f"Akun {kode} adalah akun kontrol buku pembantu {lbl}; setor {jenis['nama']} tidak boleh menjurnal "
                f"langsung ke sana. Pilih akun hutang pajak lain untuk \"{jenis['akun_label']}\" di Pengaturan › "
                "Keuangan & Pajak › Pemetaan Akun.")
    baris = (await glm.remap_lines([{"account_code": kode, "debit": 1.0, "credit": 0.0}], entity_id,
                                   "cash_transaction"))[0]
    jadi = baris.get("account_code") or ""
    if jadi != kode:
        lain = reg.BY_KEY.get(baris.get("mapping_key") or "", {}).get("label") or "kebutuhan lain"
        return (f"Akun {kode} juga akun bawaan \"{lain}\", yang di {await _nama_pt(entity_id)} dipetakan ke {jadi}: "
                f"jurnal kas akan memindahkan baris setor {jenis['nama']} ke {jadi}. Pilih akun hutang lain untuk "
                f"\"{jenis['akun_label']}\" di Pemetaan Akun, atau samakan pemetaan \"{lain}\" dengan {kode}.")
    return ""


async def _periksa_posting(doc: Dict[str, Any]) -> Dict[str, Any]:
    """PERIKSA tanpa tulisan: jenis masih aktif, akun hutang terpetakan & bisa dipakai, rekening, periode tanggal setor.
    → isian niat (akun, rekening, potret kewajiban)."""
    from services import gl_service as gl
    eid = doc["entity_id"]
    try:
        jenis = await jenis_dari_kode(eid, doc.get("jenis") or "")
        rek = await _rekening(eid, doc.get("account_id") or "", doc.get("cash_type") or "")
    except SetorPajakError as exc:
        raise SetorPajakConflict(str(exc)) from exc
    kontra = await akun_hutang(eid, jenis)
    alasan = await masalah_akun(eid, jenis, kontra)   # putaran 1 — I-2 akun kontrol (P10), I-1 pemetaan ulang (P9)
    if alasan:
        raise SetorPajakConflict(alasan)
    await gl.preflight_posting(eid, doc.get("tanggal_setor") or "")       # P2 — ClosedPeriodError → 409
    try:   # akun aktif/postable + periode, baris yang SAMA dengan jurnal kas yang akan terbit
        await gl.preflight_cash({"direction": "out", "amount": doc.get("nominal"), "entity_id": eid,
                                 "account_id": rek["account_id"], "cash_type": rek["cash_type"],
                                 "ref_type": REF_TYPE, "contra_account_code": kontra,
                                 "txn_date": doc.get("tanggal_setor") or ""})
    except gl.JournalValidationError as exc:
        raise SetorPajakConflict(f"Setor pajak {_nomor(doc)} belum bisa diposting: {exc}") from exc
    sisa = next((it for it in (await kewajiban(eid, doc["masa"]))["items"] if it["jenis"] == jenis["kode"]), {})
    potret = {"kewajiban": sisa.get("kewajiban"), "disetor_akun": sisa.get("disetor_akun"), "sisa": sisa.get("sisa"),
              "selisih": _r(float(doc.get("nominal") or 0) - float(sisa["sisa"])) if sisa.get("sisa") is not None
              else None}
    return {"akun_key": jenis["akun_key"], "jenis_nama": jenis["nama"], "contra_account_code": kontra, **rek,
            "potret_kewajiban": potret}


async def periksa_orang_kedua(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """PP-14 (PG-600) — yang memposting setor pajak bukan pembuat drafnya, bila PT menuntut dua orang atau nilainya di atas batas."""
    from services import uang_keluar
    await uang_keluar.periksa("setor_pajak", doc, actor, entity_id=doc.get("entity_id") or "", nominal=float(doc.get("nominal") or 0),
                              pengaju=[doc.get("created_by_id"), doc.get("created_by")], izin=(("tax_remittance", "post"),),
                              sebab="Anda yang membuat draf Setor Pajaknya. Simpan sebagai draf, lalu rekan Anda yang memposting")


async def posting(sid: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Draf → kas keluar + jurnal Dr hutang pajak jenisnya / Cr kas-bank. Galat: `SetorPajakConflict` 409 (status,
    akun belum dipetakan/nonaktif, rekening), `ClosedPeriodError` 409, `cash_ledger.CashPostingError` 409 (kas
    tersimpan, jurnal gagal → ulang dari Posting Gagal). Dokumen yang sudah `memposting` diteruskan; `diposting` =
    jawaban sama (kirim ulang)."""
    from core_utils import now_iso, safe_doc
    from db import db
    doc = await ambil(sid)
    if doc.get("status") == "diposting":
        return safe_doc(doc)
    if doc.get("status") == "memposting":
        return await selesaikan_posting(sid)
    if doc.get("status") != "draf":
        raise _tolak_status(doc, "diposting")
    # ── 1. PERIKSA (tanpa tulisan) ────────────────────────────────────────────────────────────────────────────────
    niat = await _periksa_posting(doc)
    await periksa_orang_kedua(doc, actor)
    # ── 2. NIAT (klaim bersyarat draf → memposting) ───────────────────────────────────────────────────────────────
    now = now_iso()
    res = await db[COLL].update_one({"id": sid, "status": "draf"}, {"$set": {
        **niat, "status": "memposting", "gl_status": "pending", "gl_error": "", "posted_by": actor.get("name", ""),
        "posted_by_id": actor.get("id", ""), "posting_started_at": now, "updated_at": now}})
    if not res.matched_count:   # diposting/dibatalkan proses lain di antara baca dan tulis
        fresh = await ambil(sid)
        if fresh.get("status") in ("memposting", "diposting"):
            return await selesaikan_posting(sid)
        raise _tolak_status(fresh, "diposting")
    return await selesaikan_posting(sid)


async def _jurnal_kas_terposting(doc: Dict[str, Any]) -> bool:
    """G3-D — kas setoran ada, tidak batal, dan jurnalnya sudah terposting (jurnal aktif ber-sumber kas itu). Pemetaan akun yang
    berubah sesudahnya tidak mengubah jurnal yang sudah ada, jadi pemeriksaan ulang akun hanya akan menahan penyelesaian
    (mis. proses terputus antara jurnal dan penandaan `diposting`)."""
    from db import db
    cid = doc.get("cash_txn_id") or ""
    if not cid:
        return False
    kas = await db.cash_transactions.find_one({"id": cid}, {"_id": 0, "status": 1})
    if not kas or kas.get("status") == "void":
        return False
    return bool(await db.journal_entries.find_one(
        {"source_type": "cash_transaction", "source_id": cid, "status": {"$ne": "void"}}, {"_id": 0, "id": 1}))


async def periksa_ulang_akun(doc: Dict[str, Any]) -> None:
    """G1-fix U-M5 — ULANG (dari dokumen atau panel Posting Gagal) menjalankan `masalah_akun` lagi atas akun hutang yang
    dipotret di niat (`contra_account_code`): pemetaan bisa berubah di antara jurnal gagal dan ulang, dan pemetaan ulang
    otomatis jurnal kas (I-1) lalu memindahkan baris setor ke akun yang tidak disebut dokumen. Ditolak →
    `SetorPajakConflict` (409) sebelum jurnal apa pun; setoran tetap `memposting`. Tanpa akun terpotret → lewat."""
    kode = doc.get("contra_account_code") or ""
    if not kode:
        return
    if await _jurnal_kas_terposting(doc):   # G3-D — jurnal kas SUDAH terposting: tidak ada yang bisa berubah lagi, jangan menahan
        return
    jenis = {"kode": doc.get("jenis") or "", "nama": doc.get("jenis_nama") or doc.get("jenis") or "",
             "akun_key": doc.get("akun_key") or "", "akun_label": _label_akun(doc.get("akun_key") or "")}
    alasan = await masalah_akun(doc["entity_id"], jenis, kode)
    if alasan:
        raise SetorPajakConflict(f"Setor pajak {_nomor(doc)} belum bisa diselesaikan: {alasan}")


async def periksa_ulang_kas(sid: str) -> None:
    """Kait panel Posting Gagal (`posting_registry._retry_cash`) SEBELUM jurnal kas setoran diulang: setoran yang masih
    `memposting` diperiksa ulang akunnya (`periksa_ulang_akun`). Status lain tidak diperiksa."""
    from db import db
    doc = await db[COLL].find_one({"id": sid or "__none__"}, {"_id": 0})
    if doc and doc.get("status") == "memposting":
        await periksa_ulang_akun(doc)


async def selesaikan_posting(sid: str) -> Dict[str, Any]:
    """EFEK + JURNAL + SELESAI (dan ULANG dari Posting Gagal lewat `posting_registry._retry_cash`): kas keluar ber-id tetap
    dari id setoran → jurnal kas tahan-gagal → `diposting`."""
    from core_utils import now_iso, safe_doc
    from db import db
    from services import cash_ledger
    from services import periodic_posting as pp
    doc = await ambil(sid)
    if doc.get("status") == "diposting":
        return safe_doc(doc)
    if doc.get("status") != "memposting":
        raise _tolak_status(doc, "diposting")
    await periksa_ulang_akun(doc)   # G1-fix U-M5 — akun masih boleh dipakai jurnal setor (tanpa tulisan bila ditolak)

    async def _tandai_gagal(exc: "cash_ledger.CashPostingError") -> None:
        await db[COLL].update_one({"id": sid, "status": "memposting"}, {"$set": {
            "cash_txn_id": exc.txn.get("id", ""), "cash_txn_number": exc.txn.get("number", ""), "gl_status": "failed",
            "gl_error": str(exc.error)[:300], "gl_failed_at": now_iso(), "updated_at": now_iso()}})

    cid = doc.get("cash_txn_id") or ""
    kas = await db.cash_transactions.find_one({"id": cid}, {"_id": 0}) if cid else None
    if kas:
        # Putaran 1 (M-3) — kas setoran SUDAH ada (jurnalnya gagal tadi): selesaikan dari kas itu (`ensure_posted`),
        # bukan lewat pembuat kas lagi — pemeriksaan rekening/periode pembuat kas tidak boleh menahan setoran yang
        # kasnya sudah tercatat (mis. rekening dinonaktifkan sesudah jurnal gagal).
        if kas.get("status") == "void":
            raise SetorPajakConflict(f"Kas setoran {kas.get('number') or cid} untuk {_nomor(doc)} sudah dibatalkan di "
                                     "luar dokumen ini, jadi setoran tidak bisa diselesaikan. Minta Admin memeriksa "
                                     "jejak kas itu.")
        try:
            await cash_ledger.ensure_posted(cid)
        except cash_ledger.CashPostingError as exc:
            await _tandai_gagal(exc)
            raise
        txn = await db.cash_transactions.find_one({"id": cid}, {"_id": 0}) or kas
    else:
        try:
            txn = await cash_ledger.create_cash(
                entity_id=doc["entity_id"], direction="out", amount=float(doc["nominal"]), ref_type=REF_TYPE,
                ref_id=sid, account_id=doc.get("account_id") or "", cash_type=doc.get("cash_type") or "kas_besar",
                txn_date=doc.get("tanggal_setor") or "", category="setor pajak",
                description=f"Setor {doc.get('jenis_nama') or doc.get('jenis')} masa {pp.label_periode(doc['masa'])} "
                            f"({_nomor(doc)})",
                actor=doc.get("posted_by") or "system", contra_account_code=doc.get("contra_account_code") or "",
                extra={"tax_remittance_jenis": doc.get("jenis"), "masa": doc.get("masa"),
                       "reference": doc.get("ntpn") or ""})
        except cash_ledger.CashPostingError as exc:   # kas tersimpan `failed` → Posting Gagal "Transaksi Kas"
            await _tandai_gagal(exc)
            raise
        except cash_ledger.CashRejected as exc:   # ditolak SEBELUM kas tertulis (mis. periode baru saja ditutup)
            res = await db[COLL].update_one({"id": sid, "status": "memposting", "cash_txn_id": ""}, {"$set": {
                "status": "draf", "gl_status": "", "updated_at": now_iso()}})
            lanjut = f" Setor pajak {_nomor(doc)} kembali menjadi draf." if res.modified_count else ""
            raise SetorPajakConflict(f"{exc.detail}{lanjut}") from exc
    je = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": txn["id"],
                                            "status": {"$ne": "void"}}, {"_id": 0, "id": 1, "number": 1})
    selesai = await db[COLL].update_one({"id": sid, "status": "memposting"}, {"$set": {
        "status": "diposting", "gl_status": "posted" if je else (txn.get("gl_status") or "posted"), "gl_error": "",
        "cash_txn_id": txn["id"], "cash_txn_number": txn.get("number", ""),
        "journal_entry_id": (je or {}).get("id", ""), "journal_entry_number": (je or {}).get("number", ""),
        "posted_at": now_iso(), "updated_at": now_iso()}})
    jadi = safe_doc(await ambil(sid))
    if selesai.modified_count:   # G2-C — dua orang menekan bersamaan atau diulang dari Posting Gagal: tetap satu catatan
        from dependencies import audit
        await audit(jadi.get("posted_by") or "system", "tax_remittance_posted", COLL, sid,
                    {k: jadi.get(k) for k in ("number", "jenis", "masa", "nominal", "contra_account_code",
                                              "cash_txn_number", "journal_entry_number")}, scope_entity_id=jadi.get("entity_id"))
    return jadi


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════════
# Batal — P7: draf tanpa jurnal; diposting = kas setoran dibalik lewat pintu tahan-gagal, bertanggal setor
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════════
async def batal(sid: str, actor: Dict[str, Any], reason: str) -> Dict[str, Any]:
    """Batalkan setor pajak. Draf → `batal` tanpa jurnal. Diposting → `membatalkan` → jurnal pembalik kas setoran
    (`post_durable` jenis `cash_transaction_void`, bertanggal setor seperti batal setoran gaji PY-T4) → kas `void` →
    `batal`; pembalik gagal → kembali `diposting` (409). Galat: `SetorPajakError` 400 (alasan), `SetorPajakConflict`
    409 (status, kas sudah dicocokkan, pembalik gagal), `ClosedPeriodError` 409 (periode tanggal setor)."""
    from core_utils import now_iso, safe_doc
    from db import db
    from input_rules import count_letters
    from services import gl_service as gl
    from services import kas_void_klaim as kvk
    from services.nilai_pengaturan import nilai
    doc = await ambil(sid)
    # ── 1. PERIKSA (tanpa tulisan) ────────────────────────────────────────────────────────────────────────────────
    alasan = (reason or "").strip()
    # G1-fix U-M4 — panjang minimum = pengaturan `payment.alasan_min_huruf` PT setoran (bawaan 5 = K-14), satu angka
    # dengan jalur uang masuk G1-A (dulu konstanta 5 tertanam di sini).
    n = int(await nilai("payment.alasan_min_huruf", doc.get("entity_id") or ""))
    if count_letters(alasan) < n:
        raise SetorPajakError(f"Alasan wajib diisi (minimal {n} huruf).")
    nama, st = actor.get("name", "system"), doc.get("status")
    jejak = {"void_reason": alasan[:500], "voided_by": nama, "voided_by_id": actor.get("id", "")}
    if st == "draf":
        res = await db[COLL].update_one({"id": sid, "status": "draf"}, {"$set": {
            "status": "batal", **jejak, "voided_at": now_iso(), "void_journal_id": "", "void_journal_number": "",
            "updated_at": now_iso()}})
        if not res.matched_count:
            raise _tolak_status(await ambil(sid), "dibatalkan")
        await _lepas_tanda_mutasi(sid)
        return safe_doc(await ambil(sid))
    if st == "memposting":
        raise SetorPajakConflict(f"Setor pajak {_nomor(doc)} masih Sedang diposting (jurnalnya gagal). Selesaikan dulu "
                                 "dari Posting Gagal atau posting lagi, lalu batalkan.")
    if st != "diposting":
        raise _tolak_status(doc, "dibatalkan")
    tanggal = doc.get("tanggal_setor") or ""
    await gl.preflight_posting(doc["entity_id"], tanggal)
    cid = doc.get("cash_txn_id") or ""
    kas = await db.cash_transactions.find_one({"id": cid or "__none__"}, {"_id": 0})
    if kas and float(kas.get("reconciled_amount") or 0) > 0:
        raise SetorPajakConflict("Kas setor pajak ini sudah dicocokkan dengan mutasi bank — lepaskan dulu di "
                                 "Rekonsiliasi Bank.")
    # ── 2. NIAT ────────────────────────────────────────────────────────────────────────────────────────────────────
    if not (await db[COLL].update_one({"id": sid, "status": "diposting"}, {"$set": {
            "status": "membatalkan", "void_reason": alasan[:500], "updated_at": now_iso()}})).matched_count:
        raise _tolak_status(await ambil(sid), "dibatalkan")
    # ── 3. EFEK + JURNAL (pintu kas tahan-gagal) ──────────────────────────────────────────────────────────────────
    rev: Dict[str, Any] = {}
    try:
        if kas and kas.get("status") != "void":
            # P1-F — satu pintu batal kas: jurnal asal dipastikan, pembalik, lalu `void`, bersyarat belum tercocok
            batal = await kvk.batal_kas(cid, alasan=alasan[:500], pelaku=actor, tgl=tanggal, label=_nomor(doc),
                                        dokumen=COLL, pemilik=sid)
            if not batal:
                raise RuntimeError("kasnya sedang dibatalkan proses lain. Coba lagi beberapa menit lagi")
            rev = {"id": batal.get("void_journal_entry_id") or ""}
    except Exception as exc:  # noqa: BLE001 — pembalik gagal: setoran kembali Diposting, kas tidak di-void
        await db[COLL].update_one({"id": sid, "status": "membatalkan"}, {"$set": {"status": "diposting",
                                                                                  "updated_at": now_iso()},
                                                                         "$unset": {"void_reason": ""}})
        if isinstance(exc, kvk.KasTidakDibatalkan):   # dicocokkan dengan mutasi bank sesudah diperiksa
            raise SetorPajakConflict(f"{exc} Setoran tetap Diposting.") from exc
        pesan = getattr(exc, "error", None) or getattr(exc, "detail", None) or str(exc)
        raise SetorPajakConflict(f"Jurnal pembalik setor pajak gagal: {pesan}. Setoran tetap Diposting.") from exc
    if rev.get("id") and not rev.get("number"):
        rev = await db.journal_entries.find_one({"id": rev["id"]}, {"_id": 0, "id": 1, "number": 1}) or rev
    # ── 4. SELESAI ─────────────────────────────────────────────────────────────────────────────────────────────────
    await db[COLL].update_one({"id": sid, "status": "membatalkan"}, {"$set": {
        "status": "batal", **jejak, "voided_at": now_iso(), "void_journal_id": rev.get("id", ""),
        "void_journal_number": rev.get("number", ""), "updated_at": now_iso()}})
    await _lepas_tanda_mutasi(sid)
    return safe_doc(await ambil(sid))


async def _lepas_tanda_mutasi(sid: str) -> None:
    """G3-E1 putaran 2 (N-1) — setoran dari "Catat dari mutasi" yang dibatalkan: penanda baris mutasi asalnya (yang
    belum cocok) dilepas supaya baris tidak terkunci."""
    from services import bank_line_booking_service as cdm
    await cdm.lepas_tanda_dokumen(REF_TYPE, sid)


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════════
# Lampiran bukti setor (opsional): unggah saat draf atau sesudah diposting (bukti/NTPN sering terbit sesudah bayar);
# hapus hanya saat draf. Dokumen batal/dalam proses tidak menerima lampiran.
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════════
STATUS_LAMPIRAN = ("draf", "diposting")


def _lampiran_dari(doc: Dict[str, Any], att_id: str) -> Dict[str, Any]:
    att = next((a for a in doc.get("attachments") or [] if a.get("id") == att_id), None)
    if not att:
        raise SetorPajakNotFound("Lampiran tidak ditemukan.")
    return att


async def tambah_lampiran(sid: str, filename: str, content_type: str, data: bytes,
                          actor: Dict[str, Any]) -> Dict[str, Any]:
    from core_utils import new_id, now_iso
    from db import db
    from services import storage_service as storage
    doc = await ambil(sid)
    if doc.get("status") not in STATUS_LAMPIRAN:
        raise _tolak_status(doc, "diberi lampiran")
    try:
        ct = storage.validate_upload(filename, content_type, len(data), data[:16])
    except ValueError as exc:
        raise SetorPajakError(str(exc)) from exc
    att_id = new_id("att")
    path = f"tax_remittances/{sid}/{att_id}.{storage.ext_of(filename)}"
    await storage.put_object(path, data, ct)
    att = {"id": att_id, "filename": filename or "lampiran", "content_type": ct, "size": len(data), "path": path,
           "uploaded_by": actor.get("name", ""), "uploaded_by_id": actor.get("id", ""), "uploaded_at": now_iso()}
    res = await db[COLL].update_one({"id": sid, "status": {"$in": list(STATUS_LAMPIRAN)}},
                                    {"$push": {"attachments": att}, "$set": {"updated_at": now_iso()}})
    if not res.modified_count:   # dibatalkan di antara baca dan tulis — berkas yang terlanjur tersimpan dibuang
        try:
            await storage.delete_object(path)
        except Exception:  # noqa: BLE001
            pass
        raise _tolak_status(await ambil(sid), "diberi lampiran")
    return att


async def ambil_lampiran(sid: str, att_id: str):
    """→ (lampiran, isi berkas). Tidak ada → `SetorPajakError` (router 404)."""
    from services import storage_service as storage
    att = _lampiran_dari(await ambil(sid), att_id)
    try:
        data, _ = await storage.get_object(att["path"])
    except (FileNotFoundError, ValueError) as exc:
        raise SetorPajakNotFound("Berkas lampiran tidak ditemukan di penyimpanan.") from exc
    return att, data


async def hapus_lampiran(sid: str, att_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    from core_utils import now_iso, safe_doc
    from db import db
    doc = await ambil(sid)
    if doc.get("status") != "draf":
        raise SetorPajakConflict(f"Lampiran setor pajak {_nomor(doc)} hanya bisa dihapus saat draf.")
    _lampiran_dari(doc, att_id)
    res = await db[COLL].update_one({"id": sid, "status": "draf"}, {"$pull": {"attachments": {"id": att_id}},
                                                                     "$set": {"updated_at": now_iso()}})
    if not res.modified_count:
        raise SetorPajakConflict(f"Setor pajak {_nomor(doc)} baru saja diubah proses lain. Muat ulang lalu ulangi.")
    return safe_doc(await ambil(sid))


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════════
# Pagar kas manual (14-RB-04): setor pajak tidak lagi diam-diam menjadi beban 6-4000
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════════
KUNCI_KATA_KAS = "tax.setor_pajak_kata_kas_manual"
PESAN_KAS_MANUAL = ('Kas keluar ini tampak seperti setor pajak (kata "{kata}"). Setor PPN, PPh 23, dan PPh 4(2) dicatat '
                    "lewat Pajak › PPN & PPh › Setor pajak supaya hutang pajaknya turun — kas manual akan "
                    "membebankannya ke beban operasional. Setor PPh 21 dan BPJS lewat Penggajian › Setoran & Pajak.")


async def kas_manual_setor_pajak(entity_id: str, direction: str, category: Any, description: Any) -> str:
    """Pintu kas MANUAL (`routers/cash.py` POST `/cash-transactions`; kartu Asisten memanggil rute yang sama): kata
    pengaturan `tax.setor_pajak_kata_kas_manual` PT itu yang ada di kategori/keterangan kas KELUAR → kata itu (tolak);
    tidak ada / kas masuk / daftar kosong → "". Kata dicocokkan di awal kata ("pph" kena "PPh21", tidak kena
    "suppnya").

    G1-fix U-M1 — kategori Prive (G1-A, `gl_service.kategori_prive`) tidak diperiksa: pajak PRIBADI pemilik yang dibayar
    dari kas perusahaan ("Setor PPh pribadi pemilik") sah sebagai Prive; Setor pajak akan membebankannya ke hutang pajak
    perusahaan. Berlaku di kedua pintu (rute kas manual dan persetujuan pengajuan kas keluar) karena keduanya memanggil
    fungsi ini."""
    import re
    from services.config_resolver import value_of
    from services.gl_service import kategori_prive
    if direction != "out" or kategori_prive(category):
        return ""
    kata = await value_of(KUNCI_KATA_KAS, {"entity_id": entity_id} if entity_id else {})
    teks = " ".join(f"{category or ''} {description or ''}".lower().split())   # putaran 1 — spasi ganda/baris baru
    for k in kata if isinstance(kata, list) else []:
        k = " ".join(str(k or "").lower().split())
        if k and re.search(r"(?<![a-z0-9])" + re.escape(k), teks):
            return k
    return ""


async def selesaikan_dari_kas(sid: str) -> None:
    """Kait ulang panel Posting Gagal (`posting_registry._retry_cash`): jurnal kas setoran baru saja terbit → setoran yang
    masih `memposting` menjadi `diposting`. Status lain tidak disentuh."""
    from db import db
    doc = await db[COLL].find_one({"id": sid or "__none__"}, {"_id": 0, "status": 1})
    if doc and doc.get("status") == "memposting":
        await selesaikan_posting(sid)
