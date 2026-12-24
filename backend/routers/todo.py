"""G4-E (N5-1) — Tugas Saya: `/api/todo/tasks*` (manual) dan `/api/todo/templates*` (berulang, Tugas 6).

Pintu = izin `task.*` (bukan nama peran): lihat/selesaikan/komentar `task.view`; buat untuk diri sendiri `task.create`;
menugaskan orang lain `task.assign`; tugas orang lain `task.view_team` (dalam cakupan data peran). Rincian & semua aksi atas
satu tugas memeriksa cakupan PT sesi seketat daftarnya (`todo_service.ambil`, 404 di luar cakupan).
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from db import db
from dependencies import audit, has_permission, require_any_permission, require_permission
from entity_scope import assert_entity_access, entity_ctx, resolve_list_scope, resolve_requested_entity
from pagination import build_search, envelope, fetch_page, get_page_params, merge_query, parse_sort
from services import todo_berulang_service as ber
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
    daftar_periksa: List[Any] = []


class TugasUbah(BaseModel):
    title: Optional[str] = Field(None, max_length=400)
    note: Optional[str] = None
    due_date: Optional[str] = None
    priority: Optional[str] = None
    daftar_periksa: Optional[List[Any]] = None


class CentangIn(BaseModel):
    selesai: bool = True


class TeksIn(BaseModel):
    text: str = ""


class TugaskanIn(BaseModel):
    assignee_id: str


class AlasanIn(BaseModel):
    alasan: str = ""


@router.get("/people")
async def orang_penugasan(request: Request, q: str = "", tugas_id: str = "") -> Dict[str, Any]:
    """Pilihan penerima tugas untuk pemegang `task.assign`: akun yang lolos aturan penerima yang SAMA dengan buat/tugaskan
    (`todo_service.alasan_bukan_penerima`: aktif, ditugaskan di PT aktif, memegang `task.view` — tinjauan akhir G4 Tugas
    I-3/M-10) — hanya id & nama. `tugas_id` = meneruskan tugas itu: hanya yang boleh mengerjakannya (`alasan_bukan_pelaksana`)."""
    actor = await require_permission(request, "task", "assign")
    t = (await _muat(request, tugas_id))[1] if tugas_id else None
    dokumen = await svc.tautan(t) if t else []
    ent = (await entity_ctx(request)).active_entity_id
    cari = q.strip().lower()
    out = []
    async for u in db.users.find({"status": "active", "id": {"$ne": actor["id"]}}, {"_id": 0, "password_hash": 0}):
        if cari and cari not in str(u.get("name") or "").lower():
            continue
        if await (svc.alasan_bukan_pelaksana(u, t, dokumen) if t else svc.alasan_bukan_penerima(u, ent)):
            continue
        out.append({"id": u["id"], "name": u.get("name") or ""})
    out.sort(key=lambda x: x["name"].lower())
    return {"items": out[:200]}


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
    return await _rinci(actor, t)


@router.get("/tasks")
async def daftar_tugas(request: Request, tampil: str = "saya", status: str = "", prioritas: str = "",
                       lewat: Optional[bool] = None, entity_id: Optional[str] = None) -> Dict[str, Any]:
    actor = await require_permission(request, "task", "view")
    if tampil not in svc.TAMPIL:
        raise HTTPException(status_code=422, detail="Parameter 'tampil' harus saya, dibuat, tim, atau selesai.")
    view_team = await has_permission(actor, "task", "view_team")
    ctx = await entity_ctx(request)
    q = await svc.saring_pt(actor, resolve_list_scope("todo_tasks", {}, ctx, entity_id))
    tim_ids = await svc._cakupan_tim(actor) if tampil == "tim" and view_team else None
    tugas_tim = (await svc.tugas_tim_giliran(actor) if tampil == "saya" else await svc.klausa_tugas_tim(actor) if tampil == "tim" else None)
    q = merge_query(q, svc.klausa_tampil(actor, tampil, tim_ids=tim_ids, view_team=view_team, tugas_tim=tugas_tim))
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
    field, arah = parse_sort(sort_raw, svc.SORT_BOLEH, default=("updated_at", -1) if tampil == "selesai" else ("due_sort", 1))
    items, total = await fetch_page(db.todo_tasks, q, page, page_size, sort_field=field, sort_dir=arah)
    hari = svc.hari_ini()
    ringkas = {"terbuka": await db.todo_tasks.count_documents(merge_query(q, {"status": svc.STATUS_TERBUKA})) if not status else None}
    items = await svc.tandai_penerima(items)
    return {**envelope([svc.tampil(i, hari=hari) for i in items], total, page, page_size), "tampil": tampil,
            "sort": f"{'-' if arah < 0 else ''}{'due_date' if field == 'due_sort' else field}", "ringkas": ringkas}


async def _rinci(actor: Dict[str, Any], t: Dict[str, Any]) -> Dict[str, Any]:
    """Satu tugas untuk layar rincian. `boleh_ambil` = tugas tim yang belum diambil dan boleh ia kerjakan."""
    (t,) = await svc.tandai_penerima([t])
    return {**svc.tampil(t, detail=True), "boleh_ambil": t["status"] == svc.STATUS_TERBUKA and await svc._tim_saya(actor, t)}


async def _muat(request: Request, tugas_id: str):
    actor = await require_permission(request, "task", "view")
    view_team = await has_permission(actor, "task", "view_team")
    ctx = await entity_ctx(request)
    return actor, await svc.ambil(actor, tugas_id, view_team=view_team, ctx=ctx)   # pagar PT & pemilik di `svc.ambil`


@router.get("/tasks/{tugas_id}")
async def rincian_tugas(tugas_id: str, request: Request) -> Dict[str, Any]:
    actor, t = await _muat(request, tugas_id)
    return await _rinci(actor, t)


@router.post("/tasks/{tugas_id}/selesai")
async def selesai_tugas(tugas_id: str, request: Request) -> Dict[str, Any]:
    actor, t = await _muat(request, tugas_id)
    t2 = await svc.selesai(actor, t)
    await audit(actor.get("name", ""), "complete", "todo_task", tugas_id, {"status": t2["status"]}, scope_entity_id=t["entity_id"])
    return await _rinci(actor, t2)


@router.post("/tasks/{tugas_id}/setujui")
async def setujui_tugas(tugas_id: str, request: Request) -> Dict[str, Any]:
    actor, t = await _muat(request, tugas_id)
    t2 = await svc.setujui(actor, t)
    await audit(actor.get("name", ""), "approve", "todo_task", tugas_id, {"status": t2["status"]}, scope_entity_id=t["entity_id"])
    return await _rinci(actor, t2)


@router.post("/tasks/{tugas_id}/kembalikan")
async def kembalikan_tugas(tugas_id: str, payload: AlasanIn, request: Request) -> Dict[str, Any]:
    actor, t = await _muat(request, tugas_id)
    t2 = await svc.kembalikan(actor, t, payload.alasan)
    await audit(actor.get("name", ""), "return", "todo_task", tugas_id, {"alasan": payload.alasan}, scope_entity_id=t["entity_id"])
    return await _rinci(actor, t2)


@router.post("/tasks/{tugas_id}/buka-lagi")
async def buka_lagi_tugas(tugas_id: str, request: Request) -> Dict[str, Any]:
    actor, t = await _muat(request, tugas_id)
    t2 = await svc.buka_lagi(actor, t)
    await audit(actor.get("name", ""), "reopen", "todo_task", tugas_id, {"status": t2["status"]}, scope_entity_id=t["entity_id"])
    return await _rinci(actor, t2)


@router.post("/tasks/{tugas_id}/batal")
async def batal_tugas(tugas_id: str, payload: AlasanIn, request: Request) -> Dict[str, Any]:
    actor, t = await _muat(request, tugas_id)
    t2 = await svc.batal(actor, t, payload.alasan)
    await audit(actor.get("name", ""), "cancel", "todo_task", tugas_id, {"alasan": payload.alasan}, scope_entity_id=t["entity_id"])
    return await _rinci(actor, t2)


@router.post("/tasks/{tugas_id}/komentar")
async def komentar_tugas(tugas_id: str, payload: TeksIn, request: Request) -> Dict[str, Any]:
    actor, t = await _muat(request, tugas_id)
    return await _rinci(actor, await svc.komentar(actor, t, payload.text))


# ── G8-B: jawaban penerima, tugas tim, daftar periksa, ubah isi ───────────────────────────────────────────────────
@router.post("/tasks/{tugas_id}/terima")
async def terima_tugas(tugas_id: str, request: Request) -> Dict[str, Any]:
    actor, t = await _muat(request, tugas_id)
    return await _rinci(actor, await svc.terima(actor, t))


@router.post("/tasks/{tugas_id}/tolak")
async def tolak_tugas(tugas_id: str, payload: AlasanIn, request: Request) -> Dict[str, Any]:
    actor, t = await _muat(request, tugas_id)
    t2 = await svc.tolak(actor, t, payload.alasan)
    await audit(actor.get("name", ""), "decline", "todo_task", tugas_id, {"alasan": payload.alasan}, scope_entity_id=t["entity_id"])
    return await _rinci(actor, t2)


@router.post("/tasks/{tugas_id}/ambil")
async def ambil_tugas(tugas_id: str, request: Request) -> Dict[str, Any]:
    actor, t = await _muat(request, tugas_id)
    t2 = await svc.ambil_tugas_tim(actor, t)
    await audit(actor.get("name", ""), "claim", "todo_task", tugas_id, {"assignee_id": actor["id"]}, scope_entity_id=t["entity_id"])
    return await _rinci(actor, t2)


@router.post("/tasks/{tugas_id}/lepas")
async def lepas_tugas(tugas_id: str, request: Request) -> Dict[str, Any]:
    actor, t = await _muat(request, tugas_id)
    t2 = await svc.lepas_tugas_tim(actor, t)
    await audit(actor.get("name", ""), "release", "todo_task", tugas_id, {"assignee_id": ""}, scope_entity_id=t["entity_id"])
    return await _rinci(actor, t2)


@router.post("/tasks/{tugas_id}/periksa/{butir_id}")
async def centang_butir(tugas_id: str, butir_id: str, payload: CentangIn, request: Request) -> Dict[str, Any]:
    actor, t = await _muat(request, tugas_id)
    return await _rinci(actor, await svc.centang(actor, t, butir_id, payload.selesai))


@router.patch("/tasks/{tugas_id}")
async def ubah_tugas(tugas_id: str, payload: TugasUbah, request: Request) -> Dict[str, Any]:
    actor, t = await _muat(request, tugas_id)
    isi = payload.model_dump(exclude_unset=True)
    t2 = await svc.ubah(actor, t, isi)
    await audit(actor.get("name", ""), "update", "todo_task", tugas_id, isi, scope_entity_id=t["entity_id"])
    return await _rinci(actor, t2)


# ── Templat tugas berulang (`task.template_manage`) ───────────────────────────────────────────────────────────────
class TemplatIn(BaseModel):
    title: str = Field(..., max_length=400)
    note: str = ""
    priority: str = "normal"
    jadwal: Dict[str, Any]
    target: Dict[str, Any]
    tenggat_hari: int = Field(0, ge=0, le=90)
    perlu_periksa: bool = False
    entity_id: str = ""


class TemplatUbah(BaseModel):
    title: Optional[str] = None
    note: Optional[str] = None
    priority: Optional[str] = None
    jadwal: Optional[Dict[str, Any]] = None
    target: Optional[Dict[str, Any]] = None
    tenggat_hari: Optional[int] = Field(None, ge=0, le=90)
    perlu_periksa: Optional[bool] = None
    active: Optional[bool] = None


@router.get("/templates")
async def daftar_templat(request: Request, entity_id: Optional[str] = None) -> Dict[str, Any]:
    await require_permission(request, "task", "template_manage")
    q = resolve_list_scope("todo_templates", {}, await entity_ctx(request), entity_id)
    page, page_size, qs, sort_raw = get_page_params(request)
    if qs:
        q = merge_query(q, build_search(qs, ["title", "note"]))
    field, arah = parse_sort(sort_raw, ("created_at", "title", "active"), default=("created_at", -1))
    items, total = await fetch_page(db.todo_templates, q, page, page_size, sort_field=field, sort_dir=arah)
    return envelope([ber.tampil_templat(i) for i in items], total, page, page_size)


@router.post("/templates")
async def buat_templat(payload: TemplatIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "task", "template_manage")
    ent = resolve_requested_entity(await entity_ctx(request), payload.entity_id)
    t = await ber.buat_templat(actor, payload.model_dump(), ent)
    await audit(actor.get("name", ""), "create", "todo_template", t["id"], {"title": t["title"], "jadwal": t["jadwal"]},
                scope_entity_id=ent)
    return ber.tampil_templat(t)


@router.patch("/templates/{templat_id}")
async def ubah_templat(templat_id: str, payload: TemplatUbah, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "task", "template_manage")
    t = await db.todo_templates.find_one({"id": templat_id}, {"_id": 0})
    if not t:
        raise HTTPException(status_code=404, detail="Templat tidak ditemukan.")
    assert_entity_access(t, "todo_templates", await entity_ctx(request))
    isi = payload.model_dump(exclude_unset=True)
    t2 = await ber.ubah_templat(t, isi)
    await audit(actor.get("name", ""), "update", "todo_template", templat_id, isi, scope_entity_id=t["entity_id"])
    return ber.tampil_templat(t2)


@router.post("/tasks/{tugas_id}/tugaskan")
async def tugaskan_tugas(tugas_id: str, payload: TugaskanIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "task", "assign")
    t = await svc.ambil(actor, tugas_id, view_team=await has_permission(actor, "task", "view_team"),
                        ctx=await entity_ctx(request))   # tinjauan akhir G4 Tugas I-2 — cakupan PT sesi
    t2 = await svc.tugaskan_ulang(actor, t, payload.assignee_id)
    await audit(actor.get("name", ""), "assign", "todo_task", tugas_id,
                {"assignee_id": t2["assignee_id"], "sebelumnya": t["assignee_id"]}, scope_entity_id=t["entity_id"])
    return await _rinci(actor, t2)
