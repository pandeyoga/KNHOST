"""QC 4-Point Inspection router — Fase 6.2 (P1).

Inspeksi per-roll saat QC (task qc_pending): catat poin defect (4-point) + GSM/lebar
aktual → set Grade roll (A/B/C, ambang configurable). Tanpa aksi karantina otomatis.

Permission: pakai modul `wms` (sejalan dengan QC queue/keputusan existing).
"""
from typing import Any, Dict, List
from fastapi import APIRouter, HTTPException, Request
from db import db
from dependencies import require_permission, audit
from core_utils import safe_doc
from schemas import RollGradeOverrideIn, RollInspectionInput
from services.qc_inspection_service import GradeRequired, grade_auto, grade_thresholds, inspect_roll, rolls_for_task
from services.lot_service import LotError
from services import grade_service
from domain_registry import DomainValidationError
from entity_scope import entity_ctx, assert_entity_access

router = APIRouter(prefix="/api")


@router.get("/qc/grade-thresholds")
async def get_grade_thresholds(request: Request, entity_id: str = None) -> Dict[str, Any]:
    """Ambang grade 4-point aktif (untuk preview di UI) + `grade_auto` (Trial 22 Okt F5: mati = grade diisi petugas)."""
    await require_permission(request, "wms", "view")
    return {**await grade_thresholds(entity_id), "grade_auto": await grade_auto(entity_id)}


@router.get("/inbound/qc/tasks/{task_id}/rolls")
async def list_task_rolls(task_id: str, request: Request) -> List[Dict[str, Any]]:
    """Roll milik 1 inbound task untuk diinspeksi (per qc_task_id)."""
    actor = await require_permission(request, "wms", "view")
    # FIX-1 (B3b FRM-23, P0) — dulu `find_one` tanpa cek PT/lokasi: operator PT Sukacita membaca roll tugas PT Cipta
    # Sandang (200) padahal `/plan` tugas yang sama 404. Kini lewat penjaga yang sama dengan `/plan`.
    await _qc_task(task_id, request)
    from core_utils import strip_cost_fields
    from services.roll_hold_service import tandai_aksi   # PP-06, tombol Tahan dan Lepas di jendela ini
    rolls = await rolls_for_task(task_id)
    await tandai_aksi(rolls)
    return strip_cost_fields(rolls, actor.get("role"))


async def _qc_task(task_id: str, request: Request) -> Dict[str, Any]:
    task = safe_doc(await db.wms_tasks.find_one({"id": task_id}, {"_id": 0}))
    if not task:
        raise HTTPException(status_code=404, detail="Task QC tidak ditemukan")
    assert_entity_access(task, "wms_tasks", await entity_ctx(request))
    return task


@router.get("/inbound/qc/tasks/{task_id}/plan")
async def get_qc_plan(task_id: str, request: Request) -> Dict[str, Any]:
    """PG01 — rencana QC (Cek semua / Sampling) + cakupan inspeksi aktual."""
    await require_permission(request, "wms", "view")
    from services.qc_service import qc_coverage
    return await qc_coverage(await _qc_task(task_id, request))


@router.put("/inbound/qc/tasks/{task_id}/plan")
async def put_qc_plan(task_id: str, payload: Dict[str, Any], request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "wms", "update")
    from services.qc_service import set_qc_plan
    task = await _qc_task(task_id, request)
    try:
        cov = await set_qc_plan(task, str(payload.get("mode") or ""), payload.get("sample_pct") or 0,
                                payload.get("sample_min") or 0, actor)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await audit(actor["name"], "qc_plan_set", "wms_task", task_id, {k: cov.get(k) for k in ("mode", "sample_pct", "sample_min", "required_rolls")})
    return cov


@router.post("/inbound/rolls/{roll_id}/inspect")
async def inspect(roll_id: str, payload: RollInspectionInput, request: Request) -> Dict[str, Any]:
    """Catat inspeksi 4-point pada 1 roll → hitung poin & set grade."""
    actor = await require_permission(request, "wms", "update")
    roll = safe_doc(await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0}))
    if not roll:
        raise HTTPException(status_code=404, detail="Roll tidak ditemukan")
    assert_entity_access(roll, "inventory_rolls", await entity_ctx(request))  # S#074 IDOR-WRITE

    # FASE G-0 — `qc.four_point_enabled` DULU setting mati (0 consumer). Sekarang benar-benar
    # mengendalikan alur: bila dimatikan, inspeksi 4-point tidak dipakai dan grade ditetapkan
    # lewat "Set Grade Manual" (endpoint /grade-override) agar tidak ada dua sumber kebenaran.
    from services.config_resolver import value_of as _cfg_value
    if not bool(await _cfg_value("qc.four_point_enabled",
                                 {"entity_id": roll.get("owner_entity_id")})):
        raise HTTPException(
            status_code=400,
            detail=("Inspeksi 4-Point dimatikan di Pengaturan → Kualitas (QC). "
                    "Tetapkan grade lewat 'Set Grade Manual' pada roll ini, atau aktifkan "
                    "kembali 'Aktifkan inspeksi 4-Point'."))

    defects = [d.dict() for d in (payload.defects or [])]
    for d in defects:
        if int(d.get("point_value", 0) or 0) not in (1, 2, 3, 4):
            raise HTTPException(status_code=400, detail="point_value defect harus 1..4")
        if int(d.get("count", 0) or 0) < 0:
            raise HTTPException(status_code=400, detail="count defect tak boleh negatif")

    try:
        result = await inspect_roll(roll, defects, payload.gsm_actual, payload.width_actual,
                                    payload.note or "", actor,
                                    supplier_lot=payload.supplier_lot, dye_lot=payload.dye_lot,
                                    shade_ref=payload.shade_ref, grade_input=payload.grade, quality_from_roll=True)
    except (LotError, GradeRequired) as exc:   # FASE C · D-27 mode `block` / F5 grade wajib → pesan dapat ditindak
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await audit(actor["name"], "roll_inspected", "inventory_roll", roll_id,
                {"roll_no": roll.get("roll_no"), "points": result["points"],
                 "grade": result["grade"], "lot": (result.get("lot") or {}).get("lot_number", "")})
    return result


