"""M3 — Makloon Orders router (transaksi subkontrak: create/issue/receive/cancel).

Koleksi kanonik `makloon_orders` (prefix mko_), SCOPED per entitas. Respons ARRAY/OBJEK
telanjang (kontrak KN). Auth wajib via require_permission("makloon_order", ...).
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request
from core_utils import PpnFaktur
from pydantic import BaseModel, Field

from db import db
from services import approval_policy_service as _aps   # KP-T4 — satu tabel kebijakan persetujuan
from dependencies import has_permission, require_permission, audit
from entity_scope import assert_entity_access, cakupan_daftar, entity_ctx, proyeksi_pagar
from pagination import halaman_berstatus, is_paged
from schemas import (
    MakloonOrderCreate, MakloonIssueIn, MakloonReceiveIn, MakloonOrderCancel,
    MakloonClaimIn, MakloonClaimDecisionIn, MakloonEstimateIn, MakloonServiceIn,
)
from services import contract_service as cs
from services import makloon_claim_service as mclaim
from services import makloon_persetujuan as mpj
from services import master_registry as mreg
from services.lingkup_gudang import pt_isian   # G3-A
from services.makloon_order_service import (
    lengkapi_daftar_mko,
    create_makloon_order, issue_step, receive_step, cancel_order, return_cancelled_material, partner_rolls,
    list_makloon_orders, makloon_order_detail, estimate_step_preview,
    record_service_step, cancel_partial_receipt, tutup_langkah_kiriman,
)

router = APIRouter(prefix="/api")


async def _dengan_peringatan(order: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """KODE P-11 (R-17) — `peringatan` = pemasok induk produk hasil langkah terakhir ≠ pemasok tertaut mitra langkah
    terakhir (`PEMASOK_MAKLOON_BEDA`) / mitra belum tertaut (`MITRA_MAKLOON_BELUM_TERTAUT`). Tidak memblokir, tidak
    disimpan (dihitung tiap jawaban); nama pemasok hanya untuk pelaku ber-visibilitas `supplier`."""
    from services.kode_produk_service import peringatan_makloon_untuk
    if not isinstance(order, dict):
        return order
    try:
        order["peringatan"] = await peringatan_makloon_untuk(actor, order)
    except Exception:  # noqa: BLE001 — peringatan tidak boleh menggagalkan jawaban sesudah tulisan tersimpan
        import logging
        logging.getLogger(__name__).exception("[KODE] peringatan pemasok makloon gagal dihitung (%s)", order.get("id"))
        order["peringatan"] = []
    return order


async def _peringatan_langkah_akhir(order: Dict[str, Any], seq: int, actor: Dict[str, Any], *,
                                    wajib_selesai: bool = False) -> Dict[str, Any]:
    """`peringatan` hanya bila aksi ini mengenai LANGKAH TERAKHIR (`wajib_selesai`: dan langkah itu kini `received`)."""
    from services.kode_produk_service import langkah_terakhir
    akhir = langkah_terakhir(order if isinstance(order, dict) else {}) or {}
    if int(akhir.get("seq") or 0) == int(seq or 0) and (not wajib_selesai or akhir.get("status") == "received"):
        await _dengan_peringatan(order, actor)
    return order


# ── FASE T — pemilih TAHAPAN PROSES untuk papan & form SPK ───────────────────
# Kenapa endpoint sendiri dan bukan `/api/enums` saja: form SPK butuh tahap yang
# SUDAH disaring (hanya yang boleh jadi langkah SPK, dan hanya yang berlaku untuk
# lini kerjanya). Menyaring di layar berarti setiap layar menyalin aturannya.

@router.get("/process-stages")
async def list_process_stages(request: Request, line: str = "",
                              spk_only: bool = True) -> List[Dict[str, Any]]:
    """Tahapan proses EFEKTIF untuk badan usaha aktif (dari master, fallback benih)."""
    await require_permission(request, "makloon_order", "view")
    ctx = await entity_ctx(request)
    ent = getattr(ctx, "active_entity_id", "") or ""
    if ent == "all":
        ent = ""
    if spk_only:
        return await mreg.stage_options(ent, line or "")
    return await mreg.stages_for_line(line or "", ent, spk_only=False)


@router.get("/process-stages/for-line/{line_code}")
async def process_stages_for_line(line_code: str, request: Request) -> List[Dict[str, Any]]:
    """Tahapan yang berlaku untuk satu lini kerja (kosong di master = semua lini)."""
    await require_permission(request, "makloon_order", "view")
    ctx = await entity_ctx(request)
    ent = getattr(ctx, "active_entity_id", "") or ""
    if ent == "all":
        ent = ""
    return await mreg.stage_options(ent, "" if line_code in ("all", "-") else line_code)


@router.get("/makloon-orders")
async def list_orders(request: Request, entity_id: str = None, status: str = None,
                      mode: str = None, line: str = None, limit: int = 500, skip: int = 0) -> Any:
    """FIX-7 (B3b LST-01) — `skip`/`limit` (bawaan & maks 500 = batas lama) + jumlah sungguhan di header
    `X-Total-Count`/`X-Truncated` (dulu terpotong 500 diam-diam). Array tetap (kompatibel)."""
    actor = await require_permission(request, "makloon_order", "view")
    ctx = await entity_ctx(request)
    query: Dict[str, Any] = {}
    halaman = is_paged(request)
    if status and not halaman:
        query["status"] = status
    if mode:
        query["mode"] = mode
    query = await cakupan_daftar("makloon_orders", query, ctx, entity_id)
    from services import line_scope as _lines
    query = _lines.narrow(query, actor, line)   # FASE L — pagar & penyaring lini
    if halaman:
        hal = await halaman_berstatus(request, db.makloon_orders, query, status=status or "", urut=("created_at", -1),
                                      cari=("mko_number", "material_name", "final_output_name", "steps.makloon_name"))
        return {**hal, "items": await lengkapi_daftar_mko(hal["items"])}
    from pagination import clamp_limit, window_meta, window_headers
    lim, sk = clamp_limit(limit, 500, 500), clamp_limit(skip, 0, 10 ** 7, minimum=0)
    rows = await list_makloon_orders(query, skip=sk, limit=lim)
    total = await db.makloon_orders.count_documents(query)
    from fastapi.encoders import jsonable_encoder
    from starlette.responses import JSONResponse
    return JSONResponse(jsonable_encoder(rows), headers=window_headers(window_meta(total, len(rows), sk, lim)))


@router.post("/makloon-orders")
async def create_order(payload: MakloonOrderCreate, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "makloon_order", "create")
    ctx = await entity_ctx(request)
    data = payload.model_dump()
    from entity_scope import resolve_requested_entity
    entity_id = pt_isian(ctx, data.get("entity_id") or "", "Pilih dulu SPK ini untuk PT mana.") if ctx.lintas_pt_gudang \
        else resolve_requested_entity(ctx, data.get("entity_id"))   # G3-A — PT isian diadu dengan PT penugasan
    # FASE D (PS-03) — pagar "override yield wajib beralasan" TIDAK lagi berdiri di sini.
    # Ia pindah ke `services/makloon_order_service.assert_yield_reason()` supaya SEMUA
    # penulis mematuhinya (API, seed, migrasi, realisasi PR), bukan hanya yang lewat
    # HTTP. Router tinggal mencatat jejak auditnya setelah SPK lahir.
    # G2-E (O11-3) — menyimpang dari rantai artikel (mode PT `block`) butuh izin khusus; dibaca dari izin aktor.
    order = await create_makloon_order(data, entity_id=entity_id, actor_name=actor.get("name", ""),
                                       can_deviate=await has_permission(actor, "makloon_order", "deviate_route"),
                                       penilai=mpj.penilai_wizard(actor))   # G1-H — batas persetujuan yang sama dengan PR
    for i, s in enumerate(data.get("steps") or [], start=1):
        if float(s.get("yield_factor") or 0) > 0:
            await audit(actor.get("name", ""), "makloon_yield_override", "makloon_order",
                        order["id"], {"step": i, "yield_factor": s.get("yield_factor"),
                                      "reason": s.get("yield_override_reason", "")})
    await audit(actor.get("name", ""), "makloon_order_created", "makloon_order", order["id"],
                {"mko_number": order.get("mko_number"), "mode": order.get("mode"),
                 "steps": len(order.get("steps", []))})
    return await _dengan_peringatan(order, actor)


@router.post("/makloon-orders/estimate")
async def estimate_step(payload: MakloonEstimateIn, request: Request) -> Dict[str, Any]:
    """Pratinjau langkah wizard: kontrak aktif → susut → estimasi GSM → tarif (auditable)."""
    await require_permission(request, "makloon_order", "view")
    ctx = await entity_ctx(request)
    data = payload.model_dump()
    from entity_scope import resolve_requested_entity
    data["entity_id"] = resolve_requested_entity(ctx, data.get("entity_id"))
    return await estimate_step_preview(data)


@router.post("/makloon-orders/chain-check")
async def chain_check(payload: Dict[str, Any], request: Request) -> Dict[str, Any]:
    """G2-E (MK-3) — pratinjau rantai artikel payload Wizard (kain dasar, rute terdaftar, data belum lengkap) tanpa
    menyimpan; menyebut apakah alasan dan izin menyimpang akan diminta saat simpan."""
    actor = await require_permission(request, "makloon_order", "create")
    ctx = await entity_ctx(request)
    from entity_scope import resolve_requested_entity
    from services.makloon_order_service import chain_check_preview
    entity_id = resolve_requested_entity(ctx, (payload or {}).get("entity_id") or "")   # N1 — diadu dengan cakupan
    return await chain_check_preview(payload or {}, entity_id=entity_id,
                                     can_deviate=await has_permission(actor, "makloon_order", "deviate_route"))


# ── FASE D — Selisih & klaim (PS-11 · D-09) ─────────────────────────────────
@router.get("/makloon-orders/claims")
async def list_claims(request: Request, status: str = "", entity_id: Optional[str] = None,
                      limit: int = 200) -> List[Dict[str, Any]]:
    await require_permission(request, "makloon_order", "view")
    ctx = await entity_ctx(request)
    flt = await cakupan_daftar("makloon_orders", {}, ctx, entity_id)
    from pagination import clamp_limit   # FIX-5 (B3b LST-03)
    return await mclaim.list_claims(flt, status=status, limit=clamp_limit(limit, 200, 500))


@router.get("/makloon-orders/claims/stats")
async def claim_stats(request: Request, entity_id: Optional[str] = None) -> Dict[str, Any]:
    await require_permission(request, "makloon_order", "view")
    ctx = await entity_ctx(request)
    flt = await cakupan_daftar("makloon_orders", {}, ctx, entity_id)
    return await mclaim.claim_stats(flt)


@router.get("/makloon-orders/plan-from-route")
async def plan_from_route(request: Request, product_id: str, qty: float = 0) -> Dict[str, Any]:
    """MP-T2 — langkah SPK terisi dari rute utama barang hasil (tahap, mitra, kontrak, resep, bahan, qty bahan)."""
    await require_permission(request, "makloon_order", "create")
    ctx = await entity_ctx(request)
    from services import product_route_service as _routes
    return await _routes.plan_makloon(product_id, qty, ctx.active_entity_id)


class StepForwardIn(BaseModel):
    actual_output_qty: float = Field(..., gt=0)
    rolls: List[Dict[str, Any]] = Field(default_factory=list)   # kosong = hasil antara cukup jumlahnya (K-67)
    supplier_invoice_no: str = ""
    note: str = ""


@router.post("/makloon-orders/{mko_id}/steps/{seq}/forward")
async def forward_to_next(mko_id: str, seq: int, payload: StepForwardIn, request: Request) -> Dict[str, Any]:
    """MP-T4a (K-62, K-66) — kain langkah `seq` diteruskan langsung dari mitranya ke mitra langkah berikut (dicatat MD)."""
    actor = await require_permission(request, "makloon_order", "forward")
    ctx = await entity_ctx(request)
    await _assert_access(mko_id, ctx)
    from services.makloon_order_service import forward_step
    order = await forward_step(mko_id, seq, payload.model_dump(), actor_name=actor.get("name", ""),
                               can_set_service_value=False)
    await audit(actor.get("name", ""), "makloon_forwarded", "makloon_order", mko_id,
                {"step_seq": seq, "qty": payload.actual_output_qty, "rolls": len(payload.rolls)})
    return order


class StepPartnerIn(BaseModel):
    makloon_id: str
    contract_id: str = ""


@router.post("/makloon-orders/{mko_id}/steps/{seq}/partner")
async def set_partner(mko_id: str, seq: int, payload: StepPartnerIn, request: Request) -> Dict[str, Any]:
    """MP-T2 (K-61) — isi/ganti mitra langkah yang bahannya belum dikirim."""
    actor = await require_permission(request, "makloon_order", "create")
    ctx = await entity_ctx(request)
    await _assert_access(mko_id, ctx)
    from services.makloon_order_service import set_step_partner
    order = await set_step_partner(mko_id, seq, makloon_id=payload.makloon_id, contract_id=payload.contract_id,
                                   actor_name=actor.get("name", ""))
    await audit(actor.get("name", ""), "makloon_partner_set", "makloon_order", mko_id,
                {"step_seq": seq, "makloon_id": payload.makloon_id, "contract_id": payload.contract_id})
    return await _dengan_peringatan(order, actor)


class ServiceInvoiceIn(BaseModel):
    supplier_invoice_no: str = Field(..., min_length=1, max_length=80)
    invoice_date: str = ""
    net_amount: float = Field(..., ge=0)
    ppn_amount: PpnFaktur = Field(0, ge=0)
    # G6-B (MK-2) — tagihan yang dicocokkan (tagihan per kiriman; kosong = tagihan langkah) dan alasan selisih di atas
    # toleransi PT (pengajuan ke penyetuju tagihan pemasok).
    bill_id: str = Field("", max_length=80)
    alasan: str = Field("", max_length=300)


@router.post("/makloon-orders/{mko_id}/steps/{seq}/service-invoice")
async def match_service_invoice(mko_id: str, seq: int, payload: ServiceInvoiceIn, request: Request) -> Dict[str, Any]:
    """MP-T4b (K-78) — cocokkan faktur mitra ke tagihan jasa yang menunggu faktur (sakelar PT `saat_faktur`):
    GR/IR 2-1150 → Hutang 2-1100 (+ PPN Masukan). Pemegang `vendor_bill.create` (sama dengan nilai tagihan jasa).
    G6-B (O9-2 b) — selisih dalam toleransi PT dicocokkan langsung; di atasnya diajukan dengan alasan."""
    actor = await require_permission(request, "vendor_bill", "create")
    ctx = await entity_ctx(request)
    await _assert_access(mko_id, ctx)
    from services import makloon_ap_service as _ap
    out = await _ap.match_invoice(mko_id, seq, payload.model_dump(), actor_name=actor.get("name", ""), actor=actor)
    diajukan = out.get("status") == "menunggu_persetujuan"
    await audit(actor.get("name", ""), "makloon_service_invoice_variance_requested" if diajukan
                else "makloon_service_invoice_matched", "makloon_order", mko_id,
                {"step_seq": seq, "supplier_invoice_no": payload.supplier_invoice_no.strip(),
                 "net_amount": payload.net_amount, "ppn_amount": payload.ppn_amount, "bill_id": out["bill_id"],
                 "selisih": out.get("selisih", 0), "alasan": payload.alasan.strip()})
    return out


class ServiceInvoiceDecisionIn(BaseModel):
    bill_id: str = Field("", max_length=80)
    catatan: str = Field("", max_length=300)
    # Putaran perbaikan 1 (T3-I1) — potret pengajuan yang DILIHAT pemutus: id pengajuan + nominal selisihnya.
    request_id: str = Field("", max_length=80)
    nominal: Optional[float] = None


async def _putus_selisih(mko_id: str, seq: int, payload: ServiceInvoiceDecisionIn, request: Request,
                         actor: Dict[str, Any], setuju: bool) -> Dict[str, Any]:
    ctx = await entity_ctx(request)
    await _assert_access(mko_id, ctx)
    from services import makloon_ap_service as _ap
    out = await _ap.putus_selisih(mko_id, seq, payload.bill_id, setuju=setuju, actor=actor, catatan=payload.catatan,
                                  request_id=payload.request_id, nominal=payload.nominal)
    await audit(actor.get("name", ""), "makloon_service_invoice_variance_" + ("approved" if setuju else "rejected"),
                "makloon_order", mko_id, {"step_seq": seq, "bill_id": out.get("bill_id"), "catatan": payload.catatan})
    return out


@router.post("/makloon-orders/{mko_id}/steps/{seq}/service-invoice/approve")
async def approve_service_invoice_variance(mko_id: str, seq: int, payload: ServiceInvoiceDecisionIn,
                                           request: Request) -> Dict[str, Any]:
    """G6-B (O9-2) — setujui selisih faktur jasa makloon di atas toleransi (pemegang `vendor_bill.approve`; kontrol dua
    orang "Tagihan pemasok", pembanding = pengaju)."""
    actor = await require_permission(request, "vendor_bill", "approve")
    return await _putus_selisih(mko_id, seq, payload, request, actor, True)


@router.post("/makloon-orders/{mko_id}/steps/{seq}/service-invoice/reject")
async def reject_service_invoice_variance(mko_id: str, seq: int, payload: ServiceInvoiceDecisionIn,
                                          request: Request) -> Dict[str, Any]:
    """G6-B (O9-2) — tolak pengajuan selisih faktur (alasan wajib); tagihan kembali menunggu faktur."""
    actor = await require_permission(request, "vendor_bill", "approve")
    return await _putus_selisih(mko_id, seq, payload, request, actor, False)


@router.get("/makloon-orders/{mko_id}/order-references/{file_id}")
async def get_order_reference(mko_id: str, file_id: str, request: Request):
    """G1-A — foto dari pesanan khusus yang ikut ke order makloon ini (berkas yang sama dengan di pesanannya)."""
    await require_permission(request, "makloon_order", "view")
    ctx = await entity_ctx(request)
    doc = await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Order makloon tidak ditemukan")
    assert_entity_access(doc, "makloon_orders", ctx)
    from services.special_order_brief import jawab_foto
    return await jawab_foto(doc, file_id)


@router.get("/makloon-orders/{mko_id}")
async def get_order(mko_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "makloon_order", "view")
    ctx = await entity_ctx(request)
    data = await makloon_order_detail(mko_id)
    if not data:
        raise HTTPException(status_code=404, detail="Order makloon tidak ditemukan")
    assert_entity_access(data, "makloon_orders", ctx)
    # PK-38 (IA-08) — layar tahu isian nilai tagihan jasa mana yang ditampilkan untuk pelaku ini.
    # Nilai tagihan jasa (ongkos, biaya lain, PPN, no. faktur) ditentukan pemegang `vendor_bill.create` (bagian
    # Pembelian); pelaku lain hanya menandai selesai — tarif dari kontrak.
    editable = await has_permission(actor, "vendor_bill", "create")
    for s in data.get("steps") or []:
        s["service_value_editable"] = editable
    data["approval"] = await mpj.keputusan(data, actor)   # G1-H — tombol putusan atau siapa yang ditunggu
    return await _dengan_peringatan(data, actor)


class OrderDecisionIn(BaseModel):
    notes: str = Field("", max_length=500)


async def _putuskan(putusan, mko_id: str, payload: OrderDecisionIn, request: Request, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Jenjang, aturan dua orang, jejak, dan audit ada di `services/makloon_persetujuan.py`."""
    await _assert_access(mko_id, await entity_ctx(request))
    order = await putusan(mko_id, actor, payload.notes.strip())
    order["approval"] = await mpj.keputusan(order, actor)
    return order


