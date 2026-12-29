"""Landed Cost router (Fase 5.4 — P0-5): voucher biaya tambahan → alokasi HPP roll.

Koleksi kanonik: `landed_cost_vouchers` (prefix `lcv_`, nomor `LCV-NNNNN`).
Lifecycle: draft → pending_approval → applied (→ paid) | cancelled.
Aplikasi ke HPP roll hanya saat APPROVE (manager+, SoD pembuat≠approver, idempotent).
"""
from typing import Any, Dict
from fastapi import APIRouter, HTTPException, Request
from pymongo import ReturnDocument
from db import db
from services import pintu_status
from dependencies import require_permission, current_user, audit
from entity_scope import assert_entity_access, entity_ctx, resolve_list_scope, guard_doc
from pagination import halaman_berstatus, is_paged
from core_utils import new_id, now_iso, safe_doc, DEFAULT_ENTITY_ID, timeline_entry, rupiah
from schemas import LandedCostCreate, LandedCostPaymentCreate, LandedCostDecision
from services.landed_cost_service import (
    next_voucher_number, total_cost_of, voucher_financials, resolve_target_rolls,
    compute_allocation, apply_allocation_to_rolls, build_landed_cost_context,
    attach_allocation_names, split_allocation, capitalization_of, with_treatment, preview_treatment,
    expensed_to_for, total_hutang,
    PAYABLE_VOUCHER_STATUSES, COST_CATEGORIES,
)

router = APIRouter(prefix="/api")

_DASAR = {"value": "nilai barang", "quantity": "panjang roll"}   # sebutan dasar pembagian di riwayat


def _hydrate(v: Dict[str, Any]) -> Dict[str, Any]:
    v["financials"] = voucher_financials(v)
    return v


# ── Landed cost context (pre-fill form) — STATIC sebelum route /{id} ───────────

@router.get("/purchase-orders/{po_id}/landed-cost-context")
async def po_landed_cost_context(po_id: str, request: Request) -> Dict[str, Any]:
    """Roll diterima dari PO + nilai dasar (untuk preview alokasi landed cost)."""
    await require_permission(request, "landed_cost", "view")
    po = safe_doc(await db.purchase_orders.find_one({"id": po_id}, {"_id": 0}))
    if not po:
        raise HTTPException(status_code=404, detail="Purchase Order tidak ditemukan")
    await guard_doc(request, "purchase_orders", po, strict=False)   # P18 AUTH-02 IDOR
    return await build_landed_cost_context(po)


# ── Payables summary (AP landed cost) — STATIC sebelum route /{id} ─────────────

@router.get("/landed-costs/payables/summary")
async def landed_cost_payables(request: Request, entity_id: str = None) -> Dict[str, Any]:
    """Ringkasan hutang biaya landed cost (voucher applied yang belum lunas)."""
    await require_permission(request, "landed_cost", "view")
    q = resolve_list_scope("landed_costs", {"status": {"$in": list(PAYABLE_VOUCHER_STATUSES)}}, await entity_ctx(request), entity_id)
    vouchers = await db.landed_cost_vouchers.find(q, {"_id": 0}).to_list(2000)
    total_outstanding = 0.0
    total_applied = 0.0
    by_provider: Dict[str, Dict[str, Any]] = {}
    rows = []
    for v in vouchers:
        fin = voucher_financials(v)
        total_applied += fin["grand_total"]
        out = fin["outstanding"]
        if out > 0.01:
            total_outstanding += out
            pid = v.get("provider_name") or "—"
            prov = by_provider.setdefault(pid, {"provider_name": pid, "outstanding": 0.0, "voucher_count": 0})
            prov["outstanding"] = round(prov["outstanding"] + out, 2)
            prov["voucher_count"] += 1
        rows.append({
            "voucher_id": v["id"], "voucher_number": v.get("voucher_number"),
            "provider_name": v.get("provider_name", "—"), "po_numbers": v.get("po_numbers", []),
            "status": v.get("status"), "total_cost": fin["total_cost"],
            "amount_paid": fin["amount_paid"], "outstanding": out,
            "payment_status": fin["payment_status"], "basis": v.get("basis", "value"),
            "roll_count": v.get("target_roll_count", 0),
        })
    rows.sort(key=lambda r: -r["outstanding"])
    return {
        "total_outstanding": round(total_outstanding, 2),
        "total_applied": round(total_applied, 2),
        "by_provider": sorted(by_provider.values(), key=lambda s: -s["outstanding"]),
        "vouchers": rows,
    }


