"""G7-T — uang yang mungkin sudah dicatat ulang selagi prosesnya terhenti.

Kwitansi, kas, atau uang muka yang prosesnya mati di tengah belum terlihat tuntas, jadi orangnya sering mencatatnya lagi
dari awal. Yang tanpa dokumen induk (titipan pelanggan, kas manual, kas kecil, pindah dana, uang muka) tidak ditolak apa
pun: pelanjut yang tetap menuntaskan yang pertama membuat uangnya tercatat dua kali.

Karena itu, sebelum diteruskan, dicari uang yang SAMA yang sudah terposting sesudah proses itu mulai. Ada → tidak ada yang
ditulis; prosesnya ditandai gagal dengan sebabnya (Posting Gagal / Kunci Saga) dan menunggu orang. Orang yang menekan
Lanjutkan sesudah sebab itu tertulis (`dobel_dengan`) berarti memang dua uang; penyapu tidak menyentuh yang gagal.
"""
from typing import Any, Dict, Optional

from fastapi import HTTPException

from core_utils import now_iso
from db import db

#: `ref_type` kas yang orangnya bisa mencatat ulang dari awal tanpa ditolak dokumen induknya.
KAS_TANPA_INDUK = ("manual", "petty_expense", "fund_transfer")
#: Yang dibandingkan antar-kas (tanpa isian = sama-sama kosong).
CIRI_KAS = ("entity_id", "account_id", "direction", "amount", "ref_type", "category", "contra_account_code",
            "counterparty_entity_id", "ref_number")
_PROYEKSI = {"_id": 0, "id": 1, "number": 1}


async def periksa_niat(n: Dict[str, Any]) -> None:
    """Niat (`niat_transaksi`) yang baru diambil alih pemanggil; 409 bila uangnya sudah dicatat lagi."""
    lain = await _kwitansi(n) if n["jenis"] == "ar_receipt" else None
    if lain and n.get("dobel_dengan") != lain["id"]:
        await db.niat_transaksi.update_one({"id": n["id"]}, {"$set": {"dobel_dengan": lain["id"]}})
        raise _tanya("pelanggan, rekening, nomor referensi, dan jumlah", lain)


