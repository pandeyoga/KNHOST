"""Design Studio router — siklus hidup desain, nilai per versi, colorway, kategori, tag, kode otomatis.

Menumpang koleksi `design_gallery` (bukan koleksi kedua). Izin:
- lihat   : `rnd.view` | `hr.view`
- tulis   : `rnd.manage` | `hr.manage_attendance` | `design_request.deliver` (desainer)
- menilai : `rnd.assess` (admin/manager) — review, nilai, revisi, ACC, aktifkan, arsip
"""
from typing import Any, Dict, List

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile

from dependencies import audit, require_any_permission, require_permission
from services import approval_policy_service as _aps   # KP-T4 — satu tabel kebijakan persetujuan
from entity_scope import assert_entity_access, entity_ctx
from routers.design_gallery import _perm_manage, assert_design_writer
from schemas_design_gallery import (CategoryIn, CategoryPatch, ColorwayIn, DesignFeedbackIn,
                                    DesignTransitionIn, DesignVersionIn, RoundPaperIn)
from services import design_gallery_service as gallery
from services import design_studio_service as studio
from services.design_studio_service import DesignConflict, DesignError
from services.penyaji_sample import sajikan_desain

router = APIRouter(prefix="/api")


def _err(exc: Exception, code: int = 400) -> HTTPException:
    return HTTPException(status_code=code, detail=str(exc))


async def _perm_assess(request: Request) -> Dict[str, Any]:
    return await require_permission(request, "rnd", "assess")


async def _perm_view(request: Request) -> Dict[str, Any]:
    """Baca Studio: `rnd.view` ATAU `hr.view` (cermin design_gallery._perm_view).
    Didefinisikan lokal supaya INV-AUTH-01 bisa menelusuri penegakan auth-nya."""
    return await require_any_permission(request, [("rnd", "view"), ("hr", "view")])


