"""FASE G-1 — Router **Amandemen Dokumen** (koreksi ber-alasan, ber-dampak, ber-jejak).

  GET  /api/amendment-reasons          — label alasan yang boleh dipilih (configurable)
  PUT  /api/amendment-reasons          — tambah/ubah label alasan (admin)
  POST /api/amendments/preview         — dampak & kebijakan SEBELUM mengirim usulan
  POST /api/amendments                 — ajukan amandemen
  GET  /api/amendments                 — daftar (inbox persetujuan / riwayat)
  GET  /api/amendments/stats/summary   — ringkasan untuk badge & dashboard
  GET  /api/amendments/{id}            — detail satu amandemen
  POST /api/amendments/{id}/decision   — approve / reject
  GET  /api/amendments/doc/{type}/{id} — amandemen + nota milik satu dokumen

RBAC memakai modul izin baru `finance_amendment`:
  * `propose` — mengajukan koreksi (admin, manager, sales)
  * `approve` — memutus koreksi (admin, manager)
  * `admin`   — mengelola label alasan (admin)
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request

from dependencies import audit, require_permission
from services import approval_policy_service as _aps   # KP-T4 — satu tabel kebijakan persetujuan
from entity_scope import entity_ctx, guard_doc, pt_dokumen
from services import owner_scope   # G1-E — PT + cakupan pemilik (pesanan sendiri) satu pintu
from schemas_amendment import (AmendmentDecisionIn, AmendmentPreviewIn, AmendmentProposeIn,
                               AmendmentReasonIn)
from services import amendment_service as amd_svc

router = APIRouter(prefix="/api")


def _err(exc: Exception) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


def _clean(row: Dict[str, Any]) -> Dict[str, Any]:
    """Buang payload internal (item hasil hitung ulang) dari respons publik."""
    return {k: v for k, v in (row or {}).items() if k != "payload"}


# ── Label alasan ─────────────────────────────────────────────────────────────
@router.get("/amendment-reasons")
async def list_reasons(request: Request, doc_type: str = "",
                       include_inactive: bool = False) -> List[Dict[str, Any]]:
    await require_permission(request, "finance_amendment", "propose")
    return await amd_svc.list_reasons(doc_type, include_inactive)


@router.put("/amendment-reasons")
async def upsert_reason(payload: AmendmentReasonIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "finance_amendment", "admin")
    try:
        row = await amd_svc.upsert_reason(payload.model_dump(), actor.get("name", ""))
    except amd_svc.AmendmentError as exc:
        raise _err(exc) from exc
    await audit(actor.get("name", ""), "amendment_reason_saved", "amendment_reasons",
                row.get("id", ""), row)
    return row


async def _guard_doc(request: Request, actor: Dict[str, Any], doc_type: str, doc_id: str) -> None:
    """KN-E02 — pagar entitas + pemilik pesanan (sama seperti PATCH /sales-orders/{id})."""
    if doc_type != "sales_order":
        return
    await owner_scope.ambil_dokumen(request, "sales_orders", doc_id, aktor=actor, ubah=True,
                                    tidak_ada="Pesanan tidak ditemukan.")


# ── Pratinjau & usul ─────────────────────────────────────────────────────────
@router.post("/amendments/preview")
async def preview(payload: AmendmentPreviewIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "finance_amendment", "propose")
    await _guard_doc(request, actor, payload.doc_type, payload.doc_id)
    try:
        out = await amd_svc.preview(
            payload.doc_type, payload.doc_id,
            [c.model_dump() for c in payload.changes],
            payload.reason_code, payload.order_discount_percent)
    except amd_svc.AmendmentError as exc:
        raise _err(exc) from exc
    return {k: v for k, v in out.items() if not k.startswith("_")}


@router.post("/amendments")
async def propose(payload: AmendmentProposeIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "finance_amendment", "propose")
    await _guard_doc(request, actor, payload.doc_type, payload.doc_id)
    try:
        row = await amd_svc.propose(
            payload.doc_type, payload.doc_id, payload.reason_code,
            [c.model_dump() for c in payload.changes], actor,
            note=payload.note, attachments=payload.attachments,
            order_discount_percent=payload.order_discount_percent)
    except amd_svc.AmendmentError as exc:
        raise _err(exc) from exc
    await audit(actor.get("name", ""), "amendment_proposed", "doc_amendments",
                row["id"], {"number": row["number"], "doc": row["doc_number"],
                            "reason": row["reason_code"], "impact": row["impact"],
                            "status": row["status"]}, reason=row.get("note", ""))
    return _clean(row)


# ── Daftar & detail ──────────────────────────────────────────────────────────
@router.get("/amendments")
async def list_amendments(request: Request, status: str = "", doc_type: str = "",
                          doc_id: str = "", entity_id: Optional[str] = None,
                          limit: int = 200) -> List[Dict[str, Any]]:
    await require_permission(request, "finance_amendment", "propose")
    ctx = await entity_ctx(request)
    flt: Dict[str, Any] = await owner_scope.saring_daftar("doc_amendments", {}, ctx,
                                                         pt_dokumen(entity_id, doc_id))
    for key, val in (("status", status), ("doc_type", doc_type), ("doc_id", doc_id)):
        if val:
            flt[key] = val
    rows = await amd_svc.list_amendments(flt, limit)
    return [_clean(r) for r in rows]


@router.get("/amendments/stats/summary")
async def summary(request: Request, entity_id: Optional[str] = None) -> Dict[str, Any]:
    await require_permission(request, "finance_amendment", "propose")
    ctx = await entity_ctx(request)
    return await amd_svc.stats(await owner_scope.saring_daftar("doc_amendments", {}, ctx, entity_id))


@router.get("/amendments/doc/{doc_type}/{doc_id}")
async def by_document(doc_type: str, doc_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "finance_amendment", "propose")
    await _guard_doc(request, actor, doc_type, doc_id)
    # Dokumennya sudah diketahui: riwayatnya dibaca di semua PT penugasan, bukan hanya PT aktif.
    flt = await owner_scope.saring_daftar("doc_amendments", {}, await entity_ctx(request), "all")
    rows = await amd_svc.list_amendments({**flt, "doc_type": doc_type, "doc_id": doc_id}, 200)
    return {"amendments": [_clean(r) for r in rows],
            "notes": await amd_svc.notes_for_order(doc_id)}


@router.get("/amendments/{amd_id}")
async def detail(amd_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "finance_amendment", "propose")
    row = await amd_svc.get_amendment(amd_id)
    await guard_doc(request, "doc_amendments", row, strict=False, not_found="Amandemen tidak ditemukan")
    await _guard_doc(request, actor, row.get("doc_type", ""), row.get("doc_id", ""))
    out = _clean(row)
    out["notes"] = await amd_svc.notes_for_amendment(amd_id)   # PK-32 — nota hasil: status, jurnal, tangguh
    return out


# ── Putusan ──────────────────────────────────────────────────────────────────
@router.post("/credit-notes/{cn_id}/finance-review")
async def review_od_cancel_credit_note(cn_id: str, payload: Dict[str, Any], request: Request) -> Dict[str, Any]:
    """Keputusan owner 2026-10-21 — nota kredit batal item OD (SO terbit): Finance mengoreksi nilai (`adjust`),
    menerbitkan (`issue`), atau membatalkan (`void`). Izin: `finance_amendment.review_credit_note` (bawaan Finance,
    Manager, Admin — dapat diatur di matriks izin)."""
    from services import od_cancel_credit_note as occn
    actor = await require_permission(request, "finance_amendment", "review_credit_note")
    await _aps.guard_door("od_cancel_credit_note", actor, collection="credit_notes", doc_id=cn_id)   # KP-T4
    action = str((payload or {}).get("action") or "")
    row = await occn.review(cn_id, action, payload or {}, actor, await entity_ctx(request))
    await audit(actor.get("name", ""), f"od_cancel_credit_note_{action}", "credit_notes", cn_id,
                {"number": row.get("number"), "status": row.get("status"), "gross_amount": row.get("gross_amount")},
                reason=(payload or {}).get("note") or "")
    return row


@router.post("/amendments/{amd_id}/decision")
async def decide(amd_id: str, payload: AmendmentDecisionIn,
                 request: Request) -> Dict[str, Any]:
    existing = await amd_svc.get_amendment(amd_id)
    perm = (existing or {}).get("approval_permission") or "finance_amendment.approve"
    module, _, action = perm.partition(".")
    actor = await require_permission(request, module, action)
    if existing:
        await owner_scope.pagari(existing, "doc_amendments", await entity_ctx(request))
        await _guard_doc(request, actor, existing.get("doc_type", ""), existing.get("doc_id", ""))
    try:
        row = await amd_svc.decide(amd_id, payload.action, actor, payload.note)
    except amd_svc.AmendmentError as exc:
        raise _err(exc) from exc
    await audit(actor.get("name", ""), f"amendment_{payload.action}d", "doc_amendments",
                amd_id, {"number": row["number"], "status": row["status"],
                         "impact": row["impact"], "result_refs": row.get("result_refs")},
                reason=payload.note)
    return _clean(row)
