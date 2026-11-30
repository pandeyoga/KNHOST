"""G5-C (BK-1, permintaan pemilik N13 + tambahan pemilik 1; keputusan O7-3, O7-4) — **Bukti Kas Keluar / Masuk
(BKK/BKM)**: dokumen bernomor sendiri (`cash_vouchers`, nomor `{KODE PT}/BKK-YYMM-NNNN` / `BKM-…`, Penomoran Dokumen
jenis `bkk`/`bkm`) yang menunjuk 1…n transaksi kas (`cash_transactions`) dengan PT, rekening, dan arah yang sama.

Rancangan: `docs/superpowers/plans/2026-11-29-g5-c-kas-kecil-bkk.md` (Tugas 5); audit sumber
`docs/audit/permintaan-pemilik-2026-11-29/14_keuangan_rekon_aset_kas_gaji.md` §3.3, §3.7 BK-1, §3.8.

* **Tidak menjurnal** — dokumen pengelompok & cetak saja; tidak ada jalur uang baru. Kas & jurnal tetap milik
  dokumennya (kas manual, pengeluaran kas kecil, kwitansi, bayar pemasok, catat dari mutasi, …).
* **Bawaan per transaksi, Finance boleh menggabung (O7-3):** `buat([kas])` satu kas = bukti per transaksi (id tetap dari
  id kas + generasi → klik ganda / dua orang = satu bukti); `buat([kas1, kas2, …])` = bukti gabungan (rekening, arah, PT
  sama). Satu kas hanya di SATU bukti aktif: klaim bersyarat `cash_transactions.bukti_kas_id` (update tanpa upsert;
  klaim yang tertinggal tanpa dokumen bukti lebih dari `KLAIM_BASI_MENIT` diambil alih). `batal` (beralasan) melepas
  kas-nya; bukti baru untuk kas itu bernomor berikutnya.
* **Tunai dan bank (O7-4)**, termasuk baris Rekonsiliasi Bank yang tercocok/dicatat dari mutasi: `untuk_mutasi` /
  `buat_dari_mutasi` membuat atau membuka bukti untuk kas yang tertaut baris mutasi itu.
* **Kas batal sesudah masuk bukti** — bukti tidak diubah; rinciannya menandai baris kas yang batal (`ada_batal`).
* **Cetak** lewat registri PDF (`pdf_resolvers.DOC_REGISTRY` jenis `cash_voucher_out` / `cash_voucher_in`, modul izin
  `cash_voucher`): naskah, kop, TTD, tanda air per PT di Desainer PDF. Nominal kelompok `kas_bank` (`nominal_registry`).
"""
from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException
from pymongo import ReturnDocument

from core_utils import new_id, next_doc_number, now_iso, safe_doc
from db import db

logger = logging.getLogger(__name__)

COLL = "cash_vouchers"
AKTIF, BATAL = "aktif", "batal"
STATUS_LABEL = {AKTIF: "Aktif", BATAL: "Dibatalkan"}
#: arah kas → (jenis nomor, judul, jenis cetak registri)
JENIS = {"out": ("bkk", "Bukti Kas Keluar", "cash_voucher_out"), "in": ("bkm", "Bukti Kas Masuk", "cash_voucher_in")}
MAKS_KAS = 100
KLAIM_BASI_MENIT = 10
ALASAN_MIN = 5
EPS = 0.005

PESAN_TIDAK_ADA = "Bukti kas tidak ditemukan."
PESAN_KOSONG = "Pilih minimal satu transaksi kas."
PESAN_MAKS = f"Satu bukti kas paling banyak {MAKS_KAS} transaksi kas."
PESAN_KAS_TIDAK_ADA = "Transaksi kas {id} tidak ditemukan di PT ini."
PESAN_KAS_BATAL = "Transaksi kas {nomor} sudah dibatalkan, jadi tidak bisa masuk bukti kas."
PESAN_BEDA = ("Transaksi kas dalam satu bukti harus dari PT, rekening, dan arah yang sama. {nomor} berbeda "
              "({sebab}).")
