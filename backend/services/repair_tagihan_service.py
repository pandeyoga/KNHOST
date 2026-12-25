"""P1-A (temuan RP1) — tagihan jasa untuk perbaikan yang dikerjakan mitra.

Dulu ongkosnya langsung menjadi Hutang Usaha saat hasilnya diterima, tanpa dokumen tagihan: tidak bisa dibayar dari mana pun, dan
bila faktur mitranya dicatat sebagai tagihan biasa, hutangnya dobel. Sekarang pintunya sama dengan jasa makloon:

  * Hasil diterima → satu tagihan jasa (`vendor_bills` jenis `makloon_service`, ber-`repair_order_id`) dengan nomor deret yang sama.
    Cara tagihnya mengikuti pengaturan PT `makloon.jasa_jadi_hutang`: "saat faktur" → jurnal Dr Persediaan / Cr Belum Ditagih dan
    tagihannya menunggu faktur; "saat terima" → Cr Hutang Usaha dan tagihannya langsung bisa dibayar.
  * Faktur mitra dicocokkan lewat `makloon_ap_service.match_invoice` (selisih, persetujuan, PPN, potongan uang muka). Di sana
    perbaikan dibaca sebagai order satu langkah (`sebagai_langkah`), dan semua jurnalnya lewat `durable`.
  * Dokumen dari sebelum aturan ini (`Q_PERLU_TAGIHAN`: hutangnya sudah berjurnal, tagihannya tidak ada) tampil di daftar Perbaikan
    dan di butir tutup buku. Tagihannya dibuat Finance (`buat_susulan`), tidak dimigrasi diam-diam.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from core_utils import new_id, now_iso, rupiah
from db import db

COLL, EPS, SEQ = "repair_orders", 0.005, 1
AKSI = "repair_bill_create"
#: Saringan daftar Perbaikan (bukan status dokumen): menunggu Finance membuat tagihannya.
PERLU_TAGIHAN = "perlu_tagihan"
Q_PERLU_TAGIHAN: Dict[str, Any] = {"status": "done", "partner_type": "makloon", "actual_cost": {"$gt": EPS}, "journal_id": {"$nin": [None, ""]},
                                   "service_bill_id": {"$in": [None, ""]}}


async def rencana(ro: Dict[str, Any], total: float) -> Optional[Dict[str, Any]]:
    """Tagihan yang akan lahir saat hasilnya diterima, dipotret sebelum apa pun ditulis. None = dikerjakan sendiri atau tanpa ongkos."""
    if ro.get("partner_type") != "makloon" or total <= EPS:
        return None
    from services.makloon_ap_service import ap_mode
    return {"id": new_id("vb"), "mode": await ap_mode(ro["entity_id"])}


def akun_lawan(tagihan: Optional[Dict[str, Any]]) -> str:
    """Akun kredit jurnal biaya perbaikan."""
    from services import gl_service as gl
    from services.makloon_ap_service import MODE_FAKTUR
    if not tagihan:
        return gl.ACC_OVERHEAD_APPLIED
    return gl.ACC_GRIR if tagihan["mode"] == MODE_FAKTUR else gl.ACC_HUTANG


def ref_jurnal(ro: Dict[str, Any], tagihan: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    return {"grir_mko_id": ro["id"], "vendor_bill_id": tagihan["id"]} if tagihan else None


async def terbitkan(ro: Dict[str, Any], tagihan: Dict[str, Any], total: float, tanggal: str, oleh: str) -> Dict[str, Any]:
    """Simpan tagihannya, sekali (aman diulang: id-nya sudah ditetapkan rencana). → kolom untuk dokumen perbaikannya."""
    from services import doc_refs_service as refs
    from services.makloon_ap_service import MODE_FAKTUR
    from services.makloon_order_service import _next_service_bill_no
    menunggu = tagihan["mode"] == MODE_FAKTUR
    if not await db.vendor_bills.find_one({"id": tagihan["id"]}, {"_id": 1}):
        await db.vendor_bills.insert_one({
            "id": tagihan["id"], "bill_number": await _next_service_bill_no(ro["entity_id"]), "bill_type": "makloon_service",
            "repair_order_id": ro["id"], "repair_number": ro.get("number", ""), "makloon_id": ro.get("partner_id", ""), "step_seq": SEQ, "po_id": "",
            "supplier_id": ro.get("partner_id", ""), "supplier_name": ro.get("partner_name", ""), "supplier_invoice_no": "",
            "net_amount": total, "ppn_amount": 0.0, "grand_total": total, "ap_mode": tagihan["mode"],
            "status": "awaiting_invoice" if menunggu else "posted", "entity_id": ro["entity_id"], "bill_date": tanggal, "posted_at": tanggal,
            "created_by": oleh, "created_at": now_iso(), "updated_at": now_iso()})
    await refs.safe_link(("vendor_bill", tagihan["id"]), ("repair_order", ro["id"]), "settles", note="ongkos perbaikan di mitra")
    return {"service_bill_id": tagihan["id"], "service_invoice_status": "menunggu_faktur" if menunggu else ""}


# ── dibaca sebagai order satu langkah oleh `makloon_ap_service` ──────────────────────────────────────────────
def sebagai_langkah(ro: Dict[str, Any]) -> tuple:
    """(order, langkah) untuk pintu faktur jasa. `dasar` = panjang hasil yang menanggung ongkosnya; potongan yang sudah lepas dari
    rollnya sebelum hasil ini diterima (`sejak`) tidak ikut menanggung selisih."""
    sejak = ro.get("received_at") or ""
    lots = [{"roll_id": ln["result_roll_id"], "dasar": float(ln.get("qty_out") or 0), "sejak": sejak}
            for ln in ro.get("lines") or [] if ln.get("result_roll_id") and float(ln.get("qty_out") or 0) > EPS]
    return {**ro, "mko_number": ro.get("number", "")}, {
        "seq": SEQ, "makloon_name": ro.get("partner_name", ""), "service_bill_id": ro.get("service_bill_id") or "", "lots": lots}


async def catat(ro_id: str, catatan: str, sets: Optional[Dict[str, Any]] = None, oleh: str = "") -> None:
    """Satu baris riwayat di dokumen perbaikannya, sekali per kalimat."""
    now = now_iso()
    await db[COLL].update_one({"id": ro_id, "timeline.note": {"$ne": catatan}}, {
        "$set": {"updated_at": now, **(sets or {})}, "$push": {"timeline": {"at": now, "by": oleh, "status": "done", "note": catatan}}})


async def post(ro: Dict[str, Any]) -> None:
    """Jurnal tagihan perbaikan sesudah hasilnya diterima: pindah dari hutang lama (dokumen susulan), faktur mitra, selisihnya. Aman
    diulang."""
    from services import gl_service as gl
    from services import makloon_ap_service as ap
    b = await db.vendor_bills.find_one({"id": ro.get("service_bill_id") or "-"}, {"_id": 0})
    if not b:
        return
    isi = {"entity_id": ro["entity_id"], "label": ro.get("number", "")}
    if b.get("reklas_hutang"):
        await gl.post_repair_order_reklas(ro_id=ro["id"], bill_id=b["id"], amount=float(b["reklas_hutang"]), date=b.get("created_at") or "", **isi)
    if b.get("ap_mode") != ap.MODE_FAKTUR or b.get("status") not in ("posted", "paid", "partially_paid") or not b.get("invoice_matched_at"):
        return
    faktur = {"bill_id": b["id"], "invoice_no": b.get("supplier_invoice_no") or "", "mko_id": ro["id"], **isi}
    await gl.post_subcon_service_invoice(net_amount=float(b.get("net_amount") or 0), ppn=float(b.get("ppn_amount") or 0),
                                         makloon_name=ro.get("partner_name", ""), **faktur)
    iv = b.get("invoice_variance") or {}
    if abs(float(iv.get("amount") or 0)) > EPS:
        await ap.terapkan_selisih_faktur(b)
        await gl.post_subcon_invoice_variance(split=iv.get("split") or {}, amount=float(iv["amount"]), date=iv.get("at") or "", **faktur)


async def durable(ro_id: str, *, raise_on_fail: bool = False) -> Dict[str, Any]:
    """Pintu tahan-gagal `post`: gagal → jenis `repair_order_tagihan` di Posting Gagal."""
    from services import gl_service as gl
    ro = await db[COLL].find_one({"id": ro_id}, {"_id": 0}) or {}
    b = await db.vendor_bills.find_one({"id": ro.get("service_bill_id") or "-"}, {"_id": 0}) or {}
    if b.get("invoice_matched_at"):
        return await gl.post_durable(COLL, ro_id, lambda: post(ro), source_type="subcon_service_invoice", source_id=b["id"], raise_on_fail=raise_on_fail)
    return await gl.post_durable(COLL, ro_id, lambda: post(ro), source_type="repair_order_reklas", source_id=ro_id, raise_on_fail=raise_on_fail)


# ── dokumen lama ─────────────────────────────────────────────────────────────────────────────────────────────
def perlu_tagihan(ro: Dict[str, Any]) -> bool:
    return bool(ro.get("status") == "done" and ro.get("partner_type") == "makloon" and float(ro.get("actual_cost") or 0) > EPS
                and ro.get("journal_id") and not ro.get("service_bill_id"))


async def ringkas_perlu_tagihan(entity_id: str) -> tuple:
    """(jumlah, nilai) perbaikan yang hutangnya sudah berjurnal tetapi belum punya tagihan."""
    nilai: List[float] = [float(r.get("actual_cost") or 0) async for r in db[COLL].find(
        {"entity_id": entity_id, **Q_PERLU_TAGIHAN}, {"_id": 0, "actual_cost": 1})]
    return len(nilai), round(sum(nilai), 2)


async def buat_susulan(ro_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Buat tagihan untuk perbaikan lama. PT yang menagih saat faktur: hutang lamanya dipindah ke Belum Ditagih (Dr Hutang / Cr
    Belum Ditagih, tanggal hari ini), lalu fakturnya dicocokkan seperti biasa. PT yang menagih saat terima: tagihannya langsung
    terposting, tanpa jurnal baru."""
    from services import atomic_claim as saga
    from services import gl_service as gl
    from services import niat
    from services.makloon_ap_service import MODE_FAKTUR
    ro = await db[COLL].find_one({"id": ro_id}, {"_id": 0})
    if not ro:
        raise HTTPException(status_code=404, detail="Dokumen perbaikan tidak ditemukan.")
    if not perlu_tagihan(ro):
        raise HTTPException(status_code=409, detail=f"{ro.get('number')} sudah punya tagihan. Muat ulang untuk melihatnya." if ro.get("service_bill_id") else
                            f"{ro.get('number')} tidak punya ongkos mitra yang perlu ditagihkan.")
    total = round(float(ro["actual_cost"]), 2)
    t = await rencana(ro, total)
    if t["mode"] == MODE_FAKTUR:
        try:   # diperiksa sebelum apa pun ditulis (akun, periode tertutup)
            await gl.preflight_entry(lines=gl._balanced_pair(gl.ACC_HUTANG, gl.ACC_GRIR, total, ""), entity_id=ro["entity_id"],  # noqa: SLF001
                                     source_type="repair_order_reklas")
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    lk = await saga.claim(COLL, ro_id, AKSI, precondition=Q_PERLU_TAGIHAN, actor=actor.get("name", ""),
                          niat={"tagihan": t, "total": total, "pelaku": niat.pelaku(actor)})
    try:
        return await _tuntaskan_susulan(lk, lk[saga.LOCK]["niat"])
    except Exception as exc:   # tetap terkunci beserta sebabnya: tiap langkahnya aman diteruskan
        await saga.mark_failed(COLL, ro_id, str(getattr(exc, "detail", None) or exc), lk[saga.LOCK]["token"])
        raise


