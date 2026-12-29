"""FASE G-2 — Router **Rencana Pembayaran & Denda**.

Satu pintu untuk: menyusun jadwal pembayaran per dokumen (DP/cicilan/milestone/bebas),
melihat antrean denda, dan memutuskan denda (terbitkan / bebaskan / ubah nominal / bayar).

RBAC: `payment_plan` (view/create/update/void) dan `penalty` (view/issue/waive/adjust/pay).
Seluruh aksi keuangan tercatat di audit log.
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from db import db
from dependencies import audit, require_permission
from entity_scope import assert_entity_access, entity_ctx, guard_doc, pt_dokumen, resolve_requested_entity, scope_value
from services.owner_scope import klausa_pemilik   # G1-E — cakupan pemilik (toko & pesanan sendiri) satu pintu

_SOURCE_COLL = {"sales_order": "sales_orders"}


async def _guard_source(request: Request, doc_type: str, doc_id: str) -> None:
    """PK-09 E12/E13/E16 — pesanan sumber rencana harus milik PT pengguna (404 bila tidak)."""
    coll = _SOURCE_COLL.get(doc_type or "sales_order")
    if not coll:
        return
    from db import db as _db
    await guard_doc(request, coll, await _db[coll].find_one({"id": doc_id}, {"_id": 0}),
                    not_found="Dokumen sumber tidak ditemukan.")


async def _guard_plan(request: Request, plan_id: str) -> None:
    await guard_doc(request, "payment_plans", await plans.get(plan_id),
                    not_found="Rencana pembayaran tidak ditemukan.")


async def _guard_penalty(request: Request, penalty_id: str) -> None:
    await guard_doc(request, "penalties", await penalties.get(penalty_id), not_found="Nota denda tidak ditemukan.")
from services import payment_plan_service as plans
from services import penalty_service as penalties

router = APIRouter(prefix="/api")


class PlanPreview(BaseModel):
    doc_type: str = "sales_order"
    doc_id: str
    mode: str = "dp_installment"
    dp_percent: Optional[float] = None
    installments: Optional[int] = None
    interval: Optional[str] = None
    net_days: Optional[int] = 30
    milestones: Optional[List[Dict[str, Any]]] = None


class PlanCreate(PlanPreview):
    lines: Optional[List[Dict[str, Any]]] = None
    penalty: Optional[Dict[str, Any]] = None
    note: Optional[str] = ""


class PlanUpdate(BaseModel):
    mode: Optional[str] = None
    lines: Optional[List[Dict[str, Any]]] = None
    penalty: Optional[Dict[str, Any]] = None
    note: Optional[str] = None
    reason: Optional[str] = None        # PK-09 — dicatat di `schedule_history` bila baris diubah


class VoidBody(BaseModel):
    # K-14 (26 Okt) — panjang alasan minimum seragam 5 huruf (layar & server).
    reason: str = Field(..., min_length=5)


class WaiveBody(BaseModel):
    reason_code: str
    note: Optional[str] = ""


class AdjustBody(WaiveBody):
    amount: float


class PayBody(BaseModel):
    amount: float
    account_id: Optional[str] = ""          # PK-08 — rekening penerima (wajib; diperiksa layanan)
    method: Optional[str] = "transfer"


def _err(exc: Exception, code: int = 400) -> HTTPException:
    return HTTPException(status_code=code, detail=str(exc))


def _penalty_err(exc: Exception) -> HTTPException:
    """PK-08 — galat denda/jurnal → jawaban terbaca (bukan 500)."""
    from services import gl_service as gl
    if isinstance(exc, penalties.PenaltyConflict):
        # PK-12 — keadaan sementara (jurnal gagal / berubah saat diproses): mesin kunci tidak menyimpan jawaban ini,
        # jadi kirim ulang dengan Idempotency-Key sama menyelesaikan pembayaran yang sama (PK-08 U12).
        return HTTPException(status_code=409, detail=str(exc), headers={"X-Idempotency-Retry": "true"})
    if isinstance(exc, gl.ClosedPeriodError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, gl.JournalValidationError):
        return HTTPException(status_code=409, detail=f"Jurnal denda tidak bisa dibuat: {exc}.")
    return HTTPException(status_code=400, detail=str(exc))


def _penalty_errors() -> tuple:
    from services import gl_service as gl
    return (penalties.PenaltyError, gl.ClosedPeriodError, gl.JournalValidationError)


# ── Rencana pembayaran ────────────────────────────────────────────────
@router.get("/payment-plans/meta")
async def plan_meta(request: Request, entity_id: str = Query(""),
                    customer_id: str = Query("")) -> Dict[str, Any]:
    """Pilihan mode, label, kebijakan berlaku, dan label alasan denda (untuk UI)."""
    await require_permission(request, "payment_plan", "view")
    from db import db
    ctx = await entity_ctx(request)   # PK-09 E11
    if entity_id:
        entity_id = resolve_requested_entity(ctx, entity_id)
    if customer_id:
        await guard_doc(request, "customers", await db.customers.find_one({"id": customer_id}, {"_id": 0}),
                        strict=False, not_found="Pelanggan tidak ditemukan.")
    # FASE G-2 — label alasan denda memakai taksonomi FASE G-1 (bisa ditambah admin).
    from services.amendment_service import ensure_reasons
    await ensure_reasons()
    reasons = await db.amendment_reasons.find(
        {"$or": [{"applies_to": penalties.REASON_DOC_TYPE}, {"applies_to": []}],
         "status": {"$ne": "inactive"}}, {"_id": 0}).sort("label", 1).to_list(100)
    return {
        "modes": [{"value": m, "label": plans.MODE_LABEL[m]} for m in plans.MODES],
        "kinds": [{"value": k, "label": plans.KIND_LABEL[k]} for k in plans.KINDS],
        "due_rules": [
            {"value": "net_days", "label": "N hari dari tanggal dokumen"},
            {"value": "monthly", "label": "Bulanan"},
            {"value": "weekly", "label": "Mingguan"},
            {"value": "fixed_date", "label": "Tanggal tetap"},
        ],
        "plan_policy": await plans.plan_policy(entity_id, customer_id),
        "penalty_policy": await penalties.penalty_policy(entity_id, customer_id),
        "penalty_statuses": [{"value": s, "label": penalties.STATUS_LABEL[s]}
                             for s in penalties.STATUSES],
        "reasons": reasons,
    }


@router.post("/payment-plans/preview")
async def plan_preview(body: PlanPreview, request: Request) -> Dict[str, Any]:
    """Pratinjau jadwal dari template TANPA menyimpan (dipakai builder di UI)."""
    await require_permission(request, "payment_plan", "view")
    await _guard_source(request, body.doc_type, body.doc_id)   # PK-09 E12
    try:
        return await plans.preview(body.doc_type, body.doc_id, body.mode, body.model_dump())
    except plans.PlanError as exc:
        raise _err(exc) from exc


@router.get("/payment-plans")
async def list_plans(request: Request, entity_id: str = Query(""), status: str = Query(""),
                     q: str = Query(""), limit: int = Query(100, ge=1, le=500)) -> Dict[str, Any]:
    """FASE E-0 (L2) — dulu tanpa cakupan entitas: sales CV Kanda Suka melihat 2/2
    rencana pembayaran milik PT Kain Suka Cita."""
    await require_permission(request, "payment_plan", "view")
    ctx = await entity_ctx(request)
    rows = await plans.list_plans(entity_id=scope_value(ctx, entity_id or None), status=status, q=q, limit=limit,
                                  pemilik=await klausa_pemilik(ctx.user, "payment_plans"))
    return {"count": len(rows), "items": rows, "entity_id": ctx.active_entity_id}


@router.get("/payment-plans/by-doc/{doc_type}/{doc_id}")
async def plan_by_doc(doc_type: str, doc_id: str, request: Request) -> Dict[str, Any]:
    """Rencana aktif + ringkasan denda untuk satu dokumen (panel detail SO)."""
    await require_permission(request, "payment_plan", "view")
    await _guard_source(request, doc_type, doc_id)   # PK-09 E16 — nota denda per doc_id hanya bila sumbernya milik PT
    ctx = await entity_ctx(request)
    plan = await plans.get_manual(doc_type, doc_id)   # CR-T2 — jadwal tagihan mesin: GET /customers/{id}/billing-schedule
    if plan:
        assert_entity_access(plan, "payment_plans", ctx)   # FASE E-0 (L2)
    if plan:
        plan = await plans.recompute_paid(plan["id"])
    rows = await penalties.list_penalties(doc_id=doc_id)
    tagihan: List[Dict[str, Any]] = []
    if not plan and doc_type == "sales_order":      # tanpa rencana buatan orang, tagihannya tetap ada: mengikuti termin pesanan
        from services import billing_schedule_service as bss
        order = await db.sales_orders.find_one({"id": doc_id}, {"_id": 0})
        tagihan = ((await bss.lines_for_orders([order])).get(doc_id) or {}).get("rows") or [] if order else []
    return {"plan": plan, "penalties": rows, "tagihan": tagihan,
            "next_due": plans.next_due(plan) if plan else None,
            "overdue": plans.overdue_lines(plan) if plan else []}


@router.post("/payment-plans")
async def create_plan(body: PlanCreate, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "payment_plan", "create")
    await _guard_source(request, body.doc_type, body.doc_id)   # PK-09 E13
    try:
        plan = await plans.create_plan(body.doc_type, body.doc_id, body.model_dump(), actor)
    except plans.PlanError as exc:
        raise _err(exc) from exc
    await audit(actor.get("name", ""), "payment_plan_created", "payment_plans",
                plan["id"], {"number": plan["number"], "mode": plan["mode"],
                             "lines": len(plan.get("lines") or [])})
    return plan


@router.patch("/payment-plans/{plan_id}")
async def update_plan(plan_id: str, body: PlanUpdate, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "payment_plan", "update")
    await _guard_plan(request, plan_id)   # PK-09 E14
    try:
        plan = await plans.update_plan(plan_id, body.model_dump(exclude_none=True), actor)
    except plans.PlanError as exc:
        raise _err(exc) from exc
    await audit(actor.get("name", ""), "payment_plan_updated", "payment_plans", plan_id,
                {"lines": len(plan.get("lines") or [])})
    return plan


@router.post("/payment-plans/{plan_id}/void")
async def void_plan(plan_id: str, body: VoidBody, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "payment_plan", "void")
    await _guard_plan(request, plan_id)   # PK-09 E15
    try:
        plan = await plans.void_plan(plan_id, body.reason, actor)
    except plans.PlanError as exc:
        raise _err(exc) from exc
    await audit(actor.get("name", ""), "payment_plan_voided", "payment_plans", plan_id,
                {"reason": body.reason})
    return plan


@router.post("/payment-plans/{plan_id}/accrue")
async def accrue_now(plan_id: str, request: Request) -> Dict[str, Any]:
    """Hitung denda SEKARANG untuk rencana ini (tanpa menunggu job harian).

    PK-08 — "hari ini" selalu tanggal SERVER (dulu `?today=` dari klien bisa melahirkan nota ribuan hari telat)."""
    actor = await require_permission(request, "penalty", "issue")
    plan = await plans.get(plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="Rencana pembayaran tidak ditemukan")
    assert_entity_access(plan, "payment_plans", await entity_ctx(request))
    rows = await penalties.accrue_plan(plan, actor_name=actor.get("name", ""))
    return {"plan_id": plan_id, "count": len(rows), "penalties": rows}


# ── Denda ─────────────────────────────────────────────────────────────
@router.get("/customers/{customer_id}/penalty-policy")
async def customer_penalty_policy(customer_id: str, request: Request,
                                  entity_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    """CR-T4 — aturan denda yang BERLAKU untuk (pelanggan, PT): aturan grup → PT → profil kredit pelanggan, beserta asal
    tiap unsur (`sources`: global · pt · pelanggan) dan bebas denda yang berlaku (`waiver`). Izin `penalty.view` +
    pelanggan terlihat pembaca (`can_view_credit`, 404 bila tidak); PT lewat `resolve_requested_entity` (N1)."""
    actor = await require_permission(request, "penalty", "view")
    from db import db as _db
    from services.customer_service import can_view_credit
    customer = await _db.customers.find_one({"id": customer_id}, {"_id": 0, "id": 1, "name": 1, "entity_id": 1,
                                                                 "assigned_sales_id": 1, "sales_team": 1,
                                                                 "shared_walk_in": 1})
    if not customer or not await can_view_credit(actor, customer):
        raise HTTPException(status_code=404, detail="Pelanggan tidak ditemukan.")
    eid = resolve_requested_entity(await entity_ctx(request), entity_id)
    pol = await penalties.penalty_policy(eid, customer_id)
    rule = await _db.customer_credit_profiles.find_one({"customer_id": customer_id, "entity_id": eid},
                                                       {"_id": 0, "penalty_rule": 1}) or {}
    return {
        "customer": {"id": customer["id"], "name": customer.get("name", "")}, "entity_id": eid,
        "effective": {k: pol[k] for k in ("mode", "rate_pct_per_month", "base", "cap_pct", "grace_days",
                                          "min_amount")},
        "sources": pol["sources"], "waiver": pol["waiver"], "expired_waiver": pol.get("expired_waiver"),
        "customer_rule_mode": pol.get("customer_rule_mode") or "ikut_pt", "rule": rule.get("penalty_rule"),
    }


@router.get("/penalties")
async def list_penalties(request: Request, entity_id: str = Query(""), status: str = Query(""),
                        doc_id: str = Query(""), q: str = Query(""),
                        limit: int = Query(200, ge=1, le=500), customer_id: str = Query("")) -> Dict[str, Any]:
    """FASE E-0 (L4) — dulu tanpa cakupan entitas: nota denda KSC terlihat oleh sales Kanda. CR-T5 — `customer_id`
    menyaring nota satu pelanggan (kartu pelanggan › Tagihan)."""
    await require_permission(request, "penalty", "view")
    ctx = await entity_ctx(request)
    scope = scope_value(ctx, entity_id or None)
    pemilik = await klausa_pemilik(ctx.user, "penalties")
    pt_baris = scope_value(ctx, pt_dokumen(entity_id, doc_id))   # nota satu dokumen: PT-nya ikut dokumen
    rows = await penalties.list_penalties(entity_id=pt_baris, status=status, doc_id=doc_id, q=q, limit=limit,
                                          customer_id=customer_id, pemilik=pemilik)
    return {"count": len(rows), "items": rows, "entity_id": ctx.active_entity_id,
            "stats": await penalties.stats(scope, pemilik)}


@router.get("/penalties/{penalty_id}")
async def get_penalty(penalty_id: str, request: Request) -> Dict[str, Any]:
    await require_permission(request, "penalty", "view")
    row = await penalties.get(penalty_id)
    await guard_doc(request, "penalties", row, strict=False, not_found="Nota denda tidak ditemukan")   # FASE E-0 (L4)
    return row


@router.post("/penalties/{penalty_id}/issue")
async def issue_penalty(penalty_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "penalty", "issue")
    await _guard_penalty(request, penalty_id)   # PK-09 E17
    try:
        row = await penalties.issue(penalty_id, actor)
    except _penalty_errors() as exc:
        raise _penalty_err(exc) from exc
    await audit(actor.get("name", ""), "penalty_issued", "penalties", penalty_id,
                {"number": row["number"], "amount": row["amount"], "je": row.get("je_number")})
    return row


@router.post("/penalties/{penalty_id}/waive")
async def waive_penalty(penalty_id: str, body: WaiveBody, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "penalty", "waive")
    await _guard_penalty(request, penalty_id)   # PK-09 E18
    try:
        row = await penalties.waive(penalty_id, body.reason_code, body.note or "", actor)
    except _penalty_errors() as exc:
        raise _penalty_err(exc) from exc
    await audit(actor.get("name", ""), "penalty_waived", "penalties", penalty_id,
                {"number": row["number"], "reason": row.get("reason_label")},
                reason=body.note or "")
    return row


@router.post("/penalties/{penalty_id}/adjust")
async def adjust_penalty(penalty_id: str, body: AdjustBody, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "penalty", "adjust")
    await _guard_penalty(request, penalty_id)   # PK-09 E19
    try:
        row = await penalties.adjust(penalty_id, body.amount, body.reason_code,
                                     body.note or "", actor)
    except _penalty_errors() as exc:
        raise _penalty_err(exc) from exc
    await audit(actor.get("name", ""), "penalty_adjusted", "penalties", penalty_id,
                {"number": row["number"], "amount": row["amount"],
                 "reason": row.get("reason_label")}, reason=body.note or "")
    return row


@router.post("/penalties/{penalty_id}/pay")
async def pay_penalty(penalty_id: str, body: PayBody, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "penalty", "pay")
    await _guard_penalty(request, penalty_id)   # PK-09 E20
    try:
        row = await penalties.pay(penalty_id, body.amount, body.method or "transfer", actor,
                                  account_id=body.account_id or "",
                                  intent_key=(request.headers.get("Idempotency-Key") or "").strip())
    except _penalty_errors() as exc:
        raise _penalty_err(exc) from exc
    await audit(actor.get("name", ""), "penalty_paid", "penalties", penalty_id,
                {"number": row["number"], "amount": body.amount})
    return row