@router.post("/makloon-orders/{mko_id}/approve")
async def approve_order(mko_id: str, request: Request, payload: OrderDecisionIn = OrderDecisionIn()) -> Dict[str, Any]:
    """G1-H — setujui order makloon (atau perubahan nilainya) yang melewati batas; jenjangnya sama dengan permintaan pembelian."""
    actor = await require_permission(request, "purchase_requisition", "approve")
    return await _putuskan(mpj.setujui, mko_id, payload, request, actor)


@router.post("/makloon-orders/{mko_id}/reject")
async def reject_order(mko_id: str, payload: OrderDecisionIn, request: Request) -> Dict[str, Any]:
    """G1-H — tolak: order baru dibatalkan, perubahan pada order berjalan dikembalikan."""
    actor = await require_permission(request, "purchase_requisition", "reject")
    return await _putuskan(mpj.tolak, mko_id, payload, request, actor)


class PoBahanIn(BaseModel):
    """Yang dibetulkan sebelum PO bahannya dibuat lagi. Tidak dikirim = memakai isian saat ordernya dibuat; harga 0 = dicarikan dari
    kontrak atau harga terakhir pemasoknya."""
    supplier_id: Optional[str] = None
    supplier_name: Optional[str] = Field(None, max_length=200)
    material_price: Optional[float] = Field(None, ge=0)
    expected_delivery_date: Optional[str] = Field(None, max_length=10)
    po_id: str = ""   # diisi = tautkan PO yang sudah dibuat sendiri, bukan membuat yang baru


