"""G4-A (Kartu Bagian 1) — pintu baca daftar kartu pelanggan, berhalaman (`services/party_card_lists.py`).

  GET /api/customers/{id}/card/orders      order.view
  GET /api/customers/{id}/card/shipments   order.view ATAU wms.view
  GET /api/customers/{id}/card/penalties   penalty.view
  GET /api/customers/{id}/card/cases       finance_case.view
      ?state=all|open&page&page_size&q&entity_id

Satu rute per daftar dengan izin tertulis di handler (Z1) — peta endpoint → izin (`audit_sales_roles_ux.py
--ekspor-peta`) dan cermin U15 membaca pasangan yang sama dengan `party_card_lists.CUSTOMER_LISTS`.
Urutan periksa: izin daftar (403) → pelanggan ada (404) → `can_access_customer` (403 "Pelanggan ini di luar cakupan
Anda."). PT: `entity_id` eksplisit wajib ∈ penugasan; tanpa param = PT aktif (Semua PT = semua PT yang ditugaskan, baris
berlabel PT). Bawaan 10 baris per halaman; daftar lain di bawah `card/` = 404.
"""
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Query, Request

from core_utils import safe_doc
from db import db
from dependencies import require_any_permission, require_permission
from entity_scope import entity_ctx
from pagination import get_page_params
from services import party_card_lists as pcl
from services.customer_service import BACA_PT, can_access_customer

router = APIRouter(prefix="/api")

LUAR_CAKUPAN = "Pelanggan ini di luar cakupan Anda."
STATE = Query("all", pattern="^(all|open)$")


async def _jalankan(request: Request, actor: Dict[str, Any], customer_id: str, daftar: str, state: str,
                    entity_id: Optional[str]) -> Dict[str, Any]:
    customer = safe_doc(await db.customers.find_one({"id": customer_id}, {"_id": 0}))
    if not customer:
        raise HTTPException(status_code=404, detail="Pelanggan tidak ditemukan.")
    if not await can_access_customer(actor, customer, untuk=BACA_PT):   # PLG-T10 — daftar disaring PT penugasan
        raise HTTPException(status_code=403, detail=LUAR_CAKUPAN)
    page, page_size, q, _sort = get_page_params(request, default_size=10)
    ctx = await entity_ctx(request)
    eid = entity_id if entity_id and entity_id != "all" else None
    if daftar in pcl.PEMBANGUN:
        return await pcl.PEMBANGUN[daftar](actor, customer, ctx, entity_id=eid, state=state, page=page,
                                           page_size=page_size, q=q)
    return await pcl.PEMBANGUN_PELANGGAN[daftar](customer, ctx, entity_id=eid, state=state, page=page,
                                                 page_size=page_size, q=q)


@router.get("/customers/{customer_id}/card/orders")
async def card_orders(customer_id: str, request: Request, state: str = STATE,
                      entity_id: Optional[str] = None) -> Dict[str, Any]:
    actor = await require_permission(request, "order", "view")
    return await _jalankan(request, actor, customer_id, "orders", state, entity_id)


@router.get("/customers/{customer_id}/card/shipments")
async def card_shipments(customer_id: str, request: Request, state: str = STATE,
                         entity_id: Optional[str] = None) -> Dict[str, Any]:
    actor = await require_any_permission(request, [("order", "view"), ("wms", "view")])
    return await _jalankan(request, actor, customer_id, "shipments", state, entity_id)


@router.get("/customers/{customer_id}/card/penalties")
async def card_penalties(customer_id: str, request: Request, state: str = STATE,
                         entity_id: Optional[str] = None) -> Dict[str, Any]:
    actor = await require_permission(request, "penalty", "view")
    return await _jalankan(request, actor, customer_id, "penalties", state, entity_id)


@router.get("/customers/{customer_id}/card/cases")
async def card_cases(customer_id: str, request: Request, state: str = STATE,
                     entity_id: Optional[str] = None) -> Dict[str, Any]:
    actor = await require_permission(request, "finance_case", "view")
    return await _jalankan(request, actor, customer_id, "cases", state, entity_id)