PESAN_SUDAH = "Transaksi kas {nomor} sudah ada di bukti kas {bukti}. Batalkan bukti itu dulu bila mau digabung ulang."
PESAN_ALASAN = f"Alasan pembatalan wajib diisi (minimal {ALASAN_MIN} huruf)."
PESAN_MUTASI_BELUM = ("Mutasi bank ini belum dicocokkan, dicatat, atau dititipkan, jadi belum ada transaksi kas untuk bukti "
                      "kasnya.")


def _galat(status: int, pesan: str) -> HTTPException:
    return HTTPException(status_code=status, detail=pesan)


def _f(x: Any) -> float:
    try:
        return round(float(x or 0), 2)
    except (TypeError, ValueError):
        return 0.0


def _tanggal(nilai: Any) -> str:
    from services.book_date import tanggal_buku
    try:
        return tanggal_buku(nilai or None)
    except (TypeError, ValueError):
        return tanggal_buku()


def _jejak(aksi: str, actor: Dict[str, Any], catatan: str = "") -> Dict[str, Any]:
    return {"aksi": aksi, "oleh": (actor or {}).get("name") or "", "oleh_id": (actor or {}).get("id") or "",
            "pada": now_iso(), "catatan": catatan}


def _bentuk(doc: Dict[str, Any]) -> Dict[str, Any]:
    out = safe_doc(dict(doc))
    out["status_label"] = STATUS_LABEL.get(out.get("status"), out.get("status") or "")
    out["judul"] = JENIS.get(out.get("direction"), ("", "Bukti Kas", ""))[1]
    out["doc_type"] = JENIS.get(out.get("direction"), ("", "", ""))[2]
    return out


async def _ambil(vid: str) -> Dict[str, Any]:
    doc = await db[COLL].find_one({"id": vid}, {"_id": 0})
    if not doc:
        raise _galat(404, PESAN_TIDAK_ADA)
    return doc


def _bebas() -> Dict[str, Any]:
    return {"$or": [{"bukti_kas_id": {"$exists": False}}, {"bukti_kas_id": {"$in": [None, ""]}}]}


async def _lepas_klaim_basi(kas: Dict[str, Any]) -> None:
    """Klaim bukti yang tertinggal (proses mati sebelum dokumen bukti tersimpan) lebih lama dari batas → dilepas.
    G5-C R1 (T5 I-1) — penanda yang menunjuk bukti yang SUDAH BATAL juga dilepas (kas bebas, bukan terkunci permanen)."""
    vid = kas.get("bukti_kas_id") or ""
    if not vid:
        return
    ada = await db[COLL].find_one({"id": vid}, {"_id": 0, "status": 1})
    if ada and ada.get("status") != AKTIF:
        await db.cash_transactions.update_one({"id": kas["id"], "bukti_kas_id": vid},
                                              {"$unset": {"bukti_kas_id": "", "bukti_kas_number": "",
                                                          "bukti_kas_klaim_pada": ""}})
        return
    if ada:
        return
    pada = str(kas.get("bukti_kas_klaim_pada") or "")
    try:
        dt = datetime.fromisoformat(pada.replace("Z", "+00:00"))
    except ValueError:
        dt = None
    if dt and datetime.now(timezone.utc) - (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)) < \
            timedelta(minutes=KLAIM_BASI_MENIT):
        return
    await db.cash_transactions.update_one({"id": kas["id"], "bukti_kas_id": vid},
                                          {"$unset": {"bukti_kas_id": "", "bukti_kas_number": "",
                                                      "bukti_kas_klaim_pada": ""}})


