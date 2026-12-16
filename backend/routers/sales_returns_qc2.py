"""RQC — retur QC dua tahap: pemeriksaan awal di HP sales (spec `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md`
§5.5(1), §10.1, §12).

    GET  /api/sales-returns-precheck/meta     sales_return.create  → {aktif, foto_min, alasan: [{value, label}]}
    GET  /api/sales-returns-precheck/lookup   sales_return.create + akses toko + PT pesanan → roll yang bisa diklaim
    POST /api/sales-returns-precheck          sales_return.create + akses toko + PT & status pesanan → retur qc2 (draf)
                                              per pesanan

Awalan koleksi `/api/sales-returns-…` (P15): ikut `IDEMPOTENT_PREFIXES` dan tidak tertangkap rute `/sales-returns/{id}`.
Foto per roll lewat `POST /sales-returns/{id}/attachments` (`roll_id`), ajukan lewat `POST /sales-returns/{id}/submit`
(gerbang `return_qc2_flow.gerbang_ajukan`). Logika di `services/return_qc2_precheck.py`.
"""
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from dependencies import audit, require_permission
from entity_scope import entity_ctx
from services import return_qc2_flow as qflow
from services import return_qc2_precheck as precheck

router = APIRouter(prefix="/api")


class PrecheckRollIn(BaseModel):
    roll_id: str = Field(..., min_length=1)
    scan_method: Literal["qr", "ketik", "pilih"]
    hangtag_ok: bool
    label_ok: bool
    cut: bool
    est_length: Optional[float] = None
    reason: str = Field("", max_length=300)
    note: str = Field("", max_length=300)


class PrecheckIn(BaseModel):
    customer_id: str = Field(..., min_length=1)
    place: Literal["toko", "gudang"]
    warehouse_id: str = ""
    complaint_code: str
    notes: str = Field("", max_length=1000)
    rolls: List[PrecheckRollIn] = Field(..., min_length=1, max_length=200)


@router.get("/sales-returns-precheck/meta")
async def precheck_meta(request: Request) -> Dict[str, Any]:
    """Sakelar alur PT aktif, foto minimal per roll, dan alasan keluhan yang berlaku (master)."""
    await require_permission(request, "sales_return", "create")
    ctx = await entity_ctx(request)
    eid = ctx.active_entity_id or ""
    from services import master_registry as mr
    return {"aktif": bool(await qflow.flow_for_new(eid)), "foto_min": await precheck.foto_minimal(eid),
            "alasan": [{"value": a["value"], "label": a["label"]} for a in await mr.complaint_reason_options(eid)]}


@router.get("/sales-returns-precheck/lookup")
async def precheck_lookup(request: Request, code: str = Query(..., min_length=1),
                          customer_id: str = Query(..., min_length=1)) -> Dict[str, Any]:
    user = await require_permission(request, "sales_return", "create")
    return await precheck.lookup_roll(code, customer_id, user, await entity_ctx(request))


@router.post("/sales-returns-precheck")
async def precheck_create(payload: PrecheckIn, request: Request) -> Dict[str, Any]:
    user = await require_permission(request, "sales_return", "create")
    ctx = await entity_ctx(request)   # PT penugasan pelaku — pagar pesanan sama dengan POST /sales-returns
    try:
        rows = await precheck.create_from_precheck(payload.model_dump(), user, ctx=ctx)
    except ValueError as e:   # batas klaim per roll / kunci pesanan / alasan keluhan (pesan lama apa adanya)
        raise HTTPException(status_code=400, detail=str(e))
    for x in rows:
        await audit(user.get("name", ""), "sales_return_created", "sales_return", x["id"],
                    {"number": x["number"], "precheck": True, "rolls": x["roll_nos"]})
    return {"returns": rows}