# ── List & detail ─────────────────────────────────────────────────────────────

@router.get("/landed-costs")
async def list_landed_costs(
    request: Request, entity_id: str = None, status: str = None, po_id: str = None
) -> Any:
    """Daftar Landed Cost Voucher (filter entitas/status/PO)."""
    await require_permission(request, "landed_cost", "view")
    # FASE E-0 (L17) — dulu tanpa lapisan scoping: `?entity_id=` kosong = semua PT.
    ctx = await entity_ctx(request)
    query: Dict[str, Any] = resolve_list_scope("landed_costs", {}, ctx, entity_id)
    if po_id:
        query["po_ids"] = po_id
    if is_paged(request):
        hal = await halaman_berstatus(request, db.landed_cost_vouchers, query, status=status or "",
                                      cari=("voucher_number", "provider_name", "supplier_invoice_no", "po_numbers", "notes"))
        await attach_allocation_names(hal["items"])
        return {**hal, "items": [_hydrate(v) for v in hal["items"]]}
    if status:
        query["status"] = status
    vouchers = await db.landed_cost_vouchers.find(query, {"_id": 0}).sort("created_at", -1).to_list(300)
    await attach_allocation_names(vouchers)      # INV-UI-02: nama produk, bukan `prod_*`
    return [_hydrate(v) for v in vouchers]


@router.get("/landed-costs/{voucher_id}")
async def get_landed_cost(voucher_id: str, request: Request) -> Dict[str, Any]:
    """Detail satu Landed Cost Voucher + ringkasan keuangan."""
    await require_permission(request, "landed_cost", "view")
    v = safe_doc(await db.landed_cost_vouchers.find_one({"id": voucher_id}, {"_id": 0}))
    if not v:
        raise HTTPException(status_code=404, detail="Biaya masuk tidak ditemukan")
    assert_entity_access(v, "landed_costs", await entity_ctx(request))   # FASE E-0 (L17)
    await attach_allocation_names([v])           # INV-UI-02: nama produk, bukan `prod_*`
    return _hydrate(v)


# ── Create ────────────────────────────────────────────────────────────────────