async def _kas_sah(cash_ids: List[str], entity_ids: List[str], vid: str) -> List[Dict[str, Any]]:
    """PERIKSA tanpa tulisan: kas ada di cakupan PT pengguna, tidak batal, satu PT + rekening + arah, belum di bukti
    aktif lain (klaim oleh `vid` sendiri = boleh, ulang yang sama)."""
    ids = list(dict.fromkeys(i for i in (cash_ids or []) if str(i or "").strip()))
    if not ids:
        raise _galat(400, PESAN_KOSONG)
    if len(ids) > MAKS_KAS:
        raise _galat(400, PESAN_MAKS)
    rows = {k["id"]: k for k in await db.cash_transactions.find({"id": {"$in": ids}}, {"_id": 0}).to_list(None)}
    out: List[Dict[str, Any]] = []
    for i in ids:
        k = rows.get(i)
        if not k or (k.get("entity_id") or "") not in (entity_ids or []):
            raise _galat(404, PESAN_KAS_TIDAK_ADA.format(id=i))
        if k.get("status") == "void":
            raise _galat(409, PESAN_KAS_BATAL.format(nomor=k.get("number") or i))
        if k.get("bukti_kas_id") and k.get("bukti_kas_id") != vid:
            await _lepas_klaim_basi(k)
            k = await db.cash_transactions.find_one({"id": i}, {"_id": 0}) or k
            if k.get("bukti_kas_id") and k.get("bukti_kas_id") != vid:
                raise _galat(409, PESAN_SUDAH.format(nomor=k.get("number") or i,
                                                     bukti=k.get("bukti_kas_number") or "lain"))
        out.append(k)
    acuan = out[0]
    for k in out[1:]:
        for f, sebab in (("entity_id", "PT lain"), ("account_id", "rekening lain"), ("direction", "arah lain")):
            if (k.get(f) or "") != (acuan.get(f) or ""):
                raise _galat(409, PESAN_BEDA.format(nomor=k.get("number") or k["id"], sebab=sebab))
    if not acuan.get("account_id"):
        raise _galat(409, f"Transaksi kas {acuan.get('number', '')} belum punya rekening; tetapkan rekeningnya dulu "
                          "di Rekening & Saldo.")
    return sorted(out, key=lambda k: (str(k.get("txn_date") or ""), str(k.get("number") or "")))


async def _id_gabungan(kunci: str) -> str:
    """G5-C R1 (T5 I-1) — id bukti gabungan dari kunci idempotensi, BERGENERASI: kunci yang sama sesudah buktinya batal
    (klik Bukti kas lagi dari mutasi yang sama, atau kunci dipakai ulang lewat TTL) → id baru, bukan menghidupkan id bukti
    yang batal. Generasi 0 = bentuk lama (bukti yang sudah ada tetap dikenali)."""
    for gen in range(MAKS_KAS + 1):
        dasar = f"gabung|{kunci}" if gen == 0 else f"gabung|{kunci}|{gen}"
        vid = "bkv_" + hashlib.sha1(dasar.encode("utf-8")).hexdigest()[:24]
        ada = await db[COLL].find_one({"id": vid}, {"_id": 0, "status": 1})
        if not ada or ada.get("status") == AKTIF:
            return vid
    return new_id("bkv")


async def _id_per_transaksi(cash_id: str) -> str:
    """Id tetap bukti per transaksi: turunan id kas + generasi (bukti lama kas itu yang sudah batal menaikkan generasi)."""
    gen = await db[COLL].count_documents({"cash_ids": cash_id, "status": BATAL, "mode": "per_transaksi"})
    return "bkv_" + hashlib.sha1(f"{cash_id}|{gen}".encode("utf-8")).hexdigest()[:24]


def _item(k: Dict[str, Any]) -> Dict[str, Any]:
    from services.cash_ledger import REF_LABEL
    return {"cash_id": k["id"], "number": k.get("number") or "", "txn_date": _tanggal(k.get("txn_date")),
            "description": k.get("description") or "", "category": k.get("category") or "",
            "amount": _f(k.get("amount")), "ref_type": k.get("ref_type") or "",
            "ref_label": REF_LABEL.get(k.get("ref_type") or "", "") if (k.get("ref_type") or "") != "manual"
            else "kas manual"}


