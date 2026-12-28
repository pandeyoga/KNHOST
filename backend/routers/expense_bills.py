"""G4-C (VB-2) — tagihan biaya tanpa PO (`/api/expense-bills`). Logika: `services/expense_bill_service.py`.

Izin: `expense_bill.view` (rincian, lampiran, isian form), `expense_bill.create` (draf), `expense_bill.update` (ubah draf,
lampiran). Ajukan / setujui / tolak / batalkan ada di layanan yang sama dan juga dicabangkan dari rute umum
`/vendor-bills/{id}/*` (tombol layar Tagihan dan Pusat Persetujuan).
"""
from typing import Any, Dict

from fastapi import APIRouter, File, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from dependencies import require_permission
from entity_scope import entity_ctx, guard_doc
from schemas_purchasing import ExpenseBillCreate
from services import expense_bill_service as ebs
from services import lampiran_tagihan as lampiran
from services.vendor_bill_service import bill_financials

router = APIRouter(prefix="/api")


def _hydrate(bill: Dict[str, Any]) -> Dict[str, Any]:
    bill["financials"] = bill_financials(bill)
    return bill


async def _tagihan(request: Request, bill_id: str) -> Dict[str, Any]:
    bill = await ebs.ambil(bill_id)
    await guard_doc(request, "vendor_bills", bill, not_found="Tagihan biaya tidak ditemukan")
    return bill


@router.get("/expense-bills/meta")
async def expense_bill_meta(request: Request) -> Dict[str, Any]:
    """Isian form tagihan biaya untuk PT aktif: sakelar, lampiran wajib, akun beban, tarif PPN."""
    await require_permission(request, "expense_bill", "view")
    ctx = await entity_ctx(request)
    return await ebs.meta(ctx.active_entity_id or "")


@router.post("/expense-bills")
async def create_expense_bill(payload: ExpenseBillCreate, request: Request) -> Dict[str, Any]:
    """Buat draf tagihan biaya di PT aktif (bukan dari isi permintaan). Kirim ulang ber-kunci = satu draf."""
    actor = await require_permission(request, "expense_bill", "create")
    ctx = await entity_ctx(request)
    return _hydrate(await ebs.buat(payload.model_dump(), actor, ebs.entitas_tulis(ctx)))


@router.get("/expense-bills/{bill_id}")
async def get_expense_bill(bill_id: str, request: Request) -> Dict[str, Any]:
    await require_permission(request, "expense_bill", "view")
    return _hydrate(await _tagihan(request, bill_id))


@router.patch("/expense-bills/{bill_id}")
async def update_expense_bill(bill_id: str, payload: ExpenseBillCreate, request: Request) -> Dict[str, Any]:
    """Ubah draf tagihan biaya (isi lengkap). Hanya draf; pengubah dicatat sebagai pembanding orang kedua."""
    actor = await require_permission(request, "expense_bill", "update")
    return _hydrate(await ebs.ubah(await _tagihan(request, bill_id), payload.model_dump(), actor))


class _Alasan(BaseModel):
    notes: str = ""


@router.post("/expense-bills/{bill_id}/submit")
async def submit_expense_bill(bill_id: str, request: Request) -> Dict[str, Any]:
    """Ajukan draf: ≤ batas dua orang → diposting pengajunya; di atas → menunggu persetujuan orang kedua."""
    actor = await require_permission(request, "expense_bill", "update")
    return _hydrate(await ebs.ajukan(await _tagihan(request, bill_id), actor))


@router.post("/expense-bills/{bill_id}/approve")
async def approve_expense_bill(bill_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "expense_bill", "approve")
    return _hydrate(await ebs.setujui(await _tagihan(request, bill_id), actor))


@router.post("/expense-bills/{bill_id}/reject")
async def reject_expense_bill(bill_id: str, payload: _Alasan, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "expense_bill", "reject")
    return _hydrate(await ebs.tolak(await _tagihan(request, bill_id), payload.notes, actor))


@router.post("/expense-bills/{bill_id}/cancel")
async def cancel_expense_bill(bill_id: str, payload: _Alasan, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "expense_bill", "update")
    return _hydrate(await ebs.batalkan(await _tagihan(request, bill_id), payload.notes, actor))


@router.post("/expense-bills/{bill_id}/attachments")
async def upload_expense_bill_attachment(bill_id: str, request: Request, file: UploadFile = File(...)) -> Dict[str, Any]:
    actor = await require_permission(request, "expense_bill", "update")
    bill = await _tagihan(request, bill_id)
    return await lampiran.tambah(bill, file.filename or "", file.content_type or "", await file.read(), actor)


@router.get("/expense-bills/{bill_id}/attachments/{att_id}")
async def get_expense_bill_attachment(bill_id: str, att_id: str, request: Request, download: bool = False) -> Response:
    await require_permission(request, "expense_bill", "view")
    att, data = await lampiran.ambil(await _tagihan(request, bill_id), att_id)
    from services.return_attachment_service import kepala_berkas
    return Response(content=data, media_type=att.get("content_type") or "application/octet-stream",
                    headers=kepala_berkas(att, download))


@router.delete("/expense-bills/{bill_id}/attachments/{att_id}")
async def delete_expense_bill_attachment(bill_id: str, att_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "expense_bill", "update")
    return await lampiran.hapus(await _tagihan(request, bill_id), att_id, actor)