@router.post("/makloon-orders/{mko_id}/material-po")
async def create_material_po(mko_id: str, request: Request, payload: PoBahanIn = PoBahanIn()) -> Dict[str, Any]:
    """T-26 — "Buat PO bahan" untuk order Beli + Proses yang bahannya belum dipesan, atau menautkan PO yang sudah dibuat sendiri.
    Aturannya di `services/makloon_po_bahan.py`."""
    from services import makloon_po_bahan as mpb
    actor = await require_permission(request, "makloon_order", "create")
    await _assert_access(mko_id, await entity_ctx(request))
    if payload.po_id:
        await require_permission(request, "purchase_order", "view")
    order = await mpb.buat_lagi(mko_id, payload.model_dump(), actor, payload.po_id)
    order = (await mpb.tandai([order]))[0]
    await audit(actor.get("name", ""), "makloon_material_po", "makloon_order", mko_id,
                {"mko_number": order.get("mko_number"), "po_number": order.get("po_number") or "", "ditautkan": bool(payload.po_id), "gagal": bool(order["po_bahan_belum"])})
    return order


@router.get("/makloon-orders/{mko_id}/material-po/candidates")
async def material_po_candidates(mko_id: str, request: Request) -> Dict[str, Any]:
    """T-26 — PO yang sudah dibuat sendiri dan bisa ditautkan sebagai PO bahan order ini."""
    from services import makloon_po_bahan as mpb
    await require_permission(request, "makloon_order", "create")
    await require_permission(request, "purchase_order", "view")
    await _assert_access(mko_id, await entity_ctx(request))
    order = await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0}) or {}
    if not (await mpb.tandai([order]))[0]["po_bahan_belum"]:
        return {"items": []}
    return {"items": mpb.tampil(await mpb.calon_po(order))}


