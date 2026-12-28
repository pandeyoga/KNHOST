"""UAT 24 Okt (P7) — menu Perbaikan (repair / celup ulang / finishing ulang) atas roll yang sudah ada.
Izin `repair_order` (view/create/send/receive/cancel). Logika di `services/repair_order_service.py`."""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from core_utils import PpnFaktur
from pydantic import BaseModel, Field

from dependencies import audit, require_permission
from entity_scope import assert_entity_access, entity_ctx, resolve_scope_ids
from services import repair_order_service as svc
from services import repair_tagihan_service as tagih

router = APIRouter(prefix="/api")


def _http(exc: Exception) -> HTTPException:
    if isinstance(exc, LookupError):
        return HTTPException(status_code=404, detail=str(exc))
    return HTTPException(status_code=400, detail=str(exc))


async def _load(request: Request, ro_id: str) -> Dict[str, Any]:
    try:
        ro = await svc.get(ro_id)
    except LookupError as exc:
        raise _http(exc) from exc
    from entity_scope import guard_doc   # G3-A — orang gudang: PT lain lewat roll di gudangnya
    await guard_doc(request, "repair_orders", ro, strict=False)
    return await tagih.lampirkan(ro)


async def _entity(request: Request, roll_ids: List[str] = ()) -> str:
    ctx = await entity_ctx(request)
    if ctx.lintas_pt_gudang and roll_ids:   # G3-A — PT dari pemilik rollnya
        from services.lingkup_gudang import pt_dari_roll
        per_pt = await pt_dari_roll(ctx, roll_ids, aksi="memperbaiki roll ini")
        if len(per_pt) > 1:
            raise HTTPException(status_code=400, detail=(
                "Roll yang dipilih milik lebih dari satu PT. Buat satu perbaikan per PT, karena biayanya dicatat per PT."))
        if per_pt:
            return next(iter(per_pt))
    ent = ctx.active_entity_id or ""
    if not ent or ent == "all":
        raise HTTPException(status_code=400, detail="Pilih satu badan usaha (bukan 'Semua') untuk dokumen perbaikan.")
    return ent


class CostIn(BaseModel):
    basis: str = "lumpsum"                      # per_unit | per_roll | lumpsum
    rate: float = Field(0, ge=0)
    other_costs: List[Dict[str, Any]] = Field(default_factory=list)   # [{label, amount}]
    contract_id: str = ""


class RepairCreate(BaseModel):
    kind: str = "perbaikan"                     # perbaikan | celup_ulang | finishing_ulang
    partner_type: str = "internal"              # internal | makloon
    partner_id: str = ""
    roll_ids: List[str]
    cost: CostIn = Field(default_factory=CostIn)
    target_product_id: str = ""                 # celup ulang ke SKU lain (P7-K2)
    target_color: str = ""
    target_dye_lot: str = ""
    notes: str = ""
    source_type: str = ""                       # asal: sales_return / inspection / … (Jejak Dokumen)
    source_id: str = ""


class ReceiveLine(BaseModel):
    roll_id: str
    qty_out: float = Field(..., ge=0)
    grade: str = ""
    dye_lot: str = ""


class RepairReceive(BaseModel):
    lines: List[ReceiveLine]
    actual_cost: Optional[float] = Field(None, ge=0)
    cost: Optional[CostIn] = None


class ReasonIn(BaseModel):
    reason: str = Field(..., min_length=5, max_length=300)


@router.get("/repair-orders")
async def list_repairs(request: Request, status: str = "", q: str = "", entity_id: Optional[str] = Query(None),
                       limit: int = 200, skip: int = 0) -> Dict[str, Any]:
    """FIX-7 (B3b LST-01) — `skip`/`limit` (bawaan 200 = batas lama, maks 500) + `total/truncated/skip/limit` di badan
    (dulu terpotong 200 diam-diam); jumlah per status lewat `$group` (dulu memuat 2.000 dokumen utuh)."""
    await require_permission(request, "repair_order", "view")
    ctx = await entity_ctx(request)
    ids = resolve_scope_ids(ctx, entity_id)
    from entity_scope import cakupan_daftar
    cakupan = await cakupan_daftar("repair_orders", {}, ctx, entity_id) if ctx.lintas_pt_gudang else None
    from pagination import clamp_limit, window_meta
    lim, sk = clamp_limit(limit, 200, 500), clamp_limit(skip, 0, 10 ** 7, minimum=0)
    items = await svc.list_orders(ids, status, q, limit=lim, skip=sk, cakupan=cakupan)
    counts = await svc.status_counts(ids, cakupan)
    return {"items": items, "counts": counts, "kinds": svc.KINDS, "cost_basis": svc.COST_BASIS,
            **window_meta(await svc.count_orders(ids, status, q, cakupan), len(items), sk, lim)}


