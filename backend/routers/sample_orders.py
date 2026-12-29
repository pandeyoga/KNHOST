"""REVISI SAMPEL (klien 17 Sep) — Pesanan Sample (SOS-) terpisah dari SO roll biasa.

Alur: POS (sales pilih "Order Sample", gratis/berbayar) → berbayar: persetujuan pembayaran
Finance/Admin Sample → Admin Sample meneruskan ke gudang (confirm → tugas `sample_cut`)
→ gudang pindai roll RFID, potong, catat panjang → packing → kirim / diambil.
Dokumennya tetap di koleksi `sales_orders` (order_type="sample") supaya gudang, SJ, dan
riwayat pelanggan memakai mesin yang sama; yang berbeda: nomor, penyetuju, meja kerja.
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from core_utils import now_iso, safe_doc, strip_cost_fields
from db import db
from dependencies import audit, has_permission, require_permission
from entity_scope import assert_active_entity_access, entity_ctx, resolve_list_scope
from services import sales_ownership, so_approvals
from services import pintu_status
from services import fulfillment_status
from services.sales_order_helpers import norm_backorder, so_transition
from services.sample_sale_service import SAMPLE_LIMITS
from services.work_desk_service import _age_days, _lines_of, _queue, _row
from services.data_scope import own_scoped  # PR-T4 — cakupan data peran

router = APIRouter(prefix="/api")

ACTIVE = ["waiting_approval", "approved", "confirmed", "partially_picked", "picked", "partially_shipped", "shipped"]


class NoteIn(BaseModel):
    note: str = ""


def _base_q(ctx, entity_id: Optional[str]) -> Dict[str, Any]:
    return resolve_list_scope("sales_orders", {"order_type": "sample"}, ctx, entity_id)


async def _load(order_id: str, request: Request) -> Dict[str, Any]:
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    if not order:
        raise HTTPException(status_code=404, detail="Pesanan sample tidak ditemukan")
    if order.get("order_type") != "sample":
        raise HTTPException(status_code=400, detail=f"{order.get('number')} bukan pesanan sample — gunakan alur SO biasa.")
    # KN-A07 — kembali ke penjaga KETAT (aktif), seketat daftarnya (R-3a).
    assert_active_entity_access(order, "sales_orders", await entity_ctx(request))
    return order


@router.get("/sample-orders/limits")
async def sample_limits(request: Request) -> Dict[str, Any]:
    await require_permission(request, "order", "view")
    return SAMPLE_LIMITS


class SoftIn(BaseModel):
    product_id: str


@router.get("/sample-orders/kinds")
async def sample_kinds(request: Request) -> Dict[str, Any]:
    await require_permission(request, "order", "view")
    from services.sample_sale_service import SAMPLE_KINDS, catalogue_qty
    q = await catalogue_qty((await entity_ctx(request)).active_entity_id)   # KF-T7 — isi katalog PT aktif
    return {"kinds": SAMPLE_KINDS, "catalogue": {"base_qty": q["base"], "soft_qty": q["soft"], "unit": "yard"}}


@router.get("/sample-orders/catalogue/preview")
async def catalogue_preview(request: Request, template_id: str, soft_product_id: str = "", entity_id: str = None) -> Dict[str, Any]:
    """L06 LN-060 — komposisi catalogue: 1 yd tiap warna TERSEDIA + 2 yd satu warna soft (komponen terpisah)."""
    await require_permission(request, "sample_order", "create")
    from services.sample_sale_service import build_catalogue
    ctx = await entity_ctx(request)
    ent = entity_id if entity_id and entity_id != "all" else ctx.active_entity_id
    return await build_catalogue(template_id, ent, soft_product_id)


@router.get("/sample-orders/catalogue/templates")
async def catalogue_templates(request: Request, entity_id: str = None) -> List[Dict[str, Any]]:
    """Hanya artikel yang punya stok bebas ≥1 yd milik badan usaha ini di lokasi catalogue."""
    await require_permission(request, "sample_order", "create")
    from services.sample_sale_service import catalogue_templates_for
    ctx = await entity_ctx(request)
    ent = entity_id if entity_id and entity_id != "all" else ctx.active_entity_id
    return await catalogue_templates_for(ent)


@router.post("/sample-orders/{order_id}/catalogue/soft")
async def catalogue_soft(order_id: str, payload: SoftIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "sample_order", "create")
    order = await _load(order_id, request)
    sales_ownership.assert_may_open(order, actor)     # pagar pemilik yang sama dengan rincian & batal
    from services.cutting_service import change_catalogue_soft
    out = await change_catalogue_soft(order, payload.product_id, actor)
    await audit(actor["name"], "catalogue_soft_changed", "sales_order", order_id, {"soft": payload.product_id})
    return out


@router.get("/sample-orders")
async def list_sample_orders(request: Request, status: str = None, entity_id: str = None,
                             mine: Optional[bool] = None, customer_id: str = None, limit: int = 300,
                             skip: int = 0, cari: str = "") -> Any:
    """FIX-7 (B3b LST-01) — `skip`/`limit` (bawaan 300 = batas lama, maks 500) + jumlah sungguhan di header
    `X-Total-Count`/`X-Truncated` (dulu terpotong 300 diam-diam). Array tetap (kompatibel)."""
    actor = await require_permission(request, "sample_order", "view")
    q = _base_q(await entity_ctx(request), entity_id)
    if status:
        parts = [s.strip() for s in status.split(",") if s.strip()]
        q["status"] = parts[0] if len(parts) == 1 else {"$in": parts}
    if customer_id:
        q["customer_id"] = customer_id
    q = sales_ownership.apply_scope(q, actor, mine)
    from pagination import build_search, clamp_limit, merge_query, window_meta, window_headers
    if cari.strip():
        from services.cari_dokumen import id_barang
        q = merge_query(q, {"$or": [*build_search(cari, ("number", "customer_name", "sales_name"))["$or"], {"items.product_id": {"$in": await id_barang(cari)}}]})
    lim, sk = clamp_limit(limit, 300, 500), clamp_limit(skip, 0, 10 ** 7, minimum=0)
    total = await db.sales_orders.count_documents(q)
    rows = await db.sales_orders.find(q, {"_id": 0}).sort([("created_at", -1), ("id", -1)]).skip(sk).limit(lim).to_list(lim)
    out = strip_cost_fields([norm_backorder(safe_doc(o)) for o in rows], actor.get("role"))
    from fastapi.encoders import jsonable_encoder
    from starlette.responses import JSONResponse
    return JSONResponse(jsonable_encoder(out), headers=window_headers(window_meta(total, len(out), sk, lim)))


@router.get("/sample-orders/stats/summary")
async def sample_stats(request: Request, entity_id: str = None, mine: Optional[bool] = None) -> Dict[str, Any]:
    actor = await require_permission(request, "sample_order", "view")
    q = sales_ownership.apply_scope(_base_q(await entity_ctx(request), entity_id), actor, mine)
    rows = await db.sales_orders.find(q, {"_id": 0, "status": 1, "sample_billing": 1, "grand_total": 1}).to_list(2000)
    by_status: Dict[str, int] = {}
    for r in rows:
        by_status[r.get("status", "")] = by_status.get(r.get("status", ""), 0) + 1
    return {"total": len(rows), "by_status": by_status,
            "free": sum(1 for r in rows if r.get("sample_billing") == "free"),
            "paid": sum(1 for r in rows if r.get("sample_billing") == "paid"),
            "paid_value": round(sum(float(r.get("grand_total") or 0) for r in rows
                                     if r.get("sample_billing") == "paid" and r.get("status") != "cancelled"), 2)}


def _rows(docs: List[Dict[str, Any]], action: str, kind: str) -> List[Dict[str, Any]]:
    out = []
    for o in docs:
        items = o.get("items") or []
        sub = " · ".join(f"{i.get('product_name')} {float(i.get('quantity') or 0):g} {i.get('unit') or ''}" for i in items)
        cut = sum(1 for i in items if i.get("sample_cut_status") == "cut")
        out.append(_row(ref_type="sample_order", ref_id=o["id"], number=o.get("number", ""), title=o.get("customer_name", "—"),
                        subtitle=f"{'GRATIS' if o.get('sample_billing') == 'free' else 'BERBAYAR'} · {sub}" + (f" · dipotong {cut}/{len(items)}" if cut else ""),
                        value=float(o.get("grand_total") or 0), age_days=_age_days(o.get("updated_at") or o.get("created_at")),
                        at=o.get("updated_at") or o.get("created_at") or "", entity_id=o.get("entity_id", ""),
                        badge=("bayar ditolak" if so_approvals.bayar_sampel_ditolak(o) else "persetujuan ulang" if o.get("sample_payment_status") == "reapproval_required"
                               else o.get("status", "")),
                        action=action, action_kind=kind,
                        extra={"status": o.get("status") or "", "sales_name": o.get("sales_name"), "fulfillment_method": o.get("fulfillment_method"), "items": len(items),
                               "sample_billing": o.get("sample_billing") or "", "grand_total": float(o.get("grand_total") or 0),
                               "paid_total": float(o.get("paid_total") or 0),
                               "sample_payment_status": o.get("sample_payment_status") or "",
                               "order_lines": _lines_of(o)}))
    return out


@router.get("/sample-orders/desk")
async def sample_desk(request: Request, entity_id: str = None, antrean: str = "") -> Dict[str, Any]:
    """Meja Admin Sample — antrean per tahap, satu tindakan per baris."""
    actor = await require_permission(request, "sample_order", "view")
    # G1-E (E8.10) — peran bercakupan terbatas melihat sample miliknya, sama dengan daftar & ringkasannya.
    q = sales_ownership.apply_scope(_base_q(await entity_ctx(request), entity_id), actor)

    async def find(extra: Dict[str, Any]):
        return await db.sales_orders.find({**q, **extra}, {"_id": 0}).sort("created_at", 1).to_list(None)   # jumlahnya jumlah semua; barisnya dipotong `_queue`

    # F-15 — termasuk persetujuan ULANG (tagihan berubah > toleransi sesudah potong; kiriman ditahan)
    # G2-C — pesanan lama yang disetujui padahal bayarnya belum diputus ikut di sini, bukan di "siap diteruskan"
    belum = {"$elemMatch": {"type": "pembayaran_sampel", "status": {"$in": ["pending", "rejected"]}}}
    menunggu = {"status": {"$in": ["waiting_approval", "approved"]}, "sample_payment_status": {"$ne": "approved"}}
    bayar = await find({"sample_billing": "paid", "$or": [
        {**menunggu, "status": "waiting_approval"}, {"sample_payment_status": "reapproval_required"}, {**menunggu, "pending_approvals": belum}]})
    siap = await find({"status": "approved", "$or": [
        {"sample_payment_status": {"$in": ["approved", "not_required", "", None]}}, {"pending_approvals": {"$not": belum}}]})
    gudang = await find({"status": {"$in": ["confirmed", "partially_picked", "picked"]}})
    kirim = await find({"status": {"$in": ["partially_shipped", "shipped", "delivered"]}})
    selesai = await find({"status": "done", "updated_at": {"$gte": _days_ago(7)}})
    can_pay = await has_permission(actor, "sample_order", "approve_payment")   # PR-T2 — sama dengan gerbang setujui bayar
    from routers.work_desks import saji_meja_peran
    from services.work_desk_service import ANTREAN_UTUH
    ANTREAN_UTUH.set(antrean)
    return await saji_meja_peran("sample_admin", {
        "title": "Meja Sample", "role": actor.get("role"),
        "queues": [
            _queue("bayar_sampel", "Sample berbayar — menunggu persetujuan pembayaran",
                   "Pastikan pembayaran/kesepakatan bayar sample sudah ada, lalu setujui. Baru setelah itu masuk ke tim sample.",
                   [r for o in bayar for r in (_rows([o], "Setujui Bayar", "approve_payment") if can_pay and not so_approvals.bayar_sampel_ditolak(o)
                                               else _rows([o], "Lihat", "open"))],
                   action_label="Setujui Bayar", owner="sample_admin"),
            _queue("siap_gudang", "Siap diteruskan ke gudang", "Gratis atau pembayaran sudah disetujui — teruskan agar gudang memotong dari roll (RFID).",
                   _rows(siap, "Teruskan ke Gudang", "confirm"), action_label="Teruskan ke Gudang", owner="sample_admin", value_kind="count", value_label="Pesanan"),
            _queue("di_gudang", "Sedang dipotong / disiapkan gudang", "Gudang memindai roll induk, memotong, mencatat panjang aktual, lalu packing.",
                   _rows(gudang, "Pantau", "open"), action_label="Pantau", owner="warehouse", value_kind="count", value_label="Pesanan"),
            _queue("kirim_ambil", "Dikirim / siap diambil", "Sample sudah keluar gudang — pastikan sampai ke pelanggan.",
                   _rows(kirim, "Lihat", "open"), action_label="Lihat", owner="warehouse", value_kind="count", value_label="Pesanan"),
            _queue("selesai", "Selesai (7 hari)", "Sample yang sudah diterima pelanggan.",
                   _rows(selesai, "Lihat", "open"), action_label="Lihat", owner="sample_admin", value_kind="count", value_label="Pesanan"),
        ],
        "not_my_desk": ["Pesanan roll/yard biasa (SO-) → Meja Admin Sales", "Uang masuk & faktur pajak → Meja Keuangan"],
    })


@router.post("/sample-orders/{order_id}/approve-payment")
async def approve_payment(order_id: str, payload: NoteIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "sample_order", "approve_payment")   # PR-T2 — gerbang nama peran dicabut
    from services.pesanan_tuntas import kunci_pesanan
    await _load(order_id, request)
    async with kunci_pesanan(order_id, "setujui bayar sample"):
        order = await _load(order_id, request)   # dibaca ulang di dalam kunci: putusan lewat pintu lain ikut terlihat
        if order.get("sample_billing") != "paid":
            raise HTTPException(status_code=400, detail=f"{order['number']} sample gratis — tidak ada pembayaran yang perlu disetujui.")
        if order.get("sample_payment_status") == "approved" and not (order.get("status") == "waiting_approval" and so_approvals.all_approved(order)):
            return order   # sudah disetujui, di pintu mana pun; yang terhenti sebelum pesanannya naik dituntaskan di bawah
        mati = so_approvals.closed_order_message(order)
        if mati:
            raise HTTPException(status_code=409, detail=mati)
        # `approved` = pesanan lama yang status bayarnya tertinggal; `reapproval_required` = F-15, tahap mana pun sesudah dipotong
        if order.get("status") not in ("waiting_approval", "approved") and order.get("sample_payment_status") != "reapproval_required":
            raise HTTPException(status_code=409, detail=f"{order['number']} berstatus {order.get('status')} — bukan tahap persetujuan pembayaran.")
        # G2-C — kunci yang sama dengan putusan lewat Pusat Persetujuan (`decide_approval`): yang pertama menang.
        from services import atomic_claim as _saga
        kunci = (await _saga.claim_terbaca("sales_orders", order, "sample_approve_payment", actor=actor["name"]))[_saga.LOCK]["token"]
        try:
            return await _setujui_bayar(order, payload.note, actor, kunci)
        finally:
            await _saga.release("sales_orders", order_id, kunci)


async def _setujui_bayar(order: Dict[str, Any], note: str, actor: Dict[str, Any], kunci: str) -> Dict[str, Any]:
    """Isi `approve_payment` sambil memegang pesanannya. G2-C — satu putusan untuk satu permintaan: yang sudah ditolak di Pusat
    Persetujuan tidak bisa disetujui dari sini, dan yang sudah disetujui di pintu lain hanya dituntaskan status bayarnya."""
    from routers.so_approvals import _persist_pending
    order_id, ulang = order["id"], order.get("sample_payment_status") == "reapproval_required"
    entri = so_approvals.entri_bayar_sampel(order)
    if entri and entri.get("status") == "rejected":
        raise HTTPException(status_code=409, detail=_pesan_ditolak(order, entri))
    pa = [dict(p) for p in order.get("pending_approvals") or []]
    putusan = next((p for p in pa if entri and p.get("id") == entri.get("id") and p.get("status") == "approved"), None)
    if not putusan or ulang:
        putusan = {"decided_by": actor["name"], "decided_at": now_iso()}
        for p in pa:
            if p.get("type") == "pembayaran_sampel" and p.get("status") == "pending":
                p.update({"status": "approved", "decided_by": actor["name"], "decided_by_id": actor["id"],
                          "decided_at": putusan["decided_at"], "note": note})
    hasil = await _persist_pending(order_id, pa, kunci, so_approvals.isian_bayar_sampel(order, putusan))
    if ulang:   # F-15 — panjang aktual mengubah tagihan melewati toleransi (status pesanan tidak mundur)
        await audit(actor["name"], "sample_payment_reapproved", "sales_order", order_id,
                    {"number": order["number"], "amount": order.get("grand_total"), "note": note})
        return hasil
    if hasil.get("status") == "waiting_approval" and so_approvals.all_approved(hasil):
        return await so_transition(order_id, ["waiting_approval"], "approved", actor["name"], "sample_payment_approved",
                                   {"approved_by": actor["name"], "note": note}, rincian={"number": order["number"], "note": note})
    # Bayarnya sudah beres; nilai pesanan masih menunggu persetujuannya sendiri, atau pesanan lama yang tinggal dituntaskan.
    await audit(actor["name"], "sample_payment_approved", "sales_order", order_id, {"number": order["number"], "note": note})
    return hasil


def _pesan_ditolak(order: Dict[str, Any], entri: Dict[str, Any]) -> str:
    alasan = f" ({entri['decision_notes']})" if entri.get("decision_notes") else ""
    return (f"Pembayaran {order.get('number')} sudah ditolak{' oleh ' + entri['decided_by'] if entri.get('decided_by') else ''}{alasan}. "
            "Ajukan lagi pembayarannya bila keadaannya sudah berubah, atau batalkan pesanannya.")


@router.post("/sample-orders/{order_id}/resubmit-payment")
async def resubmit_payment(order_id: str, payload: NoteIn, request: Request) -> Dict[str, Any]:
    """G2-C — bayar sample yang ditolak diajukan lagi (misalnya uangnya baru masuk): permintaan baru menggantikan penolakannya,
    seperti harga khusus dan kredit (F-09), lalu diputus di pintu mana pun. Penolakan lama tetap di riwayat."""
    actor = await require_permission(request, "sample_order", "approve_payment")
    from routers.so_approvals import _persist_pending
    from services import atomic_claim as _saga
    from services.pesanan_tuntas import kunci_pesanan
    await _load(order_id, request)
    async with kunci_pesanan(order_id, "ajukan lagi bayar sample"):
        order = await _load(order_id, request)
        sales_ownership.assert_may_open(order, actor)     # pagar pemilik yang sama dengan rincian & batal
        mati = so_approvals.closed_order_message(order)
        lama = so_approvals.entri_bayar_sampel(order)
        if mati or not lama or lama.get("status") != "rejected":
            raise HTTPException(status_code=409, detail=mati or f"Tidak ada penolakan bayar {order['number']} yang bisa diajukan lagi. Muat ulang.")
        kunci = (await _saga.claim_terbaca("sales_orders", order, "sample_resubmit_payment", actor=actor["name"]))[_saga.LOCK]["token"]
        try:
            pa = [dict(p) for p in order.get("pending_approvals") or []]
            baru = so_approvals.make_approval(
                "pembayaran_sampel", required_role="finance", reason=(payload.note or "").strip() or "Diajukan lagi sesudah ditolak.",
                requested_by=actor["name"], requested_by_id=actor["id"], amount=float(order.get("grand_total") or 0))
            so_approvals.supersede_rejected(pa, baru)
            hasil = await _persist_pending(order_id, pa + [baru], kunci)
        finally:
            await _saga.release("sales_orders", order_id, kunci)
    await audit(actor["name"], "sample_payment_resubmitted", "sales_order", order_id, {"number": order["number"], "note": payload.note})
    return hasil


async def _tuntaskan_bayar(order: Dict[str, Any], actor: Dict[str, Any]) -> bool:
    """G2-C — pesanan lama: bayarnya sudah disetujui di pintu lain tetapi status bayarnya tertinggal. True = sudah dituntaskan."""
    entri = so_approvals.entri_bayar_sampel(order)
    if not entri or entri.get("status") != "approved" or order.get("sample_payment_status") == "reapproval_required":
        return False
    await pintu_status.tulis("sales_orders", {"id": order["id"]}, {"$set": {**so_approvals.isian_bayar_sampel(order, entri), "updated_at": now_iso()}},
                             hanya_dari={"status": "approved", "sample_payment_status": order.get("sample_payment_status")})
    await audit(actor["name"], "sample_payment_approved", "sales_order", order["id"], {"number": order["number"], "diputus_oleh": entri.get("decided_by")})
    return True


@router.post("/sample-orders/{order_id}/confirm")
async def confirm_sample(order_id: str, request: Request) -> Dict[str, Any]:
    """Admin Sample meneruskan ke gudang: SO → confirmed, lahir tugas outbound `sample_cut`."""
    actor = await require_permission(request, "sample_order", "confirm")
    order = await _load(order_id, request)
    if order.get("status") == "confirmed":
        if await fulfillment_status.kurang_tugas(order):   # P2-B — dulu tugas yang tidak sempat lahir tidak pernah dilengkapi
            await fulfillment_status.lahirkan_tugas(order_id, actor)
            order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
        return order
    if order.get("sample_billing") == "paid" and order.get("sample_payment_status") != "approved" and not (
            order.get("status") == "approved" and await _tuntaskan_bayar(order, actor)):
        entri = so_approvals.entri_bayar_sampel(order) or {}
        raise HTTPException(status_code=409, detail={"code": "SAMPLE_PAYMENT_PENDING", "message": (
            _pesan_ditolak(order, entri) if entri.get("status") == "rejected" else
            f"{order['number']} sample berbayar — pembayaran belum disetujui Finance/Admin Sample.")})
    from services.so_lifecycle_service import lepas_ke_gudang
    await lepas_ke_gudang(order_id, actor, dari=["approved"], catatan="sample_forwarded_to_warehouse",
                          isian={"forwarded_by": actor["name"]}, rincian={"number": order["number"]})
    final = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    final["tasks_created"] = await db.wms_tasks.count_documents({"order_id": order_id, "flow_type": "outbound"})
    return final


@router.post("/sample-orders/{order_id}/cancel")
async def cancel_sample(order_id: str, payload: NoteIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "sample_order", "cancel")
    order = await _load(order_id, request)
    if own_scoped(actor):   # PR-T4 — cakupan data peran
        sales_ownership.assert_may_open(order, actor)
    if order.get("status") not in ("waiting_approval", "approved"):
        raise HTTPException(status_code=409, detail=f"{order['number']} sudah diteruskan ke gudang ({order.get('status')}) — tidak bisa dibatalkan dari sini.")
    result = await so_transition(order_id, ["waiting_approval", "approved"], "cancelled", actor["name"], "sample_cancelled",
                                 {"cancelled_by": actor["name"], "reason": payload.note},
                                 rincian={"number": order["number"], "reason": payload.note})
    # BTP-2 — batal sample di luar alur persetujuan batal (rancangan §5.6a); permintaan batal yang masih menunggu
    # (diajukan lewat `POST /sales-orders/{id}/cancel`) ditutup `void` supaya tidak menggantung di antrean.
    try:
        from services import so_cancel_service
        await so_cancel_service.void_pending(order_id, "Pesanan sample dibatalkan lewat layar Pesanan Sample.",
                                             actor["name"])
    except Exception as exc:  # noqa: BLE001 — sample sudah batal; permintaan basi dicatat untuk ditindak, bukan 500
        import logging
        logging.getLogger(__name__).error("Permintaan batal sample %s gagal ditutup: %s", order_id, exc)
    return result


def _days_ago(n: int) -> str:
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc) - timedelta(days=n)).isoformat()


# Meja gelombang 3 · T3 — baca SATU pesanan sample (pratinjau meja & aside). Sengaja di PALING AKHIR: rute statis
# (`/limits`, `/kinds`, `/desk`, `/stats/summary`, `/catalogue/*`) harus didaftarkan lebih dulu agar tidak tertelan `{order_id}`.
@router.get("/sample-orders/{order_id}")
async def get_sample_order(order_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "sample_order", "view")
    order = await _load(order_id, request)            # 404 · 400 bukan sample · penjaga PT aktif
    sales_ownership.assert_may_open(order, actor)     # pagar pemilik yang sama dengan GET /sales-orders/{id}
    return strip_cost_fields([norm_backorder(order)], actor.get("role"))[0]
