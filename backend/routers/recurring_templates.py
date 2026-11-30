"""G6-A (VB-3) — templat berulang: `/api/recurring-bills` (tagihan biaya) dan `/api/recurring-journals` (usulan jurnal).

Logika: `services/recurring_template_service.py` (draf lahir lewat job `recurring_drafts`). Wewenang hanya dari izin
(`02` §3): templat tagihan `expense_bill.view|create|update`, templat jurnal `accounting.view|create`. PT = PT aktif sesi
(N1; "Semua PT" ditolak untuk tulis), dokumen dijaga `guard_doc`.
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel

from dependencies import require_permission
from entity_scope import entity_ctx, guard_doc, resolve_list_scope
from services import recurring_template_service as rts

router = APIRouter(prefix="/api")


class TemplatIn(BaseModel):
    name: str = ""
    vendor_id: str = ""
    description: str = ""
    lines: List[Dict[str, Any]] = []
    tax_mode: str = "non_ppn"
    ppn_amount: float = 0.0
    nominal_mode: str = "tetap"
    hari_terbit: int = 0
    jatuh_tempo_hari: int = 0
    mulai: str = ""
    berakhir: str = ""


class AlasanIn(BaseModel):
    reason: str = ""


def _tulis_pt(request_ctx, kind: str) -> str:
    from services.cash_entity_service import assert_owned
    return assert_owned(getattr(request_ctx, "active_entity_id", "") or "",
                        what="Templat tagihan berulang" if kind == rts.TAGIHAN else "Templat jurnal berulang")


async def _templat(request: Request, kind: str, tid: str) -> Dict[str, Any]:
    t = await rts.ambil(tid)
    if t and t.get("kind") != kind:
        t = None
    await guard_doc(request, rts.COLL, t, not_found="Templat berulang tidak ditemukan.")
    return t


async def _daftar(request: Request, kind: str, status: Optional[str], entity_id: Optional[str], page: int,
                  page_size: int) -> Dict[str, Any]:
    scope = resolve_list_scope(rts.COLL, {}, await entity_ctx(request), entity_id)
    return await rts.daftar(kind, scope, (status or "").strip(), page, page_size)


async def _rincian(request: Request, kind: str, tid: str) -> Dict[str, Any]:
    t = await _templat(request, kind, tid)
    return {**rts.tampil(t), "draf": await rts.draf_templat(t)}


# ─── Tagihan berulang (Keuangan › Hutang › Tagihan Berulang) ──────────────────────────────────────────────────────
@router.get("/recurring-bills")
async def list_recurring_bills(request: Request, status: Optional[str] = Query(None),
                               entity_id: Optional[str] = Query(None), page: int = Query(1),
                               page_size: int = Query(20)) -> Dict[str, Any]:
    await require_permission(request, "expense_bill", "view")
    return await _daftar(request, rts.TAGIHAN, status, entity_id, page, page_size)


@router.post("/recurring-bills")
async def create_recurring_bill(payload: TemplatIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "expense_bill", "create")
    return await rts.buat(rts.TAGIHAN, payload.model_dump(), actor, _tulis_pt(await entity_ctx(request), rts.TAGIHAN))


@router.get("/recurring-bills/{tid}")
async def get_recurring_bill(tid: str, request: Request) -> Dict[str, Any]:
    await require_permission(request, "expense_bill", "view")
    return await _rincian(request, rts.TAGIHAN, tid)


@router.patch("/recurring-bills/{tid}")
async def update_recurring_bill(tid: str, payload: Dict[str, Any], request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "expense_bill", "update")
    return await rts.ubah(await _templat(request, rts.TAGIHAN, tid), payload, actor)


@router.post("/recurring-bills/{tid}/pause")
async def pause_recurring_bill(tid: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "expense_bill", "update")
    return await rts.jeda(await _templat(request, rts.TAGIHAN, tid), actor)


@router.post("/recurring-bills/{tid}/resume")
async def resume_recurring_bill(tid: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "expense_bill", "update")
    return await rts.lanjut(await _templat(request, rts.TAGIHAN, tid), actor)


@router.post("/recurring-bills/{tid}/end")
async def end_recurring_bill(tid: str, payload: AlasanIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "expense_bill", "update")
    return await rts.akhiri(await _templat(request, rts.TAGIHAN, tid), actor, payload.reason)


# ─── Jurnal berulang (Akuntansi › Buku Besar › Jurnal Berulang) — izin jurnal manual `accounting.view|create` ──────
@router.get("/recurring-journals")
async def list_recurring_journals(request: Request, status: Optional[str] = Query(None),
                                  entity_id: Optional[str] = Query(None), page: int = Query(1),
                                  page_size: int = Query(20)) -> Dict[str, Any]:
    await require_permission(request, "accounting", "view")
    return await _daftar(request, rts.JURNAL, status, entity_id, page, page_size)


@router.post("/recurring-journals")
async def create_recurring_journal(payload: TemplatIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "accounting", "create")
    return await rts.buat(rts.JURNAL, payload.model_dump(), actor, _tulis_pt(await entity_ctx(request), rts.JURNAL))


@router.get("/recurring-journals/{tid}")
async def get_recurring_journal(tid: str, request: Request) -> Dict[str, Any]:
    await require_permission(request, "accounting", "view")
    return await _rincian(request, rts.JURNAL, tid)


@router.patch("/recurring-journals/{tid}")
async def update_recurring_journal(tid: str, payload: Dict[str, Any], request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "accounting", "create")
    return await rts.ubah(await _templat(request, rts.JURNAL, tid), payload, actor)


@router.post("/recurring-journals/{tid}/pause")
async def pause_recurring_journal(tid: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "accounting", "create")
    return await rts.jeda(await _templat(request, rts.JURNAL, tid), actor)


@router.post("/recurring-journals/{tid}/resume")
async def resume_recurring_journal(tid: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "accounting", "create")
    return await rts.lanjut(await _templat(request, rts.JURNAL, tid), actor)


@router.post("/recurring-journals/{tid}/end")
async def end_recurring_journal(tid: str, payload: AlasanIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "accounting", "create")
    return await rts.akhiri(await _templat(request, rts.JURNAL, tid), actor, payload.reason)