@router.get("/makloon-orders/material-po/candidates")
async def material_po_candidates_baru(request: Request, product_id: str, qty: float, unit: str = "", entity_id: str = "") -> Dict[str, Any]:
    """T-26 — sebelum ordernya dibuat: PO bahan yang masih akan datang dan belum dipakai, mis. dari order makloon yang dibatalkan."""
    from entity_scope import resolve_requested_entity
    from services import makloon_po_bahan as mpb
    await require_permission(request, "makloon_order", "create")
    await require_permission(request, "purchase_order", "view")
    pt = resolve_requested_entity(await entity_ctx(request), entity_id)
    return {"items": mpb.tampil(await mpb.calon_po({"entity_id": pt, "material_product_id": product_id, "material_qty": qty, "material_unit": unit})) if qty > 0 else []}


@router.get("/makloon-orders/{mko_id}/shipments")
async def list_shipments(mko_id: str, request: Request) -> Dict[str, Any]:
    """MP-T5a (K-75) — surat jalan kirim bahan per pengiriman langkah (daftar roll)."""
    await require_permission(request, "makloon_order", "view")
    ctx = await entity_ctx(request)
    await _assert_access(mko_id, ctx)
    rows = await db.makloon_shipments.find({"mko_id": mko_id}, {"_id": 0}).sort("step_seq", 1).to_list(100)
    return {"items": rows}


