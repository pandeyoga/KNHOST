"""G4-E (N5-1) — Tugas Saya: `/api/todo/tasks*` (manual) dan `/api/todo/templates*` (berulang, Tugas 6).

Pintu = izin `task.*` (bukan nama peran): lihat/selesaikan/komentar `task.view`; buat untuk diri sendiri `task.create`;
menugaskan orang lain `task.assign`; tugas orang lain `task.view_team` (dalam cakupan data peran).
"""
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from db import db
from dependencies import audit, has_permission, require_any_permission, require_permission
from entity_scope import entity_ctx, resolve_list_scope, resolve_requested_entity
from pagination import build_search, envelope, fetch_page, get_page_params, merge_query, parse_sort
from services import todo_service as svc

router = APIRouter(prefix="/api/todo")


class TugasIn(BaseModel):
    title: str = Field(..., max_length=400)
    note: str = ""
    due_date: str = ""
    priority: str = "normal"
    assignee_id: str = ""
    perlu_periksa: bool = False
    doc_ref: Optional[Dict[str, Any]] = None
    client_key: str = ""
    entity_id: str = ""


class TeksIn(BaseModel):
    text: str = ""


class TugaskanIn(BaseModel):
    assignee_id: str


class AlasanIn(BaseModel):
    alasan: str = ""


@router.post("/tasks")
async def buat_tugas(payload: TugasIn, request: Request) -> Dict[str, Any]:
    actor = await require_any_permission(request, [("task", "create"), ("task", "assign")])
    untuk_orang_lain = bool(payload.assignee_id) and payload.assignee_id != actor["id"]
    if untuk_orang_lain:
        await require_permission(request, "task", "assign")
    elif not await has_permission(actor, "task", "create"):
        raise HTTPException(status_code=403, detail="Anda tidak berwenang membuat tugas untuk diri sendiri (izin: Buat tugas untuk diri sendiri).")
    ent = resolve_requested_entity(await entity_ctx(request), payload.entity_id)
    t = await svc.buat(actor, payload.model_dump(), ent, boleh_menugaskan=await has_permission(actor, "task", "assign"))
    await audit(actor.get("name", ""), "create", "todo_task", t["id"],
                {"title": t["title"], "assignee_id": t["assignee_id"], "due_date": t["due_date"]}, scope_entity_id=ent)
    return svc.tampil(t, detail=True)


@router.get("/tasks")
async def daftar_tugas(request: Request, tampil: str = "saya", status: str = "", prioritas: str = "",
                       lewat: Optional[bool] = None, entity_id: Optional[str] = None) -> Dict[str, Any]:
    actor = await require_permission(request, "task", "view")
    if tampil not in svc.TAMPIL:
        raise HTTPException(status_code=422, detail="Parameter 'tampil' harus saya, dibuat, atau tim.")
    view_team = await has_permission(actor, "task", "view_team")
    ctx = await entity_ctx(request)
    q = resolve_list_scope("todo_tasks", {}, ctx, entity_id)
    tim_ids = await svc._cakupan_tim(actor) if tampil == "tim" and view_team else None
    q = merge_query(q, svc.klausa_tampil(actor, tampil, tim_ids=tim_ids, view_team=view_team))
    if status:
        daftar = [s for s in status.split(",") if s in svc.STATUS]
        q = merge_query(q, {"status": {"$in": daftar or ["__tanpa__"]}})
    if prioritas in svc.PRIORITAS:
        q = merge_query(q, {"priority": prioritas})
    if lewat is True:
        q = merge_query(q, {"status": {"$in": list(svc.AKTIF)}, "due_date": {"$ne": "", "$lt": svc.hari_ini()}})
    page, page_size, qs, sort_raw = get_page_params(request)
    if qs:
        q = merge_query(q, build_search(qs, ["title", "note", "assignee_name", "created_by_name", "doc_ref.number"]))
    field, arah = parse_sort(sort_raw, svc.SORT_BOLEH, default=("due_sort", 1))
    items, total = await fetch_page(db.todo_tasks, q, page, page_size, sort_field=field, sort_dir=arah)
    hari = svc.hari_ini()
    ringkas = {"terbuka": await db.todo_tasks.count_documents(merge_query(q, {"status": svc.STATUS_TERBUKA})) if not status else None}
    return {**envelope([svc.tampil(i, hari=hari) for i in items], total, page, page_size), "tampil": tampil,
            "sort": f"{'-' if arah < 0 else ''}{'due_date' if field == 'due_sort' else field}", "ringkas": ringkas}


