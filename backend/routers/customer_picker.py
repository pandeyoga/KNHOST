"""PLB-T2 — pemilih toko untuk pesanan: `GET /api/customer-picker?q=&entity_id=&page=&page_size=`.

Izin `customer.view`. Sengaja TIDAK memakai `scope_query` pelanggan: sales boleh melihat toko lain sebagai baris
terkunci (spec §6.4); rincian toko hanya dibawa baris yang boleh dipilih (lihat `services/customer_picker`)."""
from typing import Optional

from fastapi import APIRouter, Request

from dependencies import require_permission
from entity_scope import entity_ctx, resolve_scope_ids
from pagination import get_page_params
from services import customer_picker

router = APIRouter(prefix="/api", tags=["customer-picker"])


@router.get("/customer-picker")
async def pilih_toko(request: Request, entity_id: Optional[str] = None, id: str = ""):
    """`?id=` = satu toko yang sudah dipilih di layar sebelumnya (baris & aturan kunci sama dengan hasil pencarian)."""
    await require_permission(request, "customer", "view")
    ctx = await entity_ctx(request)
    page, page_size, q, _ = get_page_params(request, default_size=30)
    if (entity_id or "").strip():
        pt = resolve_scope_ids(ctx, entity_id.strip())
    elif ctx.active_entity_id in ctx.allowed_entity_ids:
        pt = [ctx.active_entity_id]
    else:
        pt = resolve_scope_ids(ctx, None)
    return await customer_picker.cari_toko(ctx.user, pt, q=q, page=page, page_size=page_size, toko_id=id.strip())