@router.get("/makloon-orders/{mko_id}/material-ledger")
async def get_material_ledger(mko_id: str, request: Request) -> Dict[str, Any]:
    """L04 LN-043 — forecast · cadangan · dikirim/di mitra · terpakai · kembali · susut per MKO (hanya-baca)."""
    await require_permission(request, "makloon_order", "view")
    ctx = await entity_ctx(request)
    order = await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0, "timeline": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order makloon tidak ditemukan")
    assert_entity_access(order, "makloon_orders", ctx)
    from services.makloon_material_ledger import material_ledger
    return await material_ledger(order)


@router.post("/makloon-orders/{mko_id}/issue")
async def issue_order_step(mko_id: str, payload: MakloonIssueIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "makloon_order", "issue")
    ctx = await entity_ctx(request)
    await _assert_access(mko_id, ctx)
    if payload.from_warehouse_id:   # E4.1 — bahan keluar dari gudang yang boleh dipakai
        from services import warehouse_scope_service as whscope
        await whscope.assert_usable(payload.from_warehouse_id, ctx.pt_izin_gudang,
                                   action="mengeluarkan bahan dari sini",
                                   field_label="Gudang asal")
    order = await issue_step(mko_id, payload.step_seq,
                             from_warehouse_id=payload.from_warehouse_id,
                             doc_uom=payload.doc_uom, doc_qty=payload.doc_qty,
                             roll_ids=payload.roll_ids, roll_codes=payload.roll_codes,
                             actor_name=actor.get("name", ""),
                             can_approve_deviation=await has_permission(   # GRG — penjaga toleransi kirim
                                 actor, "makloon_order", "approve_issue_deviation"),
                             deviation_reason=payload.deviation_reason)
    await audit(actor.get("name", ""), "makloon_order_issued", "makloon_order", mko_id,
                {"step_seq": payload.step_seq, "doc_uom": payload.doc_uom,
                 "doc_qty": payload.doc_qty, "roll_count": len(payload.roll_ids) + len(payload.roll_codes)})
    return order