# ─── QC-06 — Tahan / Lepas roll manual ────────────────────────────────────────

async def _roll_guarded(roll_id: str, request: Request) -> Dict[str, Any]:
    roll = safe_doc(await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0}))
    if not roll:
        raise HTTPException(status_code=404, detail="Roll tidak ditemukan")
    assert_entity_access(roll, "inventory_rolls", await entity_ctx(request))
    return roll


@router.get("/inventory/rolls/{roll_id}/janji-terdampak")
async def roll_janji_terdampak(roll_id: str, request: Request) -> Dict[str, Any]:
    """G5-B — pesanan yang kehilangan barang bila roll ini ditahan (dibaca sebelum menekan Tahan)."""
    await require_permission(request, "wms", "view")
    from services import hak_roll
    roll = await _roll_guarded(roll_id, request)
    return {"pesanan": await hak_roll.terdampak({roll["id"]: 0})}


@router.post("/inventory/rolls/{roll_id}/hold")
async def hold_roll_endpoint(roll_id: str, payload: Dict[str, Any], request: Request) -> Dict[str, Any]:
    """Tahan roll (alasan wajib) → status `blocked`, keluar dari ATP & alokasi."""
    actor = await require_permission(request, "wms", "update")
    from services.roll_hold_service import hold_roll
    roll = await _roll_guarded(roll_id, request)
    try:
        updated = await hold_roll(roll, str(payload.get("reason") or ""), actor)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await audit(actor["name"], "roll_hold", "inventory_roll", roll_id,
                {"roll_no": roll.get("roll_no"), "from": roll.get("status"), "reason": payload.get("reason")})
    return {"roll": updated}


@router.post("/inventory/rolls/{roll_id}/release")
async def release_roll_endpoint(roll_id: str, payload: Dict[str, Any], request: Request) -> Dict[str, Any]:
    """Lepas tahanan roll (manajer/admin) → kembali ke status sebelum ditahan. Tahanan MD Quality hanya ikut lepas bila pelakunya
    juga berhak melepasnya; `sisa_tahanan` = pihak yang masih menahan."""
    actor = await require_permission(request, "wms", "approve")
    from services.roll_hold_service import PEMILIK, aktif, boleh_lepas_mutu, release_roll
    roll = await _roll_guarded(roll_id, request)
    from services import approval_policy_service as _aps   # PP-06 — Aturan Persetujuan yang sama dengan melepas dari SPK
    await _aps.guard_door("inspection_hold", actor, doc={"id": roll_id, "entity_id": roll.get("owner_entity_id") or ""})
    try:
        updated = await release_roll(roll, str(payload.get("note") or ""), actor, await boleh_lepas_mutu(actor))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await audit(actor["name"], "roll_release", "inventory_roll", roll_id,
                {"roll_no": roll.get("roll_no"), "to": updated.get("status"), "note": payload.get("note")})
    return {"roll": updated, "sisa_tahanan": [PEMILIK[p] for p in aktif(updated)]}


# ─── Fase A · PS-09/D-23 — Tata kelola perubahan grade roll ───────────────────

@router.get("/inventory/rolls/{roll_id}/grade-history")
async def roll_grade_history(roll_id: str, request: Request) -> Dict[str, Any]:
    """Riwayat perubahan grade satu roll (before → after, sumber, alasan, aktor)."""
    await require_permission(request, "wms", "view")
    roll = safe_doc(await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0}))
    if not roll:
        raise HTTPException(status_code=404, detail="Roll tidak ditemukan")
    assert_entity_access(roll, "inventory_rolls", await entity_ctx(request))   # P18 AUTH-02 IDOR
    history = await grade_service.grade_history(roll_id)
    return {"roll_id": roll_id, "roll_no": roll.get("roll_no", ""),
            "grade": roll.get("grade", ""), "grade_source": roll.get("grade_source", ""),
            "grade_updated_at": roll.get("grade_updated_at", ""),
            "count": len(history), "history": history}


@router.post("/inventory/rolls/{roll_id}/grade-override")
async def roll_grade_override(roll_id: str, payload: RollGradeOverrideIn,
                              request: Request) -> Dict[str, Any]:
    """Koreksi grade roll TANPA inspeksi — izin `inventory.override_grade` (G2-C1 Fase 0; dulu `wms.approve` + nama
    peran manager/admin di layanan), alasan WAJIB (D-23).

    Jalur normal perubahan grade adalah inspeksi QC; endpoint ini untuk koreksi
    salah input / kasus darurat dan SELALU menulis `grade_history` + audit log.
    """
    actor = await require_permission(request, "inventory", "override_grade")
    roll = safe_doc(await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0}))
    if not roll:
        raise HTTPException(status_code=404, detail="Roll tidak ditemukan")
    assert_entity_access(roll, "inventory_rolls", await entity_ctx(request))
    try:
        result = await grade_service.set_roll_grade(
            roll_id, payload.grade, source="manager_override",
            reason=payload.reason, actor=actor,
            extra={"roll_no": roll.get("roll_no", "")})
    except DomainValidationError as exc:
        raise HTTPException(status_code=400, detail=exc.message)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    return result
