"""G4-A (Kartu Bagian 1) — pintu baca daftar kartu pemasok, berhalaman (`services/supplier_card_lists.py`).

  GET /api/suppliers/{id}/card/tagihan       vendor_bill.view ATAU expense_bill.view (G4-C: baris per jenis hutang)
  GET /api/suppliers/{id}/card/pembayaran    vendor_bill.view ATAU expense_bill.view (riwayat, tanpa saringan Terbuka)
  GET /api/suppliers/{id}/card/kontrabon     contra_bon.view
  GET /api/suppliers/{id}/card/po            purchase_order.view
  GET /api/suppliers/{id}/card/retur         purchase_return.view
  GET /api/suppliers/{id}/card/biaya_masuk   landed_cost.view          (riwayat, tanpa saringan Terbuka)
  GET /api/suppliers/{id}/card/penerimaan    goods_receipt.view ATAU purchase_order.view (pagar lokasi daftar GRN)
      ?state=all|open&page&page_size&q

Satu rute per daftar dengan izin tertulis di handler (Z1) — peta endpoint → izin dan cermin U15 membaca pasangan yang
sama dengan `supplier_card_lists.SUPPLIER_LISTS`. Urutan periksa: izin daftar (403) → pemasok ada (404) →
`assert_entity_access` pemasok (403). PT = PT sesi (`resolve_scope_ids`; Semua PT = semua PT yang ditugaskan).
Bawaan 10 baris per halaman; daftar lain di bawah `card/` = 404.

G4-C (VB-1, M25) — kartu pemasok NON-PRODUK tanpa `vendor_biaya.view` = 404 (sama dengan `/suppliers/{id}/360`);
tagihan, pembayaran, dan kontrabon disaring per jenis hutang yang terlihat pelaku (`services/supplier_card_lists.py`).
"""
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Query, Request

from db import db
from dependencies import require_any_permission, require_permission
from entity_scope import assert_entity_access, entity_ctx, resolve_scope_ids
from pagination import get_page_params
from services import supplier_card_lists as scl

router = APIRouter(prefix="/api")
STATE = Query("all", pattern="^(all|open)$")


async def _jalankan(request: Request, actor: Dict[str, Any], supplier_id: str, daftar: str,
                    state: str) -> Dict[str, Any]:
    sup = await db.suppliers.find_one({"id": supplier_id}, {"_id": 0, "id": 1, "entity_id": 1, "vendor_kind": 1})
    if not sup:
        raise HTTPException(status_code=404, detail="Pemasok tidak ditemukan.")
    from routers.suppliers import _tolak_non_produk_tanpa_izin
    await _tolak_non_produk_tanpa_izin(actor, sup)   # G4-C (VB-1)
    ctx = await entity_ctx(request)
    assert_entity_access(sup, "suppliers", ctx)
    page, page_size, q, _sort = get_page_params(request, default_size=10)
    if daftar in scl.TANPA_SARINGAN:
        state = "all"
    return await scl.PEMBANGUN[daftar](supplier_id, resolve_scope_ids(ctx, None), actor, ctx, state=state, page=page,
                                       page_size=page_size, q=q)


@router.get("/suppliers/{supplier_id}/card/tagihan")
async def card_tagihan(supplier_id: str, request: Request, state: str = STATE) -> Dict[str, Any]:
    actor = await require_any_permission(request, [("vendor_bill", "view"), ("expense_bill", "view")])
    return await _jalankan(request, actor, supplier_id, "tagihan", state)


@router.get("/suppliers/{supplier_id}/card/pembayaran")
async def card_pembayaran(supplier_id: str, request: Request, state: str = STATE) -> Dict[str, Any]:
    actor = await require_any_permission(request, [("vendor_bill", "view"), ("expense_bill", "view")])
    return await _jalankan(request, actor, supplier_id, "pembayaran", state)


@router.get("/suppliers/{supplier_id}/card/kontrabon")
async def card_kontrabon(supplier_id: str, request: Request, state: str = STATE) -> Dict[str, Any]:
    actor = await require_permission(request, "contra_bon", "view")
    return await _jalankan(request, actor, supplier_id, "kontrabon", state)


@router.get("/suppliers/{supplier_id}/card/po")
async def card_po(supplier_id: str, request: Request, state: str = STATE) -> Dict[str, Any]:
    actor = await require_permission(request, "purchase_order", "view")
    return await _jalankan(request, actor, supplier_id, "po", state)


@router.get("/suppliers/{supplier_id}/card/retur")
async def card_retur(supplier_id: str, request: Request, state: str = STATE) -> Dict[str, Any]:
    actor = await require_permission(request, "purchase_return", "view")
    return await _jalankan(request, actor, supplier_id, "retur", state)


@router.get("/suppliers/{supplier_id}/card/biaya_masuk")
async def card_biaya_masuk(supplier_id: str, request: Request, state: str = STATE) -> Dict[str, Any]:
    actor = await require_permission(request, "landed_cost", "view")
    return await _jalankan(request, actor, supplier_id, "biaya_masuk", state)


@router.get("/suppliers/{supplier_id}/card/penerimaan")
async def card_penerimaan(supplier_id: str, request: Request, state: str = STATE) -> Dict[str, Any]:
    actor = await require_any_permission(request, [("goods_receipt", "view"), ("purchase_order", "view")])
    return await _jalankan(request, actor, supplier_id, "penerimaan", state)