@router.get("/makloon-orders/{mko_id}/steps/{seq}/issue-rolls")
async def issue_rolls_ep(mko_id: str, seq: int, request: Request, warehouse_id: str = "") -> Dict[str, Any]:
    """Pop-up Issue mode "Pilih roll": roll bahan di gudang sumber (boleh dipilih + yang tertahan beserta
    alasannya, dengan EPC untuk pencocokan pindai). Aturan kelayakan = validasi issue (`makloon_issue_rolls`).
    Endpoint sendiri, bukan `/inventory/rolls/available`: picker itu menawarkan PANJANG BEBAS roll yang sebagian
    dipesan & tidak membawa EPC/tahanan inspeksi — roll seperti itu akan ditolak saat issue."""
    await require_permission(request, "makloon_order", "view")
    ctx = await entity_ctx(request)
    await _assert_access(mko_id, ctx)
    from services import makloon_issue_rolls as mir
    return await mir.candidates_for(mko_id, seq, warehouse_id.strip())


@router.post("/makloon-orders/{mko_id}/receive")
async def receive_order_step(mko_id: str, payload: MakloonReceiveIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "makloon_order", "receive")
    ctx = await entity_ctx(request)
    await _assert_access(mko_id, ctx)
    from services.receiving_mode_service import guard_makloon_receive
    await guard_makloon_receive(await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0, "entity_id": 1}) or {})
    data = payload.model_dump()
    import domain_registry as _dr
    try:  # GRN Fase 0.4 — grade roll makloon mengikuti SSOT (A+→A, C→BS; tak dikenal → 400)
        for _r in data.get("rolls") or []:
            _r["grade"] = _dr.require_grade(_r.get("grade"), "A")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    order = await receive_step(mko_id, payload.step_seq, data,
                               actor_name=actor.get("name", ""),
                               can_set_service_value=await has_permission(actor, "vendor_bill", "create"))   # PK-38
    await audit(actor.get("name", ""), "makloon_order_received", "makloon_order", mko_id,
                {"step_seq": payload.step_seq})
    return await _peringatan_langkah_akhir(order, payload.step_seq, actor)   # KODE R-17 — terima hasil langkah terakhir


@router.post("/makloon-orders/{mko_id}/steps/{seq}/tutup-kiriman")
async def close_step_after_shipments(mko_id: str, seq: int, request: Request) -> Dict[str, Any]:
    """G6-B (O9-4; putaran perbaikan 2) — tutup langkah yang seluruh hasilnya sudah datang per kiriman. Aksi tersendiri,
    bukan penerimaan barang: tidak terkena penjaga mode penerimaan (berlaku sama di PT bermode Kedatangan Barang). Izin =
    menerima hasil makloon (`makloon_order.receive`)."""
    actor = await require_permission(request, "makloon_order", "receive")
    ctx = await entity_ctx(request)
    await _assert_access(mko_id, ctx)
    order = await tutup_langkah_kiriman(mko_id, seq, actor_name=actor.get("name", ""),
                                        can_set_service_value=await has_permission(actor, "vendor_bill", "create"))
    await audit(actor.get("name", ""), "makloon_step_closed_after_shipments", "makloon_order", mko_id, {"step_seq": seq})
    return await _peringatan_langkah_akhir(order, seq, actor, wajib_selesai=True)   # KODE R-17


class PartialCancelIn(BaseModel):
    reason: str = Field("", max_length=300)


@router.post("/makloon-orders/{mko_id}/steps/{seq}/partial-receipts/{grn_id}/cancel")
async def cancel_partial(mko_id: str, seq: int, grn_id: str, payload: PartialCancelIn,
                         request: Request) -> Dict[str, Any]:
    """Batalkan kiriman makloon sebagian yang masih DITAHAN (sebelum kiriman terakhir)."""
    actor = await require_permission(request, "makloon_order", "receive")
    ctx = await entity_ctx(request)
    await _assert_access(mko_id, ctx)
    order = await cancel_partial_receipt(mko_id, seq, grn_id, payload.reason, actor)
    await audit(actor.get("name", ""), "makloon_partial_cancelled", "makloon_order", mko_id,
                {"step_seq": seq, "grn_id": grn_id, "reason": payload.reason.strip()})
    return order


@router.post("/makloon-orders/{mko_id}/record-service")
async def record_order_service(mko_id: str, payload: MakloonServiceIn,
                               request: Request) -> Dict[str, Any]:
    """FASE T — catat JASA langkah yang tidak memindahkan kain (mis. pembuatan kasa).

    Izinnya sengaja `receive` (bukan `issue`): aksi ini MENYELESAIKAN langkah dan
    melahirkan tagihan mitra, jadi wewenangnya setara menerima hasil — bukan setara
    mengeluarkan bahan.
    """
    actor = await require_permission(request, "makloon_order", "receive")
    ctx = await entity_ctx(request)
    await _assert_access(mko_id, ctx)
    order = await record_service_step(mko_id, payload.step_seq, payload.model_dump(),
                                      actor_name=actor.get("name", ""),
                                      can_set_service_value=await has_permission(actor, "vendor_bill", "create"))
    await audit(actor.get("name", ""), "makloon_service_recorded", "makloon_order", mko_id,
                {"step_seq": payload.step_seq, "tariff": payload.tariff,
                 "aux_cost": payload.aux_cost, "note": payload.note})
    return await _peringatan_langkah_akhir(order, payload.step_seq, actor, wajib_selesai=True)   # KODE R-17


