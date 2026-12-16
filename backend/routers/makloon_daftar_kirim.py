"""GRG — daftar kirim bahan makloon: saran roll utuh (Task 2); Task 3 menambah endpoint daftar kirim di router ini
(`docs/superpowers/specs/2026-12-16-greige-keluar-per-yard-design.md` §5, §7.4). Entitas dari dokumen SPK."""
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request

from db import db
from dependencies import require_permission
from entity_scope import assert_entity_access, entity_ctx

router = APIRouter(prefix="/api")


async def assert_akses_spk(mko_id: str, ctx) -> None:
    """Entitas SPK harus dalam cakupan pengguna (N1) — dipakai semua endpoint daftar kirim."""
    doc = await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0, "entity_id": 1})
    if not doc:
        raise HTTPException(status_code=404, detail="Order makloon tidak ditemukan")
    assert_entity_access(doc, "makloon_orders", ctx)


@router.get("/makloon-orders/{mko_id}/steps/{seq}/roll-suggestion")
async def roll_suggestion_ep(mko_id: str, seq: int, request: Request, warehouse_id: str = "") -> Dict[str, Any]:
    """Saran roll utuh yang jumlahnya paling dekat jumlah SPK (subset-sum). Aturan kelayakan = `pilah_roll`."""
    await require_permission(request, "makloon_order", "view")
    ctx = await entity_ctx(request)
    await assert_akses_spk(mko_id, ctx)
    if warehouse_id.strip():
        from services import warehouse_scope_service as whscope
        await whscope.assert_usable(warehouse_id.strip(), ctx.active_entity_id,
                                    action="mengeluarkan bahan dari sini", field_label="Gudang asal")
    from services import makloon_roll_saran as saran
    return await saran.saran_untuk_langkah(mko_id, seq, warehouse_id.strip())