async def _guard(gallery_id: str, ctx) -> Dict[str, Any]:
    doc = await gallery.get_gallery(gallery_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Desain tidak ditemukan.")
    assert_entity_access(doc, "design_gallery", ctx)
    return doc


# ═══ META: kategori · tag · kode ═════════════════════════════════════════════
@router.get("/design-studio/meta")
async def studio_meta(request: Request, entity_id: str = Query("")) -> Dict[str, Any]:
    actor = await _perm_view(request)
    ctx = await entity_ctx(request)
    eid = entity_id or ctx.active_entity_id
    from dependencies import permission_matrix
    matrix = await permission_matrix()
    rnd_perms = (matrix.get(actor.get("role"), {}) or {}).get("rnd", [])
    dr_perms = (matrix.get(actor.get("role"), {}) or {}).get("design_request", [])
    return {"statuses": [{"value": s, "label": studio.STATUS_LABEL[s]} for s in studio.STATUSES if s != "retired"],
            "transitions": {k: {"from": sorted(v[0]), "to": v[1]} for k, v in studio.TRANSITIONS.items()},
            "hold": {"allowed_statuses": sorted(studio.HOLDABLE),
                     "can_hold": "hold" in rnd_perms or "*" in rnd_perms,
                     "can_release": "release_hold" in dr_perms or "*" in dr_perms},
            "can_paper_check": "paper_check" in dr_perms or "*" in dr_perms,
            "origins": [{"value": k, "label": v} for k, v in studio.ORIGIN_LABEL.items()],
            "proofing_states": [{"value": k, "label": v} for k, v in studio.PROOFING_STATE_LABEL.items()],
            "categories": await studio.list_categories(),
            "code": await studio.code_config(eid),
            "designer_code": actor.get("designer_code") or studio.designer_prefix(actor.get("name", ""))}


@router.get("/design-studio/next-code")
async def studio_next_code(request: Request, design_type: str = Query(""),
                           category_code: str = Query(""),
                           design_category_code: str = Query("")) -> Dict[str, Any]:
    actor = await _perm_view(request)
    ctx = await entity_ctx(request)
    return await studio.next_code(ctx.active_entity_id, actor, design_type, category_code,
                                  design_category_code)


@router.get("/design-studio/tags")
async def studio_tags(request: Request, q: str = Query(""), limit: int = Query(20, ge=1, le=100)) -> List[Dict[str, Any]]:
    await _perm_view(request)
    return await studio.suggest_tags(q, limit)


@router.get("/design-studio/categories")
async def list_categories(request: Request, design_type: str = Query(""),
                          status: str = Query("active")) -> List[Dict[str, Any]]:
    await _perm_view(request)
    return await studio.list_categories(design_type, status)


@router.post("/design-studio/categories")
async def create_category(payload: CategoryIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "rnd", "manage")
    try:
        doc = await studio.create_category(payload.model_dump())
    except DesignError as exc:
        raise _err(exc) from exc
    await audit(actor["name"], "design_category_created", "design_categories", doc["id"], doc)
    return doc


@router.patch("/design-studio/categories/{cat_id}")
async def patch_category(cat_id: str, payload: CategoryPatch, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "rnd", "manage")
    try:
        doc = await studio.update_category(cat_id, payload.model_dump(exclude_unset=True))
    except DesignError as exc:
        raise _err(exc) from exc
    await audit(actor["name"], "design_category_updated", "design_categories", cat_id,
                payload.model_dump(exclude_unset=True))
    return doc


# ═══ LIFECYCLE ═══════════════════════════════════════════════════════════════
async def _do_transition(gallery_id: str, action: str, payload: DesignTransitionIn,
                         request: Request, assess: bool) -> Dict[str, Any]:
    actor = await (_perm_assess(request) if assess else _perm_manage(request))
    ctx = await entity_ctx(request)
    doc0 = await _guard(gallery_id, ctx)
    if not assess:
        await assert_design_writer(doc0, actor)
    if assess:
        await _aps.guard_door("design_gallery", actor, doc=doc0)   # KP-T4 — Aturan Persetujuan
    try:
        doc = await studio.transition(gallery_id, action, actor, payload.note, payload.score,
                                      ctx.active_entity_id,
                                      extra={"recommended_product_ids": payload.recommended_product_ids,
                                             "final_color_count": payload.final_color_count})
    except DesignConflict as exc:
        raise _err(exc, 409) from exc
    except DesignError as exc:
        raise _err(exc) from exc
    await audit(actor["name"], f"design_{action}", "design_gallery", gallery_id,
                {"code": doc.get("code"), "version": doc.get("version"), "status": doc.get("status")},
                reason=payload.note or "")
    return doc


@router.post("/design-gallery/{gallery_id}/lifecycle/submit")
async def lc_submit(gallery_id: str, payload: DesignTransitionIn, request: Request):
    return await _do_transition(gallery_id, "submit", payload, request, assess=False)


@router.post("/design-gallery/{gallery_id}/lifecycle/start-review")
async def lc_start_review(gallery_id: str, payload: DesignTransitionIn, request: Request):
    return await _do_transition(gallery_id, "start_review", payload, request, assess=True)


@router.post("/design-gallery/{gallery_id}/lifecycle/request-revision")
async def lc_request_revision(gallery_id: str, payload: DesignTransitionIn, request: Request):
    return await _do_transition(gallery_id, "request_revision", payload, request, assess=True)


@router.post("/design-gallery/{gallery_id}/lifecycle/approve")
async def lc_approve(gallery_id: str, payload: DesignTransitionIn, request: Request):
    return await _do_transition(gallery_id, "approve", payload, request, assess=True)


@router.post("/design-gallery/{gallery_id}/lifecycle/activate")
async def lc_activate(gallery_id: str, payload: DesignTransitionIn, request: Request):
    return await _do_transition(gallery_id, "activate", payload, request, assess=True)


@router.post("/design-gallery/{gallery_id}/lifecycle/submit-final")
async def lc_submit_final(gallery_id: str, payload: DesignTransitionIn, request: Request):
    """Desainer menyerahkan berkas final (varian warna + mockup WAJIB) sesudah ACC."""
    return await _do_transition(gallery_id, "submit_final", payload, request, assess=False)


@router.post("/design-gallery/{gallery_id}/lifecycle/return-final")
async def lc_return_final(gallery_id: str, payload: DesignTransitionIn, request: Request):
    """Penilai mengembalikan berkas final yang kurang (catatan wajib)."""
    return await _do_transition(gallery_id, "return_final", payload, request, assess=True)


@router.post("/design-gallery/{gallery_id}/lifecycle/archive")
async def lc_archive(gallery_id: str, payload: DesignTransitionIn, request: Request):
    return await _do_transition(gallery_id, "archive", payload, request, assess=True)


@router.post("/design-gallery/{gallery_id}/lifecycle/reopen")
async def lc_reopen(gallery_id: str, payload: DesignTransitionIn, request: Request):
    return await _do_transition(gallery_id, "reopen", payload, request, assess=True)


@router.post("/design-gallery/{gallery_id}/new-version")
async def new_version(gallery_id: str, payload: DesignVersionIn, request: Request) -> Dict[str, Any]:
    actor = await _perm_manage(request)
    ctx = await entity_ctx(request)
    await assert_design_writer(await _guard(gallery_id, ctx), actor)
    try:
        doc = await studio.new_version(gallery_id, actor, payload.note,
                                       payload.model_dump(exclude_unset=True))
    except DesignError as exc:
        raise _err(exc) from exc
    await audit(actor["name"], "design_version_bumped", "design_gallery", gallery_id,
                {"version": doc.get("version")}, reason=payload.note)
    return doc


@router.post("/design-gallery/{gallery_id}/lifecycle/hold")
async def lc_hold(gallery_id: str, payload: DesignTransitionIn, request: Request) -> Dict[str, Any]:
    """HOLD desain yang sudah ACC (izin `rnd.hold`, dapat diatur di matriks hak akses)."""
    actor = await require_permission(request, "rnd", "hold")
    ctx = await entity_ctx(request)
    await _guard(gallery_id, ctx)
    try:
        doc = await studio.set_hold(gallery_id, actor, True, payload.note)
    except DesignError as exc:
        raise _err(exc) from exc
    await audit(actor["name"], "design_hold", "design_gallery", gallery_id,
                {"code": doc.get("code"), "status": doc.get("status")}, reason=payload.note or "")
    return doc


@router.post("/design-gallery/{gallery_id}/lifecycle/release-hold")
async def lc_release_hold(gallery_id: str, payload: DesignTransitionIn, request: Request) -> Dict[str, Any]:
    """L03 LN-030 — HOLD hanya dilepas PIC Designer berwenang (`design_request.release_hold`)."""
    actor = await require_permission(request, "design_request", "release_hold")
    ctx = await entity_ctx(request)
    await _guard(gallery_id, ctx)
    try:
        doc = await studio.set_hold(gallery_id, actor, False, payload.note)
    except DesignError as exc:
        raise _err(exc) from exc
    await audit(actor["name"], "design_release_hold", "design_gallery", gallery_id,
                {"code": doc.get("code"), "status": doc.get("status")}, reason=payload.note or "")
    return doc


@router.post("/design-gallery/{gallery_id}/rounds/{version}/paper")
async def round_paper(gallery_id: str, version: int, payload: RoundPaperIn, request: Request) -> Dict[str, Any]:
    """L03 LN-031 — Designer mencentang print paper per ronde (`design_request.paper_check`)."""
    actor = await require_permission(request, "design_request", "paper_check")
    ctx = await entity_ctx(request)
    await assert_design_writer(await _guard(gallery_id, ctx), actor)
    try:
        doc = await studio.set_paper(gallery_id, version, actor, payload.checked, payload.note)
    except DesignError as exc:
        raise _err(exc) from exc
    await audit(actor["name"], "design_paper_check" if payload.checked else "design_paper_uncheck",
                "design_gallery", gallery_id, {"version": version}, reason=payload.note or "")
    return doc


@router.get("/design-gallery/{gallery_id}/history")
async def design_history(gallery_id: str, request: Request, kind: str = Query("")) -> Dict[str, Any]:
    """Riwayat lengkap desain (timeline internal + peristiwa modul lain), opsional saring per jenis."""
    viewer = await _perm_view(request)
    ctx = await entity_ctx(request)
    doc = await sajikan_desain(viewer, await _guard(gallery_id, ctx))
    rows = sorted(doc.get("timeline") or [], key=lambda e: e.get("at") or "", reverse=True)
    if kind:
        rows = [e for e in rows if e.get("event") == kind]
    return {"count": len(rows), "items": rows, "kinds": sorted({e.get("event") for e in doc.get("timeline") or []})}


@router.post("/design-gallery/{gallery_id}/feedback")
async def add_feedback(gallery_id: str, payload: DesignFeedbackIn, request: Request) -> Dict[str, Any]:
    actor = await _perm_manage(request)
    ctx = await entity_ctx(request)
    await _guard(gallery_id, ctx)
    try:
        fb = await studio.add_feedback(gallery_id, actor, payload.text, payload.version)
    except DesignError as exc:
        raise _err(exc) from exc
    await audit(actor["name"], "design_feedback", "design_gallery", gallery_id,
                {"feedback_id": fb["id"]}, reason=payload.text[:200])
    return fb


# ═══ COLORWAY ════════════════════════════════════════════════════════════════
@router.post("/design-gallery/{gallery_id}/colorways")
async def add_colorway(gallery_id: str, payload: ColorwayIn, request: Request) -> Dict[str, Any]:
    actor = await _perm_manage(request)
    ctx = await entity_ctx(request)
    await assert_design_writer(await _guard(gallery_id, ctx), actor)
    try:
        cw = await studio.add_colorway(gallery_id, actor, payload.model_dump())
    except DesignError as exc:
        raise _err(exc) from exc
    await audit(actor["name"], "design_colorway_added", "design_gallery", gallery_id,
                {"colorway": cw["code"]})
    return cw


@router.put("/design-gallery/{gallery_id}/colorways/{cw_id}")
async def update_colorway(gallery_id: str, cw_id: str, payload: ColorwayIn, request: Request) -> Dict[str, Any]:
    actor = await _perm_manage(request)
    ctx = await entity_ctx(request)
    await assert_design_writer(await _guard(gallery_id, ctx), actor)
    try:
        cw = await studio.update_colorway(gallery_id, cw_id, payload.model_dump(exclude_unset=True), actor=actor)
    except DesignError as exc:
        raise _err(exc) from exc
    await audit(actor["name"], "design_colorway_updated", "design_gallery", gallery_id, {"colorway": cw_id})
    return cw


@router.delete("/design-gallery/{gallery_id}/colorways/{cw_id}")
async def delete_colorway(gallery_id: str, cw_id: str, request: Request) -> Dict[str, Any]:
    actor = await _perm_manage(request)
    ctx = await entity_ctx(request)
    await assert_design_writer(await _guard(gallery_id, ctx), actor)
    try:
        res = await studio.delete_colorway(gallery_id, cw_id, actor=actor)
    except DesignError as exc:
        raise _err(exc) from exc
    await audit(actor["name"], "design_colorway_deleted", "design_gallery", gallery_id, {"colorway": cw_id})
    return res


# ═══ BERKAS BERJENIS (referensi / mockup / artwork) ═══════════════════════════
@router.post("/design-gallery/{gallery_id}/files-kind/{kind}")
async def upload_kind_file(gallery_id: str, kind: str, request: Request,
                           file: UploadFile = File(...),
                           caption: str = Query(""), colorway_id: str = Query("")) -> Dict[str, Any]:
    actor = await _perm_manage(request)
    ctx = await entity_ctx(request)
    await assert_design_writer(await _guard(gallery_id, ctx), actor)
    if kind not in ("artwork", "reference", "mockup", "colorway", "source", "print_png"):
        raise HTTPException(status_code=400, detail="Jenis berkas harus artwork, reference, mockup, colorway, source, "
                                                    "atau print_png.")
    data = await file.read()
    if kind == "print_png":
        # UAT 24 Okt (P3.3) — PNG cetak: benar-benar PNG (tanda tangan berkas), bukan sekadar nama .png.
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise HTTPException(status_code=400, detail="PNG cetak harus berkas PNG (bukan JPG/PSD/PDF).")
        import struct
        w, h = struct.unpack(">II", data[16:24]) if len(data) >= 24 else (0, 0)
        if min(w, h) < 600:
            raise HTTPException(status_code=400, detail=f"Resolusi PNG cetak terlalu kecil ({w}×{h}) — minimal 600 px "
                                                        "di sisi terpendek supaya pattern terbaca saat dicetak.")
    try:
        fmeta = await gallery.add_file(gallery_id, file.filename or kind, file.content_type or "", data,
                                       kind=kind, caption=caption, uploaded_by=actor.get("name", ""),
                                       colorway_id=colorway_id)
    except ValueError as exc:
        raise _err(exc) from exc
    await audit(actor["name"], f"design_{kind}_uploaded", "design_gallery", gallery_id,
                {"file": fmeta.get("filename")})
    return fmeta