@router.get("/repair-orders/candidate-rolls")
async def candidate_rolls(request: Request, q: str = "") -> List[Dict[str, Any]]:
    await require_permission(request, "repair_order", "create")
    ctx = await entity_ctx(request)
    if ctx.lintas_pt_gudang:
        from entity_scope import resolve_work_scope
        return await svc.candidate_rolls("", q, cakupan=await resolve_work_scope("inventory_rolls", {}, ctx))
    return await svc.candidate_rolls(await _entity(request), q)


@router.get("/repair-orders/target-products")
async def target_products(request: Request, q: str = "") -> List[Dict[str, Any]]:
    """SKU tujuan celup ulang (P7-K2 — boleh berganti SKU): cari SKU aktif per kode/nama."""
    actor = await require_permission(request, "repair_order", "create")
    from db import db
    if len(q.strip()) < 2:
        return []
    from services.cari_dokumen import kueri_barang
    return await db.products.find(await kueri_barang(q, {"status": {"$ne": "inactive"}}, actor),
                                  {"_id": 0, "id": 1, "sku": 1, "name": 1, "base_unit": 1}).limit(20).to_list(20)


@router.post("/repair-orders")
async def create_repair(payload: RepairCreate, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "repair_order", "create")
    try:
        ro = await svc.create(payload.model_dump(), actor, await _entity(request, payload.roll_ids))
    except svc.RepairError as exc:
        raise _http(exc) from exc
    await audit(actor.get("name", ""), "repair_order_created", "repair_order", ro["id"],
                {"number": ro["number"], "kind": ro["kind"], "rolls": len(ro["lines"]), "partner": ro.get("partner_name")})
    return ro


@router.get("/repair-orders/{ro_id}")
async def get_repair(ro_id: str, request: Request) -> Dict[str, Any]:
    await require_permission(request, "repair_order", "view")
    return await _load(request, ro_id)


@router.post("/repair-orders/{ro_id}/send")
async def send_repair(ro_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "repair_order", "send")
    await _load(request, ro_id)
    try:
        ro = await svc.send(ro_id, actor)
    except svc.RepairError as exc:
        raise _http(exc) from exc
    await audit(actor.get("name", ""), "repair_order_sent", "repair_order", ro_id, {"number": ro["number"]})
    return ro


@router.post("/repair-orders/{ro_id}/receive")
async def receive_repair(ro_id: str, payload: RepairReceive, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "repair_order", "receive")
    await _load(request, ro_id)
    try:
        ro = await svc.receive(ro_id, payload.model_dump(exclude_none=True), actor)
    except svc.RepairError as exc:
        raise _http(exc) from exc
    await audit(actor.get("name", ""), "repair_order_received", "repair_order", ro_id,
                {"number": ro["number"], "cost": ro.get("actual_cost"), "shrink": ro.get("total_shrink")})
    return ro


@router.post("/repair-orders/{ro_id}/cancel")
async def cancel_repair(ro_id: str, payload: ReasonIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "repair_order", "cancel")
    await _load(request, ro_id)
    try:
        ro = await svc.cancel(ro_id, actor, payload.reason)
    except svc.RepairError as exc:
        raise _http(exc) from exc
    await audit(actor.get("name", ""), "repair_order_cancelled", "repair_order", ro_id, {"number": ro["number"]},
                reason=payload.reason)
    return ro


class ReceiveBackIn(BaseModel):
    roll_ids: Optional[List[str]] = None


@router.post("/repair-orders/{ro_id}/receive-back")
async def receive_back_repair(ro_id: str, request: Request, payload: Optional[ReceiveBackIn] = None) -> Dict[str, Any]:
    """FIX-3b (FLW-OUT-11) — terima kembali roll perbaikan yang dibatalkan saat barang di luar."""
    actor = await require_permission(request, "repair_order", "receive")
    await _load(request, ro_id)
    try:
        ro = await svc.receive_back(ro_id, actor, (payload.roll_ids if payload else None) or None)
    except svc.RepairError as exc:
        raise _http(exc) from exc
    await audit(actor.get("name", ""), "repair_order_received_back", "repair_order", ro_id,
                {"number": ro["number"], "status": ro["status"]})
    return ro


