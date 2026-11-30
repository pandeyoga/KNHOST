"""G5-C (KK-1, O7-5) — klaim reimbursement karyawan tanpa uang muka. Logika di `services/reimbursement_service.py`;
layar Kas & Bank › Kas Kecil › bagian Reimbursement.

Izin (`reimbursement.*`, modul Kas Kecil; pemegang izin LPJ lama mendapatkannya lewat migrasi `g5c:izin-kas-kecil`):
lihat `view` (tanpa approve/pay/void: hanya klaim sendiri), buat/ubah draf/lampiran/ajukan `create`, setujui/tolak
`approve` (+ Aturan Persetujuan jenis `reimbursement`, `guard_door`), bayar `pay`, batal klaim orang lain & anulir
`void`. Cakupan PT: dokumen hanya dibaca/diubah dalam cakupan PT pengguna (`guard_doc`). Di bawah awalan idempotensi
`/api/kas-kecil/` (kirim `Idempotency-Key`).

  GET    /api/kas-kecil/reimbursement                     daftar (`entity_id`, `status`, `q`, `page`, `page_size`)
  GET    /api/kas-kecil/reimbursement/aturan              cara bayar yang boleh, bukti wajib, kontrol dua orang
  GET    /api/kas-kecil/reimbursement/karyawan            karyawan HR aktif PT (pilihan "uang dikeluarkan oleh"; `create`)
  POST   /api/kas-kecil/reimbursement                     draf `{karyawan?, lines[], cara_bayar, periode_gaji?, catatan?}`
  GET    /api/kas-kecil/reimbursement/{id}                rincian (+ jurnal & kas bayar)
  PATCH  /api/kas-kecil/reimbursement/{id}                ubah draf (pembuatnya)
  POST   /api/kas-kecil/reimbursement/{id}/lampiran       unggah bukti (draf)
  GET    /api/kas-kecil/reimbursement/{id}/lampiran/{att} lihat/unduh bukti
  DELETE /api/kas-kecil/reimbursement/{id}/lampiran/{att} hapus bukti (draf)
  POST   /api/kas-kecil/reimbursement/{id}/ajukan         draf → diajukan
  POST   /api/kas-kecil/reimbursement/{id}/approve        jurnal Dr beban / Cr hutang reimburse
  POST   /api/kas-kecil/reimbursement/{id}/reject         `{alasan}` (≥ 5 huruf), bukan pengaju
  POST   /api/kas-kecil/reimbursement/{id}/batal          `{alasan?}` — draf/diajukan; pembuat atau `reimbursement.void`
  POST   /api/kas-kecil/reimbursement/{id}/bayar          `{account_id, tanggal?}` — kas keluar Dr hutang / Cr kas
  POST   /api/kas-kecil/reimbursement/{id}/anulir         `{alasan}` — disetujui & belum dibayar: jurnal balik
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from dependencies import audit, denied, has_permission, require_any_permission, require_permission
from entity_scope import entity_ctx, guard_doc, resolve_requested_entity, resolve_scope_ids, resolve_write_entity
from pagination import MAX_PAGE_SIZE
from services import approval_policy_service, reimbursement_service as rms

router = APIRouter(prefix="/api/kas-kecil/reimbursement")


class BarisIn(BaseModel):
    tanggal: str = ""
    category: str = ""
    uraian: str = ""
    amount: float = Field(0, ge=0)


class KaryawanIn(BaseModel):
    jenis: str = "pengguna"
    id: str = ""


class KlaimIn(BaseModel):
    karyawan: Optional[KaryawanIn] = None
    lines: List[BarisIn] = []
    cara_bayar: str = "finance"
    periode_gaji: str = ""
    catatan: str = ""


class KlaimUbah(BaseModel):
    karyawan: Optional[KaryawanIn] = None
    lines: Optional[List[BarisIn]] = None
    cara_bayar: Optional[str] = None
    periode_gaji: Optional[str] = None
    catatan: Optional[str] = None


class AlasanIn(BaseModel):
    alasan: str = ""


class BayarIn(BaseModel):
    account_id: str = ""
    tanggal: str = ""


async def _dokumen(request: Request, doc_id: str, actor: Dict[str, Any], *, tulis: bool) -> Dict[str, Any]:
    from db import db
    doc = await db[rms.COLL].find_one({"id": doc_id}, {"_id": 0})
    await guard_doc(request, rms.COLL, doc, strict=tulis, not_found=rms.PESAN_TIDAK_ADA)
    if not rms.milik(doc, actor) and not await rms.boleh_lihat_semua(actor):
        raise HTTPException(status_code=404, detail=rms.PESAN_TIDAK_ADA)   # klaim orang lain: tidak dibocorkan
    return doc


def _jejak_audit(res: Dict[str, Any]) -> Dict[str, Any]:
    return {"number": res.get("number"), "status": res.get("status"), "total": res.get("total"),
            "cara_bayar": res.get("cara_bayar"), "hutang": (res.get("hutang") or {}).get("status")}


@router.get("")
async def list_reimbursements(request: Request, entity_id: str = Query(None), status: str = Query(""),
                              q: str = Query(""), page: int = Query(1, ge=1),
                              page_size: int = Query(25, ge=1, le=MAX_PAGE_SIZE)) -> Dict[str, Any]:
    actor = await require_permission(request, "reimbursement", "view")
    ids = resolve_scope_ids(await entity_ctx(request), entity_id)
    return await rms.daftar(ids, actor, status=status, q=q, page=page, page_size=page_size)


@router.get("/aturan")
async def get_reimbursement_rules(request: Request, entity_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    await require_any_permission(request, [("reimbursement", "view"), ("reimbursement", "create")])
    eid = resolve_requested_entity(await entity_ctx(request), entity_id)
    return await rms.aturan(eid)


@router.get("/karyawan")
async def list_reimbursement_employees(request: Request, entity_id: Optional[str] = Query(None),
                                       q: str = Query("")) -> List[Dict[str, Any]]:
    """Pilihan "uang dikeluarkan oleh": karyawan HR aktif PT (id, kode, nama) — pemilih yang sama dengan pemegang PD
    dan opname kas (tanpa data pribadi lain), dibuka `reimbursement.create`."""
    await require_permission(request, "reimbursement", "create")
    eid = resolve_requested_entity(await entity_ctx(request), entity_id)
    from services import cash_count_service as ccs
    return await ccs.karyawan(eid, q)


@router.post("")
async def create_reimbursement(payload: KlaimIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "reimbursement", "create")
    eid = resolve_write_entity(await entity_ctx(request), None)
    kunci = (request.headers.get("Idempotency-Key") or "").strip()
    res = await rms.buat(payload.model_dump(), actor, eid, kunci)
    await audit(actor["name"], "reimbursement_created", "reimbursement_claim", res["id"], _jejak_audit(res),
                scope_entity_id=eid)
    return res


@router.get("/{doc_id}")
async def get_reimbursement(doc_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "reimbursement", "view")
    await _dokumen(request, doc_id, actor, tulis=False)
    return await rms.rincian(doc_id)


@router.patch("/{doc_id}")
async def update_reimbursement(doc_id: str, payload: KlaimUbah, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "reimbursement", "create")
    await _dokumen(request, doc_id, actor, tulis=True)
    return await rms.ubah(doc_id, payload.model_dump(exclude_none=True), actor)


@router.post("/{doc_id}/lampiran")
async def upload_reimbursement_attachment(doc_id: str, request: Request,
                                          file: UploadFile = File(...)) -> Dict[str, Any]:
    actor = await require_permission(request, "reimbursement", "create")
    await _dokumen(request, doc_id, actor, tulis=True)
    data = await file.read()
    return await rms.tambah_lampiran(doc_id, file.filename or "", file.content_type or "", data, actor)


@router.get("/{doc_id}/lampiran/{att_id}")
async def get_reimbursement_attachment(doc_id: str, att_id: str, request: Request, download: bool = False) -> Response:
    actor = await require_permission(request, "reimbursement", "view")
    await _dokumen(request, doc_id, actor, tulis=False)
    att, data = await rms.ambil_lampiran(doc_id, att_id)
    from services.return_attachment_service import disposition
    return Response(content=data, media_type=att.get("content_type") or "application/octet-stream",
                    headers={"Content-Disposition": disposition(att, download)})


@router.delete("/{doc_id}/lampiran/{att_id}")
async def delete_reimbursement_attachment(doc_id: str, att_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "reimbursement", "create")
    await _dokumen(request, doc_id, actor, tulis=True)
    return await rms.hapus_lampiran(doc_id, att_id, actor)


@router.post("/{doc_id}/ajukan")
async def submit_reimbursement(doc_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "reimbursement", "create")
    await _dokumen(request, doc_id, actor, tulis=True)
    res = await rms.ajukan(doc_id, actor)
    await audit(actor["name"], "reimbursement_submitted", "reimbursement_claim", doc_id, _jejak_audit(res),
                scope_entity_id=res.get("entity_id", ""))
    return res


@router.post("/{doc_id}/approve")
async def approve_reimbursement(doc_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "reimbursement", "approve")
    doc = await _dokumen(request, doc_id, actor, tulis=True)
    # Aturan Persetujuan jenis `reimbursement` (bawaan: semua pemegang `reimbursement.approve`).
    await approval_policy_service.guard_door("reimbursement", actor, doc=doc, amount=float(doc.get("total") or 0))
    res = await rms.setujui(doc_id, actor)
    await audit(actor["name"], "reimbursement_approved", "reimbursement_claim", doc_id, _jejak_audit(res),
                scope_entity_id=res.get("entity_id", ""))
    return res


@router.post("/{doc_id}/reject")
async def reject_reimbursement(doc_id: str, payload: AlasanIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "reimbursement", "approve")
    doc = await _dokumen(request, doc_id, actor, tulis=True)
    await approval_policy_service.guard_door("reimbursement", actor, doc=doc, amount=float(doc.get("total") or 0),
                                             action="reject")
    res = await rms.tolak(doc_id, payload.alasan, actor)
    await audit(actor["name"], "reimbursement_rejected", "reimbursement_claim", doc_id,
                {**_jejak_audit(res), "alasan": payload.alasan}, scope_entity_id=res.get("entity_id", ""))
    return res


@router.post("/{doc_id}/batal")
async def cancel_reimbursement(doc_id: str, request: Request, payload: Optional[AlasanIn] = None) -> Dict[str, Any]:
    actor = await require_any_permission(request, [("reimbursement", "create"), ("reimbursement", "void")])
    doc = await _dokumen(request, doc_id, actor, tulis=True)
    if not rms.pengaju_sendiri(doc, actor) and not await has_permission(actor, "reimbursement", "void"):
        raise denied([("reimbursement", "void")], rms.PESAN_BUKAN_PENGAJU.format(aksi="membatalkannya"))
    alasan = (payload.alasan if payload else "") or ""
    res = await rms.batal(doc_id, actor, alasan)
    await audit(actor["name"], "reimbursement_cancelled", "reimbursement_claim", doc_id,
                {**_jejak_audit(res), "alasan": alasan}, scope_entity_id=res.get("entity_id", ""))
    return res


@router.post("/{doc_id}/bayar")
async def pay_reimbursement(doc_id: str, payload: BayarIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "reimbursement", "pay")
    await _dokumen(request, doc_id, actor, tulis=True)
    res = await rms.bayar(doc_id, payload.model_dump(), actor)
    await audit(actor["name"], "reimbursement_paid", "reimbursement_claim", doc_id, _jejak_audit(res),
                scope_entity_id=res.get("entity_id", ""))
    return res


@router.post("/{doc_id}/anulir")
async def void_reimbursement(doc_id: str, payload: AlasanIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "reimbursement", "void")
    await _dokumen(request, doc_id, actor, tulis=True)
    res = await rms.anulir(doc_id, payload.alasan, actor)
    await audit(actor["name"], "reimbursement_voided", "reimbursement_claim", doc_id,
                {**_jejak_audit(res), "alasan": payload.alasan}, scope_entity_id=res.get("entity_id", ""))
    return res