async def _tuntaskan_susulan(lk: Dict[str, Any], n: Dict[str, Any]) -> Dict[str, Any]:
    from services import atomic_claim as saga
    from services.makloon_ap_service import MODE_FAKTUR
    t, oleh = n["tagihan"], (n.get("pelaku") or {}).get("name", "")
    je = await db.journal_entries.find_one({"id": lk.get("journal_id") or "-"}, {"_id": 0, "date": 1}) or {}
    kolom = await terbitkan(lk, t, n["total"], je.get("date") or lk.get("received_at") or now_iso(), oleh)
    if t["mode"] == MODE_FAKTUR:
        await db.vendor_bills.update_one({"id": t["id"]}, {"$set": {"reklas_hutang": n["total"]}})
    nomor = (await db.vendor_bills.find_one({"id": t["id"]}, {"_id": 0, "bill_number": 1}) or {}).get("bill_number", "")
    await catat(lk["id"], f"Tagihan {nomor} dibuat {oleh} untuk ongkos {rupiah(n['total'])} yang sudah tercatat sebagai hutang", kolom, oleh)
    if t["mode"] == MODE_FAKTUR:
        await durable(lk["id"])
    await db[COLL].update_one({"id": lk["id"], "saga_lock.token": lk[saga.LOCK]["token"]}, saga.finish_set({"updated_at": now_iso()}))
    return await db[COLL].find_one({"id": lk["id"]}, {"_id": 0}) or {}


async def lanjutkan(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Any:
    from services import niat
    return await niat.teruskan(COLL, doc, AKSI, _tuntaskan_susulan)


# ── layar ────────────────────────────────────────────────────────────────────────────────────────────────────
KOLOM_LAYAR = ("id", "bill_number", "status", "step_seq", "supplier_name", "supplier_invoice_no", "net_amount", "ppn_amount", "grand_total",
               "invoice_variance_request")


async def lampirkan(ro: Dict[str, Any]) -> Dict[str, Any]:
    """Rincian perbaikan membawa ringkasan tagihannya (`service_bill`) dan tanda bila tagihannya belum dibuat."""
    ro["perlu_tagihan"] = perlu_tagihan(ro)
    if ro.get("service_bill_id"):
        ro["service_bill"] = await db.vendor_bills.find_one({"id": ro["service_bill_id"]}, {"_id": 0, **{k: 1 for k in KOLOM_LAYAR}})
    return ro
