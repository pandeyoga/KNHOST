"""F2 — Multi-bucket Stock router (WIP & Hold/Pending SO).

Papan bucket per produk; hanya membaca (PP-06: menahan per roll, mengerjakan lewat Perbaikan atau perintah kerja).
Akses: permission "inventory" (view). SCOPED owner_entity_id.
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Request, Query

from dependencies import require_permission
from entity_scope import entity_ctx, pt_disaring, resolve_list_scope
from services import stock_bucket_service as svc

router = APIRouter(prefix="/api")


@router.get("/stock/buckets")
async def stock_buckets(request: Request, product_id: Optional[str] = Query(None),
                        owner_entity_id: Optional[str] = Query(None)) -> List[Dict[str, Any]]:
    await require_permission(request, "inventory", "view")
    ctx = await entity_ctx(request)
    scope = resolve_list_scope("inventory_balances", {}, ctx, owner_entity_id)
    return await svc.bucket_board(scope, product_id=product_id)


@router.get("/stock/holds")
async def list_holds(request: Request, owner_entity_id: Optional[str] = Query(None)) -> List[Dict[str, Any]]:
    await require_permission(request, "inventory", "view")
    ctx = await entity_ctx(request)
    scope = resolve_list_scope("inventory_rolls", {}, ctx, owner_entity_id)
    return await svc.list_rolls_in_bucket(scope, "hold")


@router.get("/stock/wip")
async def list_wip(request: Request, owner_entity_id: Optional[str] = Query(None)) -> List[Dict[str, Any]]:
    await require_permission(request, "inventory", "view")
    ctx = await entity_ctx(request)
    scope = resolve_list_scope("inventory_rolls", {}, ctx, owner_entity_id)
    return await svc.list_rolls_in_bucket(scope, "wip")


@router.get("/stock/pending-so")
async def pending_so(request: Request, owner_entity_id: Optional[str] = Query(None)) -> List[Dict[str, Any]]:
    """F2b — Papan Pending SO: backorder aktif + pencocokan ke incoming PO (promise date)."""
    await require_permission(request, "inventory", "view")
    ctx = await entity_ctx(request)
    from entity_scope import resolve_work_scope
    scope = await resolve_work_scope("sales_orders", {}, ctx, owner_entity_id, cross_pt=ctx.view_all)
    return await svc.pending_so_board(scope)


@router.get("/stock/atp")
async def stock_atp(request: Request, product_id: str = Query(...),
                    owner_entity_id: Optional[str] = Query(None),
                    horizon_days: Optional[int] = Query(None, description="kosong = setelan stock.atp_horizon_days")
                    ) -> Dict[str, Any]:
    """F2b — Detail ATP future-aware satu produk: available + incoming(horizon) − pending."""
    await require_permission(request, "inventory", "view")
    ctx = await entity_ctx(request)
    scope = resolve_list_scope("inventory_balances", {}, ctx, owner_entity_id)
    owner = pt_disaring(ctx, owner_entity_id if owner_entity_id != "all" else None) or (None if ctx.lintas_pt_gudang else ctx.active_entity_id)
    return await svc.atp_detail(scope, product_id, owner_entity_id=owner, horizon_days=horizon_days)