@router.post("/makloon-orders/{mko_id}/claim")
async def propose_claim(mko_id: str, payload: MakloonClaimIn, request: Request) -> Dict[str, Any]:
    """Ajukan tindakan klaim selisih (potong bon / ganti rugi / terima) — butuh approval."""
    actor = await require_permission(request, "makloon_order", "claim")
    ctx = await entity_ctx(request)
    await _assert_access(mko_id, ctx)
    try:
        order = await mclaim.propose_claim(mko_id, payload.step_seq, action=payload.action,
                                           amount=payload.amount, reason=payload.reason,
                                           actor=actor.get("name", ""), actor_id=actor.get("id", ""),
                                           dilihat=payload.dilihat and payload.dilihat.model_dump())
    except mclaim.ClaimError as exc:
        raise HTTPException(status_code=409 if isinstance(exc, mclaim.ClaimConflict) else 400, detail=str(exc)) from exc
    await audit(actor.get("name", ""), "makloon_claim_proposed", "makloon_order", mko_id,
                {"step_seq": payload.step_seq, "action": payload.action,
                 "amount": payload.amount, "reason": payload.reason})
    return order


@router.post("/makloon-orders/{mko_id}/claim/approve")
async def approve_claim(mko_id: str, payload: MakloonClaimDecisionIn,
                        request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "makloon_order", "claim_approve")
    ctx = await entity_ctx(request)
    await _assert_access(mko_id, ctx)
    # KF-T6 — pengusul klaim ≠ penyetuju dari `kontrol.klaim_makloon.*` (bawaan satu orang).
    mko = await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0, "entity_id": 1, "mko_number": 1, "steps": 1}) or {}
    cl = next(((s.get("claim") or {}) for s in mko.get("steps") or [] if s.get("seq") == payload.step_seq), {})
    if cl.get("status") == "pending_approval":
        from services import dual_control as _dc
        await _dc.tolak_bila_pelaku_sama("klaim_makloon", {**cl, "id": mko_id, "number": mko.get("mko_number", "")},
                                         actor, mko.get("entity_id", ""), nominal=float(cl.get("amount") or 0),
                                         pengaju=[cl.get("proposed_by_id"), cl.get("proposed_by")])
    try:
        order = await mclaim.approve_claim(mko_id, payload.step_seq, actor=actor.get("name", ""),
                                           actor_role=actor.get("role", ""), note=payload.note,
                                           dilihat=payload.dilihat and payload.dilihat.model_dump())
    except mclaim.ClaimError as exc:
        raise HTTPException(status_code=409 if isinstance(exc, mclaim.ClaimConflict) else 400, detail=str(exc)) from exc
    await audit(actor.get("name", ""), "makloon_claim_approved", "makloon_order", mko_id,
                {"step_seq": payload.step_seq, "note": payload.note})
    return order


@router.post("/makloon-orders/{mko_id}/claim/reject")
async def reject_claim(mko_id: str, payload: MakloonClaimDecisionIn,
                       request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "makloon_order", "claim_approve")
    ctx = await entity_ctx(request)
    await _assert_access(mko_id, ctx)
    try:
        order = await mclaim.reject_claim(mko_id, payload.step_seq,
                                          reason=payload.reason or payload.note,
                                          actor=actor.get("name", ""),
                                          actor_role=actor.get("role", ""),
                                          dilihat=payload.dilihat and payload.dilihat.model_dump())
    except mclaim.ClaimError as exc:
        raise HTTPException(status_code=409 if isinstance(exc, mclaim.ClaimConflict) else 400, detail=str(exc)) from exc
    await audit(actor.get("name", ""), "makloon_claim_rejected", "makloon_order", mko_id,
                {"step_seq": payload.step_seq, "reason": payload.reason or payload.note})
    return order


@router.post("/makloon-orders/{mko_id}/cancel")
async def cancel_order_ep(mko_id: str, payload: MakloonOrderCancel, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "makloon_order", "cancel")
    ctx = await entity_ctx(request)
    await _assert_access(mko_id, ctx)
    order = await cancel_order(mko_id, reason=payload.reason, actor_name=actor.get("name", ""))
    await audit(actor.get("name", ""), "makloon_order_cancelled", "makloon_order", mko_id,
                {"reason": payload.reason})
    return order


class PartialReturnIn(BaseModel):
    roll_id: str
    qty: float


class MaterialReturnIn(BaseModel):
    reason: str = Field(..., max_length=300)
    roll_ids: Optional[List[str]] = None
    partial: Optional[List[PartialReturnIn]] = None   # L04 — retur sebagian panjang satu roll (roll dipecah)


class MaterialLossIn(BaseModel):
    reason: str = Field(..., max_length=300)
    roll_ids: Optional[List[str]] = None
    partial: Optional[List[PartialReturnIn]] = None   # L04 — susut sebagian panjang roll (roll dipecah di mitra)


