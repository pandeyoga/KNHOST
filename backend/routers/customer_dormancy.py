"""PLB-T6 — keputusan kasus toko tanpa belanja (spec §6.5).

* `GET  /api/customer-dormancy-cases?status=&entity_id=&page=&page_size=` — daftar kasus (izin `sales_force.assign`).
* `POST /api/customer-dormancy-cases/{id}/decide` — pertahankan / pindah sales / pindah PT / lepas.
* `GET  /api/customers/{id}/dormancy-case` — kasus terbuka toko ini untuk lencana kartu 360 (`customer.view` + akses toko,
  termasuk sales pemegang yang tidak memegang `sales_force.assign`).

Aturan bisnis (alasan, toko basi, CAS kasus, pindah lewat pintu kepemilikan) ada di
`services/customer_dormancy_cases.putuskan`; router hanya izin + akses PT."""
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Request

from db import db
from dependencies import require_permission
from entity_scope import entity_ctx, resolve_scope_ids
from pagination import envelope, get_page_params
from schemas_crm import DormancyDecision
from services import customer_dormancy_cases as kasus
from services.customer_service import PENGELOLA, can_access_customer

router = APIRouter(prefix="/api", tags=["customer-dormancy"])

_STATUS = ("terbuka", "dipertahankan", "dipindah", "dilepas", "batal")


@router.get("/customer-dormancy-cases")
async def daftar_kasus(request: Request, status: str = "", entity_id: Optional[str] = None) -> Dict[str, Any]:
    await require_permission(request, "sales_force", "assign")
    ctx = await entity_ctx(request)
    pt = resolve_scope_ids(ctx, (entity_id or "").strip() or None)
    page, page_size, _, _ = get_page_params(request, default_size=50)
    saring: Dict[str, Any] = {"entity_id": {"$in": pt}}
    if (status or "").strip():
        if status not in _STATUS:
            raise HTTPException(status_code=400, detail="Status kasus tidak dikenal.")
        saring["status"] = status
    total = await db[kasus.COLL].count_documents(saring)
    baris = await db[kasus.COLL].find(saring, {"_id": 0}).sort([("created_at", -1), ("id", 1)]) \
        .skip((page - 1) * page_size).limit(page_size).to_list(page_size)
    return envelope(baris, total, page, page_size)


@router.post("/customer-dormancy-cases/{case_id}/decide")
async def putuskan_kasus(case_id: str, payload: DormancyDecision, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "sales_force", "assign")
    k = await db[kasus.COLL].find_one({"id": case_id}, {"_id": 0, "entity_id": 1})
    if not k:
        raise HTTPException(status_code=404, detail="Kasus tidak ditemukan")
    ctx = await entity_ctx(request)
    tujuan = [k.get("entity_id") or ""]
    if payload.aksi == "pindah_pt" and (payload.to_entity_id or "").strip():
        tujuan.append(payload.to_entity_id.strip())
    for pt in dict.fromkeys(p for p in tujuan if p and p != "all"):
        if not ctx.can_access(pt):
            from services.entity_lifecycle_service import entity_denied_message
            raise HTTPException(status_code=403, detail=await entity_denied_message(pt, ctx.allowed_entity_ids))
    return await kasus.putuskan(case_id, aksi=payload.aksi, reason=payload.reason, to_sales_id=payload.to_sales_id,
                                to_entity_id=payload.to_entity_id, actor=actor)


@router.get("/customers/{customer_id}/dormancy-case")
async def kasus_toko(customer_id: str, request: Request) -> Optional[Dict[str, Any]]:
    actor = await require_permission(request, "customer", "view")
    c = await db.customers.find_one({"id": customer_id}, {"_id": 0})
    if not c:
        raise HTTPException(status_code=404, detail="Customer tidak ditemukan")
    if not await can_access_customer(actor, c, untuk=PENGELOLA):
        raise HTTPException(status_code=403, detail="Customer ini bukan milik Anda")
    k = await db[kasus.COLL].find_one({"customer_id": customer_id, "status": "terbuka"}, {"_id": 0})
    if not k:
        return None
    return {key: k.get(key) for key in ("id", "days_without_order", "batas", "reference_date", "created_at")}
