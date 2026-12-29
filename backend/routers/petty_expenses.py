"""G5-C (KK-1) — pengeluaran kas kecil. Logika di `services/petty_expense_service.py`; layar Kas & Bank › Kas Kecil ›
bagian Pengeluaran.

Izin (`petty_expense.*`, modul Kas Kecil; pemegang izin kas lama mendapatkannya lewat migrasi `g5c:izin-kas-kecil`):
lihat `view`, buat/ubah draf/lampiran/catat `create`, setujui/tolak pengajuan di atas batas `approve` (+ Aturan
Persetujuan jenis `petty_expense`, `guard_door`), batal draf/pengajuan orang lain & anulir `void`. Cakupan PT: dokumen hanya
dibaca/diubah dalam cakupan PT pengguna (`guard_doc`, ketat untuk tulisan); PT dokumen = PT aktif saat dibuat.
Di bawah awalan idempotensi `/api/kas-kecil/` (kirim `Idempotency-Key`).

  GET    /api/kas-kecil/pengeluaran                     daftar (`entity_id`, `status`, `q`, `page`, `page_size`)
  GET    /api/kas-kecil/pengeluaran/aturan              aturan untuk form (`account_id?`): lampiran, batas biaya
  POST   /api/kas-kecil/pengeluaran                     draf `{tanggal, account_id, category, uraian, amount, pihak?,
                                                        ppn_termasuk?}`
  GET    /api/kas-kecil/pengeluaran/{id}                rincian (+ kas & jurnalnya)
  PATCH  /api/kas-kecil/pengeluaran/{id}                ubah draf (pembuatnya)
  POST   /api/kas-kecil/pengeluaran/{id}/lampiran       unggah bukti (draf)
  GET    /api/kas-kecil/pengeluaran/{id}/lampiran/{att} lihat/unduh bukti
  DELETE /api/kas-kecil/pengeluaran/{id}/lampiran/{att} hapus bukti (draf)
  POST   /api/kas-kecil/pengeluaran/{id}/catat          kas + jurnal; di atas batas lokasi → `menunggu_persetujuan`
  POST   /api/kas-kecil/pengeluaran/{id}/approve        orang kedua; kas + jurnal terbit atas nama pengaju
  POST   /api/kas-kecil/pengeluaran/{id}/reject         `{alasan}` (≥ 5 huruf), bukan pengaju
  POST   /api/kas-kecil/pengeluaran/{id}/batal          `{alasan?}` — draf/pengajuan; pembuat atau `petty_expense.void`
  POST   /api/kas-kecil/pengeluaran/{id}/anulir         `{alasan}` (≥ 5 huruf) — jurnal balik, kas void
"""
from typing import Any, Dict, Optional

from fastapi import APIRouter, File, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from dependencies import audit, denied, has_permission, require_any_permission, require_permission
from entity_scope import entity_ctx, guard_doc, resolve_requested_entity, resolve_scope_ids, resolve_write_entity
from pagination import MAX_PAGE_SIZE
from services import approval_policy_service, petty_expense_service as pes

router = APIRouter(prefix="/api/kas-kecil/pengeluaran")


class PengeluaranIn(BaseModel):
    tanggal: str = ""
    account_id: str = ""
    category: str = ""
    uraian: str = ""
    amount: float = Field(0, ge=0)
    pihak: str = ""
    ppn_termasuk: float = Field(0, ge=0)


class PengeluaranUbah(BaseModel):
    tanggal: Optional[str] = None
    account_id: Optional[str] = None
    category: Optional[str] = None
    uraian: Optional[str] = None
    amount: Optional[float] = Field(None, ge=0)
    pihak: Optional[str] = None
    ppn_termasuk: Optional[float] = Field(None, ge=0)


class AlasanIn(BaseModel):
    alasan: str = ""


async def _dokumen(request: Request, doc_id: str, *, tulis: bool) -> Dict[str, Any]:
    from db import db
    doc = await db[pes.COLL].find_one({"id": doc_id}, {"_id": 0})
    await guard_doc(request, pes.COLL, doc, strict=tulis, not_found=pes.PESAN_TIDAK_ADA)
    return doc


def _jejak_audit(res: Dict[str, Any]) -> Dict[str, Any]:
    return {k: res.get(k) for k in ("number", "status", "amount", "account_id", "category", "tanggal", "cash_id",
                                    "cash_number")}


@router.get("")
async def list_petty_expenses(request: Request, entity_id: str = Query(None), status: str = Query(""),
                              q: str = Query(""), page: int = Query(1, ge=1),
                              page_size: int = Query(25, ge=1, le=MAX_PAGE_SIZE)) -> Dict[str, Any]:
    await require_permission(request, "petty_expense", "view")
    ids = resolve_scope_ids(await entity_ctx(request), entity_id)
    return await pes.daftar(ids, status=status, q=q, page=page, page_size=page_size)