@router.post("/landed-costs")
async def create_landed_cost(payload: LandedCostCreate, request: Request) -> Dict[str, Any]:
    """Buat voucher landed cost dari 1+ PO + baris biaya. Hitung preview alokasi.
    submit_now=True → langsung submit (pending_approval)."""
    actor = await require_permission(request, "landed_cost", "create")
    if not payload.po_ids:
        raise HTTPException(status_code=400, detail="Minimal 1 PO referensi.")
    cost_lines = [{"category": (c.category if c.category in COST_CATEGORIES else "other"),
                   "description": c.description, "amount": round(float(c.amount or 0), 2)}
                  for c in (payload.cost_lines or []) if float(c.amount or 0) > 0]
    if not cost_lines:
        raise HTTPException(status_code=400, detail="Minimal 1 baris biaya dengan nominal > 0.")
    total_cost = total_cost_of(cost_lines)

    pos = await db.purchase_orders.find({"id": {"$in": payload.po_ids}}, {"_id": 0}).to_list(100)
    if len(pos) != len(set(payload.po_ids)):
        raise HTTPException(status_code=404, detail="Sebagian PO tidak ditemukan.")
    for po in pos:
        await guard_doc(request, "purchase_orders", po, not_found="Sebagian PO tidak ditemukan.")
    entity_id = pos[0].get("entity_id") or payload.entity_id or DEFAULT_ENTITY_ID
    if any((p.get("entity_id") or entity_id) != entity_id for p in pos) or (payload.entity_id and payload.entity_id != entity_id):
        raise HTTPException(status_code=400, detail="PT biaya masuk mengikuti PO-nya, dan semua PO harus dari PT yang sama.")
    po_numbers = [p.get("po_number", "") for p in pos]

    # PP-12 — penyedia, nomor faktur, tanggal, jatuh tempo, dan PPN diperiksa aturan yang sama dengan tagihan lain (PG-531, PG-1116).
    from services import isi_tagihan as isi
    penyedia = await isi.pihak(payload.supplier_id)
    if payload.supplier_id and not penyedia:
        raise HTTPException(status_code=400, detail="Penyedia jasa tidak ditemukan di data pemasok.")
    nama_penyedia = (penyedia.get("name") or payload.provider_name or "").strip()
    from services import group_partner_service as _grp   # PT grup menagih lewat Antar Entitas, juga bila namanya hanya diketik
    await _grp.assert_supplier_not_group_entity(penyedia or {"name": nama_penyedia}, doc_label="Biaya masuk")
    kepala = await isi.kepala(entity_id=entity_id, pihak_id=payload.supplier_id, nama_pihak=nama_penyedia, nomor=payload.supplier_invoice_no,
                              tanggal=payload.voucher_date, jatuh_tempo_isian=payload.due_date, koleksi="landed_cost_vouchers")
    kepala.pop("pihak")
    tgl, ppn = kepala.pop("bill_date"), float(payload.ppn_amount or 0)
    pajak = await isi.pajak(entity_id, tgl, isi.sen(total_cost), ppn=ppn or None, tax_mode="ppn" if ppn else "non_ppn", pemasok=penyedia)
    pajak.pop("net_amount")
    from services import mungkin_kembar   # PP-15 (PG-820) — tanpa nomor faktur, atau nilainya sama: ditanya dulu
    await mungkin_kembar.tanya_tagihan(entity_id=entity_id, pihak_id=payload.supplier_id, nama=nama_penyedia, nomor=payload.supplier_invoice_no, tanggal=tgl,
                                       nilai=pajak["grand_total"])

    basis = payload.basis if payload.basis in ("value", "quantity") else "value"
    rolls = await resolve_target_rolls(payload.po_ids, entity_id)
    if not rolls:
        raise HTTPException(status_code=400,
                            detail="PO terpilih belum memiliki roll diterima (GR). Selesaikan penerimaan dulu.")
    preview = compute_allocation(rolls, total_cost, basis)

    voucher_number = await next_voucher_number(entity_id)   # KP-T5 — PT dokumen (N1)
    actor_name = payload.created_by or actor.get("name", "Admin")
    timeline = [timeline_entry("created", "Biaya masuk dibuat", actor_name,
                               f"{len(cost_lines)} biaya · {rupiah(total_cost)} · {preview['roll_count']} roll · dibagi menurut {_DASAR.get(preview['basis'], preview['basis'])}")]
    voucher = {
        "id": new_id("lcv"),
        "voucher_number": voucher_number,
        "provider_name": nama_penyedia, "supplier_id": payload.supplier_id,
        **kepala, **pajak,
        "po_ids": list(payload.po_ids),
        "po_numbers": po_numbers,
        "entity_id": entity_id,
        "basis": basis,
        "effective_basis": preview["basis"],
        "cost_lines": cost_lines,
        "total_cost": total_cost,
        "voucher_date": tgl,
        "target_roll_count": preview["roll_count"],
        # PK-26 — pratinjau memuat golongan roll (`treatment`) untuk tampilan; persetujuan menghitung ulang.
        "allocation_preview": preview_treatment(rolls, preview["allocations"]),
        "allocations": [],
        # lifecycle
        "status": "draft",
        "approval_required": True,
        "required_approval_role": "manager",
        "approval_status": "not_required",
        "approved_by": "", "approved_at": "", "applied_at": "",
        # AP
        "amount_paid": 0.0,
        "payment_status": "n/a",
        "payments": [],
        "notes": payload.notes,
        "timeline": timeline,
        "created_by": actor_name,
        "created_by_id": actor.get("id", ""),
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    voucher["pihak_kunci"] = isi.kunci_nama(nama_penyedia) or payload.supplier_id or voucher["id"]   # tanpa nama: tidak sama dengan siapa pun
    await isi.lahirkan_biaya_masuk(voucher)
    # FASE G-4 — voucher biaya masuk menaut ke SEMUA PO yang dibebaninya.
    from services import doc_refs_service as _refs
    for _poid in voucher.get("po_ids") or []:
        await _refs.safe_link(("landed_cost", voucher["id"]), ("purchase_order", _poid),
                              "parent", note="biaya masuk untuk PO")
    await audit(actor["name"], "landed_cost_created", "landed_cost", voucher["id"], {
        "voucher_number": voucher_number, "po_numbers": po_numbers, "total_cost": total_cost})

    if payload.submit_now:
        return await _do_submit(voucher["id"], actor)
    return _hydrate(safe_doc(voucher))


# ── Submit / approve(apply) / reject ──────────────────────────────────────────

async def _do_submit(voucher_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    v = await db.landed_cost_vouchers.find_one({"id": voucher_id}, {"_id": 0})
    if not v:
        raise HTTPException(status_code=404, detail="Biaya masuk tidak ditemukan")
    if v.get("status") != "draft":
        raise HTTPException(status_code=409, detail="Biaya masuk ini sudah dikirim atau selesai, jadi tidak bisa dikirim lagi.")
    updated = await pintu_status.ambil(
        "landed_cost_vouchers", {"id": voucher_id},
        {"$set": {"status": "pending_approval", "approval_status": "pending", "updated_at": now_iso()},
         "$push": {"timeline": timeline_entry(
             "submitted_for_approval", "Dikirim untuk disetujui", actor.get("name", ""),
             "Harga pokok roll berubah sesudah disetujui")}}, hanya_dari="draft")
    await audit(actor["name"], "landed_cost_submitted", "landed_cost", voucher_id,
                {"voucher_number": v.get("voucher_number"), "to": "pending_approval"})
    return _hydrate(safe_doc(updated))


@router.post("/landed-costs/{voucher_id}/submit")
async def submit_landed_cost(voucher_id: str, request: Request) -> Dict[str, Any]:
    """Submit voucher → pending_approval (selalu butuh approval karena ubah HPP)."""
    actor = await require_permission(request, "landed_cost", "update")
    await guard_doc(request, "landed_cost_vouchers", await db.landed_cost_vouchers.find_one({"id": voucher_id}, {"_id": 0}),
                    not_found="Biaya masuk tidak ditemukan")  # KN-B33
    return await _do_submit(voucher_id, actor)


@router.post("/landed-costs/{voucher_id}/approve")
async def approve_landed_cost(voucher_id: str, request: Request) -> Dict[str, Any]:
    """Approve → ALOKASIKAN landed cost ke HPP roll (manager+, SoD, idempotent)."""
    actor = await current_user(request)
    v = await db.landed_cost_vouchers.find_one({"id": voucher_id}, {"_id": 0})
    await guard_doc(request, "landed_cost_vouchers", v, not_found="Biaya masuk tidak ditemukan")  # KN-B33
    if v.get("status") != "pending_approval":
        raise HTTPException(status_code=409, detail="Biaya masuk ini tidak sedang menunggu persetujuan.")
    # KP-T4 (PR-05) — izin `landed_cost.approve` + Aturan Persetujuan (dulu hanya peringkat, tanpa izin).
    from services import approval_policy_service as _aps
    await _aps.assert_can_decide("landed_cost", v.get("entity_id"), float(v.get("total_cost") or 0), actor)
    # KF-T6 — pembuat ≠ penyetuju dari `kontrol.biaya_masuk.*` (satu pembantu).
    from services import dual_control as _dc
    await _dc.tolak_bila_pelaku_sama("biaya_masuk", v, actor, v.get("entity_id", ""),
                                     nominal=float(v.get("total_cost") or 0), pengaju=[v.get("created_by_id")])
    # PK-37 (K-03) — PERIKSA periode buku hari ini sebelum HPP roll diubah.
    from services.book_date import periksa_periode_dokumen_409
    await periksa_periode_dokumen_409(v.get("entity_id") or DEFAULT_ENTITY_ID, None, jenis="biaya masuk (landed cost)")
    # Recompute alokasi terhadap kondisi roll TERKINI (anti-drift), lalu terapkan.
    rolls = await resolve_target_rolls(v.get("po_ids", []), v.get("entity_id", ""))
    if not rolls:
        raise HTTPException(status_code=400, detail="Tidak ada roll target untuk dialokasi (mungkin sudah dihapus).")
    alloc = compute_allocation(rolls, v.get("total_cost", 0), v.get("basis", "value"))
    # PK-26 (IV-01, K-05) — PERIKSA: nominal dipecah menurut golongan roll SEBELUM biaya roll dinaikkan (persediaan →
    # 1-1300, di makloon → 1-1350, sudah keluar → beban menurut `inventory.landed_cost_porsi_terjual` PT voucher).
    # Hitungan rusak → 409 tanpa tulisan. Potretnya (`capitalization`) ditulis bersama status `applied` (`02` D3).
    expensed_to = await expensed_to_for(v.get("entity_id") or DEFAULT_ENTITY_ID)
    try:
        split = split_allocation(rolls, alloc["allocations"], alloc["allocated_total"])
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    capitalization = capitalization_of(split, expensed_to)
    allocations = with_treatment(alloc["allocations"], split)
    # INV-ATOMIC-01 — klaim voucher (masih pending approval) SESUDAH validasi, sebelum HPP roll
    # ditulis: klik ganda / dua approver → satu 409, bukan alokasi dobel ke roll.
    from services import atomic_claim as _saga
    from services import niat
    n = {"basis": alloc["basis"], "roll_count": alloc["roll_count"], "allocated_total": alloc["allocated_total"],
         "allocations": allocations, "capitalization": capitalization, "pelaku": niat.pelaku(actor)}
    await _saga.claim("landed_cost_vouchers", voucher_id, "landed_cost_approve",
                      precondition={"status": v.get("status")}, actor=actor["name"], niat=n)
    return _hydrate(await _bebankan(v, n))


async def _bebankan(v: Dict[str, Any], n: Dict[str, Any]) -> Dict[str, Any]:
    """Sesudah voucher diklaim: harga pokok roll naik (sekali per roll per voucher) → voucher `applied`, kunci lepas → jurnal.
    `n` = hitungan yang disetujui, tersimpan di kuncinya; diteruskan dari hitungan itu bila prosesnya mati (G7-T3)."""
    from services import atomic_claim as _saga
    voucher_id, alloc, allocations, capitalization = v["id"], n, n["allocations"], n["capitalization"]
    actor = {"name": "", **n["pelaku"]}
    try:
        applied_count = await apply_allocation_to_rolls(v["voucher_number"], allocations)
    except Exception as exc:  # noqa: BLE001
        await _saga.mark_failed("landed_cost_vouchers", voucher_id, str(exc))
        raise
    updated = await db.landed_cost_vouchers.find_one_and_update(
        {"id": voucher_id, "status": "pending_approval"},
        {**_saga.finish_set({"status": "applied", "approval_status": "approved",
                             "approved_by": actor["name"], "approved_by_id": actor.get("id", ""), "approved_at": now_iso(), "applied_at": now_iso(),
                             "effective_basis": alloc["basis"], "allocations": allocations,
                             "target_roll_count": alloc["roll_count"],
                             # PK-18 — nominal yang dikapitalisasi disimpan: ulang posting memakai angka yang sama
                             # PK-26 — beserta pecahannya (`capitalization`): jurnal & ulang posting dari potret ini
                             "allocated_total": alloc["allocated_total"], "capitalization": capitalization,
                             "gl_status": "pending",
                             "payment_status": "unpaid", "updated_at": now_iso()}),
         "$push": {"timeline": timeline_entry(
             "applied", "Disetujui dan dibebankan ke harga pokok roll", actor["name"],
             f"{applied_count} roll · {rupiah(alloc['allocated_total'])} · dibagi menurut {_DASAR.get(alloc['basis'], alloc['basis'])}")}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if updated is None:   # kuncinya dilepas admin lalu voucher diputus di tempat lain
        raise HTTPException(status_code=409, detail="Biaya masuk ini tidak sedang menunggu persetujuan.")
    # S#074 (LC-APPLY-GL): jurnal landed cost — PK-26: Dr Persediaan / Dr WIP makloon / Dr HPP|biaya masuk (porsi roll
    # keluar) / Cr Hutang dari `capitalization` tersimpan. PK-18 — lewat pintu tahan-gagal:
    # HPP roll sudah berubah, jadi jurnal gagal tidak membatalkan voucher dan tidak 500 (tampil di Posting Gagal).
    from services import gl_service
    jr = await gl_service.post_durable(
        "landed_cost_vouchers", voucher_id,
        lambda: gl_service.post_landed_cost(updated, amount=alloc["allocated_total"],
                                            label=v.get("voucher_number", voucher_id)),
        source_type="landed_cost", source_id=voucher_id)
    updated.update({"gl_status": jr["gl_status"], "gl_error": jr["gl_error"],
                    "journal_entry_id": jr["journal_entry_id"]})
    await audit(actor["name"], "landed_cost_applied", "landed_cost", voucher_id, {
        "voucher_number": v.get("voucher_number"), "rolls": applied_count,
        "allocated": alloc["allocated_total"], "basis": alloc["basis"], "capitalization": capitalization})
    return safe_doc(updated)


async def lanjutkan_setujui(doc: Dict[str, Any], actor: Dict[str, Any]) -> Any:
    """G7-T3 — pelanjut `landed_cost_approve`."""
    from services import niat
    return await niat.teruskan("landed_cost_vouchers", doc, "landed_cost_approve", _bebankan)


@router.post("/landed-costs/{voucher_id}/reject")
async def reject_landed_cost(voucher_id: str, payload: LandedCostDecision, request: Request) -> Dict[str, Any]:
    """Tolak voucher yang menunggu persetujuan → cancelled (tidak ubah HPP)."""
    actor = await current_user(request)
    v = await db.landed_cost_vouchers.find_one({"id": voucher_id}, {"_id": 0})
    await guard_doc(request, "landed_cost_vouchers", v, not_found="Biaya masuk tidak ditemukan")  # KN-B33
    if v.get("status") != "pending_approval":
        raise HTTPException(status_code=409, detail="Biaya masuk ini tidak sedang menunggu persetujuan.")
    from services import approval_policy_service as _aps   # KP-T4 (PR-05) — izin `landed_cost.reject` + Aturan
    await _aps.assert_can_decide("landed_cost", v.get("entity_id"), float(v.get("total_cost") or 0), actor,
                                 action="reject")
    updated = await pintu_status.ambil(
        "landed_cost_vouchers", {"id": voucher_id},
        {"$set": {"status": "cancelled", "approval_status": "rejected",
                  "rejected_by": actor["name"], "rejection_reason": payload.notes,
                  "rejected_at": now_iso(), "updated_at": now_iso()},
         "$push": {"timeline": timeline_entry("rejected", "Biaya masuk ditolak", actor["name"], payload.notes or "")}},
        hanya_dari="pending_approval")
    await audit(actor["name"], "landed_cost_rejected", "landed_cost", voucher_id,
                {"voucher_number": v.get("voucher_number"), "reason": payload.notes})
    return _hydrate(safe_doc(updated))


# ── Pay (opsional, setelah applied) ───────────────────────────────────────────

@router.post("/landed-costs/{voucher_id}/pay")
async def pay_landed_cost(voucher_id: str, payload: LandedCostPaymentCreate, request: Request) -> Dict[str, Any]:
    """Bayar voucher landed cost (kas keluar) → cash_transaction(out, ref_type=landed_cost)."""
    actor = await require_permission(request, "landed_cost", "pay")
    v = await db.landed_cost_vouchers.find_one({"id": voucher_id}, {"_id": 0})
    await guard_doc(request, "landed_cost_vouchers", v, not_found="Biaya masuk tidak ditemukan")  # KN-B33
    if v.get("status") not in ("applied",):
        raise HTTPException(status_code=400, detail="Biaya masuk hanya bisa dibayar sesudah disetujui dan selama belum lunas.")
    amount = round(float(payload.amount or 0), 2)
    if amount <= 0:
        raise HTTPException(status_code=400, detail="Isi nilai pembayaran.")
    fin = voucher_financials(v)
    if amount > fin["outstanding"] + 0.01:
        raise HTTPException(status_code=400,
                            detail=f"Pembayaran {rupiah(amount)} melebihi sisa {rupiah(fin['outstanding'])}.")
    # PM-T1 — cara bayar dari daftar induk (kata lama → kode kanonik; tak dikenal / nonaktif → 400) sebelum kas lahir.
    from services.payment_method_service import kode_400 as _cara_bayar
    payload.method = await _cara_bayar(v.get("entity_id") or DEFAULT_ENTITY_ID, payload.method or "transfer",
                                       arah="keluar")
    # PK-20 (SL-11, `02` §3.4 N1) — kas milik PT VOUCHER; `entity_id` & `cash_type` isi permintaan diabaikan. Rekening
    # (isian baru `account_id`; kosong = rekening tunggal PT jenis kas itu) diperiksa SEBELUM klaim/kas.
    cash_entity = v.get("entity_id") or DEFAULT_ENTITY_ID
    # PK-37 (K-03) — PERIKSA periode tanggal bayar sebelum kas lahir.
    from services.book_date import periksa_periode_dokumen_409
    await periksa_periode_dokumen_409([cash_entity], payload.paid_at or None, jenis="pembayaran")
    from services import cash_ledger
    rek = await cash_ledger.periksa_rekening(cash_entity, getattr(payload, "account_id", "") or "",
                                             payload.cash_type if payload.cash_type in ("kas_kecil", "kas_besar")
                                             else "kas_besar")
    # INV-ATOMIC-01 — klaim voucher (status applied) SESUDAH validasi sisa, sebelum kas lahir:
    # dua pembayaran bersamaan tidak boleh sama-sama lolos cek sisa → satu 409.
    from services import atomic_claim as _saga
    from services import niat
    pay_id = new_id("pay")
    from services import uang_keluar   # PP-14 — aturan orang kedua bayar hutang, sama dengan bayar tagihan
    await uang_keluar.periksa(
        "bayar_hutang", v, actor, entity_id=cash_entity, nominal=round(float(v.get("amount_paid") or 0) + amount, 2), nominal_kini=amount,
        pengaju=[v.get("approved_by_id") or v.get("approved_by")], sebab="Anda yang menyetujui biaya masuknya", izin=(("landed_cost", "pay"),),
        pihak=v.get("supplier_id") or v.get("provider_name") or "", kunci=pay_id,
        rujukan=[("landed_cost_vouchers", {"id": voucher_id, "payments.id": pay_id}), ("landed_cost_vouchers", {"id": voucher_id, "saga_lock.niat.pay_id": pay_id})])
    n = {"pay_id": pay_id, "amount": amount, "method": payload.method, "notes": payload.notes,
         "paid_at": payload.paid_at or "", "account_id": rek["account_id"], "cash_type": rek["cash_type"],
         "pelaku": niat.pelaku(actor)}
    await _saga.claim("landed_cost_vouchers", voucher_id, "landed_cost_pay",
                      precondition={"status": "applied"}, actor=actor["name"], niat=n)
    return await _catat_bayar(v, n)


async def lanjutkan_bayar(doc: Dict[str, Any], actor: Dict[str, Any]) -> Any:
    """G7-T3 — pelanjut `landed_cost_pay`."""
    from services import niat
    return await niat.teruskan("landed_cost_vouchers", doc, "landed_cost_pay", _catat_bayar)


async def _catat_bayar(v: Dict[str, Any], n: Dict[str, Any]) -> Dict[str, Any]:
    """Sesudah voucher diklaim: satu kas (id tetap dari pembayarannya) → pembayaran tercatat, kunci lepas. Aman diulang."""
    from services import atomic_claim as _saga
    from services import cash_ledger
    voucher_id, pay_id, amount, actor = v["id"], n["pay_id"], n["amount"], {"name": "", **n["pelaku"]}
    gl_error = ""
    try:
        # S#074 (LC-PAY): jurnal Dr Hutang / Cr Kas di buku PT voucher — lewat pembuat kas (pintu tahan-gagal).
        cash_doc = await cash_ledger.create_cash(
            entity_id=v.get("entity_id") or DEFAULT_ENTITY_ID, direction="out", amount=amount, ref_type="landed_cost",
            ref_id=voucher_id, seq=pay_id, account_id=n["account_id"], cash_type=n["cash_type"], txn_date=n["paid_at"],
            category="pembelian", actor=actor["name"],
            description=f"Pembayaran {v.get('voucher_number')} — landed cost {v.get('provider_name','')} ({n['method']})")
    except cash_ledger.CashPostingError as exc:
        # Pembayaran tetap tercatat (uangnya keluar); kas `failed` tampil di Posting Gagal.
        cash_doc, gl_error = exc.txn, exc.error
    except Exception as exc:  # noqa: BLE001
        await _saga.mark_failed("landed_cost_vouchers", voucher_id, str(exc))
        raise
    payment = {
        "id": pay_id, "amount": amount, "method": n["method"],
        "cash_txn_id": cash_doc["id"], "cash_txn_number": cash_doc["number"],
        "cash_type": cash_doc.get("cash_type", ""), "account_id": cash_doc.get("account_id", ""),
        "gl_status": cash_doc.get("gl_status", ""), "notes": n["notes"],
        "paid_by": actor["name"], "paid_by_id": actor.get("id", ""), "paid_at": n["paid_at"] or now_iso(),
    }
    new_paid = round(float(v.get("amount_paid", 0) or 0) + amount, 2)
    new_pay_status = "paid" if new_paid + 0.01 >= total_hutang(v) else "partial"
    new_status = "paid" if new_pay_status == "paid" else "applied"
    await db.landed_cost_vouchers.update_one(
        {"id": voucher_id},
        {"$inc": {"amount_paid": amount},
         **_saga.finish_set({"status": new_status, "payment_status": new_pay_status, "updated_at": now_iso()}),
         "$push": {"payments": payment, "timeline": timeline_entry(
             "paid", "Pembayaran dicatat", actor["name"],
             f"{rupiah(amount)} via {n['method']} ({cash_doc.get('number', '')})")}})
    await audit(actor["name"], "landed_cost_payment", "landed_cost", voucher_id,
                {"voucher_number": v.get("voucher_number"), "amount": amount, "cash": cash_doc["number"]})
    updated = await db.landed_cost_vouchers.find_one({"id": voucher_id}, {"_id": 0})
    out = _hydrate(safe_doc(updated))
    if gl_error:   # PK-20 — jawaban 200 memberi tahu layar bahwa jurnal kas pembayaran ini menunggu diulang
        out["payment_gl_status"], out["payment_gl_error"] = "failed", gl_error
    return out


@router.post("/landed-costs/{voucher_id}/cancel")
async def cancel_landed_cost(voucher_id: str, payload: LandedCostDecision, request: Request) -> Dict[str, Any]:
    """Batalkan voucher (hanya draft/pending_approval; setelah applied tidak bisa)."""
    actor = await require_permission(request, "landed_cost", "update")
    v = await db.landed_cost_vouchers.find_one({"id": voucher_id}, {"_id": 0})
    await guard_doc(request, "landed_cost_vouchers", v, not_found="Biaya masuk tidak ditemukan")  # KN-B33
    if v.get("status") not in ("draft", "pending_approval"):
        raise HTTPException(status_code=409,
                            detail="Biaya masuk ini sudah dibebankan ke harga pokok roll, jadi tidak bisa dibatalkan.")
    updated = await pintu_status.ambil(
        "landed_cost_vouchers", {"id": voucher_id},
        {"$set": {"status": "cancelled", "cancelled_by": actor["name"],
                  "cancel_reason": payload.notes, "cancelled_at": now_iso(), "updated_at": now_iso()},
         "$push": {"timeline": timeline_entry("cancelled", "Biaya masuk dibatalkan", actor["name"], payload.notes or "")}},
        hanya_dari=v["status"])
    await audit(actor["name"], "landed_cost_cancelled", "landed_cost", voucher_id,
                {"voucher_number": v.get("voucher_number")})
    return _hydrate(safe_doc(updated))
