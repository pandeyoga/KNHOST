"""G5-B (E7 + VB-4 + O9-3) — Uang Muka Pemasok (`/api/supplier-prepayments`). Logika: `services/supplier_prepayment_service.py`.

Izin per JENIS HUTANG dokumen (M25 a): pemasok produk & mitra makloon → `supplier_prepayment.<aksi>`; pemasok non-produk →
`expense_bill.<aksi>`. Pintu memeriksa SALAH SATU pasangan sebagai pernyataan pertama (Z1); layanan menegakkan pasangan
jenis hutang dokumen (403 berkalimat). PT dokumen baru = PT aktif sesi (N1); dokumen ber-id dijaga `guard_doc`.
"""
from typing import Any, Dict, Optional

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from dependencies import require_any_permission
from entity_scope import entity_ctx, guard_doc, resolve_scope_ids
from services import supplier_prepayment_service as sps

router = APIRouter(prefix="/api")


class UangMukaIsi(BaseModel):
    pihak_jenis: str = "pemasok"
    pihak_id: str = ""
    jenis: str = "uang_muka"
    amount: float = 0
    alasan: str = ""
    rencana_tanggal: str = ""
    rencana_rekening_id: str = ""
    notes: str = ""


class _Alasan(BaseModel):
    notes: str = ""


class _Bayar(BaseModel):
    account_id: str = ""
    txn_date: str = ""
    method: str = "transfer"
    notes: str = ""
    bank_line_id: str = ""


async def _dok(request: Request, ump_id: str) -> Dict[str, Any]:
    doc = await sps.ambil(ump_id)
    await guard_doc(request, sps.COLL, doc, not_found="Uang muka pemasok tidak ditemukan")
    return doc


@router.get("/supplier-prepayments/meta")
async def supplier_prepayment_meta(request: Request) -> Dict[str, Any]:
    """Isian form UMP untuk PT aktif: kontrol dua orang, sakelar tagihan biaya, jenis hutang yang boleh dibuat."""
    actor = await require_any_permission(request, [("supplier_prepayment", "create"), ("expense_bill", "create"),
                                                   ("supplier_prepayment", "view"), ("expense_bill", "view")])
    ctx = await entity_ctx(request)
    return await sps.meta(ctx.active_entity_id or "", actor)


@router.get("/supplier-prepayments/tersedia")
async def supplier_prepayment_available(request: Request, bill_id: str = Query(..., max_length=80),
                                        amount: float = Query(0, ge=0), nota: Optional[float] = Query(None, ge=0),
                                        tanggal: str = Query("", max_length=40)) -> Dict[str, Any]:
    """Pratinjau form bayar tagihan: uang muka pemasok tagihan itu di PT tagihan (kolam jenis hutang, tanpa jaminan) dan
    usulan potongan untuk kas `amount` pada tanggal bayar `tanggal` (izin bayar per jenis tagihan, seperti pintu
    bayarnya). Uang muka yang dibayar sesudah tanggal itu disebut di `belum_berlaku`. PP-13 — `nota_debit` = nota debit retur
    beli yang dipotong lebih dulu (`nota` = nominal pilihan pembayar), `ditahan` = yang sedang dipegang kontrabon yang belum dibayar."""
    actor = await require_any_permission(request, [("vendor_bill", "pay"), ("expense_bill", "pay")])
    from db import db
    from services import ap_payment_service as aps
    from services import vendor_kind as vk
    bill = await db.vendor_bills.find_one({"id": bill_id}, {"_id": 0})
    await guard_doc(request, "vendor_bills", bill, not_found="Tagihan tidak ditemukan")
    await vk.periksa_izin_tagihan(actor, bill, "pay")
    from services.tanggal_hutang import tanggal as _tgl
    u = await aps.usulan_potongan(bill, amount, _tgl(tanggal), nota)
    return {k: v for k, v in u.items() if k != "versi"}


@router.get("/supplier-prepayments")
async def list_supplier_prepayments(request: Request, pihak_id: str = Query("", max_length=80),
                                    status: str = Query("", max_length=20), page: int = Query(1, ge=1),
                                    page_size: int = Query(50, ge=1, le=200)) -> Dict[str, Any]:
    """Daftar UMP berhalaman (PT dalam cakupan; hanya jenis hutang yang boleh dilihat)."""
    actor = await require_any_permission(request, [("supplier_prepayment", "view"), ("expense_bill", "view")])
    scope = resolve_scope_ids(await entity_ctx(request))
    return await sps.daftar(scope, actor, pihak_id=pihak_id, status=status, page=page, page_size=page_size)


