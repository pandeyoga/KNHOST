"""G4-A (Kartu Bagian 1) — pintu baca daftar kartu pemasok, berhalaman (`services/supplier_card_lists.py`).

  GET /api/suppliers/{id}/card/{daftar}?state=all|open&page&page_size&q
      daftar = tagihan · pembayaran (vendor_bill.view) · kontrabon (contra_bon.view) · po (purchase_order.view) ·
               retur (purchase_return.view) · biaya_masuk (landed_cost.view) ·
               penerimaan (goods_receipt.view ATAU purchase_order.view; pagar lokasi daftar GRN)

Urutan periksa: izin daftar (403) → pemasok ada (404) → `assert_entity_access` pemasok (403) → daftar dikenal (404).
PT = PT sesi (`resolve_scope_ids`; Semua PT = semua PT yang ditugaskan). Bawaan 10 baris per halaman.
"""
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Query, Request

from db import db
from dependencies import require_any_permission, require_permission
from entity_scope import assert_entity_access, entity_ctx, resolve_scope_ids
from pagination import get_page_params
from services import supplier_card_lists as scl

router = APIRouter(prefix="/api")


@router.get("/suppliers/{supplier_id}/card/{daftar}")
async def supplier_card_list(supplier_id: str, daftar: str, request: Request,
                             state: str = Query("all", pattern="^(all|open)$")) -> Dict[str, Any]:
    izin = scl.SUPPLIER_LISTS.get(daftar)
    actor = (await require_any_permission(request, list(izin)) if izin
             else await require_permission(request, "supplier", "view"))
    sup = await db.suppliers.find_one({"id": supplier_id}, {"_id": 0, "id": 1, "entity_id": 1})
    if not sup:
        raise HTTPException(status_code=404, detail="Pemasok tidak ditemukan.")
    ctx = await entity_ctx(request)
    assert_entity_access(sup, "suppliers", ctx)
    if not izin:
        raise HTTPException(status_code=404, detail="Daftar kartu tidak dikenal.")
    page, page_size, q, _sort = get_page_params(request, default_size=10)
    if daftar in scl.TANPA_SARINGAN:
        state = "all"
    return await scl.PEMBANGUN[daftar](supplier_id, resolve_scope_ids(ctx, None), actor, ctx, state=state, page=page,
                                       page_size=page_size, q=q)