async def niat_induk(kind: str, doc: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Niat kwitansi yang belum tuntas pemilik baris Posting Gagal ini (kwitansinya sendiri, kasnya, atau titipan tunainya)."""
    rid = {"ar_receipt": doc.get("id"), "cash_holding": doc.get("receipt_id"),
           "cash_transaction": doc.get("ref_id") if doc.get("ref_type") == "ar_receipt" else None}.get(kind)
    return await db.niat_transaksi.find_one({"doc_id": rid, "gl_status": {"$in": ["pending", "failed"]}}, {"_id": 0}) if rid else None


async def periksa_induk(kind: str, doc: Dict[str, Any]) -> None:
    """Bagian dari kwitansi yang terhenti tidak dituntaskan sendiri-sendiri: keputusannya di baris kwitansinya."""
    n = await niat_induk(kind, doc)
    if n:
        raise HTTPException(status_code=409, detail=(f"Ini bagian dari pembayaran {n.get('number') or ''} yang terhenti. Lanjutkan "
                                                     "atau batalkan di barisnya sendiri (jenis Proses Terhenti)."))


async def periksa_kas(kas: Dict[str, Any]) -> None:
    """Transaksi kas yang jurnalnya belum terbit; 409 dan bertanda gagal bila uangnya sudah dicatat lagi."""
    await periksa_induk("cash_transaction", kas)
    if kas.get("ref_type") in _INDUK:
        koleksi, cari = _INDUK[kas["ref_type"]]
        induk = await db[koleksi].find_one({"id": kas.get("ref_id")}, {"_id": 0})
        lain = await cari(induk, kas["created_at"]) if induk else None
        ciri = "penerima dan jumlah"
    elif kas.get("ref_type") in KAS_TANPA_INDUK:
        lain, ciri = await _kas(kas), "rekening, kategori, dan jumlah"
    else:
        return
    if lain and kas.get("dobel_dengan") != lain["id"]:
        galat = _tanya(ciri, lain)
        await db.cash_transactions.update_one({"id": kas["id"], "gl_status": {"$ne": "posted"}}, {"$set": {
            "dobel_dengan": lain["id"], "gl_status": "failed", "gl_error": galat.detail, "gl_failed_at": now_iso(),
            "updated_at": now_iso()}})
        raise galat


async def periksa_kunci(koleksi: str, doc: Dict[str, Any]) -> None:
    """Uang muka yang kuncinya terhenti; 409 dan kuncinya bertanda gagal bila uangnya sudah keluar lewat dokumen lain."""
    from services.atomic_claim import LOCK, terhenti
    kunci = doc[LOCK]
    cari = {"supplier_prepayment_pay": _uang_muka_pemasok, "cash_advance_disburse": _dana_karyawan}.get(kunci.get("action"))
    if not cari or not terhenti(kunci):
        return
    lain = await cari(doc, kunci.get("sejak") or kunci["started_at"])
    if lain and kunci.get("dobel_dengan") != lain["id"]:
        galat = _tanya("penerima dan jumlah", lain)
        await db[koleksi].update_one({"id": doc["id"], f"{LOCK}.token": kunci.get("token"), f"{LOCK}.started_at": kunci["started_at"]},
                                     {"$set": {f"{LOCK}.dobel_dengan": lain["id"], f"{LOCK}.failed_at": now_iso(),
                                               f"{LOCK}.error": galat.detail}})
        raise galat


def _tanya(ciri: str, lain: Dict[str, Any]) -> HTTPException:
    return HTTPException(status_code=409, detail=(
        f"Uang dengan {ciri} yang sama sudah tercatat di {lain.get('number') or lain['id']} sesudah proses ini terhenti. "
        "Uang yang sama? Batalkan yang ini. Memang dua uang yang berbeda? Tekan Lanjutkan."))


async def _kwitansi(n: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    isi = n["isi"]
    if isi["amount"] <= 0:   # hanya memakai titipan lama: saldonya sendiri yang menahan pemakaian kedua
        return None
    p = isi["payload"]
    return await db.ar_receipts.find_one({
        "id": {"$ne": n["doc_id"]}, "entity_id": n["entity_id"], "customer_id": isi["customer_id"], "amount": isi["amount"],
        "account_id": p.get("account_id") or "", "reference_no": (p.get("_uang_masuk") or {}).get("reference_no") or "",
        "created_at": {"$gt": n["created_at"]}, "status": {"$ne": "void"}, "effects_done": {"$ne": False}}, _PROYEKSI)


async def _kas(kas: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    return await db.cash_transactions.find_one({
        "id": {"$ne": kas["id"]}, "ref_id": {"$ne": kas.get("ref_id")}, **{f: kas.get(f) for f in CIRI_KAS},
        "created_at": {"$gt": kas["created_at"]}, "status": {"$ne": "void"}, "gl_status": "posted"}, _PROYEKSI)


async def _uang_muka_pemasok(doc: Dict[str, Any], sejak: str) -> Optional[Dict[str, Any]]:
    return await db.supplier_prepayments.find_one({
        "id": {"$ne": doc["id"]}, **{f: doc.get(f) for f in ("entity_id", "pihak_jenis", "pihak_id", "jenis", "amount")},
        "pembayaran.paid_at": {"$gt": sejak}}, _PROYEKSI)


async def _dana_karyawan(doc: Dict[str, Any], sejak: str) -> Optional[Dict[str, Any]]:
    from services.cash_advance_service import kunci_pemegang
    async for d in db.cash_advances.find({
            "id": {"$ne": doc["id"]}, "entity_id": doc.get("entity_id"), "total_amount": doc.get("total_amount"),
            "disbursement.disbursed_at": {"$gt": sejak}}, {"_id": 0}):
        if kunci_pemegang(d) == kunci_pemegang(doc):
            return d
    return None


_INDUK = {"supplier_prepayment": ("supplier_prepayments", _uang_muka_pemasok),
          "cash_advance": ("cash_advances", _dana_karyawan)}