@router.post("/supplier-prepayments")
async def create_supplier_prepayment(payload: UangMukaIsi, request: Request) -> Dict[str, Any]:
    """Buat draf UMP di PT aktif (bukan dari isi permintaan)."""
    actor = await require_any_permission(request, [("supplier_prepayment", "create"), ("expense_bill", "create")])
    ctx = await entity_ctx(request)
    return await sps.hiasi(await sps.buat(payload.model_dump(), actor, sps.entitas_tulis(ctx)), actor)


@router.get("/supplier-prepayments/{ump_id}")
async def get_supplier_prepayment(ump_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_any_permission(request, [("supplier_prepayment", "view"), ("expense_bill", "view")])
    doc = await _dok(request, ump_id)
    await sps.periksa_izin(actor, doc, "view")
    return await sps.hiasi(doc, actor)


@router.patch("/supplier-prepayments/{ump_id}")
async def update_supplier_prepayment(ump_id: str, payload: UangMukaIsi, request: Request) -> Dict[str, Any]:
    actor = await require_any_permission(request, [("supplier_prepayment", "create"), ("expense_bill", "create")])
    return await sps.hiasi(await sps.ubah(await _dok(request, ump_id), payload.model_dump(), actor), actor)


@router.post("/supplier-prepayments/{ump_id}/submit")
async def submit_supplier_prepayment(ump_id: str, request: Request) -> Dict[str, Any]:
    """Ajukan: potret kontrol dua orang; SELALU menunggu Setujui (G5-B putaran 1, R1.3). Tidak butuh orang kedua →
    pemegang izin setuju boleh menyetujui ajuannya sendiri lewat pintu Setujui."""
    actor = await require_any_permission(request, [("supplier_prepayment", "create"), ("expense_bill", "create")])
    return await sps.hiasi(await sps.ajukan(await _dok(request, ump_id), actor), actor)


@router.post("/supplier-prepayments/{ump_id}/approve")
async def approve_supplier_prepayment(ump_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_any_permission(request, [("supplier_prepayment", "approve"), ("expense_bill", "approve")])
    return await sps.hiasi(await sps.setujui(await _dok(request, ump_id), actor), actor)


@router.post("/supplier-prepayments/{ump_id}/reject")
async def reject_supplier_prepayment(ump_id: str, payload: _Alasan, request: Request) -> Dict[str, Any]:
    actor = await require_any_permission(request, [("supplier_prepayment", "reject"), ("expense_bill", "reject")])
    return await sps.hiasi(await sps.tolak(await _dok(request, ump_id), payload.notes, actor), actor)


@router.post("/supplier-prepayments/{ump_id}/cancel")
async def cancel_supplier_prepayment(ump_id: str, payload: _Alasan, request: Request) -> Dict[str, Any]:
    actor = await require_any_permission(request, [("supplier_prepayment", "create"), ("expense_bill", "create")])
    return await sps.hiasi(await sps.batalkan(await _dok(request, ump_id), payload.notes, actor), actor)


@router.post("/supplier-prepayments/{ump_id}/pay")
async def pay_supplier_prepayment(ump_id: str, payload: _Bayar, request: Request) -> Dict[str, Any]:
    """Bayar UMP yang disetujui (kas keluar + jurnal Dr uang muka / Cr kas). Dari mutasi bank (`bank_line_id`): baris
    diperiksa & diklaim SEBELUM uang bergerak (rekening & nominal = mutasi), lalu ditautkan ke kasnya."""
    actor = await require_any_permission(request, [("supplier_prepayment", "pay"), ("expense_bill", "pay")])
    doc = await _dok(request, ump_id)
    line_id = (payload.bank_line_id or "").strip()
    klaim = ""
    from services import bank_recon_service as brs
    if line_id and doc.get("status") == "approved":
        await sps.periksa_bayar(doc, payload.model_dump(), actor)   # PERIKSA dulu: klaim baris hanya bila bisa dibayar
        try:
            _ln, klaim = await brs.klaim_bayar_dari_mutasi(line_id, resolve_scope_ids(await entity_ctx(request)),
                                                          untuk="uang muka pemasok", rekening=payload.account_id,
                                                          nominal=doc.get("amount"))
        except brs.HoldingConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    try:
        out = await sps.bayar(doc, payload.model_dump(), actor)
    except BaseException:
        if klaim:
            await brs.lepas_klaim_bayar(line_id, klaim)
        raise
    if klaim:
        kas_id = (out.get("pembayaran") or {}).get("cash_txn_id") or ""
        out.update(await brs.tautkan_bayar_dari_mutasi(line_id, kas_id, actor.get("name", ""), klaim,
                                                       resolve_scope_ids(await entity_ctx(request)),
                                                       dokumen=f"uang muka {doc.get('number', '')}".strip()))
    tambahan = {k: out[k] for k in ("warning", "replayed", "bank_line", "bank_line_error") if k in out}
    return {**await sps.hiasi(out, actor), **tambahan}


class _Kembali(BaseModel):
    amount: float = 0
    account_id: str = ""
    txn_date: str = ""
    notes: str = ""


class _Hangus(BaseModel):
    amount: float = 0
    akun_beban: str = ""
    alasan: str = ""
    tanggal: str = ""


@router.post("/supplier-prepayments/{ump_id}/return")
async def return_supplier_prepayment(ump_id: str, payload: _Kembali, request: Request) -> Dict[str, Any]:
    """Pemasok mengembalikan uang muka / jaminan: kas masuk Dr kas / Cr akun uang muka kolam (izin bayar jenis hutang)."""
    actor = await require_any_permission(request, [("supplier_prepayment", "pay"), ("expense_bill", "pay")])
    doc = await _dok(request, ump_id)
    out = await sps.kembalikan(doc, payload.model_dump(), actor,
                               kunci=(request.headers.get("Idempotency-Key") or "").strip())
    return {**await sps.hiasi(out, actor), **{k: out[k] for k in ("pemakaian", "warning", "replayed") if k in out}}


@router.post("/supplier-prepayments/{ump_id}/forfeit")
async def forfeit_supplier_prepayment(ump_id: str, payload: _Hangus, request: Request) -> Dict[str, Any]:
    """Jaminan hangus ke akun beban pilihan (persetujuan seperti tagihan biaya: `expense_bill.approve` + kontrol dua
    orang tagihan biaya)."""
    actor = await require_any_permission(request, [("expense_bill", "approve")])
    doc = await _dok(request, ump_id)
    out = await sps.hanguskan(doc, payload.model_dump(), actor,
                              kunci=(request.headers.get("Idempotency-Key") or "").strip())
    return {**await sps.hiasi(out, actor), **{k: out[k] for k in ("pemakaian", "warning", "replayed") if k in out}}


@router.post("/supplier-prepayments/{ump_id}/attachments")
async def upload_supplier_prepayment_attachment(ump_id: str, request: Request,
                                                file: UploadFile = File(...)) -> Dict[str, Any]:
    actor = await require_any_permission(request, [("supplier_prepayment", "create"), ("expense_bill", "create")])
    doc = await _dok(request, ump_id)
    return await sps.tambah_lampiran(doc, file.filename or "", file.content_type or "", await file.read(), actor)


@router.get("/supplier-prepayments/{ump_id}/attachments/{att_id}")
async def get_supplier_prepayment_attachment(ump_id: str, att_id: str, request: Request,
                                             download: bool = False) -> Response:
    actor = await require_any_permission(request, [("supplier_prepayment", "view"), ("expense_bill", "view")])
    doc = await _dok(request, ump_id)
    await sps.periksa_izin(actor, doc, "view")
    att, data = await sps.ambil_lampiran(doc, att_id)
    from services.return_attachment_service import kepala_berkas
    return Response(content=data, media_type=att.get("content_type") or "application/octet-stream",
                    headers=kepala_berkas(att, download))


@router.delete("/supplier-prepayments/{ump_id}/attachments/{att_id}")
async def delete_supplier_prepayment_attachment(ump_id: str, att_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_any_permission(request, [("supplier_prepayment", "create"), ("expense_bill", "create")])
    return await sps.hapus_lampiran(await _dok(request, ump_id), att_id, actor)