async def buat(cash_ids: List[str], actor: Dict[str, Any], entity_ids: List[str], *, idem_key: str = "",
               sumber: str = "") -> Dict[str, Any]:
    """Buat bukti kas untuk 1…n transaksi kas. Satu kas = per transaksi (id tetap); banyak = gabungan (id dari kunci
    idempotensi). Kas yang sudah di bukti ini (ulang) → bukti yang sama. PERIKSA → KLAIM kas → NOMOR → SIMPAN."""
    ids = list(dict.fromkeys(i for i in (cash_ids or []) if str(i or "").strip()))
    if not ids:
        raise _galat(400, PESAN_KOSONG)
    if len(ids) == 1:
        vid, mode = await _id_per_transaksi(ids[0]), "per_transaksi"
    else:
        kunci = (idem_key or "").strip()[:120]
        vid = await _id_gabungan(kunci) if kunci else new_id("bkv")
        mode = "gabung"
    ada = await db[COLL].find_one({"id": vid}, {"_id": 0})
    if ada and ada.get("status") == AKTIF:
        # G5-C R1 (T5 I-2) — bukti yang sudah ada hanya dikembalikan dalam cakupan PT pengguna (sama dengan GET rincian).
        if (ada.get("entity_id") or "") not in (entity_ids or []):
            raise _galat(404, PESAN_KAS_TIDAK_ADA.format(id=ids[0]))
        return _bentuk(ada)
    kas = await _kas_sah(ids, entity_ids, vid)
    # ── KLAIM tiap kas (bersyarat: belum di bukti lain) ──
    now = now_iso()
    diklaim: List[str] = []
    for k in kas:
        res = await db.cash_transactions.update_one(
            {"id": k["id"], "status": {"$ne": "void"}, "$or": [*_bebas()["$or"], {"bukti_kas_id": vid}]},
            {"$set": {"bukti_kas_id": vid, "bukti_kas_klaim_pada": now}})
        if not res.matched_count:
            for cid in diklaim:   # lepas yang sudah diklaim — tidak ada nomor yang terpakai
                await db.cash_transactions.update_one({"id": cid, "bukti_kas_id": vid},
                                                      {"$unset": {"bukti_kas_id": "", "bukti_kas_klaim_pada": ""}})
            segar = await db.cash_transactions.find_one({"id": k["id"]}, {"_id": 0}) or {}
            raise _galat(409, PESAN_SUDAH.format(nomor=k.get("number") or k["id"],
                                                 bukti=segar.get("bukti_kas_number") or "lain"))
        diklaim.append(k["id"])
    # ── NOMOR + SIMPAN ──
    acuan = kas[0]
    arah = acuan.get("direction") or "out"
    jenis, judul, _dt = JENIS[arah]
    tanggal = max(_tanggal(k.get("txn_date")) for k in kas)
    yymm = tanggal[2:4] + tanggal[5:7]
    eid = acuan.get("entity_id") or ""
    # G5-C R1 (T5 M5) — `at` = tanggal bukti: sisipan tanggal yang diganti di Penomoran (mis. YYYYMM) tetap memakai
    # bulan kas, bukan jam sekarang (awalan berstempel YYMM tetap untuk format bawaan, KPT5a).
    async def _nomor_baru() -> str:
        return await next_doc_number(COLL, "number", f"BKK-{yymm}-" if arah == "out" else f"BKM-{yymm}-", width=4,
                                     entity_id=eid, at=datetime.strptime(tanggal, "%Y-%m-%d"))
    nomor = await _nomor_baru()
    rek = await db.bank_accounts.find_one({"id": acuan.get("account_id")}, {"_id": 0, "name": 1, "location_id": 1}) or {}
    items = [_item(k) for k in kas]
    doc = {"id": vid, "number": nomor, "jenis": jenis, "direction": arah, "entity_id": eid,
           "account_id": acuan.get("account_id") or "", "account_name": rek.get("name") or "",
           "account_code": acuan.get("account_code") or "", "cash_type": acuan.get("cash_type") or "",
           "location_id": rek.get("location_id") or "", "mode": mode, "sumber": sumber or "",
           "cash_ids": [k["id"] for k in kas], "items": items, "total": _f(sum(i["amount"] for i in items)),
           "tanggal": tanggal, "status": AKTIF, "dibuat_oleh": (actor or {}).get("name") or "",
           "dibuat_oleh_id": (actor or {}).get("id") or "", "jejak": [_jejak("buat", actor, judul)],
           "idempotency_key": (idem_key or "")[:120], "created_at": now, "updated_at": now}
    from pymongo.errors import DuplicateKeyError
    for _coba in range(COBA_NOMOR):
        try:
            await db[COLL].update_one({"id": vid}, {"$setOnInsert": doc}, upsert=True)
            break
        except DuplicateKeyError as exc:
            if not _tabrakan_nomor(exc):
                # G5-C R1 (T5 M8) — dua klik bersamaan: upsert yang kalah pada indeks unik `uq_id` membaca bukti
                # pemenangnya (pola `hr_pay_inputs.enqueue_input`); nomor permintaan ini tidak terpakai (celah nomor).
                break
            # G5-C R2 (N7) — tabrakan NOMOR (`uq_number`, mis. deret tergeser data lama): ambil nomor berikutnya.
            doc["number"] = await _nomor_baru()
    else:
        await db.cash_transactions.update_many({"id": {"$in": doc["cash_ids"]}, "bukti_kas_id": vid},
                                               {"$unset": {"bukti_kas_id": "", "bukti_kas_klaim_pada": ""}})
        raise _galat(409, PESAN_NOMOR_BENTROK)
    simpan = await _ambil(vid)
    await db.cash_transactions.update_many({"id": {"$in": simpan["cash_ids"]}, "bukti_kas_id": vid},
                                           {"$set": {"bukti_kas_number": simpan["number"]},
                                            "$unset": {"bukti_kas_klaim_pada": ""}})
    return _bentuk(simpan)


