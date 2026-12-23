"""PLB-T8 — permintaan pegang toko lepas (spec §5.6).

* `POST /api/customers/{id}/claim-requests` — sales mengajukan diri memegang toko lepas (`customer.view` + akses PT toko).
* `GET  /api/customer-claims?status=&mine=&entity_id=&page=&page_size=` — `mine=1` = permintaan milik pengaju
  (`customer.view`); selain itu daftar PT dalam cakupan (`sales_force.assign`).
* `POST /api/customer-claims/{id}/decide` — setujui / tolak (`sales_force.assign` + akses PT).
* `POST /api/customer-claims/{id}/cancel` — pengaju menarik permintaannya.

Aturan bisnis ada di `services/customer_claims`; router hanya izin + akses PT."""
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Request

from db import db
from dependencies import require_permission
from entity_scope import entity_ctx, resolve_scope_ids
from pagination import envelope, get_page_params
from schemas_crm import ClaimDecision, ClaimRequestCreate
from services import customer_claims as klaim

router = APIRouter(prefix="/api", tags=["customer-claims"])

_STATUS = ("diajukan", "disetujui", "ditolak", "dibatalkan")


async def _pagar_pt(request: Request, entity_id: str) -> None:
    ctx = await entity_ctx(request)
    if entity_id and entity_id != "all" and not ctx.can_access(entity_id):
        from services.entity_lifecycle_service import entity_denied_message
        raise HTTPException(status_code=403, detail=await entity_denied_message(entity_id, ctx.allowed_entity_ids))


@router.post("/customers/{customer_id}/claim-requests")
async def ajukan_pegang(customer_id: str, payload: ClaimRequestCreate, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "customer", "view")
    c = await db.customers.find_one({"id": customer_id}, {"_id": 0, "entity_id": 1})
    if not c:
        raise HTTPException(status_code=404, detail="Customer tidak ditemukan")
    await _pagar_pt(request, c.get("entity_id") or "")
    return await klaim.ajukan(customer_id, payload.reason, actor)


@router.get("/customer-claims")
async def daftar_permintaan(request: Request, status: str = "", mine: str = "",
                            entity_id: Optional[str] = None) -> Dict[str, Any]:
    saya = (mine or "").strip().lower() in ("1", "true", "ya")
    if saya:
        actor = await require_permission(request, "customer", "view")
        saring: Dict[str, Any] = {"requested_by_id": actor["id"]}
    else:
        await require_permission(request, "sales_force", "assign")
        ctx = await entity_ctx(request)
        saring = {"entity_id": {"$in": resolve_scope_ids(ctx, (entity_id or "").strip() or None)}}
    if (status or "").strip():
        if status not in _STATUS:
            raise HTTPException(status_code=400, detail="Status permintaan tidak dikenal.")
        saring["status"] = status
    page, page_size, _, _ = get_page_params(request, default_size=50)
    total = await db[klaim.COLL].count_documents(saring)
    baris = await db[klaim.COLL].find(saring, {"_id": 0}).sort([("created_at", -1), ("id", 1)]) \
        .skip((page - 1) * page_size).limit(page_size).to_list(page_size)
    return envelope(baris, total, page, page_size)


@router.post("/customer-claims/{request_id}/decide")
async def putuskan_permintaan(request_id: str, payload: ClaimDecision, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "sales_force", "assign")
    r = await db[klaim.COLL].find_one({"id": request_id}, {"_id": 0, "entity_id": 1})
    if not r:
        raise HTTPException(status_code=404, detail="Permintaan tidak ditemukan")
    await _pagar_pt(request, r.get("entity_id") or "")
    return await klaim.putuskan(request_id, aksi=payload.aksi, reason=payload.reason, actor=actor)


@router.post("/customer-claims/{request_id}/cancel")
async def batalkan_permintaan(request_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "customer", "view")
    return await klaim.batalkan(request_id, actor)
