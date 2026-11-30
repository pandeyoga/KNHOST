"""G4-A (Kartu Bagian 1) — pintu baca daftar kartu pelanggan, berhalaman (`services/party_card_lists.py`).

  GET /api/customers/{id}/card/{daftar}?state=all|open&page&page_size&q&entity_id
      daftar = orders (order.view) · shipments (order.view ATAU wms.view) · penalties (penalty.view) ·
               cases (finance_case.view)

Urutan periksa: izin daftar (403) → pelanggan ada (404) → `can_access_customer` (403 "Pelanggan ini di luar cakupan
Anda.") → daftar dikenal (404). PT: `entity_id` eksplisit wajib ∈ penugasan (`resolve_list_scope`/`scope_value`); tanpa
param = PT aktif (Semua PT = semua PT yang ditugaskan, baris berlabel PT). Bawaan 10 baris per halaman.
"""
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Query, Request

from core_utils import safe_doc
from db import db
from dependencies import require_any_permission, require_permission
from entity_scope import entity_ctx
from pagination import get_page_params
from services import party_card_lists as pcl
from services.customer_service import can_access_customer

router = APIRouter(prefix="/api")

LUAR_CAKUPAN = "Pelanggan ini di luar cakupan Anda."


@router.get("/customers/{customer_id}/card/{daftar}")
async def customer_card_list(customer_id: str, daftar: str, request: Request,
                             state: str = Query("all", pattern="^(all|open)$"),
                             entity_id: Optional[str] = None) -> Dict[str, Any]:
    izin = pcl.CUSTOMER_LISTS.get(daftar)
    actor = (await require_any_permission(request, list(izin)) if izin
             else await require_permission(request, "customer", "view"))
    customer = safe_doc(await db.customers.find_one({"id": customer_id}, {"_id": 0}))
    if not customer:
        raise HTTPException(status_code=404, detail="Pelanggan tidak ditemukan.")
    if not await can_access_customer(actor, customer):
        raise HTTPException(status_code=403, detail=LUAR_CAKUPAN)
    if not izin:
        raise HTTPException(status_code=404, detail="Daftar kartu tidak dikenal.")
    page, page_size, q, _sort = get_page_params(request, default_size=10)
    ctx = await entity_ctx(request)
    eid = entity_id if entity_id and entity_id != "all" else None
    if daftar in pcl.PEMBANGUN:
        return await pcl.PEMBANGUN[daftar](actor, customer, ctx, entity_id=eid, state=state, page=page,
                                           page_size=page_size, q=q)
    return await pcl.PEMBANGUN_PELANGGAN[daftar](customer, ctx, entity_id=eid, state=state, page=page,
                                                 page_size=page_size, q=q)
