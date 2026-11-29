"""G2-F (MK-4 dimajukan) — stok WIP di mitra makloon: posisi per mitra × SPK × tahap, rantai lintas SPK, catatan progres.

Router sendiri (bukan `routers/makloon_orders.py`) supaya pemantauan tidak bercampur dengan pembuatan/validasi SPK.
Wewenang hanya dari izin: lihat = `makloon_order.view`; kolom nilai = `costing.view`; catat progres =
`makloon_order.update`. Entitas = entitas dokumen (`assert_entity_access`) / cakupan daftar (`resolve_list_scope`).
"""
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from db import db
from dependencies import audit, require_permission
from entity_scope import assert_entity_access, entity_ctx
from services import makloon_wip_service as wip
from services.makloon_order_service import makloon_order_detail

router = APIRouter(prefix="/api")


class ProgressIn(BaseModel):
    progress_pct: Optional[float] = Field(None, ge=0, le=100)
    qty_done: Optional[float] = Field(None, ge=0)
    promised_date: str = Field("", max_length=32)
    note: str = Field("", max_length=300)


@router.post("/makloon-wip/{mko_id}/steps/{seq}/progress")
async def record_progress(mko_id: str, seq: int, payload: ProgressIn, request: Request) -> Dict[str, Any]:
    """O10-2 — catat progres mitra (persen, jumlah selesai, janji kirim baru → perkiraan tiba) di langkah yang kainnya
    sedang di mitra. Tercatat di Riwayat SPK. Tanpa jurnal."""
    actor = await require_permission(request, "makloon_order", "update")
    ctx = await entity_ctx(request)
    doc = await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0, "entity_id": 1})
    if not doc:
        raise HTTPException(status_code=404, detail="Order makloon tidak ditemukan")
    assert_entity_access(doc, "makloon_orders", ctx)
    out = await wip.catat_progres(mko_id, seq, payload.model_dump(), actor)
    await audit(actor.get("name", ""), "makloon_progress_recorded", "makloon_order", mko_id,
                {"step_seq": seq, **{k: v for k, v in out["catatan"].items() if k not in ("by", "by_id", "at")}})
    return await makloon_order_detail(mko_id)
