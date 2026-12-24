"""G4-E (N2-b) — layar "Penjualan Saya": `/api/penjualan-saya/{ringkasan,pesanan,retur,retur-belum-kembali,outstanding}`.

Pintu = izin yang sudah ada (`order.view`; retur: + `sales_return.view`). Pagar = kepemilikan pelaku (`sales_ownership`,
`penanggung_tagih`) — bukan nama peran. Isi uang dilewatkan redaktor nominal (`nominal_registry.JALUR`).
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request

from db import db
from core_utils import safe_doc
from dependencies import require_permission, has_permission
from entity_scope import entity_ctx, resolve_list_scope, resolve_scope_ids
from pagination import (build_search, envelope, fetch_page, get_page_params, merge_query, parse_sort)
from services import penjualan_saya_service as svc
from services import sales_ownership

router = APIRouter(prefix="/api/penjualan-saya")


async def _pintu(request: Request, *tambahan) -> Dict[str, Any]:
    actor = await require_permission(request, "order", "view")
    for res, act in tambahan:
        await require_permission(request, res, act)
    return actor


async def _scope(request: Request, entity_id: Optional[str]) -> Dict[str, Any]:
    return resolve_list_scope("sales_orders", {}, await entity_ctx(request), entity_id)


@router.get("/ringkasan")
async def ringkasan(request: Request, entity_id: Optional[str] = None) -> Dict[str, Any]:
    actor = await _pintu(request)
    scope = await _scope(request, entity_id)
    out = {"kelompok": await svc.ringkasan_status(actor, scope), "urutan": list(svc.KELOMPOK_URUT)}
    ids = resolve_scope_ids(await entity_ctx(request), entity_id)
    rows = await svc.baris_outstanding(actor, ids)
    pel = svc.per_pelanggan(rows)
    out["outstanding"] = {"so": len(rows), "pelanggan": len(pel),
                          "total": round(sum(r["outstanding"] for r in rows), 2),
                          "terlambat": sum(1 for r in rows if r["overdue"])}
    if await has_permission(actor, "sales_return", "view"):
        out["retur"] = {"count": await db.sales_returns.count_documents(await _retur_query(request, actor, entity_id, ""))}
    return out


@router.get("/pesanan")
async def pesanan(request: Request, kelompok: str = "semua", entity_id: Optional[str] = None) -> Dict[str, Any]:
    actor = await _pintu(request)
    if kelompok not in svc.KELOMPOK_STATUS:
        raise HTTPException(status_code=422, detail=f"Kelompok '{kelompok}' tidak dikenal.")
    query = svc.klausa_pesanan(actor, await _scope(request, entity_id), kelompok)
    page, page_size, qs, sort_raw = get_page_params(request)
    if qs:
        query = merge_query(query, build_search(qs, list(svc.PESANAN_CARI)))
    boleh = svc.PESANAN_SORT if await svc.sort_nominal_boleh(actor) else tuple(
        f for f in svc.PESANAN_SORT if f not in svc.PESANAN_SORT_NOMINAL)
    field, arah = parse_sort(sort_raw, boleh)
    items, total = await fetch_page(db.sales_orders, query, page, page_size, sort_field=field, sort_dir=arah)
    return {**envelope([svc.baris_pesanan(safe_doc(o)) for o in items], total, page, page_size),
            "kelompok": kelompok, "sort": f"{'-' if arah < 0 else ''}{field}"}


async def _retur_query(request: Request, actor: Dict[str, Any], entity_id: Optional[str], status: str) -> Dict[str, Any]:
    ctx = await entity_ctx(request)
    q: Dict[str, Any] = {}
    if status:
        q["status"] = {"$in": [s for s in status.split(",") if s]}
    q = resolve_list_scope("sales_returns", q, ctx, entity_id)
    return merge_query(q, await sales_ownership.return_clause(actor, mine=True))


@router.get("/retur")
async def retur(request: Request, status: str = "", entity_id: Optional[str] = None) -> Dict[str, Any]:
    actor = await _pintu(request, ("sales_return", "view"))
    query = await _retur_query(request, actor, entity_id, status)
    page, page_size, qs, sort_raw = get_page_params(request)
    if qs:
        query = merge_query(query, build_search(qs, ["number", "customer_name", "order_number"]))
    field, arah = parse_sort(sort_raw, svc.RETUR_SORT)
    items, total = await fetch_page(db.sales_returns, query, page, page_size, sort_field=field, sort_dir=arah)
    rows = [{"id": r.get("id"), "number": r.get("number"), "order_id": r.get("order_id"),
             "order_number": r.get("order_number"), "customer_name": r.get("customer_name", ""),
             "status": r.get("status"), "return_type": r.get("return_type"),
             "flow": r.get("flow") or "", "goods_stage": r.get("goods_stage") or "",   # G6-C — uang selesai ≠ barang kembali
             "created_at": r.get("created_at"), "updated_at": r.get("updated_at")} for r in map(safe_doc, items)]
    return {**envelope(rows, total, page, page_size), "sort": f"{'-' if arah < 0 else ''}{field}"}


@router.get("/retur-belum-kembali")
async def retur_belum_kembali(request: Request, entity_id: Optional[str] = None) -> Dict[str, Any]:
    """G6-C — beranda HP sales: barang retur pelanggannya yang belum tiba di gudang (baris = antrean Meja Saya)."""
    from services.return_qc2_desk import not_back_rows
    actor = await _pintu(request, ("sales_return", "view"))
    return {"items": await not_back_rows(await _retur_query(request, actor, entity_id, ""))}


@router.get("/outstanding")
async def outstanding(request: Request, by: str = "so", entity_id: Optional[str] = None) -> Dict[str, Any]:
    actor = await _pintu(request)
    if by not in ("so", "pelanggan"):
        raise HTTPException(status_code=422, detail="Parameter 'by' harus 'so' atau 'pelanggan'.")
    ids = resolve_scope_ids(await entity_ctx(request), entity_id)
    rows = await svc.baris_outstanding(actor, ids)
    page, page_size, qs, sort_raw = get_page_params(request)
    ringkas = {"total": round(sum(r["outstanding"] for r in rows), 2), "so": len(rows),
               "terlambat": sum(1 for r in rows if r["overdue"])}
    if by == "pelanggan":
        rows = svc.per_pelanggan(rows)
        daftar_sort, bawaan, cari = svc.OUTSTANDING_SORT_PEL, ("max_days_late", -1), ("customer_name",)
    else:
        daftar_sort, bawaan, cari = svc.OUTSTANDING_SORT_SO, ("days_late", -1), ("customer_name", "order_number")
    if not await svc.sort_nominal_boleh(actor):
        daftar_sort = tuple(f for f in daftar_sort if f not in svc.OUTSTANDING_SORT_NOMINAL)
    rows = svc._cari(rows, qs, cari)
    field, arah = parse_sort(sort_raw, daftar_sort, default=bawaan)
    rows = svc._sortir(rows, field, arah)
    total = len(rows)
    return {**envelope(svc._halaman(rows, page, page_size), total, page, page_size), "by": by, "ringkas": ringkas,
            "sort": f"{'-' if arah < 0 else ''}{field}"}