# ── P1-A (RP1) — tagihan ongkos perbaikan di mitra: pintu dan izin yang sama dengan faktur jasa makloon ──
class FakturIn(BaseModel):
    supplier_invoice_no: str = Field(..., min_length=1, max_length=80)
    invoice_date: str = ""
    net_amount: float = Field(..., ge=0)
    ppn_amount: PpnFaktur = Field(0, ge=0)
    bill_id: str = Field("", max_length=80)
    alasan: str = Field("", max_length=300)


@router.post("/repair-orders/{ro_id}/service-invoice")
async def match_repair_invoice(ro_id: str, payload: FakturIn, request: Request) -> Dict[str, Any]:
    """Cocokkan faktur mitra ke tagihan perbaikan yang menunggu faktur."""
    actor = await require_permission(request, "vendor_bill", "create")
    await _load(request, ro_id)
    from services import makloon_ap_service as ap
    out = await ap.match_invoice(ro_id, tagih.SEQ, payload.model_dump(), actor_name=actor.get("name", ""), actor=actor)
    await audit(actor.get("name", ""), "repair_invoice_variance_requested" if out.get("status") == "menunggu_persetujuan"
                else "repair_invoice_matched", "repair_order", ro_id,
                {"supplier_invoice_no": payload.supplier_invoice_no.strip(), "net_amount": payload.net_amount, "ppn_amount": payload.ppn_amount,
                 "bill_id": out["bill_id"], "selisih": out.get("selisih", 0), "alasan": payload.alasan.strip()})
    return out


class PutusFakturIn(BaseModel):
    bill_id: str = Field("", max_length=80)
    catatan: str = Field("", max_length=300)
    request_id: str = Field("", max_length=80)
    nominal: Optional[float] = None


async def _putus(ro_id: str, payload: PutusFakturIn, request: Request, actor: Dict[str, Any], setuju: bool) -> Dict[str, Any]:
    await _load(request, ro_id)
    from services import makloon_ap_service as ap
    out = await ap.putus_selisih(ro_id, tagih.SEQ, payload.bill_id, setuju=setuju, actor=actor, catatan=payload.catatan,
                                 request_id=payload.request_id, nominal=payload.nominal)
    await audit(actor.get("name", ""), f"repair_invoice_variance_{'approved' if setuju else 'rejected'}", "repair_order", ro_id,
                {"bill_id": out.get("bill_id"), "catatan": payload.catatan})
    return out


@router.post("/repair-orders/{ro_id}/service-invoice/approve")
async def approve_repair_invoice(ro_id: str, payload: PutusFakturIn, request: Request) -> Dict[str, Any]:
    """Setujui selisih faktur mitra di atas toleransi."""
    actor = await require_permission(request, "vendor_bill", "approve")
    return await _putus(ro_id, payload, request, actor, True)


@router.post("/repair-orders/{ro_id}/service-invoice/reject")
async def reject_repair_invoice(ro_id: str, payload: PutusFakturIn, request: Request) -> Dict[str, Any]:
    """Tolak selisih faktur mitra (alasan wajib); tagihannya kembali menunggu faktur."""
    actor = await require_permission(request, "vendor_bill", "approve")
    return await _putus(ro_id, payload, request, actor, False)


@router.post("/repair-orders/{ro_id}/service-bill")
async def create_repair_bill(ro_id: str, request: Request) -> Dict[str, Any]:
    """Buat tagihan untuk perbaikan lama yang ongkosnya sudah tercatat sebagai hutang tetapi belum punya tagihan."""
    actor = await require_permission(request, "vendor_bill", "create")
    await _load(request, ro_id)
    ro = await tagih.lampirkan(await tagih.buat_susulan(ro_id, actor))
    await audit(actor.get("name", ""), "repair_bill_created", "repair_order", ro_id,
                {"number": ro.get("number"), "bill_id": ro.get("service_bill_id"), "nilai": ro.get("actual_cost")})
    return ro


@router.get("/inventory/rolls/{roll_id}/repairs")
async def roll_repairs(roll_id: str, request: Request) -> List[Dict[str, Any]]:
    """Riwayat perbaikan satu roll (jejak roll)."""
    await require_permission(request, "product", "view")
    # FIX-1 (G-SCOPE-01) — dulu tanpa pagar: riwayat perbaikan roll PT/lokasi mana pun terbaca lewat id roll.
    from db import db
    roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0, "id": 1, "owner_entity_id": 1, "warehouse_id": 1})
    if not roll:
        raise HTTPException(status_code=404, detail="Roll tidak ditemukan")
    assert_entity_access(roll, "inventory_rolls", await entity_ctx(request))
    return await svc.roll_repairs(roll_id)