class LossDecisionIn(BaseModel):
    approve: bool
    note: str = Field("", max_length=300)
    settle: str = "tagih_ganti"     # tagih_ganti (piutang klaim) | potong_bon (potong tagihan jasa mitra)
    bill_id: str = ""


class StepToleranceIn(BaseModel):
    tolerance_pct: float
    reason: str = Field(..., max_length=300)


@router.post("/makloon-orders/{mko_id}/steps/{seq}/tolerance")
async def step_tolerance_ep(mko_id: str, seq: int, payload: StepToleranceIn, request: Request) -> Dict[str, Any]:
    from services.makloon_order_service import set_step_tolerance
    actor = await require_permission(request, "supplier_contract", "update")
    ctx = await entity_ctx(request)
    await _assert_access(mko_id, ctx)
    order = await set_step_tolerance(mko_id, seq, pct=payload.tolerance_pct, reason=payload.reason,
                                     actor=actor.get("name", ""))
    await audit(actor.get("name", ""), "mko_step_tolerance_changed", "makloon_orders", mko_id,
                {"step_seq": seq, "tolerance_pct": payload.tolerance_pct, "reason": payload.reason})
    return order


@router.get("/makloon-orders/{mko_id}/steps/{seq}/deductible-bills")
async def deductible_bills_ep(mko_id: str, seq: int, request: Request) -> List[Dict[str, Any]]:
    from services import makloon_loss_service as mls
    await require_permission(request, "makloon_order", "approve_loss")
    ctx = await entity_ctx(request)
    await _assert_access(mko_id, ctx)
    return await mls.deductible_bills(mko_id, seq)


@router.post("/makloon-orders/{mko_id}/steps/{seq}/material-loss")
async def material_loss_ep(mko_id: str, seq: int, payload: MaterialLossIn, request: Request) -> Dict[str, Any]:
    from services import makloon_loss_service as mls
    actor = await require_permission(request, "makloon_order", "record_loss")
    ctx = await entity_ctx(request)
    await _assert_access(mko_id, ctx)
    partial = [p.model_dump() for p in payload.partial] if payload.partial is not None else None
    order = await mls.record_loss(mko_id, seq, roll_ids=payload.roll_ids, reason=payload.reason, actor=actor,
                                  partial=partial)
    await audit(actor.get("name", ""), "material_loss_recorded", "makloon_orders", mko_id,
                {"step_seq": seq, "roll_ids": payload.roll_ids, "reason": payload.reason})
    return order


@router.post("/makloon-orders/{mko_id}/steps/{seq}/material-loss/{loss_id}/decide")
async def material_loss_decide_ep(mko_id: str, seq: int, loss_id: str, payload: LossDecisionIn,
                                  request: Request) -> Dict[str, Any]:
    from services import makloon_loss_service as mls
    actor = await require_permission(request, "makloon_order", "approve_loss")
    ctx = await entity_ctx(request)
    await _assert_access(mko_id, ctx)
    await _aps.guard_door("makloon_loss", actor, collection="makloon_orders", doc_id=mko_id,
                          action="approve" if payload.approve else "reject")   # KP-T4
    order = await mls.decide_loss(mko_id, seq, loss_id, approve=payload.approve, note=payload.note, actor=actor,
                                  settle=payload.settle, bill_id=payload.bill_id)
    await audit(actor.get("name", ""), "material_loss_" + ("approved" if payload.approve else "rejected"),
                "makloon_orders", mko_id, {"step_seq": seq, "loss_id": loss_id, "note": payload.note})
    return order


@router.get("/makloon-orders/{mko_id}/steps/{seq}/partner-rolls")
async def partner_rolls_ep(mko_id: str, seq: int, request: Request) -> Dict[str, Any]:
    await require_permission(request, "makloon_order", "view")
    ctx = await entity_ctx(request)
    await _assert_access(mko_id, ctx)
    return await partner_rolls(mko_id, seq)


@router.post("/makloon-orders/{mko_id}/steps/{seq}/return-material")
async def return_material_ep(mko_id: str, seq: int, payload: MaterialReturnIn,
                             request: Request) -> Dict[str, Any]:
    """P05 DEC-13 — catat retur bahan dari mitra untuk order yang sudah dibatalkan."""
    actor = await require_permission(request, "makloon_order", "cancel")
    ctx = await entity_ctx(request)
    await _assert_access(mko_id, ctx)
    partial = [p.model_dump() for p in payload.partial] if payload.partial is not None else None
    order = await return_cancelled_material(mko_id, seq, reason=payload.reason, roll_ids=payload.roll_ids,
                                            partial=partial, actor_name=actor.get("name", ""))
    await audit(actor.get("name", ""), "makloon_material_returned", "makloon_order", mko_id,
                {"step_seq": seq, "reason": payload.reason.strip(), "roll_ids": payload.roll_ids, "partial": partial})
    return order


async def _assert_access(mko_id: str, ctx) -> None:
    doc = await db.makloon_orders.find_one({"id": mko_id}, proyeksi_pagar("makloon_orders"))
    if not doc:
        raise HTTPException(status_code=404, detail="Order makloon tidak ditemukan")
    assert_entity_access(doc, "makloon_orders", ctx)
