"""R6.2 — Fixed Assets & Depresiasi router. Akses: permission "fixed_asset" (admin/manager).

Respons OBJEK/ARRAY telanjang (konsisten dgn bank.py / bank_reconciliation.py).
Penyusutan straight-line + disposal gain/loss (self-balancing JE). GL-safe & idempotent.
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Request, Query, HTTPException
from pydantic import BaseModel

from dependencies import require_permission, audit
from entity_scope import entity_ctx, resolve_scope_ids, guard_doc, resolve_requested_entity
from schemas_interco_loan import FixedAssetTransferIn, FixedAssetTransferSettleIn
from services import depreciation_methods as dm   # G3-E2 — pilihan metode untuk layar
from services import fixed_asset_service as svc
from services import fixed_asset_transfer_service as tsvc   # PK-23 — pindah antar-PT & pembayarannya
from services import gl_service

router = APIRouter(prefix="/api")


class FixedAssetIn(BaseModel):
    name: str
    category: str = "Peralatan & Mesin"
    acquisition_cost: float = 0
    acquisition_date: str = ""
    useful_life_months: int = 0           # G3-E2 — 0 = masa manfaat bawaan kategori
    salvage_value: Optional[float] = None  # G3-E2 — kosong = nilai sisa % bawaan kategori × harga perolehan
    method: Optional[str] = ""            # G3-E2 (O6-1) — kosong = metode bawaan kategori
    declining_rate_pct: Optional[float] = None
    units_total: Optional[float] = None
    unit_label: Optional[str] = ""
    entity_id: Optional[str] = ""
    gl_account_asset: Optional[str] = ""
    funding_account: Optional[str] = ""   # PK-23 — diabaikan: akun lawan diturunkan dari `funding_source`
    funding_source: Optional[str] = ""    # PK-23 (FY-03) — wajib: kas · hutang · saldo_awal
    account_id: Optional[str] = ""        # PK-23 — rekening kas/bank untuk sumber `kas`
    notes: Optional[str] = ""
    serial_number: Optional[str] = ""     # G6-C (14-AT-13) — nomor seri, lokasi kerja, pemegang
    location_id: Optional[str] = ""
    holder_name: Optional[str] = ""


class PindahLokasiIn(BaseModel):
    """G6-C (14-AT-13) — pindah lokasi kerja / pemegang dalam PT (tanpa jurnal)."""
    location_id: Optional[str] = ""
    holder_name: Optional[str] = None
    date: Optional[str] = ""
    note: Optional[str] = ""


class FixedAssetPatch(BaseModel):
    name: Optional[str] = None
    category: Optional[str] = None
    notes: Optional[str] = None
    gl_account_asset: Optional[str] = None
    acquisition_cost: Optional[float] = None
    useful_life_months: Optional[int] = None
    salvage_value: Optional[float] = None
    acquisition_date: Optional[str] = None
    method: Optional[str] = None               # G3-E2 — hanya sebelum ada penyusutan (sesudahnya: Ubah Estimasi)
    declining_rate_pct: Optional[float] = None
    units_total: Optional[float] = None
    unit_label: Optional[str] = None
    serial_number: Optional[str] = None   # G6-C
    holder_name: Optional[str] = None
    location_id: Optional[str] = None     # ditolak bila berubah: lokasi lewat Pindah lokasi


class RunDepreciationIn(BaseModel):
    period: str                       # YYYY-MM
    asset_id: Optional[str] = ""
    entity_id: Optional[str] = ""


class EstimateIn(BaseModel):
    """G3-E2 — ubah estimasi prospektif. Kosong = tetap seperti sekarang."""
    useful_life_months: Optional[int] = None   # masa manfaat TOTAL sejak bulan mulai
    salvage_value: Optional[float] = None
    method: Optional[str] = ""
    declining_rate_pct: Optional[float] = None
    units_total: Optional[float] = None
    reason: Optional[str] = ""


class UsageIn(BaseModel):
    """G3-E2 — pemakaian satu periode untuk aset bermetode unit produksi."""
    period: str
    quantity: Any = None
    note: Optional[str] = ""


class SelesaikanIn(BaseModel):
    """G6-C (AT-2) — selesaikan aset dalam penyelesaian. Kosong = bawaan kategori."""
    date: Optional[str] = ""
    useful_life_months: Optional[int] = None
    salvage_value: Optional[float] = None
    method: Optional[str] = ""
    declining_rate_pct: Optional[float] = None
    units_total: Optional[float] = None


class DisposeIn(BaseModel):
    proceeds: float = 0
    date: Optional[str] = ""
    note: Optional[str] = ""
    # G6-C (AT-2, 14-AT-11) — dokumen pelepasan
    payment: Optional[str] = ""           # kas (rekening) · piutang · kosong = tanpa hasil
    bank_account_id: Optional[str] = ""
    buyer_name: Optional[str] = ""
    customer_id: Optional[str] = ""
    tax_mode: Optional[str] = "non_ppn"   # non_ppn · ppn (PPN keluaran tarif PT pada tanggal lepas)
    portion_pct: Optional[float] = None   # pelepasan sebagian (0 < p ≤ 100; kosong = seluruhnya)


class TerimaPelunasanIn(BaseModel):
    """G6-C — pelunasan piutang pelepasan aset (boleh sebagian)."""
    amount: float = 0
    bank_account_id: Optional[str] = ""
    date: Optional[str] = ""


def _scope(ctx, entity_id: Optional[str]) -> Dict[str, Any]:
    ids = resolve_scope_ids(ctx, entity_id)
    return {"entity_id": {"$in": ids}}


def _galat(e: ValueError) -> HTTPException:
    """PK-23 — `AssetError` membawa kodenya sendiri (409/400/403); ValueError lain tetap 400."""
    return HTTPException(status_code=getattr(e, "status_code", 400), detail=str(e))


@router.get("/fixed-assets")
async def list_fixed_assets(request: Request, entity_id: str = Query(None),
                            location_id: str = Query(None)) -> List[Dict[str, Any]]:
    await require_permission(request, "fixed_asset", "view")
    ctx = await entity_ctx(request)
    scope = _scope(ctx, entity_id)
    if location_id:   # G6-C (14-AT-13) — saring lokasi kerja
        scope = {**scope, "location_id": location_id}
    return await svc.list_assets(scope=scope)


@router.get("/fixed-assets/meta")
async def fixed_asset_meta(request: Request, entity_id: str = Query(None)) -> Dict[str, Any]:
    """Kategori + akun GL aset yang bisa dipilih (postable di bawah 1-2000, kecuali akumulasi) + PK-23: pilihan sumber
    dana untuk PT itu (pilihan yang akun lawannya belum dipetakan tampil mati beralasan)."""
    await require_permission(request, "fixed_asset", "view")
    ctx = await entity_ctx(request)
    eid = entity_id if entity_id and entity_id != "all" else (
        ctx.active_entity_id if getattr(ctx, "active_entity_id", "") != "all" else None)
    cats = await svc.category_options(eid)   # G3-E2 — kategori & isian penyusutan per PT (pengaturan `aset.kategori`)
    return {
        "categories": cats,
        "category_account": {c["name"]: c["asset_account"] for c in cats},
        # G3-E2 — pilihan metode, aturan bulan pertama, dan penyusutan otomatis yang berlaku untuk PT itu (`02` §4 L6)
        "methods": [{"value": m, "label": dm.METHOD_LABEL[m]} for m in dm.METHODS],
        "first_month": await svc.first_month_rule(eid),
        "auto": await svc.auto_status(eid),
        "asset_accounts": await svc.asset_accounts(eid),
        "acc_dep_account": gl_service.ACC_FA_ACCUM_DEP,
        "dep_expense_account": gl_service.ACC_DEP_EXPENSE,
        "funding_sources": await svc.funding_options(eid),
        "lokasi": await svc.lokasi_options(),   # G6-C (14-AT-13) — lokasi kerja aktif
    }


@router.get("/fixed-assets/summary")
async def fixed_asset_summary(request: Request, entity_id: str = Query(None)) -> Dict[str, Any]:
    await require_permission(request, "fixed_asset", "view")
    ctx = await entity_ctx(request)
    return await svc.summary(scope=_scope(ctx, entity_id))


@router.post("/fixed-assets")
async def create_fixed_asset(payload: FixedAssetIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "fixed_asset", "create")
    # PK-23 (N1) — PT dari konteks pengguna (`resolve_requested_entity`: isian PT wajib ∈ PT yang ditugaskan → 403);
    # id aset dari kunci idempotensi bila dikirim (kirim ulang = aset yang sama, diteruskan).
    ent = resolve_requested_entity(await entity_ctx(request), payload.entity_id)
    try:
        asset = await svc.create_asset(payload.model_dump(), actor, entity_id=ent,
                                       idem_key=(request.headers.get("Idempotency-Key") or "").strip()[:120])
    except ValueError as e:
        raise _galat(e)
    await audit(actor.get("name", ""), "fixed_asset_created", "fixed_asset", asset["id"],
                {"number": asset["number"], "cost": asset["acquisition_cost"]})
    return asset


@router.post("/fixed-assets/run-depreciation")
async def run_depreciation(payload: RunDepreciationIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "fixed_asset", "run")
    ctx = await entity_ctx(request)
    try:
        res = await svc.run_depreciation(payload.period, actor,
                                         asset_id=payload.asset_id or None,
                                         scope=_scope(ctx, payload.entity_id))
    except gl_service.ClosedPeriodError as e:   # PK-22 — periode tertutup: 409, pesan apa adanya
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise _galat(e)
    await audit(actor.get("name", ""), "fixed_asset_depreciation_run", "fixed_asset",
                payload.asset_id or "batch", {"period": res["period"], "posted": res["posted"],
                                              "total": res["total_amount"]})
    return res


@router.get("/fixed-assets/schedule-preview")
async def fixed_asset_schedule_preview(
        request: Request, entity_id: str = Query(None), category: str = Query(""),
        acquisition_cost: float = Query(0), acquisition_date: str = Query(""), useful_life_months: int = Query(0),
        salvage_value: Optional[float] = Query(None), method: str = Query(""),
        declining_rate_pct: Optional[float] = Query(None), units_total: Optional[float] = Query(None)) -> Dict[str, Any]:
    """G3-E2 — pratinjau jadwal penyusutan form Tambah Aset (tanpa tulisan): metode & bulan mulai menurut kategori dan
    aturan PT. Isian yang tidak sah dijawab 200 dengan `error` (ditampilkan di form)."""
    await require_permission(request, "fixed_asset", "view")
    ent = resolve_requested_entity(await entity_ctx(request), entity_id or "")
    return await svc.preview_schedule({
        "category": category, "acquisition_cost": acquisition_cost, "acquisition_date": acquisition_date,
        "useful_life_months": useful_life_months, "salvage_value": salvage_value, "method": method,
        "declining_rate_pct": declining_rate_pct, "units_total": units_total}, ent)


@router.get("/fixed-assets/{asset_id}")
async def get_fixed_asset(asset_id: str, request: Request) -> Dict[str, Any]:
    await require_permission(request, "fixed_asset", "view")
    a = await svc.get_asset(asset_id)
    await guard_doc(request, "fin_fixed_assets", a, not_found="Aset tidak ditemukan")  # KN-B32
    return a


@router.patch("/fixed-assets/{asset_id}")
async def patch_fixed_asset(asset_id: str, payload: FixedAssetPatch, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "fixed_asset", "update")
    await guard_doc(request, "fin_fixed_assets", await svc.get_asset(asset_id), not_found="Aset tidak ditemukan")  # KN-B32
    try:
        a = await svc.update_asset(asset_id, payload.model_dump(exclude_none=True))
    except ValueError as e:
        raise _galat(e)
    if a is None:
        raise HTTPException(status_code=404, detail="Aset tidak ditemukan")
    await audit(actor.get("name", ""), "fixed_asset_updated", "fixed_asset", asset_id, {})
    return a


@router.post("/fixed-assets/{asset_id}/estimate")
async def change_fixed_asset_estimate(asset_id: str, payload: EstimateIn, request: Request) -> Dict[str, Any]:
    """G3-E2 (14-AT-08) — ubah masa manfaat / nilai sisa / metode mulai periode berikutnya (periode lalu tetap)."""
    actor = await require_permission(request, "fixed_asset", "update")
    await guard_doc(request, "fin_fixed_assets", await svc.get_asset(asset_id), not_found="Aset tidak ditemukan")
    try:
        a = await svc.change_estimate(asset_id, payload.model_dump(), actor)
    except ValueError as e:
        raise _galat(e)
    ch = (a.get("estimate_changes") or [{}])[-1]
    await audit(actor.get("name", ""), "fixed_asset_estimate_changed", "fixed_asset", asset_id,
                {"rev": ch.get("rev"), "effective_period": ch.get("effective_period"), "before": ch.get("before"),
                 "after": ch.get("after"), "reason": ch.get("reason")})
    return a


@router.post("/fixed-assets/{asset_id}/usage")
async def record_fixed_asset_usage(asset_id: str, payload: UsageIn, request: Request) -> Dict[str, Any]:
    """G3-E2 (O6-1) — catat pemakaian periode (unit produksi). Periode yang sudah disusutkan terkunci (409)."""
    actor = await require_permission(request, "fixed_asset", "update")
    await guard_doc(request, "fin_fixed_assets", await svc.get_asset(asset_id), not_found="Aset tidak ditemukan")
    try:
        a = await svc.record_usage(asset_id, payload.period, payload.quantity, actor, payload.note or "")
    except ValueError as e:
        raise _galat(e)
    await audit(actor.get("name", ""), "fixed_asset_usage_recorded", "fixed_asset", asset_id,
                {"period": payload.period, "quantity": payload.quantity})
    return a


@router.post("/fixed-assets/{asset_id}/disposal/terima")
async def terima_pelunasan_pelepasan(asset_id: str, payload: TerimaPelunasanIn, request: Request) -> Dict[str, Any]:
    """G6-C (AT-2) — pelunasan piutang pelepasan aset: kas masuk berekening (Dr kas / Cr piutang pelepasan)."""
    actor = await require_permission(request, "fixed_asset", "dispose")
    await guard_doc(request, "fin_fixed_assets", await svc.get_asset(asset_id), not_found="Aset tidak ditemukan")
    try:
        a = await svc.terima_pelunasan(asset_id, payload.model_dump(), actor)
    except ValueError as e:
        raise _galat(e)
    await audit(actor.get("name", ""), "fixed_asset_disposal_receipt", "fixed_asset", asset_id,
                {"amount": payload.amount, "outstanding": (a.get("disposal") or {}).get("receivable_outstanding")})
    return a


@router.post("/fixed-assets/{asset_id}/pindah-lokasi")
async def pindah_lokasi_fixed_asset(asset_id: str, payload: PindahLokasiIn, request: Request) -> Dict[str, Any]:
    """G6-C (14-AT-13) — pindah lokasi kerja / pemegang aset dalam PT, berriwayat, tanpa jurnal."""
    actor = await require_permission(request, "fixed_asset", "update")
    await guard_doc(request, "fin_fixed_assets", await svc.get_asset(asset_id), not_found="Aset tidak ditemukan")
    try:
        a = await svc.pindah_lokasi(asset_id, payload.model_dump(), actor)
    except ValueError as e:
        raise _galat(e)
    h = (a.get("location_history") or [{}])[-1]
    await audit(actor.get("name", ""), "fixed_asset_moved", "fixed_asset", asset_id,
                {"from": h.get("from"), "to": h.get("to"), "holder": h.get("holder_to")})
    return a


@router.post("/fixed-assets/{asset_id}/selesaikan")
async def selesaikan_fixed_asset(asset_id: str, payload: SelesaikanIn, request: Request) -> Dict[str, Any]:
    """G6-C (AT-2) — aset dalam penyelesaian → aset (jurnal Dr aset kelompok / Cr aset dalam penyelesaian)."""
    actor = await require_permission(request, "fixed_asset", "update")
    await guard_doc(request, "fin_fixed_assets", await svc.get_asset(asset_id), not_found="Aset tidak ditemukan")
    try:
        a = await svc.selesaikan_adp(asset_id, payload.model_dump(exclude_none=True), actor)
    except ValueError as e:
        raise _galat(e)
    await audit(actor.get("name", ""), "fixed_asset_completed", "fixed_asset", asset_id,
                {"acquisition_cost": a.get("acquisition_cost"), "date": a.get("acquisition_date")})
    return a


@router.post("/fixed-assets/{asset_id}/dispose")
async def dispose_fixed_asset(asset_id: str, payload: DisposeIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "fixed_asset", "dispose")
    await guard_doc(request, "fin_fixed_assets", await svc.get_asset(asset_id), not_found="Aset tidak ditemukan")  # KN-B32
    try:
        a = await svc.dispose_asset(asset_id, payload.proceeds, actor,
                                    date=payload.date or "", note=payload.note or "",
                                    dokumen=payload.model_dump(exclude={"proceeds", "date", "note"}))
    except ValueError as e:
        raise _galat(e)
    await audit(actor.get("name", ""), "fixed_asset_disposed", "fixed_asset", asset_id,
                {"proceeds": payload.proceeds, "gain_loss": (a.get("disposal") or {}).get("gain_loss")})
    return a


# ── FASE E-7 (E7g) — PINDAH ASET TETAP ANTAR-PT ──────────────────────────────
@router.post("/fixed-assets/{asset_id}/transfer")
async def transfer_fixed_asset(asset_id: str, payload: FixedAssetTransferIn,
                               request: Request) -> Dict[str, Any]:
    """Pindahkan aset ke badan usaha lain di dalam grup (nilai buku + masa manfaat sisa).

    Bukan sekadar mengganti `entity_id`: aset lahir kembali di PT penerima, akumulasi
    penyusutan di PT pengirim dihapus lewat jurnal, dan laba pindah (bila harga di atas
    nilai buku) ikut dieliminasi di konsolidasi grup — karena pembelinya PT sendiri.
    """
    actor = await require_permission(request, "fixed_asset", "update")
    ctx = await entity_ctx(request)
    # KN-B32 — transfer memvalidasi entitas ASAL juga, bukan hanya tujuan.
    await guard_doc(request, "fin_fixed_assets", await svc.get_asset(asset_id), not_found="Aset tidak ditemukan")
    if payload.to_entity_id not in ctx.allowed_entity_ids:
        raise HTTPException(
            status_code=403,
            detail=("Anda tidak berwenang di badan usaha penerima — minta admin/manajer "
                    "yang ditugaskan di sana yang memindahkan asetnya."))
    try:
        res = await tsvc.transfer_to_entity(asset_id, payload.model_dump(), actor)
    except ValueError as e:
        raise _galat(e)
    await audit(actor.get("name", ""), "fixed_asset_transferred", "fixed_asset", asset_id,
                {"to_entity_id": payload.to_entity_id, "price": res["price"],
                 "book_value": res["book_value"], "gain": res["gain"],
                 "new_asset": res["new_asset"]["number"]})
    return res


@router.post("/fixed-assets/{asset_id}/transfer/settle")
async def settle_fixed_asset_transfer(asset_id: str, payload: FixedAssetTransferSettleIn,
                                      request: Request) -> Dict[str, Any]:
    """Catat pembayaran utang antar-PT atas aset yang dipindah (uang benar-benar pindah).

    PK-23 (FY-04) — pelaku wajib berwenang di PT PEMBAYAR (PT penerima aset); selain itu 403."""
    actor = await require_permission(request, "fixed_asset", "update")
    ctx = await entity_ctx(request)
    try:
        res = await tsvc.settle_transfer(asset_id, actor, payload.note or "",
                                         allowed_entity_ids=list(ctx.allowed_entity_ids))
    except ValueError as e:
        raise _galat(e)
    await audit(actor.get("name", ""), "fixed_asset_transfer_settled", "fixed_asset",
                asset_id, res)
    return res