@router.get("/aturan")
async def get_petty_expense_rules(request: Request, account_id: str = Query(""),
                                  entity_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    """Aturan PT (dan lokasi rekening) untuk catatan form; server tetap penentu saat dicatat."""
    await require_any_permission(request, [("petty_expense", "view"), ("petty_expense", "create")])
    eid = resolve_requested_entity(await entity_ctx(request), entity_id)
    return await pes.aturan(eid, account_id)


@router.post("")
async def create_petty_expense(payload: PengeluaranIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "petty_expense", "create")
    eid = resolve_write_entity(await entity_ctx(request), None)
    kunci = (request.headers.get("Idempotency-Key") or "").strip()
    from services import ongkir_service   # PP-15 (PG-366)
    await ongkir_service.tanya_kas_kecil(eid, payload.pihak, payload.amount)
    res = await pes.buat(payload.model_dump(), actor, eid, kunci)
    await audit(actor["name"], "petty_expense_created", "petty_expense", res["id"], _jejak_audit(res),
                scope_entity_id=eid)
    return res


@router.get("/{doc_id}")
async def get_petty_expense(doc_id: str, request: Request) -> Dict[str, Any]:
    await require_permission(request, "petty_expense", "view")
    await _dokumen(request, doc_id, tulis=False)
    return await pes.rincian(doc_id)


@router.patch("/{doc_id}")
async def update_petty_expense(doc_id: str, payload: PengeluaranUbah, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "petty_expense", "create")
    await _dokumen(request, doc_id, tulis=True)
    return await pes.ubah(doc_id, payload.model_dump(exclude_none=True), actor)


@router.post("/{doc_id}/lampiran")
async def upload_petty_expense_attachment(doc_id: str, request: Request,
                                          file: UploadFile = File(...)) -> Dict[str, Any]:
    actor = await require_permission(request, "petty_expense", "create")
    await _dokumen(request, doc_id, tulis=True)
    data = await file.read()
    return await pes.tambah_lampiran(doc_id, file.filename or "", file.content_type or "", data, actor)


@router.get("/{doc_id}/lampiran/{att_id}")
async def get_petty_expense_attachment(doc_id: str, att_id: str, request: Request,
                                       download: bool = False) -> Response:
    await require_permission(request, "petty_expense", "view")
    await _dokumen(request, doc_id, tulis=False)
    att, data = await pes.ambil_lampiran(doc_id, att_id)
    from services.return_attachment_service import kepala_berkas
    return Response(content=data, media_type=att.get("content_type") or "application/octet-stream",
                    headers=kepala_berkas(att, download))


@router.delete("/{doc_id}/lampiran/{att_id}")
async def delete_petty_expense_attachment(doc_id: str, att_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "petty_expense", "create")
    await _dokumen(request, doc_id, tulis=True)
    return await pes.hapus_lampiran(doc_id, att_id, actor)


@router.post("/{doc_id}/catat")
async def record_petty_expense(doc_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "petty_expense", "create")
    await _dokumen(request, doc_id, tulis=True)
    res = await pes.catat(doc_id, actor)
    await audit(actor["name"], "petty_expense_recorded", "petty_expense", doc_id, _jejak_audit(res),
                scope_entity_id=res.get("entity_id", ""))
    return res


@router.post("/{doc_id}/approve")
async def approve_petty_expense(doc_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "petty_expense", "approve")
    doc = await _dokumen(request, doc_id, tulis=True)
    # Aturan Persetujuan jenis `petty_expense` (bawaan: semua pemegang `petty_expense.approve`).
    await approval_policy_service.guard_door("petty_expense", actor, doc=doc, amount=float(doc.get("amount") or 0))
    res = await pes.setujui(doc_id, actor)
    await audit(actor["name"], "petty_expense_approved", "petty_expense", doc_id, _jejak_audit(res),
                scope_entity_id=res.get("entity_id", ""))
    return res


@router.post("/{doc_id}/reject")
async def reject_petty_expense(doc_id: str, payload: AlasanIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "petty_expense", "approve")
    doc = await _dokumen(request, doc_id, tulis=True)
    await approval_policy_service.guard_door("petty_expense", actor, doc=doc, amount=float(doc.get("amount") or 0),
                                             action="reject")
    res = await pes.tolak(doc_id, payload.alasan, actor)
    await audit(actor["name"], "petty_expense_rejected", "petty_expense", doc_id,
                {**_jejak_audit(res), "alasan": payload.alasan}, scope_entity_id=res.get("entity_id", ""))
    return res


@router.post("/{doc_id}/batal")
async def cancel_petty_expense(doc_id: str, request: Request, payload: Optional[AlasanIn] = None) -> Dict[str, Any]:
    actor = await require_any_permission(request, [("petty_expense", "create"), ("petty_expense", "void")])
    doc = await _dokumen(request, doc_id, tulis=True)
    if not pes.pengaju_sendiri(doc, actor) and not await has_permission(actor, "petty_expense", "void"):
        raise denied([("petty_expense", "void")], pes.PESAN_BUKAN_PENGAJU.format(aksi="membatalkannya"))
    alasan = (payload.alasan if payload else "") or ""
    res = await pes.batal(doc_id, actor, alasan)
    await audit(actor["name"], "petty_expense_cancelled", "petty_expense", doc_id, {**_jejak_audit(res),
                                                                                    "alasan": alasan},
                scope_entity_id=res.get("entity_id", ""))
    return res


@router.post("/{doc_id}/anulir")
async def void_petty_expense(doc_id: str, payload: AlasanIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "petty_expense", "void")
    await _dokumen(request, doc_id, tulis=True)
    res = await pes.anulir(doc_id, payload.alasan, actor)
    await audit(actor["name"], "petty_expense_voided", "petty_expense", doc_id,
                {**_jejak_audit(res), "alasan": payload.alasan}, scope_entity_id=res.get("entity_id", ""))
    return res