COBA_NOMOR = 5
PESAN_NOMOR_BENTROK = ("Nomor bukti kas berikutnya terus bertabrakan dengan bukti yang sudah ada. Periksa deret nomor BKK/BKM "
                       "di Pengaturan › Penomoran Dokumen, lalu coba lagi.")


def _tabrakan_nomor(exc: Exception) -> bool:
    """G5-C R2 (N7) — `DuplicateKeyError` karena NOMOR bukti (indeks `uq_number`), bukan id. Dibaca dari `keyPattern`
    (MongoDB ≥ 4.x) atau nama indeks di pesan galat."""
    detail = getattr(exc, "details", None) or {}
    pola = detail.get("keyPattern") or detail.get("keyValue") or {}
    if pola:
        return "number" in pola
    pesan = str(exc)
    return "uq_number" in pesan or "number_1" in pesan


async def batal(vid: str, alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Batalkan bukti (beralasan): kas-nya bebas lagi untuk bukti baru (bernomor berikutnya). Tanpa jurnal."""
    teks = (alasan or "").strip()
    if len(teks) < ALASAN_MIN:
        raise _galat(400, PESAN_ALASAN)
    doc = await _ambil(vid)
    if doc.get("status") == BATAL:
        return await rincian(vid)
    res = await db[COLL].find_one_and_update(
        {"id": vid, "status": AKTIF},
        {"$set": {"status": BATAL, "alasan_batal": teks[:500], "dibatalkan_oleh": (actor or {}).get("name") or "",
                  "dibatalkan_oleh_id": (actor or {}).get("id") or "", "dibatalkan_pada": now_iso(),
                  "updated_at": now_iso()}, "$push": {"jejak": _jejak("batal", actor, teks[:500])}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if res:
        await db.cash_transactions.update_many({"id": {"$in": doc.get("cash_ids") or []}, "bukti_kas_id": vid},
                                               {"$unset": {"bukti_kas_id": "", "bukti_kas_number": "",
                                                           "bukti_kas_klaim_pada": ""}})
    return await rincian(vid)


# ── Baca ────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _lawan(k: Dict[str, Any]) -> List[Dict[str, str]]:
    """Akun lawan kas dari jurnal kasnya (baris selain akun kas rekening). Kas yang dijurnal dokumen induk memakai
    jurnal induk (`parent_journal`)."""
    jid = k.get("journal_entry_id") or k.get("parent_journal") or ""
    je = await db.journal_entries.find_one({"id": jid}, {"_id": 0, "lines": 1}) if jid else None
    if not je:
        je = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": k.get("id"),
                                                "status": {"$ne": "void"}}, {"_id": 0, "lines": 1})
    kas_acc = k.get("account_code") or ""
    out = []
    for ln in (je or {}).get("lines") or []:
        if ln.get("account_code") and ln.get("account_code") != kas_acc:
            out.append({"code": ln["account_code"], "name": ln.get("account_name") or ""})
    return out


async def rincian(vid: str) -> Dict[str, Any]:
    doc = await _ambil(vid)
    out = _bentuk(doc)
    kas = {k["id"]: k for k in await db.cash_transactions.find({"id": {"$in": doc.get("cash_ids") or []}},
                                                              {"_id": 0}).to_list(None)}
    ada_batal = False
    items = []
    for it in doc.get("items") or []:
        k = kas.get(it["cash_id"]) or {}
        batal_kas = k.get("status") == "void"
        ada_batal = ada_batal or batal_kas
        items.append({**it, "status_kas": k.get("status", ""), "kas_batal": batal_kas,
                      "gl_status": k.get("gl_status", ""), "akun_lawan": await _lawan(k) if k else []})
    out["items"] = items
    out["ada_batal"] = ada_batal
    return out


async def daftar(entity_ids: List[str], *, jenis: str = "", status: str = "", account_id: str = "", q: str = "",
                 page: int = 1, page_size: int = 25) -> Dict[str, Any]:
    from pagination import build_search, envelope, merge_query
    base: Dict[str, Any] = {"entity_id": {"$in": list(entity_ids or [])}}
    query = dict(base)
    if jenis in ("bkk", "bkm"):
        query["jenis"] = jenis
    if status in STATUS_LABEL:
        query["status"] = status
    if account_id:
        query["account_id"] = account_id
    query = merge_query(query, build_search(q, ("number", "items.number", "items.description", "account_name")))
    total = await db[COLL].count_documents(query)
    rows = await db[COLL].find(query, {"_id": 0}).sort([("tanggal", -1), ("created_at", -1), ("id", -1)]) \
        .skip((page - 1) * page_size).limit(page_size).to_list(page_size)
    return envelope([_bentuk(r) for r in rows], total, page, page_size)


async def untuk_kas(cash_id: str) -> Optional[Dict[str, Any]]:
    """Bukti AKTIF yang memuat kas ini (atau None)."""
    doc = await db[COLL].find_one({"cash_ids": cash_id, "status": AKTIF}, {"_id": 0})
    return _bentuk(doc) if doc else None


async def calon(entity_id: str, account_id: str, direction: str, *, dari: str = "", sampai: str = "",
                q: str = "", limit: int = 200) -> List[Dict[str, Any]]:
    """Transaksi kas yang bisa digabung: PT + rekening + arah sama, tidak batal, belum di bukti aktif."""
    from pagination import build_search, merge_query
    query: Dict[str, Any] = {"entity_id": entity_id, "account_id": account_id, "direction": direction,
                             "status": {"$ne": "void"}, **_bebas()}
    rng: Dict[str, str] = {}
    if dari:
        rng["$gte"] = dari[:10]
    if sampai:
        rng["$lte"] = sampai[:10] + "T99"
    if rng:
        query["txn_date"] = rng
    query = merge_query(query, build_search(q, ("number", "description", "category")))
    rows = await db.cash_transactions.find(query, {"_id": 0}).sort([("txn_date", -1), ("number", -1)]) \
        .limit(min(max(int(limit or 200), 1), 500)).to_list(None)
    return [_item(k) for k in rows]


# ── Rekonsiliasi Bank (O7-4 + tambahan pemilik 1) ────────────────────────────────────────────────────────────────────
PESAN_MUTASI_TIDAK_ADA = "Baris mutasi bank tidak ditemukan."


async def _baris_mutasi(line_id: str, entity_ids: List[str]) -> Dict[str, Any]:
    """Baris mutasi lewat pagar rekonsiliasi (`bank_recon_service._line`: cakupan PT). G5-C R1 (T5 M3) — tidak ada → 404
    berkalimat (dulu `ValueError` tak tertangkap = 500)."""
    from services import bank_recon_service as brs
    try:
        return await brs._line(line_id, entity_ids)   # noqa: SLF001 — pagar akun & cakupan PT yang sama
    except ValueError as exc:
        raise _galat(404, PESAN_MUTASI_TIDAK_ADA) from exc


def _id_kas_mutasi(ln: Dict[str, Any]) -> List[str]:
    """Id kas yang tertaut satu baris mutasi: baris tercocok/dicatat (`matched`) → `allocations[].txn_id`; baris titipan
    dana (`holding`, G5-fix M-1) → kas masuk titipannya (`holding.cash_txn_id`); selain itu tidak ada kas."""
    if ln.get("status") == "matched":
        return [a.get("txn_id") for a in (ln.get("allocations") or []) if a.get("txn_id")]
    if ln.get("status") == "holding":
        return [x for x in [(ln.get("holding") or {}).get("cash_txn_id")] if x]
    return []


async def _kas_mutasi(line_id: str, entity_ids: List[str]) -> List[Dict[str, Any]]:
    ln = await _baris_mutasi(line_id, entity_ids)
    ids = _id_kas_mutasi(ln)
    if not ids:
        raise _galat(409, PESAN_MUTASI_BELUM)
    return [k for k in await db.cash_transactions.find({"id": {"$in": ids}}, {"_id": 0}).to_list(None)
            if k.get("status") != "void"]


async def _bukti_aktif(vids: List[Optional[str]]) -> set:
    ids = sorted({v for v in vids if v})
    if not ids:
        return set()
    return {d["id"] for d in await db[COLL].find({"id": {"$in": ids}, "status": AKTIF}, {"_id": 0, "id": 1})
            .to_list(None)}


async def untuk_mutasi(line_id: str, entity_ids: List[str]) -> Dict[str, Any]:
    """Bukti kas untuk kas yang tertaut satu baris mutasi bank (dibaca): daftar bukti aktif + kas yang belum berbukti.
    Baris tercocok/dicatat dan baris titipan dana (`_id_kas_mutasi`)."""
    ln = await _baris_mutasi(line_id, entity_ids)
    ids = _id_kas_mutasi(ln)
    kas = [k for k in await db.cash_transactions.find({"id": {"$in": ids}}, {"_id": 0}).to_list(None)
           if k.get("status") != "void"] if ids else []
    vids = sorted({k.get("bukti_kas_id") for k in kas if k.get("bukti_kas_id")})
    bukti = [_bentuk(d) for d in await db[COLL].find({"id": {"$in": vids}, "status": AKTIF}, {"_id": 0}).to_list(None)]
    aktif = {b["id"] for b in bukti}
    belum = [_item(k) for k in kas if k.get("bukti_kas_id") not in aktif]
    return {"line_id": line_id, "status": ln.get("status"), "bukti": bukti, "kas_belum": belum,
            "bisa_buat": bool(belum)}


async def buat_dari_mutasi(line_id: str, actor: Dict[str, Any], entity_ids: List[str]) -> Dict[str, Any]:
    """Buat bukti untuk kas baris mutasi yang belum berbukti (satu kas = per transaksi; banyak = gabungan berkunci
    baris itu). Semua sudah berbukti → bukti yang ada. → `untuk_mutasi` sesudahnya."""
    kas = await _kas_mutasi(line_id, entity_ids)
    # G5-C R1 (T5 I-1) — "belum berbukti" satu definisi dengan `untuk_mutasi`: tanpa penanda, atau penanda ke bukti yang
    # sudah tidak aktif (dilepas `_kas_sah` saat dibuat).
    aktif = await _bukti_aktif([k.get("bukti_kas_id") for k in kas])
    belum = [k["id"] for k in kas if k.get("bukti_kas_id") not in aktif]
    if belum:
        await buat(belum, actor, entity_ids, idem_key=f"mutasi|{line_id}|{'|'.join(sorted(belum))}",
                   sumber=f"mutasi:{line_id}")
    return await untuk_mutasi(line_id, entity_ids)
