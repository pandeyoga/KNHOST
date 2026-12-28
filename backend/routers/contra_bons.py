"""FASE G-7 — Router **KONTRABON** (siklus tukar faktur supplier).

Koleksi kanonik: `contra_bons` (prefix `cbn_`, nomor `<ENT>/CB-#####`) — **SCOPED**.
Router sengaja TIPIS: seluruh aturan uang ada di `services/contra_bon_service.py`
supaya bisa diuji tanpa HTTP dan tidak tersebar di dua tempat.
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request

from core_utils import safe_doc
from db import db
from services import approval_policy_service as _aps   # KP-T4 — satu tabel kebijakan persetujuan
from dependencies import audit, require_permission
from entity_scope import entity_ctx, resolve_scope_ids
from schemas_contrabon import (
    ContraBonCreate, ContraBonDecisionIn, ContraBonDeductionIn, ContraBonMutasiIn, ContraBonNoteIn,
    ContraBonPayIn, ContraBonScheduleIn, InvoiceExchangeIn,
)
from services import contra_bon_reminder as reminder
from services import contra_bon_service as cbs
from services import nominal
from services import owner_scope
from services import vendor_kind as vk

router = APIRouter(prefix="/api")


async def _scope(request: Request, entity_id: Optional[str] = None) -> List[str]:
    ctx = await entity_ctx(request)
    return resolve_scope_ids(ctx, entity_id)


def _fail(exc: Exception) -> HTTPException:
    """Kesalahan bisnis → 400 dengan kalimat yang SUDAH siap dibaca pengguna. PK-05: simpan kalah versi → 409;
    galat bayar hutang (`ApPaymentError`) membawa kodenya sendiri (400/404/409)."""
    from services.ap_payment_service import ApPaymentError
    if isinstance(exc, ApPaymentError):
        return HTTPException(status_code=exc.status_code, detail=exc.detail())
    if isinstance(exc, cbs.ContraBonConflict):
        return HTTPException(status_code=409, detail=str(exc))
    return HTTPException(status_code=400, detail=str(exc))


# ── PK-17 (IA-09) + G4-C R1/R2 — nominal kontrabon per JENIS hutang ──────────────────────────────────────────
# Aturan & penyamar tinggal di `contra_bon_service` (satu fungsi, dipakai juga kartu pemasok › Kontrabon; tinjauan akhir
# G4 Kartu I-1). Nama lama tetap tersedia untuk pemanggil router ini.
_kosongkan_nilai = cbs._kosongkan_nilai
redact_contra_bon = cbs.redact_contra_bon
_boleh_nominal = cbs.boleh_nominal


def _tanpa_nilai(row: Dict[str, Any]) -> Dict[str, Any]:
    """Ringkasan/baris jadwal: field berakhiran `_value` menjadi `null`; hitungan (`_count`) tetap."""
    return {k: (None if k.endswith("_value") else v) for k, v in row.items()}


# ── Meta & bantuan layar (STATIS sebelum route /{id}) ─────────────────────────

@router.get("/contra-bons/meta")
async def contra_bon_meta(request: Request, entity_id: str = "") -> Dict[str, Any]:
    """Kamus siklus/potongan/aksi + label alasan + kebijakan berlaku (satu panggilan)."""
    await require_permission(request, "contra_bon", "view")
    return {
        "statuses": [{"value": s, "label": cbs.STATUS_LABEL[s]} for s in cbs.STATUSES],
        "deduction_kinds": list(cbs.DEDUCTION_KINDS),
        "exception_actions": list(cbs.EXCEPTION_ACTIONS),
        "reasons": await cbs.reasons(),
        "policy": await cbs.policy(entity_id),
        "schedule_modes": [{"value": m, "label": reminder.MODE_LABEL[m]} for m in reminder.MODES],
        "weekdays": [{"value": i, "label": reminder.WEEKDAY_LABEL[i]} for i in range(7)],
    }


@router.get("/contra-bons/summary")
async def contra_bon_summary(request: Request, entity_id: str = "") -> Dict[str, Any]:
    actor = await require_permission(request, "contra_bon", "view")
    # G4-C R2 (keputusan lead) — ringkasan per JENIS hutang yang terlihat pelaku; tanpa izin lihat jenis apa pun → hitungan
    # semua kontrabon, nilai disembunyikan (PK-17, perilaku lama).
    terlihat = await vk.jenis_terlihat(actor)
    out = await cbs.summary(await _scope(request, entity_id), entity_id, ledgers=terlihat or None)
    if not terlihat:   # PK-17 — nilai (`*_value`) disembunyikan, hitungan tetap
        out = {**_tanpa_nilai(out), "amount_hidden": True}
    return out


@router.get("/contra-bons/status-counts")
async def contra_bon_status_counts(request: Request, entity_id: str = "") -> Dict[str, int]:
    await require_permission(request, "contra_bon", "view")
    return await cbs.status_counts(await _scope(request, entity_id), entity_id)


@router.get("/contra-bons/prepare")
async def contra_bon_prepare(request: Request, supplier_id: str, entity_id: str = "",
                             exclude_cb_id: str = "") -> Dict[str, Any]:
    """Rakit kandidat: tagihan siap dikontrabon + potongan tersedia + GR belum ditagih."""
    actor = await require_permission(request, "contra_bon", "view")
    scope = await _scope(request, entity_id)
    ent = entity_id or (scope[0] if scope else "")
    try:
        out = await cbs.prepare(supplier_id, ent, exclude_cb_id)
    except cbs.ContraBonError as exc:
        raise _fail(exc) from exc
    if not await _boleh_nominal(actor, ledger=vk.USAHA):   # G2-D — sama dengan daftar & ringkasannya (PK-17)
        out = {**nominal.samarkan_semua(out), "amount_hidden": True}
    return out


@router.get("/contra-bons/unbilled-receipts")
async def contra_bon_unbilled(request: Request, entity_id: str = "",
                              supplier_id: str = "") -> Dict[str, Any]:
    """US3 — penerimaan barang yang belum ditagih supplier (jangan sampai terlewat)."""
    actor = await require_permission(request, "contra_bon", "view")
    out = await cbs.unbilled_receipts(await _scope(request, entity_id),
                                      supplier_id=supplier_id, entity_id=entity_id)
    if not await _boleh_nominal(actor, ledger=vk.USAHA):   # PK-17 — GR belum ditagih = Hutang Usaha; qty & umur tetap
        out = {**out, "total_value": None, "rows": _kosongkan_nilai(out.get("rows") or []), "amount_hidden": True}
    return out


@router.get("/contra-bons/exchange-schedules")
async def contra_bon_schedules(request: Request, entity_id: str = "") -> Dict[str, Any]:
    """US1 — jadwal tukar faktur seluruh supplier + kesiapan siklus berikutnya."""
    actor = await require_permission(request, "contra_bon", "view")
    terlihat = await vk.jenis_terlihat(actor)   # G4-C R2 — "siap dikontrabon" per jenis hutang yang terlihat
    out = await reminder.schedules(await _scope(request, entity_id), entity_id, ledgers=terlihat or None)
    if not terlihat:   # PK-17 — "siap dikontrabon"/"belum ditagih" bernilai uang tagihan pemasok
        out = {**out, "rows": [_tanpa_nilai(r) for r in out.get("rows") or []],
               "due_soon": [_tanpa_nilai(r) for r in out.get("due_soon") or []], "amount_hidden": True}
    return out


@router.put("/suppliers/{supplier_id}/invoice-exchange")
async def set_invoice_exchange(supplier_id: str, payload: InvoiceExchangeIn,
                               request: Request) -> Dict[str, Any]:
    """Atur jadwal tukar faktur satu supplier (mis. setiap Selasa / tanggal 25)."""
    actor = await require_permission(request, "contra_bon", "update")
    await owner_scope.ambil_dokumen(request, "suppliers", supplier_id, tidak_ada="Supplier tidak ditemukan.")
    try:
        res = await reminder.set_schedule(supplier_id, payload.model_dump(), actor)
    except cbs.ContraBonError as exc:
        raise _fail(exc) from exc
    await audit(actor["name"], "supplier_invoice_exchange_set", "supplier", supplier_id,
                res["invoice_exchange"])
    return res


@router.get("/contra-bons/bank-line-candidates/{line_id}")
async def contra_bon_bank_candidates(line_id: str, request: Request,
                                     entity_id: str = "") -> Dict[str, Any]:
    """US8 — kontrabon yang pantas dilunasi oleh satu baris mutasi bank keluar."""
    await require_permission(request, "contra_bon", "view")
    # G1-E — baris mutasi bank milik PT yang ditugaskan ke pengguna
    await owner_scope.ambil_dokumen(request, "bank_statement_lines", line_id,
                                    tidak_ada="Baris mutasi bank tidak ditemukan.")
    try:
        return await cbs.bank_line_candidates(line_id, await _scope(request, entity_id))
    except cbs.ContraBonError as exc:
        raise _fail(exc) from exc


@router.post("/contra-bons/run-reminder")
async def contra_bon_run_reminder(request: Request) -> Dict[str, Any]:
    """Jalankan pengingat siklus SEKARANG (tanpa menunggu jadwal) — untuk uji & operasional."""
    actor = await require_permission(request, "contra_bon", "update")
    res = await reminder.job_contra_bon_reminder()
    await audit(actor["name"], "contra_bon_reminder_run", "contra_bon", "", res)
    return res


# ── Daftar & detail ───────────────────────────────────────────────────────────

@router.get("/contra-bons")
async def list_contra_bons(request: Request, entity_id: str = "", status: str = "",
                           supplier_id: str = "", q: str = "") -> List[Dict[str, Any]]:
    actor = await require_permission(request, "contra_bon", "view")
    rows = await cbs.list_contra_bons(await _scope(request, entity_id), entity_id,
                                      status=status, supplier_id=supplier_id, q=q, limit=None if status and status != "all" else 200)
    return [r if await _boleh_nominal(actor, r) else redact_contra_bon(r) for r in rows]


@router.get("/contra-bons/{cb_id}")
async def get_contra_bon(cb_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "contra_bon", "view")
    try:
        cb = await cbs._get(cb_id, await _scope(request))
    except cbs.ContraBonError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    dec = await cbs.decorate(cb)
    return {**dec, "akibat_tarik": await cbs.akibat_tarik(cb, actor)} if await _boleh_nominal(actor, dec) else redact_contra_bon(dec)


@router.get("/contra-bons/{cb_id}/receipt")
async def contra_bon_receipt(cb_id: str, request: Request) -> Dict[str, Any]:
    """US9 — data **Tanda Terima Kontrabon** (dipakai layar & mesin PDF)."""
    actor = await require_permission(request, "contra_bon", "view")
    try:
        cb = await cbs._get(cb_id, await _scope(request))
    except cbs.ContraBonError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    dec = await cbs.decorate(cb)
    receipts: List[Dict[str, Any]] = []
    for b in dec.get("bills", []):
        po_ids = [i for i in b.get("po_ids") or [b.get("po_id")] if i]
        if not po_ids:
            continue
        async for t in db.wms_tasks.find({"po_id": {"$in": po_ids}, "flow_type": "inbound"},
                                          {"_id": 0, "id": 1, "status": 1, "completed_at": 1}):
            receipts.append({"bill_number": b.get("bill_number", ""),
                             "po_number": b.get("po_number", ""),
                             "grn_task_id": t.get("id", ""), "status": t.get("status", ""),
                             "completed_at": t.get("completed_at", "")})
    if not await _boleh_nominal(actor, dec):   # G4-C R2 (I8-2, probe C3-P2) — per jenis, sama dengan rincian
        dec = redact_contra_bon(dec)
    return {"contra_bon": dec, "goods_receipts": receipts}


# ── Siklus ────────────────────────────────────────────────────────────────────

@router.post("/contra-bons")
async def create_contra_bon(payload: ContraBonCreate, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "contra_bon", "create")
    try:
        cb = await cbs.create(payload.model_dump(), actor, await _scope(request))
    except cbs.ContraBonError as exc:
        raise _fail(exc) from exc
    await audit(actor["name"], "contra_bon_created", "contra_bon", cb["id"], {
        "number": cb.get("number"), "supplier": cb.get("supplier_name"),
        "bills": len(cb.get("bills") or []),
        "net_payable": (cb.get("totals") or {}).get("net_payable")})
    return cb


@router.post("/contra-bons/{cb_id}/deductions")
async def add_deduction(cb_id: str, payload: ContraBonDeductionIn,
                        request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "contra_bon", "update")
    try:
        cb = await cbs.add_deduction(cb_id, payload.model_dump(), actor, await _scope(request))
    except cbs.ContraBonError as exc:
        raise _fail(exc) from exc
    await audit(actor["name"], "contra_bon_deduction_added", "contra_bon", cb_id, {
        "kind": payload.kind, "amount": float(payload.amount or 0), "ref_id": payload.ref_id})
    return cb


@router.delete("/contra-bons/{cb_id}/deductions/{ded_id}")
async def remove_deduction(cb_id: str, ded_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "contra_bon", "update")
    try:
        cb = await cbs.remove_deduction(cb_id, ded_id, actor, await _scope(request))
    except cbs.ContraBonError as exc:
        raise _fail(exc) from exc
    await audit(actor["name"], "contra_bon_deduction_removed", "contra_bon", cb_id,
                {"deduction_id": ded_id})
    return cb


@router.post("/contra-bons/{cb_id}/deductions/{ded_id}/tarik")
async def tarik_potongan(cb_id: str, ded_id: str, payload: ContraBonNoteIn, request: Request) -> Dict[str, Any]:
    """PP-13 (PG-521) — tarik satu potongan yang sudah diterapkan, dengan alasan (`contra_bon_service.tarik_potongan`). Izin sama dengan membayar
    dan membatalkan pembayarannya."""
    actor = await require_permission(request, "contra_bon", "pay")
    try:
        cb = await cbs.tarik_potongan(cb_id, ded_id, payload.model_dump(), actor, await _scope(request))
    except cbs.ContraBonError as exc:
        raise _fail(exc) from exc
    await audit(actor["name"], "contra_bon_deduction_withdrawn", "contra_bon", cb_id, {"number": cb.get("number"), "deduction_id": ded_id}, reason=payload.note)
    return cb


@router.post("/contra-bons/{cb_id}/decide")
async def decide_exception(cb_id: str, payload: ContraBonDecisionIn,
                           request: Request) -> Dict[str, Any]:
    """Keputusan BERLABEL atas satu selisih 3-way (INV-CB-03)."""
    actor = await require_permission(request, "contra_bon", "update")
    await _aps.guard_door("contra_bon_dispute", actor, collection="contra_bons", doc_id=cb_id)   # KP-T4
    try:
        cb = await cbs.decide(cb_id, payload.model_dump(), actor, await _scope(request))
    except cbs.ContraBonError as exc:
        raise _fail(exc) from exc
    await audit(actor["name"], "contra_bon_variance_decided", "contra_bon", cb_id, {
        "exception_key": payload.exception_key, "action": payload.action,
        "reason_code": payload.reason_code})
    return cb


@router.post("/contra-bons/{cb_id}/submit")
async def submit_contra_bon(cb_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "contra_bon", "update")
    try:
        cb = await cbs.submit(cb_id, actor, await _scope(request))
    except cbs.ContraBonError as exc:
        raise _fail(exc) from exc
    await audit(actor["name"], "contra_bon_submitted", "contra_bon", cb_id,
                {"number": cb.get("number")})
    return cb


@router.post("/contra-bons/{cb_id}/verify")
async def verify_contra_bon(cb_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "contra_bon", "verify")
    await _aps.guard_door("contra_bon_verify", actor, collection="contra_bons", doc_id=cb_id)   # KP-T4
    try:
        cb = await cbs.verify(cb_id, actor, await _scope(request))
    except cbs.ContraBonError as exc:
        raise _fail(exc) from exc
    await audit(actor["name"], "contra_bon_verified", "contra_bon", cb_id, {
        "number": cb.get("number"), "match": (cb.get("match_summary") or {}).get("status")})
    return cb


@router.post("/contra-bons/{cb_id}/approve")
async def approve_contra_bon(cb_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "contra_bon", "approve")
    try:
        cb = await cbs.approve(cb_id, actor, await _scope(request))
    except cbs.ContraBonError as exc:
        raise HTTPException(status_code=409 if isinstance(exc, cbs.ContraBonConflict) else 403, detail=str(exc)) from exc
    await audit(actor["name"], "contra_bon_approved", "contra_bon", cb_id, {
        "number": cb.get("number"),
        "net_payable": (cb.get("totals") or {}).get("net_payable")})
    return cb


@router.post("/contra-bons/{cb_id}/schedule")
async def schedule_contra_bon(cb_id: str, payload: ContraBonScheduleIn,
                              request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "contra_bon", "update")
    try:
        cb = await cbs.schedule(cb_id, payload.model_dump(), actor, await _scope(request))
    except cbs.ContraBonError as exc:
        raise _fail(exc) from exc
    await audit(actor["name"], "contra_bon_scheduled", "contra_bon", cb_id,
                {"planned": payload.planned_payment_date})
    return cb


@router.get("/contra-bons/{cb_id}/potongan-tersedia")
async def contra_bon_potongan(cb_id: str, request: Request, amount: float = 0, nota: Optional[float] = None, tanggal: str = "") -> Dict[str, Any]:
    """PP-13 (PG-519) — pratinjau form bayar kontrabon: uang muka dan nota debit pemasoknya yang belum menjadi potongan, dan usulannya untuk kas
    `amount` (`ap_payment_service.usulan_kontrabon`). Izin sama dengan membayarnya."""
    actor = await require_permission(request, "contra_bon", "pay")
    from services import ap_payment_service as aps
    from services.tanggal_hutang import tanggal as _tgl
    try:
        cb = await cbs._get(cb_id, await _scope(request))
    except cbs.ContraBonError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    await vk.periksa_izin_kontrabon(actor, cb, "pay")
    if not await _boleh_nominal(actor, cb):   # PK-17 — nominal hutang tidak dibuka lewat pratinjaunya
        return {"amount_hidden": True, "usulan": 0, "tersedia": 0, "nota_debit": {}, "ditahan": []}
    u = await aps.usulan_kontrabon(cb, amount, _tgl(tanggal), nota)
    return {k: v for k, v in u.items() if k != "versi"}


@router.post("/contra-bons/{cb_id}/pay")
async def pay_contra_bon(cb_id: str, payload: ContraBonPayIn,
                         request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "contra_bon", "pay")
    from services.ap_payment_service import ApPaymentError
    try:
        cb = await cbs.pay(cb_id, payload.model_dump(), actor, await _scope(request),
                           idempotency_key=(request.headers.get("Idempotency-Key") or "").strip())
    except (cbs.ContraBonError, ApPaymentError) as exc:
        raise _fail(exc) from exc
    await audit(actor["name"], "contra_bon_paid", "contra_bon", cb_id, {
        "number": cb.get("number"), "amount": float(payload.amount or 0),
        "status": cb.get("status")})
    return cb


@router.post("/contra-bons/{cb_id}/payments/{payment_id}/void")
async def void_contra_bon_payment(cb_id: str, payment_id: str, payload: ContraBonNoteIn,
                                  request: Request) -> Dict[str, Any]:
    """Perbaikan G4 (X-1) — batalkan satu pembayaran kontrabon: kas dibalik dan SEMUA tagihan yang dilunasinya terbuka
    lagi (`contra_bon_service.void_payment`). Izin sama dengan bayar (`contra_bon.pay`; Hutang Biaya + `expense_bill.pay`)."""
    actor = await require_permission(request, "contra_bon", "pay")
    try:
        cb = await cbs.void_payment(cb_id, payment_id, payload.model_dump(), actor, await _scope(request))
    except cbs.ContraBonError as exc:
        raise _fail(exc) from exc
    await audit(actor["name"], "contra_bon_payment_voided", "contra_bon", cb_id,
                {"number": cb.get("number"), "payment_id": payment_id}, reason=payload.note)
    return cb


@router.post("/contra-bons/{cb_id}/pay-from-bank-line/{line_id}")
async def pay_from_bank_line(cb_id: str, line_id: str, request: Request,
                             payload: Optional[ContraBonMutasiIn] = None) -> Dict[str, Any]:
    """US8 — bayar kontrabon dari baris mutasi bank keluar lalu tautkan barisnya (G-8)."""
    actor = await require_permission(request, "contra_bon", "pay")
    from services.ap_payment_service import ApPaymentError
    try:
        cb = await cbs.pay_from_bank_line(cb_id, line_id, actor, await _scope(request),
                                           payload.model_dump() if payload else None)
    except (cbs.ContraBonError, ApPaymentError) as exc:
        raise _fail(exc) from exc
    except ValueError as exc:                     # dari bank_recon_service
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    # Tinjauan akhir G3 (U-I2) — tautan yang gagal sesudah bayar tidak lagi melompati audit: layanan mengembalikan
    # `bank_line_error` (pembayaran tetap sah) dan jejaknya mencatat apakah mutasi tertaut.
    await audit(actor["name"], "contra_bon_paid_from_bank_line", "contra_bon", cb_id,
                {"line_id": line_id, "number": cb.get("number"), "linked": bool(cb.get("bank_line")),
                 "link_error": cb.get("bank_line_error") or ""})
    return cb


@router.post("/contra-bons/{cb_id}/dispute")
async def dispute_contra_bon(cb_id: str, payload: ContraBonNoteIn,
                             request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "contra_bon", "update")
    try:
        cb = await cbs.dispute(cb_id, payload.model_dump(), actor, await _scope(request))
    except cbs.ContraBonError as exc:
        raise _fail(exc) from exc
    await audit(actor["name"], "contra_bon_disputed", "contra_bon", cb_id,
                {"reason_code": payload.reason_code})
    return cb


@router.post("/contra-bons/{cb_id}/cancel")
async def cancel_contra_bon(cb_id: str, payload: ContraBonNoteIn,
                            request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "contra_bon", "update")
    try:
        cb = await cbs.cancel(cb_id, payload.model_dump(), actor, await _scope(request))
    except cbs.ContraBonError as exc:
        raise _fail(exc) from exc
    await audit(actor["name"], "contra_bon_cancelled", "contra_bon", cb_id,
                {"note": payload.note})
    return safe_doc(cb)