async def _muat(request: Request, tugas_id: str):
    actor = await require_permission(request, "task", "view")
    view_team = await has_permission(actor, "task", "view_team")
    return actor, await svc.ambil(actor, tugas_id, view_team=view_team)


@router.get("/tasks/{tugas_id}")
async def rincian_tugas(tugas_id: str, request: Request) -> Dict[str, Any]:
    _, t = await _muat(request, tugas_id)
    return svc.tampil(t, detail=True)


@router.post("/tasks/{tugas_id}/selesai")
async def selesai_tugas(tugas_id: str, request: Request) -> Dict[str, Any]:
    actor, t = await _muat(request, tugas_id)
    t2 = await svc.selesai(actor, t)
    await audit(actor.get("name", ""), "complete", "todo_task", tugas_id, {"status": t2["status"]}, scope_entity_id=t["entity_id"])
    return svc.tampil(t2, detail=True)


@router.post("/tasks/{tugas_id}/setujui")
async def setujui_tugas(tugas_id: str, request: Request) -> Dict[str, Any]:
    actor, t = await _muat(request, tugas_id)
    t2 = await svc.setujui(actor, t)
    await audit(actor.get("name", ""), "approve", "todo_task", tugas_id, {"status": t2["status"]}, scope_entity_id=t["entity_id"])
    return svc.tampil(t2, detail=True)


@router.post("/tasks/{tugas_id}/kembalikan")
async def kembalikan_tugas(tugas_id: str, payload: AlasanIn, request: Request) -> Dict[str, Any]:
    actor, t = await _muat(request, tugas_id)
    t2 = await svc.kembalikan(actor, t, payload.alasan)
    await audit(actor.get("name", ""), "return", "todo_task", tugas_id, {"alasan": payload.alasan}, scope_entity_id=t["entity_id"])
    return svc.tampil(t2, detail=True)


@router.post("/tasks/{tugas_id}/buka-lagi")
async def buka_lagi_tugas(tugas_id: str, request: Request) -> Dict[str, Any]:
    actor, t = await _muat(request, tugas_id)
    t2 = await svc.buka_lagi(actor, t)
    await audit(actor.get("name", ""), "reopen", "todo_task", tugas_id, {"status": t2["status"]}, scope_entity_id=t["entity_id"])
    return svc.tampil(t2, detail=True)


@router.post("/tasks/{tugas_id}/batal")
async def batal_tugas(tugas_id: str, payload: AlasanIn, request: Request) -> Dict[str, Any]:
    actor, t = await _muat(request, tugas_id)
    t2 = await svc.batal(actor, t, payload.alasan)
    await audit(actor.get("name", ""), "cancel", "todo_task", tugas_id, {"alasan": payload.alasan}, scope_entity_id=t["entity_id"])
    return svc.tampil(t2, detail=True)


@router.post("/tasks/{tugas_id}/komentar")
async def komentar_tugas(tugas_id: str, payload: TeksIn, request: Request) -> Dict[str, Any]:
    actor, t = await _muat(request, tugas_id)
    return svc.tampil(await svc.komentar(actor, t, payload.text), detail=True)


@router.post("/tasks/{tugas_id}/tugaskan")
async def tugaskan_tugas(tugas_id: str, payload: TugaskanIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "task", "assign")
    t = await svc.ambil(actor, tugas_id, view_team=await has_permission(actor, "task", "view_team"))
    t2 = await svc.tugaskan_ulang(actor, t, payload.assignee_id)
    await audit(actor.get("name", ""), "assign", "todo_task", tugas_id,
                {"assignee_id": t2["assignee_id"], "sebelumnya": t["assignee_id"]}, scope_entity_id=t["entity_id"])
    return svc.tampil(t2, detail=True)
