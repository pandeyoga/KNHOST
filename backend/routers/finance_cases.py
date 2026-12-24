"""FASE G-9 — Router **PUSAT KASUS KEUANGAN** (Finance Exception Desk).

Satu pintu untuk: daftar playbook (sumber wizard di layar), inbox kasus, ringkasan,
tindakan (tugaskan · catatan/bukti · selesaikan · tolak · buka ulang), pemindai kasus
otomatis, dan label alasan (taksonomi G-1).

RBAC: modul izin baru **`finance_case`**
  * `view`    → inbox, detail, ringkasan, playbook, label alasan
  * `create`  → buat kasus manual, tambah catatan/bukti, tugaskan, jalankan pemindai
  * `resolve` → selesaikan / tolak / buka ulang kasus

ISOLASI ENTITAS: setiap endpoint menghitung `entity_ids` lewat `resolve_scope_ids(ctx)`
lalu meneruskannya ke service — kasus milik PT lain menghasilkan **403**, termasuk bila
id-nya dikirim eksplisit.
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from dependencies import audit, require_permission
from entity_scope import EntityContext, entity_ctx, resolve_scope_ids
from schemas_finance_case import (
    CaseAssignInput, CaseCreate, CaseIntentCancelInput, CaseNoteInput, CaseRejectInput, CaseResolveInput,
)
from services import finance_case_scan as scanner
from services import finance_case_service as svc
from services.finance_case_playbooks import PLAYBOOKS

router = APIRouter(prefix="/api")


def _ids(ctx: EntityContext, entity_id: Optional[str] = None) -> List[str]:
    return resolve_scope_ids(ctx, entity_id)


async def _pagari(ctx: EntityContext, case_id: str) -> None:
    """G1-E — peran bercakupan terbatas hanya membuka/menindak kasus toko & pesanannya, yang ia buat, atau yang
    ditugaskan kepadanya (403). Kasus tidak ada / PT lain dijawab layanannya."""
    from db import db
    from services.owner_scope import pagari_dokumen
    await pagari_dokumen(ctx.user, svc.COLL, await db[svc.COLL].find_one({"id": case_id}, {"_id": 0}))


async def _pemilik(ctx: EntityContext) -> Optional[Dict[str, Any]]:
    from services.owner_scope import klausa_pemilik
    return await klausa_pemilik(ctx.user, svc.COLL)


def _bad(e: Exception) -> None:
    if isinstance(e, HTTPException):
        raise e
    raise HTTPException(status_code=400, detail=str(e))


# ── Referensi (playbook & label alasan) ──────────────────────────────────────
@router.get("/finance-cases/playbooks")
async def list_playbooks(request: Request) -> List[Dict[str, Any]]:
    """Daftar 11 playbook — dipakai wizard di layar supaya langkahnya satu sumber."""
    await require_permission(request, "finance_case", "view")
    return PLAYBOOKS


@router.get("/finance-cases/reasons")
async def list_reasons(request: Request) -> List[Dict[str, Any]]:
    await require_permission(request, "finance_case", "view")
    return await svc.reasons()


@router.get("/finance-cases/policy")
async def get_policy(request: Request,
                     ctx: EntityContext = Depends(entity_ctx)) -> Dict[str, Any]:
    """Kebijakan berlaku (SLA, ambang persetujuan, jendela duplikat) dari Pusat Pengaturan."""
    await require_permission(request, "finance_case", "view")
    ent = ctx.active_entity_id or ""
    out = await svc.policy(ent)
    # PK-38 — wizard menampilkan batas pengurang piutang tanpa uang masuk dari server (bukan angka di layar).
    from services import ar_reduction_guard as _arg
    out["needs_second_person_above"] = await _arg.batas("" if ent == "all" else ent)
    out["ar_reduction_actions"] = sorted(_arg.TANPA_KAS["finance_case"])
    return out


@router.get("/finance-cases/stats")
async def get_stats(request: Request,
                    ctx: EntityContext = Depends(entity_ctx)) -> Dict[str, Any]:
    await require_permission(request, "finance_case", "view")
    return await svc.stats(_ids(ctx), pemilik=await _pemilik(ctx))


# ── Inbox & detail ───────────────────────────────────────────────────────────
@router.get("/finance-cases")
async def list_cases(request: Request, ctx: EntityContext = Depends(entity_ctx),
                     status: str = Query("", description="open|in_progress|resolved|rejected"),
                     case_type: str = Query(""), assignee: str = Query(""),
                     overdue_only: bool = Query(False),
                     limit: int = Query(200, ge=1, le=1000),
                     customer_id: str = Query("", description="MN-T3 — kasus satu pelanggan (kartu pelanggan)")
                     ) -> List[Dict[str, Any]]:
    await require_permission(request, "finance_case", "view")
    try:
        return await svc.list_cases(_ids(ctx), status, case_type, assignee,
                                    overdue_only, limit, customer_id=customer_id, pemilik=await _pemilik(ctx))
    except Exception as e:  # noqa: BLE001
        _bad(e)


@router.get("/finance-cases/{case_id}")
async def get_case(case_id: str, request: Request,
                   ctx: EntityContext = Depends(entity_ctx)) -> Dict[str, Any]:
    await require_permission(request, "finance_case", "view")
    await _pagari(ctx, case_id)
    try:
        return await svc.get(case_id, _ids(ctx))
    except Exception as e:  # noqa: BLE001
        _bad(e)


@router.post("/finance-cases")
async def create_case(payload: CaseCreate, request: Request,
                      ctx: EntityContext = Depends(entity_ctx)) -> Dict[str, Any]:
    actor = await require_permission(request, "finance_case", "create")
    body = payload.model_dump()
    if body.get("entity_id") and body["entity_id"] != "all":   # PK-09 E9 — isi di luar penugasan → 403
        from entity_scope import resolve_requested_entity
        body["entity_id"] = resolve_requested_entity(ctx, body["entity_id"])
    try:
        case = await svc.create_case(body, actor, _ids(ctx), ctx.active_entity_id or "")
    except Exception as e:  # noqa: BLE001
        _bad(e)
    await audit(actor.get("name", ""), "finance_case_created", "finance_case", case["id"],
                {"number": case["number"], "case_type": case["case_type"],
                 "amount": case["amount"]})
    return case


# ── Tindakan ────────────────────────────────────────────────────────────────
@router.post("/finance-cases/{case_id}/assign")
async def assign_case(case_id: str, payload: CaseAssignInput, request: Request,
                      ctx: EntityContext = Depends(entity_ctx)) -> Dict[str, Any]:
    actor = await require_permission(request, "finance_case", "create")
    await _pagari(ctx, case_id)
    try:
        case = await svc.assign(case_id, payload.assignee, actor, _ids(ctx))
    except Exception as e:  # noqa: BLE001
        _bad(e)
    await audit(actor.get("name", ""), "finance_case_assigned", "finance_case", case_id,
                {"assignee": payload.assignee})
    return case


@router.post("/finance-cases/{case_id}/note")
async def add_note(case_id: str, payload: CaseNoteInput, request: Request,
                   ctx: EntityContext = Depends(entity_ctx)) -> Dict[str, Any]:
    actor = await require_permission(request, "finance_case", "create")
    await _pagari(ctx, case_id)
    try:
        case = await svc.add_note(case_id, payload.note, payload.attachments, actor, _ids(ctx))
    except Exception as e:  # noqa: BLE001
        _bad(e)
    await audit(actor.get("name", ""), "finance_case_note_added", "finance_case", case_id,
                {"attachments": len(payload.attachments or [])})
    return case


@router.post("/finance-cases/{case_id}/resolve")
async def resolve_case(case_id: str, payload: CaseResolveInput, request: Request,
                       ctx: EntityContext = Depends(entity_ctx)) -> Dict[str, Any]:
    actor = await require_permission(request, "finance_case", "resolve")
    await _pagari(ctx, case_id)
    body = payload.model_dump()
    body["allocations"] = [a.model_dump() for a in (payload.allocations or [])]
    try:
        # PK-25 — PT pemilik tagihan (kasus salah PT) diadu dengan penugasan pengguna, bukan PT yang sedang aktif.
        case = await svc.resolve(case_id, body, actor, _ids(ctx), assigned_ids=list(ctx.allowed_entity_ids))
    except Exception as e:  # noqa: BLE001
        _bad(e)
    await audit(actor.get("name", ""), "finance_case_resolved", "finance_case", case_id,
                {"number": case["number"], "action": payload.action,
                 "reason_code": payload.reason_code,
                 "documents": len(case.get("documents") or []),
                 "status": case.get("status"), "gl_status": case.get("gl_status", "")})
    return case


@router.post("/finance-cases/{case_id}/intent/resume")
async def resume_case_intent(case_id: str, request: Request,
                             ctx: EntityContext = Depends(entity_ctx)) -> Dict[str, Any]:
    """G5 perbaikan akhir (NB-R6) — teruskan penyelesaian tertunda (niat `pending`) dari rincian kasus."""
    actor = await require_permission(request, "finance_case", "resolve")
    await _pagari(ctx, case_id)
    try:
        case = await svc.lanjutkan_niat(case_id, actor, _ids(ctx))
    except Exception as e:  # noqa: BLE001
        _bad(e)
    await audit(actor.get("name", ""), "finance_case_intent_resumed", "finance_case", case_id,
                {"number": case["number"], "status": case.get("status"), "gl_status": case.get("gl_status", "")})
    return case


@router.post("/finance-cases/{case_id}/intent/cancel")
async def cancel_case_intent(case_id: str, payload: CaseIntentCancelInput, request: Request,
                             ctx: EntityContext = Depends(entity_ctx)) -> Dict[str, Any]:
    """G5 perbaikan akhir (NB-R6) — cabut penyelesaian tertunda yang belum berefek (alasan wajib)."""
    actor = await require_permission(request, "finance_case", "resolve")
    await _pagari(ctx, case_id)
    try:
        case = await svc.batalkan_niat(case_id, payload.reason, actor, _ids(ctx))
    except Exception as e:  # noqa: BLE001
        _bad(e)
    await audit(actor.get("name", ""), "finance_case_intent_cancelled", "finance_case", case_id,
                {"number": case["number"]}, reason=payload.reason)
    return case


@router.post("/finance-cases/{case_id}/reject")
async def reject_case(case_id: str, payload: CaseRejectInput, request: Request,
                      ctx: EntityContext = Depends(entity_ctx)) -> Dict[str, Any]:
    actor = await require_permission(request, "finance_case", "resolve")
    await _pagari(ctx, case_id)
    try:
        case = await svc.reject(case_id, payload.reason_code, payload.note, actor, _ids(ctx))
    except Exception as e:  # noqa: BLE001
        _bad(e)
    await audit(actor.get("name", ""), "finance_case_rejected", "finance_case", case_id,
                {"reason_code": payload.reason_code})
    return case


@router.post("/finance-cases/{case_id}/reopen")
async def reopen_case(case_id: str, payload: CaseNoteInput, request: Request,
                      ctx: EntityContext = Depends(entity_ctx)) -> Dict[str, Any]:
    actor = await require_permission(request, "finance_case", "resolve")
    await _pagari(ctx, case_id)
    try:
        case = await svc.reopen(case_id, payload.note, actor, _ids(ctx))
    except Exception as e:  # noqa: BLE001
        _bad(e)
    await audit(actor.get("name", ""), "finance_case_reopened", "finance_case", case_id, {})
    return case


# ── Pemindai otomatis ────────────────────────────────────────────────────────
@router.post("/finance-cases/scan")
async def run_scan(request: Request) -> Dict[str, Any]:
    """Cari titipan dana menganggur & pembayaran dobel → buat kasusnya (idempoten)."""
    actor = await require_permission(request, "finance_case", "create")
    try:
        res = await scanner.scan(actor.get("name", "sistem"))
    except Exception as e:  # noqa: BLE001
        _bad(e)
    await audit(actor.get("name", ""), "finance_case_scanned", "finance_case", "scan", res)
    return res
