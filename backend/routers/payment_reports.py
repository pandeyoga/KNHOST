"""Lapor Bayar CBD & DP (LB-T1, LB-T3, LB-T4) — laporan bayar pelanggan: buat, lampiran bukti, baca per pesanan, dan
keputusan Finance terima/tolak.

Rancangan `docs/superpowers/specs/2026-11-25-lapor-bayar-cbd-design.md` §5.4. Pintu keputusan bernama `terima`/`tolak`
(bukan kata `approve|reject|…`), terdaftar di `verify_approval_queues` sebagai pintu ber-antrean Meja Keuangan
`lapor_bayar`. Mesin status laporan: `services/payment_report_service.py`.
Setiap rute melewati urutan pagar yang sama: izin → pesanan ada → PT pengguna (403 untuk PT lain) → pemilik pesanan
(sales hanya pesanan miliknya). Lampiran mengikuti pola bukti persetujuan SO (`storage_service`; unduh inline lewat blob).
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from urllib.parse import quote

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from core_utils import new_id, now_iso, safe_doc
from db import db
from dependencies import audit, has_permission, require_permission
from entity_scope import assert_entity_access, entity_ctx, guard_doc
from services import payment_report_service as prs
from services import sales_ownership, storage_service as storage

router = APIRouter(prefix="/api")
logger = logging.getLogger(__name__)


class TolakIn(BaseModel):
    reason: Optional[str] = ""   # panjang diperiksa layanan (400 berkalimat, bukan 422)


class LaporBayarIn(BaseModel):
    amount: float   # tak hingga/NaN ditolak layanan (400); PosQty membuat 422 yang gagal diserialkan (500)
    transfer_date: str
    account_id: str
    method: str
    reference_no: Optional[str] = ""
    note: Optional[str] = ""
    # LB-T4 (R10-a) — alasan bila rekening tujuan ≠ rekening instruksi bayar pesanan (wajib ≥ 5 huruf dalam kasus itu)
    mismatch_note: Optional[str] = ""
    # G4-B T1 (D2) — pelapor mengonfirmasi nominal di atas sisa tagihan (kelebihan → titipan pelanggan saat diterima)
    lebih_sisa_dikonfirmasi: Optional[bool] = False


class TerimaIn(BaseModel):
    # G4-B T1 (D2) — "Terima + kelebihan jadi titipan": kelebihan di atas sisa tagihan pesanan → titipan pelanggan
    kelebihan_titipan: Optional[bool] = False


async def _pesanan_berpagar(request: Request, actor: Dict[str, Any], order_id: str,
                            *, tulis: bool = True) -> Dict[str, Any]:
    """Pesanan yang boleh disentuh pemanggil: ada, PT sah, dan — untuk peran bercakupan "milik sendiri" — miliknya.
    Rute tulis memakai pagar PT AKTIF (`guard_doc`); rute baca memakai pagar yang sama dengan rincian pesanan
    (`assert_entity_access`, penugasan PT). PT di luar penugasan → 403; 404 lokasi tugas tetap 404."""
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    if not order:
        raise HTTPException(status_code=404, detail="Order tidak ditemukan")
    ctx = await entity_ctx(request)
    try:
        if tulis:
            await guard_doc(request, "sales_orders", order)
        else:
            assert_entity_access(order, "sales_orders", ctx)
    except HTTPException as exc:
        ent = order.get("entity_id")
        if tulis:
            di_luar = exc.status_code == 404
        else:
            di_luar = bool(ent) and ent not in ctx.allowed_entity_ids
        if di_luar:
            raise HTTPException(status_code=403, detail="Pesanan ini milik badan usaha lain") from exc
        raise
    await sales_ownership.assert_may_open_tagih(order, actor)   # G2-B (O1-6) — penanggung jawab tagih boleh melapor
    return order


LUAR_CAKUPAN = "Pelanggan ini di luar cakupan Anda."
PESAN_PT_LAIN_LAPORAN = "Laporan ini milik badan usaha lain"


async def _pelanggan_berpagar(request: Request, actor: Dict[str, Any], customer_id: str, *,
                              tulis: bool = True) -> Dict[str, Any]:
    """G5-A T2 — pelanggan laporan titipan: ada (404) dan dalam cakupan pemanggil (`can_access_customer`, 403).
    R-T10a — `tulis` (buat/terima/tolak/unggah) = PT pengelola saja; baca (daftar per PT cakupan sesi, unduh lampiran
    laporan ber-PT) = juga PT tempat toko punya dokumen nyata."""
    from services.customer_service import BACA_PT, UBAH, can_access_customer
    customer = safe_doc(await db.customers.find_one({"id": customer_id}, {"_id": 0}))
    if not customer:
        raise HTTPException(status_code=404, detail="Pelanggan tidak ditemukan.")
    if not await can_access_customer(actor, customer, untuk=UBAH if tulis else BACA_PT):
        raise HTTPException(status_code=403, detail=LUAR_CAKUPAN)
    return customer


async def _laporan_berpagar(request: Request, actor: Dict[str, Any], report_id: str, *, tulis: bool = True):
    rep = await db.payment_reports.find_one({"id": report_id}, {"_id": 0})
    if not rep:
        raise HTTPException(status_code=404, detail="Laporan bayar tidak ditemukan")
    if prs.laporan_titipan(rep):
        # G5-A T2 — laporan titipan (tanpa pesanan): PT laporan ∈ penugasan (tulis: PT aktif kecuali mode Semua PT) +
        # pelanggan dalam cakupan pemanggil. Kembalian pesanan = None.
        ctx = await entity_ctx(request)
        ent = rep.get("entity_id") or ""
        if ent not in ctx.allowed_entity_ids or (tulis and not ctx.view_all and ent != ctx.active_entity_id):
            raise HTTPException(status_code=403, detail=PESAN_PT_LAIN_LAPORAN)
        await _pelanggan_berpagar(request, actor, rep.get("customer_id") or "", tulis=tulis)
        return rep, None
    order = await _pesanan_berpagar(request, actor, rep.get("order_id", ""), tulis=tulis)
    return rep, order


@router.get("/sales-orders/{order_id}/payment-reports")
async def list_payment_reports(order_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "order", "view")
    order = await _pesanan_berpagar(request, actor, order_id, tulis=False)
    putuskan = await has_permission(actor, "payment_report", "decide")
    return {
        # G4-B T2 (D3) — pemegang izin terima mendapat penilaian empat mata per laporan (`terima_kontrol`).
        "items": await prs.list_for_order(order_id, order=order, pemutus=actor if putuskan else None),
        "bisa_lapor": await has_permission(actor, "payment_report", "create"),
        "bisa_putuskan": putuskan,
    }


@router.post("/sales-orders/{order_id}/payment-reports")
async def create_payment_report(order_id: str, body: LaporBayarIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "payment_report", "create")
    order = await _pesanan_berpagar(request, actor, order_id)
    rep = await prs.create_report(order, body.model_dump(), actor)
    await audit(actor["name"], "payment_report_created", "sales_order", order_id,
                {"report_id": rep["id"], "number": rep["number"], "amount": rep["amount"]})
    return rep


@router.get("/customers/{customer_id}/payment-reports")
async def list_customer_payment_reports(customer_id: str, request: Request, cocok_nominal: Optional[float] = None,
                                        cocok_tanggal: Optional[str] = None,
                                        cocok_line_id: Optional[str] = None) -> Dict[str, Any]:
    """G5-A T2 — laporan titipan (laporan bayar tanpa pesanan) satu pelanggan, PT cakupan sesi. Izin: salah satu
    `payment_report.create`, `payment_report.decide`, `ar_receipt.view`; pelanggan dalam cakupan.

    G5-A R2 — `cocok_nominal` + `cocok_tanggal` (form kwitansi dari mutasi): `cocok_ids` = laporan titipan menunggu di PT
    aktif yang mungkin uang itu, menurut aturan pagar catat ganda yang SAMA (`laporan_titipan_cocok`: toleransi
    `bank.kwitansi_otomatis_selisih_rp`, jendela `bank.date_window_days`). Mode Semua PT → `[]`.
    G5-A R3 (M2) — `cocok_line_id` (dipakai layar): PT, nominal, dan tanggal BARIS MUTASI itu (PT yang sama dengan pagar
    server = PT kwitansi), juga di mode Semua PT / PT sesi ≠ PT rekening; PT baris di luar penugasan → `[]`."""
    from dependencies import require_any_permission
    from entity_scope import resolve_scope_ids
    actor = await require_any_permission(request, [("payment_report", "create"), ("payment_report", "decide"),
                                                   ("ar_receipt", "view")])
    await _pelanggan_berpagar(request, actor, customer_id, tulis=False)
    putuskan = await has_permission(actor, "payment_report", "decide")
    ctx = await entity_ctx(request)
    cocok: list = []
    if cocok_line_id:
        ln = await db.bank_statement_lines.find_one({"id": cocok_line_id}, {"_id": 0, "entity_id": 1, "amount": 1,
                                                                            "stmt_date": 1, "direction": 1})
        if ln and (ln.get("direction") or "in") == "in" and (ln.get("entity_id") or "") in ctx.allowed_entity_ids:
            cocok = [r["id"] for r in await prs.laporan_titipan_cocok(customer_id, ln["entity_id"], ln.get("amount"),
                                                                      ln.get("stmt_date") or "")]
    elif cocok_nominal is not None and cocok_tanggal and not ctx.view_all and ctx.active_entity_id:
        cocok = [r["id"] for r in await prs.laporan_titipan_cocok(customer_id, ctx.active_entity_id, cocok_nominal,
                                                                  cocok_tanggal)]
    return {
        "items": await prs.list_for_customer(customer_id, entity_ids=resolve_scope_ids(ctx, None),
                                             pemutus=actor if putuskan else None),
        "bisa_lapor": await has_permission(actor, "payment_report", "create"),
        "bisa_putuskan": putuskan,
        "cocok_ids": cocok,
    }


@router.post("/customers/{customer_id}/payment-reports")
async def create_customer_payment_report(customer_id: str, body: LaporBayarIn, request: Request) -> Dict[str, Any]:
    """G5-A T2 (E6 + B3) — "Lapor titipan": pelanggan mentransfer uang untuk dititipkan (tanpa pesanan). PT = PT aktif
    sesi (mode Semua PT → 400). Finance menerima lewat `POST /payment-reports/{id}/terima` (kwitansi titipan)."""
    actor = await require_permission(request, "payment_report", "create")
    customer = await _pelanggan_berpagar(request, actor, customer_id)
    ctx = await entity_ctx(request)
    if ctx.view_all:
        raise HTTPException(status_code=400, detail="Pilih satu PT untuk mencatat pembayaran.")
    rep = await prs.create_report_titipan(customer, ctx.active_entity_id, body.model_dump(), actor)
    await audit(actor["name"], "payment_report_created", "customer", customer_id,
                {"report_id": rep["id"], "number": rep["number"], "amount": rep["amount"], "jenis": prs.JENIS_TITIPAN})
    return rep


@router.post("/payment-reports/{report_id}/attachments")
async def upload_attachment(report_id: str, request: Request, file: UploadFile = File(...)) -> Dict[str, Any]:
    actor = await require_permission(request, "payment_report", "create")
    rep, _order = await _laporan_berpagar(request, actor, report_id)
    if rep.get("status") != prs.MENUNGGU:
        raise HTTPException(status_code=409, detail="Laporan sudah diputus; lampiran tidak bisa ditambah")
    data = await file.read()
    try:
        content_type = storage.validate_upload(file.filename, file.content_type, len(data), data[:16])
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    path = storage.build_path("payment_reports", storage.ext_of(file.filename))
    try:
        res = await storage.put_object(path, data, content_type)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Gagal mengunggah file: {e}")
    att = {
        "id": new_id("att"), "storage_path": res.get("path", path), "original_filename": file.filename,
        "content_type": content_type, "size": res.get("size", len(data)),
        "uploaded_by": actor["name"], "uploaded_at": now_iso(), "is_deleted": False,
    }
    out = await prs.add_attachment(rep, att)
    await audit(actor["name"], "payment_report_attachment_added", "payment_report", report_id,
                {"file": file.filename, "number": rep.get("number", "")})
    return out


@router.post("/payment-reports/{report_id}/terima")
async def terima_payment_report(report_id: str, request: Request, body: Optional[TerimaIn] = None) -> Dict[str, Any]:
    """Finance menerima laporan → kwitansi AR + kas + jurnal (lewat `create_receipt`), tahan bayar dibuka, lepas otomatis
    ke gudang bila Admin Sales sudah "Periksa & lepas". Klaim CAS pada status laporan: Terima ganda = satu kwitansi.
    G4-B T1 (D2) — `{"kelebihan_titipan": true}` = "Terima + kelebihan jadi titipan" (tanpa isi = Terima biasa)."""
    actor = await require_permission(request, "payment_report", "decide")
    rep, order = await _laporan_berpagar(request, actor, report_id)
    out = await prs.terima(rep, order, actor, kelebihan_titipan=bool(body and body.kelebihan_titipan))
    await audit(actor["name"], "payment_report_accepted", "payment_report", report_id,
                {"number": rep.get("number", ""), "order_id": (order or {}).get("id", ""), "amount": rep.get("amount"),
                 "receipt_number": out["receipt_number"], "released": out["released"],
                 "waiting_bank": out["waiting_bank"], "lebih_bayar_titipan": out.get("lebih_bayar_titipan", 0)})
    # Sama dengan `POST /ar-receipts`: kirim WhatsApp kwitansi bila ada aturan aktif (efek samping, tidak menggagalkan).
    try:
        from services import delivery_service as _ds
        rid = (out.get("report") or {}).get("receipt_id")
        if rid:
            await _ds.dispatch_event("ar_receipt", rid, "created", (order or rep).get("entity_id"), actor.get("name"))
    except Exception as exc:  # noqa: BLE001
        logger.warning("[payment_report] kirim kwitansi %s gagal diabaikan: %s", report_id, exc)
    return out


@router.post("/payment-reports/{report_id}/tolak")
async def tolak_payment_report(report_id: str, body: TolakIn, request: Request) -> Dict[str, Any]:
    """Finance menolak laporan (alasan wajib) — tanpa uang; sales diberi tahu alasannya dan boleh lapor ulang."""
    actor = await require_permission(request, "payment_report", "decide")
    rep, order = await _laporan_berpagar(request, actor, report_id)
    out = await prs.tolak(rep, order, body.reason or "", actor)
    await audit(actor["name"], "payment_report_rejected", "payment_report", report_id,
                {"number": rep.get("number", ""), "order_id": (order or {}).get("id", ""),
                 "reason": out.get("reason", "")})
    return out


@router.get("/payment-reports/{report_id}/attachments/{att_id}")
async def download_attachment(report_id: str, att_id: str, request: Request):
    actor = await require_permission(request, "order", "view")
    rep, _order = await _laporan_berpagar(request, actor, report_id, tulis=False)
    att = next((a for a in (rep.get("attachments") or []) if a.get("id") == att_id and not a.get("is_deleted")), None)
    if not att:
        raise HTTPException(status_code=404, detail="Lampiran tidak ditemukan.")
    try:
        content, ctype = await storage.get_object(att["storage_path"])
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Gagal mengambil file: {e}")
    return Response(
        content=content, media_type=att.get("content_type", ctype),
        headers={"Content-Disposition": _disposisi(att.get("original_filename") or "file")},
    )


def _disposisi(nama: str) -> str:
    """`Content-Disposition` inline aman: `filename` ASCII (tanpa kutip/kendali) + `filename*` UTF-8 berkode persen."""
    ascii_ = "".join(c if 32 <= ord(c) < 127 and c not in '"\\;' else "_" for c in nama) or "file"
    return f"inline; filename=\"{ascii_}\"; filename*=UTF-8''{quote(nama, safe='')}"
