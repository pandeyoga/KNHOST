"""Special Orders Router - Sub-fase 1.12

Handles custom product orders (products not yet in catalog).
Status flow aligned with sales_orders for consistency.
"""
import json
import logging
from typing import Any, Dict, Optional, Union
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
import penjaga_isian
from db import db
from services import simpan_usang
from services import pintu_status
from dependencies import has_permission, require_permission, audit, current_user
from core_utils import new_id, now_iso, rupiah, safe_doc
from entity_scope import entity_ctx, resolve_list_scope, assert_entity_access
from pagination import envelope, fetch_page, get_page_params, is_paged
from services.cari_dokumen import saring_cari
from services.special_order_service import (
    generate_special_order_number,
    can_approve_special_order,
    approve_special_order,
    reject_special_order,
    transition_special_order_status,
    create_sku_from_special_order,
)
from services import approval_policy_service as aps   # KP-T4 — ambang & penyetuju dari Aturan Persetujuan
from services import approval_matrix_service as amx  # PS-20 — PO Custom 2 tingkat (Manager → Direksi)
from services import special_order_routing as routing
from services import special_order_perkiraan as perkiraan
from services import special_order_phase2 as p2
from services import special_order_items as so_items
from fastapi import UploadFile, File, Form
from fastapi.responses import Response
from services.doc_events import catat_tingkat
from services.rnd_spec_service import RndError
from schemas import (
    SyaratDilihat,
    PurchaseRequisitionCreate, PurchaseRequisitionItem, SpecialOrderToPR,
    SalesOrderCreate, SalesOrderItemIn,
)
logger = logging.getLogger(__name__)


router = APIRouter(prefix="/api")


# ─── Schemas ─────────────────────────────────────────────────────────────────

class WarnaPesanan(BaseModel):
    """G1-A — warna yang diminta: dari Pustaka (`color_id`) atau warna bebas (nama/hex/Pantone; Pantone tidak wajib)."""
    color_id: str = ""
    name: str = ""
    hex: str = ""
    pantone_code: str = ""
    note: str = ""


class CustomItemSpec(BaseModel):
    """Custom item specification"""
    description: str = Field(..., description="Item description")
    specifications: Dict[str, Any] = Field(default_factory=dict, description="Custom specs (size, color, material, etc)")
    quantity: float = Field(..., gt=0, description="Quantity")
    unit: str = Field(..., description="Unit of measure")
    target_price: float = Field(..., ge=0, description="Target price per unit (IDR)")
    notes: str = Field(default="", description="Additional notes")


class SpecialOrderSpec(BaseModel):
    """Spesifikasi terstruktur (opsional bila pelanggan hanya memberi referensi)."""
    template_id: str = ""
    fabric_type: str = ""
    gramasi: Optional[float] = None
    lebar: Optional[Union[float, str]] = None
    color_id: str = ""
    color_targets: list[WarnaPesanan] = Field(default_factory=list)
    color_new_note: str = ""
    sku_hint: str = ""
    notes: str = ""


class SpecialOrderItemIn(BaseModel):
    """L03 LN-030 — satu item Pesanan Khusus beserta sumber desainnya."""
    source_type: str
    description: str = ""
    request_types: list = Field(default_factory=list)
    source_template_id: str = ""
    source_product_id: str = ""
    source_design_id: str = ""
    color_id: str = ""
    color_targets: list[WarnaPesanan] = Field(default_factory=list)
    fabric_type: str = ""   # G6-A — kain per barang; kosong = spesifikasi pesanan (data lama)
    gramasi: Optional[float] = Field(default=None, gt=0)
    lebar: Optional[Union[float, str]] = None   # G3-C — boleh bersatuan ("150 cm"); diperiksa `special_order_items.lebar_pesanan`
    quantity: float = Field(..., gt=0)
    unit: str = "meter"
    target_price: float = Field(default=0, ge=0)
    notes: str = ""


class RedesignBody(BaseModel):
    item_id: str = ""
    reason: str = Field(..., min_length=5)
    description: str = ""


class SpecialOrderCreate(BaseModel):
    """Create special order request"""
    customer_id: str = Field(..., description="Customer ID")
    title: str = ""
    request_types: list = Field(default_factory=list, description="printing | labdip | handfeel | proofing")
    detail_level: str = "reference"   # reference | full
    reference_notes: str = ""
    spec: Optional[SpecialOrderSpec] = None
    pattern_category_code: str = ""
    design_category_code: str = ""
    entity_id: str = Field(default="", description="Selling entity ID")
    custom_item: Optional[CustomItemSpec] = None
    items: list[SpecialOrderItemIn] = Field(default_factory=list)
    expected_delivery: str = Field(..., description="Expected delivery date (ISO format)")
    shipping_address_id: str = Field(default="", description="Shipping address ID")
    arahan: str = Field(default="", description="Arahan untuk pembuat: ikut ke desain, R&D, sample, PO, dan suratnya")
    notes: str = Field(default="", description="Catatan internal: tidak pernah tercetak")
    submit_for_approval: bool = Field(default=False, description="Auto-submit if needs approval")
    # PP-10 — kosong = ikut tokonya (`services/cara_bayar_toko.py`)
    payment_term_code: str = Field(default="", description="Termin pesanan penjualannya")
    tax_override: str = Field(default="", description="'' ikut toko · 'non_ppn' · 'ppn'")
    tax_override_reason: str = Field(default="", description="Wajib bila non_ppn")
    syarat_dilihat: Optional[SyaratDilihat] = Field(default=None, description="Termin dan PPN yang tampil saat diajukan")


class SyaratBayarIn(BaseModel):
    payment_term_code: str = ""
    tax_override: Optional[str] = None      # None = PPN-nya tidak diubah
    tax_override_reason: str = ""


class SpecialOrderApprove(BaseModel):
    """Approve special order"""
    notes: str = Field(default="", description="Approval notes")


class SpecialOrderReject(BaseModel):
    """Reject special order"""
    reason: str = Field(..., min_length=5, description="Rejection reason")   # K-14


class SpecialOrderStatusUpdate(BaseModel):
    """Update special order status"""
    status: str = Field(..., description="New status")
    notes: str = Field(default="", description="Update notes")


# ─── Endpoints ───────────────────────────────────────────────────────────────

OD_CARI = ["number", "customer_name", "title", "custom_item.description", "items.description"]


@router.get("/special-orders")
async def list_special_orders(
    request: Request,
    status: Optional[str] = None,
    customer_id: Optional[str] = None,
    entity_id: Optional[str] = None,
    origin: Optional[str] = None,
    terlambat: bool = False
) -> Dict[str, Any]:
    """List special orders with optional filters.
    
    Query params:
    - status: Filter by status (`partially_shipped` = baru sebagian terkirim)
    - customer_id: Filter by customer
    - entity_id: Filter by entity
    - terlambat: hanya yang perkiraannya lewat dari tanggal dibutuhkan atau tahapnya lewat target (G6-A)
    """
    user = await require_permission(request, "order", "view")
    ctx = await entity_ctx(request)
    
    query = {}
    if customer_id:
        query["customer_id"] = customer_id
    if origin == "redesign":
        query["origin"] = "redesign"
    elif origin == "special_order":
        query["origin"] = {"$ne": "redesign"}
    query = resolve_list_scope("special_orders", query, ctx, entity_id)
    from services import pemilik_dokumen   # G1-C — satu aturan pemilik untuk daftar, angka status, dan unduhan
    from services import special_order_nilai as sn
    from services import special_order_status as sos
    query = await pemilik_dokumen.saring("special_orders", query, user)
    
    belum_dihitung = await perkiraan.lengkapi(query)
    telat = {"perkiraan.terlambat": True, "status": {"$nin": list(perkiraan.SELESAI)}}
    saringan = [query] + ([sos.saring(status)] if status else []) + ([telat] if terlambat else [])
    saring, kolom = {"$and": saringan} if len(saringan) > 1 else query, {"_id": 0, "perkiraan.sebab": 0}   # `sebab`: teks bebas dari data lama
    halaman: Dict[str, Any] = {}
    if is_paged(request):   # PP-05 (PG-1301) — daftar berhalaman, dicari di server: pesanan ke-501 tetap terbuka dari daftarnya
        page, page_size, q, _sort = get_page_params(request)
        special_orders, total = await fetch_page(db.special_orders, await saring_cari("special_orders", saring, q, OD_CARI) if q else saring,
                                                 page, page_size, projection=kolom)
        halaman = {k: v for k, v in envelope([], total, page, page_size).items() if k != "items"}
    else:   # antrean putusan (`status`) selalu lengkap
        special_orders = await db.special_orders.find(saring, kolom).sort("created_at", -1).to_list(None if status or terlambat else 500)
    
    # Angka tiap keadaan mengikuti saringan yang sama kecuali keadaannya sendiri → angka di pilihan = isi daftarnya.
    pipeline = [
        {"$match": query},
        *sn.TAHAP,
        {"$group": {
            "_id": sos.EKSPRESI,
            "count": {"$sum": 1},
            "total_amount": {"$sum": "$nilai_tampil"}
        }}
    ]
    
    status_counts = {}
    async for doc in db.special_orders.aggregate(pipeline):
        status_counts[doc["_id"]] = {
            "count": doc["count"],
            "total_amount": doc["total_amount"]
        }
    
    return {
        "items": await sn.pasang(special_orders),
        "count": len(special_orders), **halaman,
        "by_status": status_counts,
        "terlambat": await db.special_orders.count_documents({"$and": [query, telat]}),
        "belum_dihitung": belum_dihitung,
        "approval_threshold": await aps.lowest_threshold("special_order", entity_id or None),   # KP-T4
    }


async def _setujui_otomatis(order_id: str, user: Dict[str, Any], entity_id: str) -> None:
    """KP-T4 — Aturan Persetujuan tidak menuntut jenjang apa pun untuk nilai pesanan ini → disetujui otomatis
    (seperti PR yang tidak butuh persetujuan). Bawaan: jenjang 1 selalu berlaku, jadi jalan ini hanya terpakai bila
    Admin memasang batas bawah jenjang 1 di Aturan Persetujuan."""
    od = await approve_special_order(order_id, user.get("email", ""), ikut={
        "approval_chain": [], "approval_level_current": 0, "approval_status": "approved",
        "required_approval_role": "", "approved_automatically": True})
    await amx.record(stage="po_custom", action="approve", actor=user, doc=od, entity_id=entity_id, level=0,
                     level_label="", outcome="disetujui otomatis — tidak butuh persetujuan menurut Aturan Persetujuan",
                     note="", enforced=True)
    fresh = safe_doc(await db.special_orders.find_one({"id": order_id}, {"_id": 0})) or od
    await routing.route_on_approve(fresh, user, entity_id)


@router.post("/special-orders")
async def create_special_order(payload: SpecialOrderCreate, request: Request) -> Dict[str, Any]:
    """Create new special order for custom product.
    
    Flow:
    1. Validate customer exists
    2. Calculate total amount
    3. Generate order number
    4. Check approval requirement (amount > threshold)
    5. Create order document
    6. Return created order
    """
    await require_permission(request, "order", "create")
    user = await current_user(request)
    ctx = await entity_ctx(request)
    
    # Validate customer
    customer = await db.customers.find_one({"id": payload.customer_id}, {"_id": 0})
    if not customer:
        raise HTTPException(status_code=404, detail="Customer tidak ditemukan")
    
    # Get shipping address
    from services.customer_identity import alamat_kirim   # G2-A — dulu alamat PERTAMA, bukan alamat utama
    address = alamat_kirim(customer, payload.shipping_address_id) or {}
    
    entity_id = payload.entity_id or customer.get("entity_id") or ctx.active_entity_id
    from services.customer_order_guard import periksa_pelanggan_pesanan   # PLG-T10 (KP-5)
    await periksa_pelanggan_pesanan(customer, user, entity_id)
    from routers.sales_orders import _periksa_tax_override
    from services import special_order_bayar as bayar
    pajak = await _periksa_tax_override(user, payload)
    syarat = await bayar.potret(customer, entity_id, term_code=payload.payment_term_code, mode=pajak[0], alasan=pajak[1], pelaku=user.get("name") or "")
    await bayar.periksa_dilihat(payload.syarat_dilihat, entity_id, syarat)
    items = []
    if payload.items:
        try:
            items = await so_items.build_items([i.model_dump() for i in payload.items], entity_id, customer["id"])
        except so_items.ItemError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        first = items[0]
        custom_item = {"description": payload.title.strip() or first["description"], "specifications": {},
                       "quantity": first["quantity"], "unit": first["unit"],
                       "target_price": first["target_price"], "notes": payload.notes}
        total_amount = round(sum(i["subtotal"] for i in items), 2)
        req_types = sorted({t for i in items for t in i["request_types"]})
    elif payload.custom_item:
        custom_item = payload.custom_item.model_dump()
        total_amount = payload.custom_item.target_price * payload.custom_item.quantity
        req_types = [t for t in payload.request_types if t in routing.REQUEST_TYPES]
    else:
        raise HTTPException(status_code=422, detail="Isi minimal satu item pesanan khusus.")
    
    spec = payload.spec.model_dump() if payload.spec else {}
    if spec:
        try:
            spec.update(await so_items.rapikan_warna(spec, [] if items else req_types, "Spesifikasi", customer["id"]),
                        lebar=so_items.lebar_pesanan(spec.get("lebar"), "Spesifikasi"))
        except so_items.ItemError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # Generate order ID and number
    order_id = new_id("sord")
    order_number = await generate_special_order_number(entity_id=entity_id)   # KP-T5 — PT pesanan (N1)
    
    # Determine initial status
    initial_status = "draft"
    if payload.submit_for_approval:
        initial_status = "pending_approval"   # OD selalu lewat persetujuan (routing ke Desainer/R&D terjadi saat disetujui)
    
    # Create special order document
    special_order = {
        "id": order_id,
        "number": order_number,
        "status": initial_status,
        "type": "special_order",
        "title": payload.title.strip() or custom_item["description"],
        "request_types": req_types,
        "items": items,
        "origin": "special_order", "redesign_of": {},
        "detail_level": payload.detail_level, "reference_notes": payload.reference_notes,
        "spec": spec, "references": [],
        "pattern_category_code": payload.pattern_category_code.strip().upper(),
        "design_category_code": payload.design_category_code.strip().upper(),
        
        # Customer info
        "customer_id": customer["id"],
        "customer_name": customer["name"],
        "customer_email": customer.get("email", ""),
        "customer_phone": customer.get("phone", ""),
        
        # Shipping
        "shipping_address": address,
        
        # Custom item
        "custom_item": custom_item,
        
        # Financial
        "total_amount": total_amount,
        **syarat,   # PP-10 — termin dan PPN pesanan penjualannya, sudah terlihat sejak sekarang
        # KP-T4 — dari Aturan Persetujuan (dulu `> APPROVAL_THRESHOLD` Rp10 jt yang tidak menentukan apa pun).
        "requires_approval": bool(await aps.required_levels("special_order", entity_id, total_amount)),
        "approval_threshold": await aps.lowest_threshold("special_order", entity_id),
        
        # Timeline
        "expected_delivery": payload.expected_delivery,
        
        # Entity
        "entity_id": entity_id,
        
        # Notes
        "arahan": payload.arahan.strip(), "notes": payload.notes,
        
        # Status tracking
        "status_history": [{
            "status": initial_status,
            "timestamp": now_iso(),
            "user": user["email"]
        }],
        
        # Metadata
        "created_at": now_iso(),
        "created_by": user["email"],
        "updated_at": now_iso()
    }

    # PS-20 — cap rantai persetujuan sejak awal supaya pembuat dokumen langsung
    # melihat berapa tingkat yang dibutuhkan (Manager, dan Direksi bila nilainya besar).
    if initial_status == "pending_approval":
        # B1 DIBAYAR (2026-08-25) — KAPAN dokumen ini MULAI menunggu keputusan ditulis
        # di dokumen, bukan ditebak. Sebelum ini `AGING_META["special_order"].since`
        # menyebut `submitted_at`/`approval_requested_at` yang TIDAK PERNAH diisi
        # siapa pun, sehingga umur tunggu di Papan PO Custom & pengingat harian selalu
        # jatuh ke `created_at` — dokumen yang lama berstatus draf dilaporkan jauh
        # lebih tua daripada kenyataan, tanpa satu pun galat.
        special_order["approval_requested_at"] = now_iso()
        _chain, _cfg = await amx.special_order_chain(special_order,
                                                     special_order.get("entity_id", ""))
        special_order["approval_chain"] = _chain
        special_order["approval_level_current"] = (_chain[0]["level"] if _chain else 0)
        special_order["required_approval_role"] = (
            (_chain[0].get("roles") or ["manager"])[0] if _chain else "")
        special_order["approval_status"] = "pending"

    from services import line_scope as _lines            # FASE L
    await _lines.stamp_doc(db, special_order)
    await db.special_orders.insert_one(special_order)
    special_order.pop("_id", None)

    # FASE N butir 3 — PO CUSTOM YANG DIAJUKAN HARUS TERLIHAT. Terukur 2026-08-24:
    # 3 dokumen `special_orders` di data demo dan **0** notifikasi. Artinya pesanan
    # custom yang menunggu keputusan hanya ketahuan oleh orang yang kebetulan membuka
    # layarnya — padahal justru dokumen inilah yang paling mahal bila terlambat
    # (kain dipesan khusus, tidak bisa dijual ke pelanggan lain).
    # Alamatnya BUKAN "manager" yang diketik di sini, melainkan peran yang memang
    # diminta rantai persetujuan dokumen ini (`required_approval_role`, hasil
    # `approval_matrix_service.special_order_chain` — nilai besar bisa menuntut
    # Direksi). Ditambah pemegang `order.approve` supaya tidak pernah ada dokumen
    # menunggu tanpa satu pun penerima.
    #
    # A1 DIBAYAR (2026-08-25): pesannya TIDAK lagi disusun di sini. Judul, isi, tautan,
    # dan tingkat keparahan dulu diketik DUA KALI (di sini saat dokumen LAHIR, dan di
    # `notification_service._notify_pending_special_orders()` saat KEADAAN masih
    # menunggu) — dan keduanya sudah tidak identik: versi endpoint menyebut "Diajukan
    # oleh …", versi job tidak. Sekarang keduanya memanggil SATU penyusun pesan
    # (`notification_service.notify_special_order_waiting`), dan penjaga INV-NOTIF-02
    # aturan K3 melarang `notif_type="special_order_approval"` disusun di tempat lain.
    if initial_status == "pending_approval" and not special_order.get("approval_chain"):
        await _setujui_otomatis(order_id, user, special_order.get("entity_id", ""))   # KP-T4
        special_order = safe_doc(await db.special_orders.find_one({"id": order_id}, {"_id": 0})) or special_order
        initial_status = special_order.get("status", initial_status)
    if initial_status == "pending_approval":
        try:
            from services.notification_service import notify_special_order_waiting
            await notify_special_order_waiting(special_order,
                                               actor_name=user.get("name", ""))
        except Exception:  # noqa: BLE001
            # Notifikasi TIDAK boleh menggagalkan pembuatan dokumen — pesanannya
            # sudah tersimpan dan sah; pemberitahuan adalah lapisan di atasnya.
            pass
    
    # Audit log
    await audit(
        user.get("name", ""),
        "special_order_created",
        "special_order",
        order_id,
        {"number": order_number, "customer_id": payload.customer_id, "total_amount": total_amount}
    )
    
    return {**special_order, "syarat_bayar": await bayar.keadaan(special_order)}


@router.put("/special-orders/{order_id}/syarat-bayar")
async def ubah_syarat_bayar(order_id: str, payload: SyaratBayarIn, request: Request,
                            dilihat: Optional[Dict[str, Any]] = Depends(simpan_usang.penanda)) -> Dict[str, Any]:
    """PP-10 — ganti termin atau PPN pesanan khusus sebelum pesanan penjualannya lahir."""
    user = await require_permission(request, "order", "update")
    od = await _od_or_404(order_id, request)
    from routers.sales_orders import _periksa_tax_override
    from services import special_order_bayar as bayar
    await simpan_usang.periksa(od, {"payment_term_code": payload.payment_term_code or od.get("payment_term_code") or ""}, dilihat, uang=("payment_term_code",),
                               label={"payment_term_code": "Termin"})
    mode, alasan = (None, "") if payload.tax_override is None else await _periksa_tax_override(user, payload)
    if mode == "" and od.get("tax_source") == "pesanan" and od.get("tax_override"):   # melepas pilihan tanpa PPN memakai izin yang sama
        await require_permission(request, "order", "tax_override")
    isi = await bayar.ubah(od, term_code=payload.payment_term_code, mode=mode, alasan=alasan, pelaku=user)
    await audit(user.get("name", ""), "special_order_terms_changed", "special_order", order_id, isi, before={k: od.get(k) for k in isi})
    return await bayar.keadaan({**od, **isi})


@router.get("/special-orders/{order_id}")
async def get_special_order(order_id: str, request: Request) -> Dict[str, Any]:
    """Get special order detail by ID."""
    await require_permission(request, "order", "view")
    ctx = await entity_ctx(request)
    
    special_order = await db.special_orders.find_one({"id": order_id}, {"_id": 0, "perkiraan.sebab": 0})
    if not special_order:
        raise HTTPException(status_code=404, detail="Special order tidak ditemukan")
    assert_entity_access(special_order, "special_orders", ctx)
    special_order["chain"] = await routing.chain_of(special_order)
    from services import special_order_bayar as bayar
    special_order["syarat_bayar"] = await bayar.keadaan(special_order)
    return await _with_names(special_order)


@router.get("/special-orders/{order_id}/lacak")
async def lacak_pesanan(order_id: str, request: Request) -> Dict[str, Any]:
    """G6-A — layar lacak: tahap tiap barang, pemegangnya, target, dan perkiraan selesainya (dihitung saat dibuka)."""
    await require_permission(request, "order", "view")
    return await perkiraan.hitung(await _od_or_404(order_id, request))


@router.post("/special-orders/{order_id}/references")
async def upload_od_reference(order_id: str, request: Request, file: UploadFile = File(...), caption: str = Form(""),
                              item_id: str = Form("")) -> Dict[str, Any]:
    """Referensi pelanggan (foto swatch / pattern / kain fisik); `item_id` = milik satu item. Ikut ke semua dokumen turunan."""
    user = await require_permission(request, "order", "create")
    od = await _od_or_404(order_id, request)
    data = await file.read()
    try:
        meta = await routing.add_reference(od, user.get("name", ""), file.filename or "referensi", file.content_type or "", data, caption, item_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return meta


@router.get("/special-orders/{order_id}/references/{file_id}")
async def get_od_reference(order_id: str, file_id: str, request: Request):
    await require_permission(request, "order", "view")
    od = await _od_or_404(order_id, request)
    try:
        data, ctype, fname = await routing.reference_bytes(od, file_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(content=data, media_type=ctype, headers={"Cache-Control": "private, max-age=300"})


@router.post("/special-orders/{order_id}/route")
async def route_od_now(order_id: str, request: Request) -> Dict[str, Any]:
    """Jalankan/ulangi routing ke Desainer & R&D (untuk OD lama yang disetujui sebelum fitur ini)."""
    user = await require_permission(request, "order", "approve")
    od = await _od_or_404(order_id, request)
    if od.get("status") in ("draft", "pending_approval", "cancelled"):
        raise HTTPException(status_code=400, detail="OD harus sudah disetujui sebelum diteruskan ke Desainer/R&D.")
    await routing.route_on_approve(od, user, od.get("entity_id", ""))
    fresh = safe_doc(await db.special_orders.find_one({"id": order_id}, {"_id": 0}))
    fresh["chain"] = await routing.chain_of(fresh)
    return fresh


class CustomerDecisionBody(BaseModel):
    decision: str
    note: str = ""
    decided_at: str = ""
    contact_name: str = ""


class LockPriceBody(BaseModel):
    margin_pct: Optional[float] = None
    item_margins: Dict[str, float] = Field(default_factory=dict)   # FE-01 — margin per item OD multi-item
    # UAT 24 Okt (P2.0) — harga PIC Special Order per SATUAN ITEM untuk item tanpa induk (`od_pricing.set_price`).
    item_prices: Dict[str, float] = Field(default_factory=dict)
    unit_price: Optional[float] = None
    note: str = ""
    site_id: str = ""             # UAT 24 Okt (P9) — lokasi kirim pengadaan; gudang penerimaan diturunkan server
    warehouse_id: str = ""
    auto_po: bool = False         # UAT 24 Okt (P2.1) — kunci harga ≠ pengadaan; PO menyusul sesudah nego beres


class PicPriceBody(BaseModel):
    item_prices: Dict[str, float] = Field(default_factory=dict)
    unit_price: Optional[float] = None
    note: str = ""


class ProcureBody(BaseModel):
    site_id: str = ""
    warehouse_id: str = ""


async def _site_to_warehouse(payload, od: Dict[str, Any]) -> None:
    """P9 — lokasi kirim → gudang penerimaan lokasi itu (ditulis ke `payload.warehouse_id`)."""
    if getattr(payload, "site_id", ""):
        from services import site_receiving_service as srs
        payload.warehouse_id = (await srs.receiving_warehouse(payload.site_id, od.get("entity_id")))["id"]


async def _od_or_404(order_id: str, request: Request) -> Dict[str, Any]:
    ctx = await entity_ctx(request)
    od = await db.special_orders.find_one({"id": order_id}, {"_id": 0})
    if not od:
        raise HTTPException(status_code=404, detail="Special order tidak ditemukan")
    assert_entity_access(od, "special_orders", ctx)
    return od


async def _with_names(od: Dict[str, Any]) -> Dict[str, Any]:
    """23 Okt — layar menyebut NAMA orang, bukan email mentah ("Dibuat oleh sales@…", riwayat status,
    "Disetujui oleh manager@…"). Field asli tetap; nama ditambahkan sebagai *_name / user_name.
    G1-H — `nilai` = nilai yang berlaku per barang dan totalnya (`special_order_nilai`)."""
    from services import special_order_nilai as sn
    await sn.pasang([od])
    hist = od.get("status_history") or []
    emails = [e for e in {od.get("created_by") or "", od.get("approved_by") or ""} | {h.get("user") or "" for h in hist} if "@" in e]
    if not emails:
        return od
    names = {u["email"]: u.get("name") or u["email"] async for u in db.users.find(
        {"email": {"$in": emails}}, {"_id": 0, "email": 1, "name": 1})}
    for key in ("created_by", "approved_by"):
        if od.get(key):
            od[f"{key}_name"] = names.get(od[key], od[key])
    for h in hist:
        if h.get("user") in names:
            h["user_name"] = names[h["user"]]
    return od


async def _fresh(order_id: str) -> Dict[str, Any]:
    od = safe_doc(await db.special_orders.find_one({"id": order_id}, {"_id": 0, "perkiraan.sebab": 0}))
    od["chain"] = await routing.chain_of(od)
    return await _with_names(od)


async def _periksa_warna(od: Dict[str, Any]) -> None:
    """S-12 — draf lama bisa memuat warna yang kini milik pelanggan lain."""
    try:
        await so_items.periksa_kunci_pesanan(od)
    except so_items.ItemError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/special-orders/{order_id}/submit")
async def submit_special_order(order_id: str, request: Request) -> Dict[str, Any]:
    """Ajukan OD draft ke persetujuan (Manager → Direksi bila nilai besar)."""
    user = await require_permission(request, "order", "create")
    od = await _od_or_404(order_id, request)
    if od.get("status") != "draft":
        raise HTTPException(status_code=400, detail="Hanya OD draft yang bisa diajukan.")
    await _periksa_warna(od)
    chain, _cfg = await amx.special_order_chain(od, od.get("entity_id", ""))
    await pintu_status.tulis("special_orders", {"id": order_id}, {
        "$set": {"status": "pending_approval", "approval_requested_at": now_iso(), "approval_chain": chain,
                 "approval_level_current": (chain[0]["level"] if chain else 0),
                 "required_approval_role": ((chain[0].get("roles") or ["manager"])[0] if chain else ""),
                 "approval_status": "pending", "updated_at": now_iso()},
        "$push": {"status_history": {"status": "pending_approval", "timestamp": now_iso(), "user": user.get("email", ""), "note": "Diajukan"}}},
        hanya_dari="draft")
    if not chain:   # KP-T4 — nilai ini tidak butuh persetujuan menurut Aturan Persetujuan
        await _setujui_otomatis(order_id, user, od.get("entity_id", ""))
        return await _fresh(order_id)
    fresh = safe_doc(await db.special_orders.find_one({"id": order_id}, {"_id": 0}))
    try:
        from services.notification_service import notify_special_order_waiting
        await notify_special_order_waiting(fresh, actor_name=user.get("name", ""))
    except Exception as exc:  # noqa: BLE001
        logger.warning("[submit_special_order] efek samping gagal diabaikan: %s", exc)  # KN-C10
    fresh["chain"] = await routing.chain_of(fresh)
    return fresh


@router.post("/special-orders/{order_id}/redesign")
async def redesign_special_order(order_id: str, payload: RedesignBody, request: Request) -> Dict[str, Any]:
    """L03 LN-030 — motif berubah = Special Order BARU berlabel redesign dengan tautan asal."""
    user = await require_permission(request, "order", "create")
    od = await _od_or_404(order_id, request)
    from services.customer_order_guard import periksa_pesanan_turunan   # PLG-T10 — pesanan baru, PT = PT OD asal
    await periksa_pesanan_turunan(od, user)
    try:
        item, design = await so_items.artwork_of(od, payload.item_id)
    except so_items.ItemError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    dup = await db.special_orders.find_one(
        {"origin": "redesign", "redesign_of.special_order_id": od["id"],
         "redesign_of.item_id": item.get("id", ""), "status": {"$in": ["draft", "pending_approval"]}},
        {"_id": 0, "number": 1})
    if dup:
        raise HTTPException(status_code=409, detail=f"Redesign untuk item ini sudah diajukan: {dup['number']}.")
    new_item = {**{k: item.get(k) for k in ("quantity", "unit", "target_price", "color_id", "color_targets",
                                            "fabric_type", "gramasi", "lebar")},
                "id": new_id("soi"), "line_no": 1, "source_type": "redesign",
                "source_type_label": so_items.SOURCE_TYPES["redesign"],
                "description": payload.description.strip() or f"Redesign {design.get('code') or ''} — {item.get('description') or ''}".strip(),
                "request_types": ["printing"], "notes": payload.reason.strip(),
                # G6-A — kain dasarnya tetap: yang diubah hanya motifnya
                "source_product_id": item.get("source_product_id") or "", "source_template_id": item.get("source_template_id") or "",
                "source_design_id": design["id"],
                "source_design_code": design.get("code", ""),
                "source_label": f"{design.get('code') or ''} {design.get('title') or ''}".strip(),
                "design_request_id": "", "sample_ids": []}
    new_item["color_targets"] = new_item.get("color_targets") or []   # pesanan lama belum punya daftar warna
    await _periksa_warna({"customer_id": od.get("customer_id"), "spec": od.get("spec"), "items": [new_item]})
    new_item["quantity"] = float(new_item.get("quantity") or 1)
    new_item["unit"] = new_item.get("unit") or "meter"
    new_item["target_price"] = float(new_item.get("target_price") or 0)
    new_item["subtotal"] = round(new_item["quantity"] * new_item["target_price"], 2)
    number = await generate_special_order_number(entity_id=od.get("entity_id", ""))   # KP-T5 — PT pesanan asal
    doc = {
        "id": new_id("sord"), "number": number, "status": "draft", "type": "special_order",
        "title": new_item["description"], "request_types": ["printing"], "items": [new_item],
        "origin": "redesign",
        "redesign_of": {"special_order_id": od["id"], "number": od.get("number", ""), "item_id": item.get("id", ""),
                        "design_id": design["id"], "design_code": design.get("code", ""),
                        "reason": payload.reason.strip(), "by": user.get("name", ""), "at": now_iso()},
        "detail_level": od.get("detail_level", "reference"), "reference_notes": payload.reason.strip(),
        "spec": od.get("spec") or {}, "references": routing.foto_ubah_motif(od, item.get("id", ""), new_item["id"]),
        "pattern_category_code": od.get("pattern_category_code", ""), "design_category_code": od.get("design_category_code", ""),
        "customer_id": od.get("customer_id"), "customer_name": od.get("customer_name"),
        "customer_email": od.get("customer_email", ""), "customer_phone": od.get("customer_phone", ""),
        "shipping_address": od.get("shipping_address") or {},
        "custom_item": {"description": new_item["description"], "specifications": {}, "quantity": new_item["quantity"],
                        "unit": new_item["unit"], "target_price": new_item["target_price"], "notes": payload.reason.strip()},
        "total_amount": new_item["subtotal"],
        "requires_approval": bool(await aps.required_levels("special_order", od.get("entity_id"),
                                                            new_item["subtotal"])),   # KP-T4
        "approval_threshold": await aps.lowest_threshold("special_order", od.get("entity_id")),
        "expected_delivery": od.get("expected_delivery", ""),
        "entity_id": od.get("entity_id", ""), "arahan": od.get("arahan") or "", "notes": payload.reason.strip(),
        "status_history": [{"status": "draft", "timestamp": now_iso(), "user": user.get("email", ""),
                            "note": f"Redesign dari {od.get('number')} ({design.get('code') or ''})"}],
        "created_at": now_iso(), "created_by": user.get("email", ""), "updated_at": now_iso(),
    }
    from services import line_scope as _lines
    await _lines.stamp_doc(db, doc)
    await db.special_orders.insert_one(doc)
    doc.pop("_id", None)
    await db.special_orders.update_one({"id": od["id"]}, {
        "$push": {"redesigns": {"id": doc["id"], "number": number, "item_id": item.get("id", ""),
                                "design_code": design.get("code", ""), "at": now_iso()}},
        "$set": {"updated_at": now_iso()}})
    await audit(user.get("name", ""), "special_order_redesign", "special_order", doc["id"],
                {"from": od.get("number"), "design_id": design["id"]}, reason=payload.reason.strip())
    return doc


@router.post("/special-orders/{order_id}/customer-decision")
async def customer_decision(order_id: str, payload: CustomerDecisionBody, request: Request) -> Dict[str, Any]:
    """Fase 2 — ACC / revisi / tolak PELANGGAN atas sample (revisi → sample R&D baru otomatis)."""
    user = await require_permission(request, "order", "update")
    od = await _od_or_404(order_id, request)
    try:
        entry = await p2.customer_decide(od, payload.model_dump(), user, od.get("entity_id", ""))
    except p2.ODConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (p2.ODError, RndError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await audit(user.get("name", ""), f"special_order_customer_{payload.decision}", "special_order", order_id,
                {"number": od.get("number"), "decision_id": entry["id"]}, reason=payload.note or "")
    await perkiraan.segarkan(order_id)
    return {"decision": entry, "special_order": await _fresh(order_id)}


@router.post("/special-orders/{order_id}/customer-decision/evidence")
async def customer_decision_evidence(order_id: str, request: Request, file: UploadFile = File(...),
                                     decision_id: str = Form(""), caption: str = Form("")) -> Dict[str, Any]:
    user = await require_permission(request, "order", "update")
    od = await _od_or_404(order_id, request)
    data = await file.read()
    try:
        meta = await p2.add_evidence(od, decision_id, user.get("name", ""), file.filename or "bukti", file.content_type or "", data, caption)
    except (p2.ODError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"evidence": meta, "special_order": await _fresh(order_id)}


@router.get("/special-orders/{order_id}/customer-decision/evidence/{file_id}")
async def customer_decision_evidence_file(order_id: str, file_id: str, request: Request):
    await require_permission(request, "order", "view")
    od = await _od_or_404(order_id, request)
    try:
        data, ctype = await p2.evidence_bytes(od, file_id)
    except (p2.ODError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(content=data, media_type=ctype, headers={"Cache-Control": "private, max-age=300"})


@router.get("/special-orders/{order_id}/pricing")
async def pricing_preview(order_id: str, request: Request, margin_pct: Optional[float] = None,
                          item_margins: str = "", item_prices: str = "", unit_price: Optional[float] = None) -> Dict[str, Any]:
    """`item_margins` (FE-01, OD multi-item) = JSON {item_id: margin%}; item tanpa entri ikut `margin_pct`.
    UAT 24 Okt (P2) — `item_prices` = JSON {item_id: harga PIC per satuan item}; `unit_price` untuk OD satu item.
    Respons memuat `nego` (pengajuan harga nego atas SO tertaut) dan `can` (hak harga pengguna)."""
    user = await require_permission(request, "order", "view")
    od = await _od_or_404(order_id, request)
    try:
        margins = json.loads(item_margins) if item_margins else {}
        prices = json.loads(item_prices) if item_prices else {}
        if not isinstance(margins, dict) or not isinstance(prices, dict):
            raise ValueError
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="item_margins/item_prices harus objek JSON {item_id: angka}.") from exc
    try:
        out = await p2.pricing_preview(od, margin_pct, margins, prices, unit_price)
    except p2.ODError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    from dependencies import has_permission
    from services import od_pricing_service as odp
    out["nego"] = await odp.nego_view(od)
    out["can"] = {a: await has_permission(user, "od_pricing", a) for a in ("lock", "set_price", "view_cost")}
    out["pricing_input"] = od.get("pricing_input") or {}
    from services import nominal, od_biaya_service
    if out["can"]["view_cost"] and "harga_pokok" not in await nominal.tersembunyi_untuk(user):
        out["actual_profit"] = await od_biaya_service.laba_nyata(od)
    return out


@router.post("/special-orders/{order_id}/pic-prices")
async def save_pic_prices(order_id: str, payload: PicPriceBody, request: Request) -> Dict[str, Any]:
    """UAT 24 Okt (P2.0) — PIC Special Order mengisi harga item TANPA induk (per satuan item) sebelum harga dikunci."""
    user = await require_permission(request, "od_pricing", "set_price")
    od = await _od_or_404(order_id, request)
    if (od.get("pricing") or {}).get("locked"):
        raise HTTPException(status_code=400, detail="Harga sudah dikunci — perubahan harga lewat nego (harga khusus SO).")
    from services import od_pricing_service as odp
    try:
        prices = odp.clean_prices(payload.item_prices)
    except odp.NegoError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    unit = float(payload.unit_price) if payload.unit_price else None
    if unit is not None and unit <= 0:
        raise HTTPException(status_code=400, detail="Harga PIC harus lebih dari 0.")
    known = {i.get("id") for i in od.get("items") or []}
    if set(prices) - known:
        raise HTTPException(status_code=400, detail="Item harga PIC tidak dikenal pada Pesanan Khusus ini.")
    doc = {"item_prices": prices, "unit_price": unit, "by": user.get("name", ""), "at": now_iso(),
           "note": (payload.note or "").strip()}
    await db.special_orders.update_one({"id": order_id}, {"$set": {"pricing_input": doc, "updated_at": now_iso()}})
    await audit(user.get("name", ""), "special_order_pic_price_set", "special_order", order_id,
                {"number": od.get("number"), "item_prices": prices, "unit_price": unit})
    return {"pricing_input": doc, "pricing": await p2.pricing_preview(await _fresh(order_id))}


@router.post("/special-orders/{order_id}/lock-price")
async def lock_price(order_id: str, payload: LockPriceBody, request: Request) -> Dict[str, Any]:
    """Fase 2 — harga final dikunci, OD Confirmed. UAT 24 Okt (P2): dasar harga = Grade A induk / harga PIC (SO-12);
    pengunci = pemegang `od_pricing.lock` (bawaan Admin Sales/Manajer/Admin — P2-K1); SO SELALU lahir saat kunci
    (backorder) supaya nego memakai harga khusus SO; pengadaan menyusul (tidak otomatis kecuali `auto_po`)."""
    await require_permission(request, "order", "update")
    user = await require_permission(request, "od_pricing", "lock")
    from dependencies import has_permission
    may_set = await has_permission(user, "od_pricing", "set_price")
    if (payload.item_prices or payload.unit_price) and not may_set:
        from dependencies import denied   # PR-T6 (Z6)
        raise denied([("od_pricing", "set_price")], note="Harga item tanpa induk diisi PIC Pesanan Khusus.")
    od = await _od_or_404(order_id, request)
    await _site_to_warehouse(payload, od)
    from services import special_order_bayar as bayar
    if not od.get("linked_sales_order_id") and not (od.get("pricing") or {}).get("locked"):   # PG-005, PG-023 — sebelum harganya terkunci
        await bayar.periksa_kunci(od, float((od.get("pricing_input") or {}).get("total") or od.get("total_amount") or 0))
    try:
        pricing = await p2.lock_price(od, {**payload.model_dump(), "_may_set_price": may_set}, user)
    except p2.ODError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await audit(user.get("name", ""), "special_order_price_locked", "special_order", order_id,
                {"number": od.get("number"), "final_unit_price": pricing["final_unit_price"], "margin_pct": pricing["margin_pct"],
                 "total": pricing.get("total"), "items": pricing.get("item_count")})
    # Fase 4 — SO hasil OD lahir otomatis (harga final) agar barang PO nanti langsung direservasi & Surat Jalan lahir.
    # UAT 24 Okt (P2.1) — SO lahir SAAT KUNCI (bukan menunggu pengadaan): sales langsung bisa mengajukan harga nego
    # lewat mekanisme harga khusus SO sebelum PO terbit.
    gagal = ""
    linked = await db.special_orders.find_one({"id": order_id}, {"_id": 0, "linked_sales_order_id": 1}) or {}
    if not linked.get("linked_sales_order_id"):
        try:
            await convert_special_order_to_so(order_id, request)
        except HTTPException as exc:   # harga tetap terkunci; sebabnya dikatakan ke penguncinya, bukan dijawab berhasil
            gagal = bayar.kalimat(exc.detail)
            await db.special_orders.update_one({"id": order_id}, {"$set": {"shipping_error": f"Pesanan penjualan belum terbentuk. {gagal}"}})
    await perkiraan.segarkan(order_id)
    return {"pricing": pricing, "special_order": await _fresh(order_id), "pesanan_gagal": gagal}


@router.post("/special-orders/{order_id}/procure")
async def procure_now(order_id: str, payload: ProcureBody, request: Request) -> Dict[str, Any]:
    """Fase 3 — ulangi PR→PO otomatis ke supplier pemenang (bila saat kunci harga gagal / dimatikan)."""
    user = await require_permission(request, "purchase_requisition", "create")
    await require_permission(request, "od_fulfillment", "realize")   # L03 LN-033
    od = await _od_or_404(order_id, request)
    await _site_to_warehouse(payload, od)
    if payload.warehouse_id:   # E4.1 — gudang tujuan wajib boleh dipakai badan usaha OD
        from services import warehouse_scope_service as whscope
        await whscope.assert_usable(payload.warehouse_id, od.get("entity_id"), action="menerima PO special order")
    try:
        res = await p2.auto_procure(od, user, payload.warehouse_id)
    except (p2.ODError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"procurement": res, "special_order": await _fresh(order_id)}


class FulfillmentRouteBody(BaseModel):
    route: str
    reason: str = ""


class FulfillmentRealizeBody(BaseModel):
    warehouse_id: str = ""
    route_reason: str = ""   # G1-H — alasan jalur, diisi di samping tombolnya bila `butuh_alasan_jalur`


def _ful_http(exc: Exception) -> HTTPException:
    from services import special_order_fulfillment as ful
    if isinstance(exc, PermissionError):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, ful.FulfillmentConflict):
        return HTTPException(status_code=409, detail=str(exc))
    return HTTPException(status_code=400, detail=str(exc))


@router.get("/special-orders/{order_id}/fulfillment")
async def fulfillment_view(order_id: str, request: Request) -> Dict[str, Any]:
    """L03 LN-033 — jalur & kemajuan pengadaan per item (PR/PO/MKO, bahan, qty diterima)."""
    user = await require_permission(request, "order", "view")
    od = await _od_or_404(order_id, request)
    from services import special_order_fulfillment as ful
    out = await ful.progress(od)
    out["can"] = {a: await ful._can(user, a) for a in ("choose_route", "override_default", "realize", "cancel")}  # noqa: SLF001
    out["can"]["release"] = await ful.can_release(user, od.get("entity_id", ""))
    out["can"]["create_pr"] = await has_permission(user, "purchase_requisition", "create")
    out["can"]["makloon_route"] = await has_permission(user, "product_route", "update")
    return out


async def _barang_pemenuhan(order_id: str, item_key: str, request: Request) -> tuple:
    od = await _od_or_404(order_id, request)
    from services import special_order_fulfillment as ful
    try:
        return od, ful._need(await ful.needs(od), item_key)  # noqa: SLF001
    except ValueError as exc:
        raise _ful_http(exc) from exc


@router.get("/special-orders/{order_id}/fulfillment/{item_key}/makloon-route")
async def fulfillment_makloon_route_draft(order_id: str, item_key: str, request: Request) -> Dict[str, Any]:
    """G1-H — isian awal rute makloon untuk artikel yang belum punya, menurut pemenang sample barang ini."""
    await require_permission(request, "product_route", "update")
    od, n = await _barang_pemenuhan(order_id, item_key, request)
    from services import special_order_makloon as mkl
    try:
        return await mkl.usulan(od, n)
    except ValueError as exc:
        raise _ful_http(exc) from exc


@router.post("/special-orders/{order_id}/fulfillment/{item_key}/makloon-route")
async def fulfillment_makloon_route(order_id: str, item_key: str, payload: Dict[str, Any], request: Request) -> Dict[str, Any]:
    """G1-H — buat rute makloon artikel dari pesanannya, dengan aturan dan akses yang sama dengan Master Produk › Rute."""
    user = await require_permission(request, "product_route", "update")
    od, n = await _barang_pemenuhan(order_id, item_key, request)
    from services import special_order_fulfillment as ful
    from services import special_order_makloon as mkl
    try:
        doc = await mkl.buat_rute(od, n, payload or {}, user)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'\"")) from exc
    except ValueError as exc:
        raise _ful_http(exc) from exc
    await audit(user.get("name", ""), "create", "product_routes", doc["id"],
                {"template_id": doc["template_id"], "name": doc["name"], "steps": len(doc["steps"]), "special_order": od.get("number", "")})
    return {"route": doc, "fulfillment": await ful.progress(od)}


@router.post("/special-orders/{order_id}/fulfillment/{item_key}/route")
async def fulfillment_set_route(order_id: str, item_key: str, payload: FulfillmentRouteBody, request: Request) -> Dict[str, Any]:
    # PR-T3 (S8) — gerbang di baris pertama (dulu dokumen dimuat dulu, izin baru diperiksa di layanan; tetap dipertahankan).
    user = await require_permission(request, "od_fulfillment", "choose_route",
                                    detail="Anda belum punya akses untuk memilih jalur pengadaan item pesanan khusus. "
                                           "Minta Admin menambahkan akses 'Pesanan Penjualan'.")
    od = await _od_or_404(order_id, request)
    from services import special_order_fulfillment as ful
    try:
        st = await ful.set_route(od, item_key, payload.route, payload.reason, user)
    except (ValueError, PermissionError) as exc:
        raise _ful_http(exc) from exc
    await audit(user.get("name", ""), "special_order_fulfillment_route", "special_order", order_id,
                {"item": item_key, "route": payload.route, "deviation": st.get("deviation"), "version": st.get("version")},
                reason=payload.reason)
    await perkiraan.segarkan(order_id)   # jalur beli dan makloon punya lama bawaan sendiri
    return {"state": st, "fulfillment": await ful.progress(await _fresh(order_id))}


@router.post("/special-orders/{order_id}/fulfillment/{item_key}/realize")
async def fulfillment_realize(order_id: str, item_key: str, payload: FulfillmentRealizeBody, request: Request) -> Dict[str, Any]:
    # PR-T3 (S8) — seperti pilih jalur; pemeriksaan di `ful.realize` tetap.
    user = await require_permission(request, "od_fulfillment", "realize",
                                    detail="Anda belum punya akses untuk merealisasikan pengadaan item pesanan khusus. "
                                           "Minta Admin menambahkan akses 'Pesanan Penjualan'.")
    od = await _od_or_404(order_id, request)
    from services import special_order_fulfillment as ful
    try:
        res = await ful.realize(od, item_key, user, payload.warehouse_id, beli_sisa=True, route_reason=payload.route_reason)
    except (ValueError, PermissionError) as exc:
        raise _ful_http(exc) from exc
    except HTTPException:
        raise
    await audit(user.get("name", ""), "special_order_fulfillment_realize", "special_order", order_id,
                {"item": item_key, **{k: v for k, v in res.items() if k in ("pr_number", "skipped", "status")},
                 "doc": (res.get("doc") or {}).get("number", "")})
    return {"result": res, "fulfillment": await ful.progress(await _fresh(order_id))}


class FulfillmentCancelBody(BaseModel):
    reason: str = Field(..., min_length=5, max_length=300)


@router.post("/special-orders/{order_id}/fulfillment/{item_key}/cancel")
async def fulfillment_cancel(order_id: str, item_key: str, payload: FulfillmentCancelBody, request: Request) -> Dict[str, Any]:
    """L03 LN-033 T08 — batalkan PO/MKO aktif satu item OD lewat aturan modul asal; histori tetap."""
    # PR-T8b (Z1, pola S8 PR-T3) — gerbang di baris pertama; dulu pesanan dimuat dulu (tanpa izin → 404), lalu
    # `ful._can(user, "cancel")` — pemeriksaan yang sama (`od_fulfillment.cancel`), kini sebelum dokumen dimuat.
    user = await require_permission(request, "od_fulfillment", "cancel",
                                    detail="Anda belum punya akses untuk membatalkan dokumen pengadaan item pesanan "
                                           "khusus. Minta Admin menambahkan akses 'Pesanan Penjualan'.")
    od = await _od_or_404(order_id, request)
    from services import special_order_fulfillment as ful
    from services import special_order_permintaan as minta
    try:
        n = ful._need(await minta.nilai(od), item_key)  # noqa: SLF001
    except ValueError as exc:
        raise _ful_http(exc) from exc
    if not n["active_docs"]:
        raise HTTPException(status_code=400, detail="Tidak ada PO/MKO aktif untuk item ini.")
    done = await _cancel_item_docs(od, n, payload.reason, user, request)
    await perkiraan.segarkan(order_id)
    return {"cancelled": done, "fulfillment": await ful.progress(await _fresh(order_id))}


async def _rencana_batal(od: Dict[str, Any], n: Dict[str, Any]) -> tuple:
    """(PO yang memuat barang di luar pesanan ini, barang LAIN pesanan ini yang ikut kehilangan PO-nya). G1-H — PO bercampur
    tidak dibatalkan utuh: hanya baris barang ini yang dikeluarkan. PO gabungan yang seluruhnya milik pesanan ini (P15.4)
    dibatalkan utuh, jadi barang lain di PO itu ikut kembali ke "direncanakan"."""
    semua = {k: st.get("docs") or [] for k, st in (od.get("fulfillment") or {}).items() if isinstance(st, dict)}
    campur, bersama = set(), []
    for d in [x for x in n.get("active_docs") or [] if x.get("type") == "po"]:
        po = await db.purchase_orders.find_one({"id": d["id"]}, {"_id": 0, "items.product_id": 1}) or {}
        milik = {x.get("product_id") or n["product_id"] for docs in semua.values() for x in docs if x.get("id") == d["id"]}
        if any(it.get("product_id") not in milik for it in po.get("items") or []):
            campur.add(d["id"])
        bersama += [k for k, docs in semua.items() if k != n["key"] and any(
            x.get("id") == d["id"] and (d["id"] not in campur or x.get("product_id") == n["product_id"]) for x in docs)]
    return campur, list(dict.fromkeys(bersama))


def _tolak_gabungan(od: Dict[str, Any], shared: list) -> None:
    if shared:
        lines = ", ".join(str(i.get("line_no")) for i in od.get("items") or [] if i.get("id") in shared)
        raise HTTPException(status_code=409, detail=(
            f"PO item ini gabungan dengan item {lines or ', '.join(shared)} — batalkan dokumen pengadaan PO gabungan "
            "di panel Pemenuhan dulu (item lain akan direalisasi ulang), lalu batalkan item ini."))


async def _keluarkan_dari_po(po_id: str, product_id: str, reason: str, request: Request) -> None:
    """Amandemen PO tanpa baris barang ini; barang lainnya tetap dipesan (aturan amandemen & persetujuan ulangnya berlaku)."""
    from routers.purchase_orders import amend_purchase_order
    from schemas_purchasing import POItemAmend, PurchaseOrderAmend
    po = await db.purchase_orders.find_one({"id": po_id}, {"_id": 0})
    if all(it.get("product_id") != product_id for it in po["items"]):   # sudah dikeluarkan sebelum prosesnya terputus
        return
    await amend_purchase_order(po_id, PurchaseOrderAmend(reason=reason, items=[
        POItemAmend(**{k: it[k] for k in POItemAmend.model_fields if it.get(k) not in (None, "")})
        for it in po["items"] if it.get("product_id") != product_id]), request)


async def _cancel_item_docs(od: Dict[str, Any], n: Dict[str, Any], reason: str, user: Dict[str, Any],
                            request: Request, *, cascade_shared: bool = True) -> list:
    """Batalkan PO/MKO aktif satu item lewat aturan modul asal; arsipkan dokumen & pensiunkan PR-nya. Barang lain di PO atau PR
    yang sama tidak tersentuh (G1-H). Dipakai batal dokumen pengadaan (LN-033 T08) dan batal item OD (FE-01 lanjutan;
    `cascade_shared=False`): semua permintaan barang itu ikut dibatalkan, dan ditolak selama PO-nya masih dipakai item lain."""
    from services import special_order_permintaan as minta
    campur, shared = await _rencana_batal(od, n)
    if not cascade_shared:
        _tolak_gabungan(od, shared)
    try:
        async with minta.terkunci([(od["id"], k) for k in [n["key"], *shared]], user.get("name", "")):
            kini = await _mentah(od["id"])
            if _id_dokumen(kini, n["key"]) != _id_dokumen(od, n["key"]):
                raise HTTPException(status_code=409, detail="Dokumen pengadaan item ini baru saja berubah. Muat ulang lalu coba lagi.")
            done = await _batalkan_dokumen(kini, n, reason, user, request, campur=campur, semua_pr=not cascade_shared)
            for other in await minta.nilai(await _mentah(od["id"])) if shared else []:
                if other["key"] in shared:   # PO gabungannya sudah batal → dokumen barang lain tinggal diarsipkan
                    await _batalkan_dokumen(await _mentah(od["id"]), {**other, "active_docs": []}, f"{reason} (PO gabungan dengan item lain dibatalkan)",
                                            user, request)
    except ValueError as exc:
        raise _ful_http(exc) from exc
    await audit(user.get("name", ""), "special_order_fulfillment_cancel", "special_order", od["id"],
                {"item": n["key"], "docs": done, "shared_items": shared}, reason=reason)
    return done


async def _mentah(order_id: str) -> Dict[str, Any]:
    return await db.special_orders.find_one({"id": order_id}, {"_id": 0})


def _id_dokumen(od: Dict[str, Any], key: str) -> list:
    return [d.get("id") for d in ((od.get("fulfillment") or {}).get(key) or {}).get("docs") or []]


async def _batalkan_dokumen(od: Dict[str, Any], n: Dict[str, Any], reason: str, user: Dict[str, Any], request: Request,
                            *, campur: Any = (), semua_pr: bool = False) -> list:
    from services import special_order_permintaan as minta
    from services.makloon_order_service import cancel_order as cancel_mko
    from services.special_order_beli import segarkan_tautan_po
    from services.special_order_fulfillment import GALAT_SELESAI
    from routers.purchase_orders_extra import cancel_purchase_order
    order_id, item_key, st = od["id"], n["key"], n["state"]
    done, batal = [], set()
    for d in n["active_docs"]:
        if d["type"] == "po" and float(d.get("received_qty") or 0) > 0:
            raise HTTPException(status_code=409, detail=f"{d.get('number') or d['id']} sudah ada penerimaan — gunakan amandemen/retur PO.")
    for d in n["active_docs"]:
        if d["id"] in campur:
            await _keluarkan_dari_po(d["id"], n["product_id"], reason, request)
        elif d["type"] == "po":
            await cancel_purchase_order(d["id"], request)
        else:
            await cancel_mko(d["id"], reason=reason, actor_name=user.get("name", ""))
        done.append(d.get("number") or d["id"])
        batal.add(d["id"])
    # Dokumen item ini yang tidak ikut dibatalkan (PO lain untuk item yang ikut PO gabungan) tetap tercatat.
    tetap = [] if semua_pr or n["active_docs"] else [d for d in n["docs"] if d.get("active")]
    arsip = [d for d in n["docs"] if d["id"] not in {x["id"] for x in tetap}]
    # Satu PO bisa lahir dari beberapa PR barang ini: semua PR-nya ikut, bukan hanya yang pertama.
    ref = {d["id"] for d in arsip}
    asal = {p["id"] for p, baris in n.get("prs_dok") or [] if any(r.get("ref_id") in ref for it in baris for r in it.get("realizations") or [])}
    pr_ids = None if semua_pr else {*(d.get("pr_id") for d in arsip), *asal, *([] if tetap else [st.get("pr_id")])}
    # Sama dengan ganti jalur: permintaannya dipensiunkan, realisasi ulang membuat PR baru.
    entry = {"at": now_iso(), "by": user.get("name", ""), "action": "cancel_docs", "docs": done, "reason": reason}
    dilepas = await minta.lepaskan(od, n, user.get("name", ""), reason, hanya=pr_ids)
    sisa_pr = next((p for p in n["prs"] if p["id"] not in (pr_ids or ()) and not semua_pr), {})
    asli = [d for d in st.get("docs") or [] if d["id"] in {x["id"] for x in tetap}]
    with penjaga_isian.boleh(GALAT_SELESAI):
        # putus-ok: yang diputus adalah pembatalan PO, order makloon, dan permintaannya, masing-masing lewat pintunya sendiri yang hanya berhasil sekali; di sini hanya arsipnya
        await db.special_orders.update_one({"id": order_id}, {
            "$push": {f"fulfillment.{item_key}.history": entry, f"fulfillment.{item_key}.history_docs": {"$each": [
                *({**d, "status": "cancelled" if d["id"] in batal else d.get("status"), "archived_at": entry["at"], "cancel_reason": reason} for d in arsip),
                *dilepas]}},
            "$set": {f"fulfillment.{item_key}.status": "realized" if asli else "planned", f"fulfillment.{item_key}.docs": asli,
                     f"fulfillment.{item_key}.pr_id": sisa_pr.get("id", ""), f"fulfillment.{item_key}.pr_number": sisa_pr.get("number", ""),
                     f"fulfillment.{item_key}.error": "", "updated_at": now_iso()}})
    for po_id in campur:
        await segarkan_tautan_po(po_id)
    return done


class ItemCancelBody(BaseModel):
    reason: str = Field(..., min_length=5, max_length=300)


@router.post("/special-orders/{order_id}/items/{item_id}/cancel")
async def cancel_special_order_item(order_id: str, item_id: str, payload: ItemCancelBody, request: Request) -> Dict[str, Any]:
    """FE-01 lanjutan — keputusan owner 2026-10-21: batalkan SATU item OD (bukan seluruh OD), juga
    sesudah SO dikonversi, dan MD diberi tahu.

    Urutan: periksa semua syarat dulu (tanpa mengubah apa pun, termasuk syarat baris SO) → batalkan
    baris SO (lepas reservasi, batalkan tugas ambil, hitung ulang total) → batalkan PO/MKO aktif item yang
    belum ada penerimaan/bahan terkirim (butuh od_fulfillment.cancel; dokumen yang sudah berjalan
    dibiarkan & dilaporkan) → batalkan sample R&D & permintaan desain yang masih berjalan → tandai item
    batal + hitung ulang header/harga → notifikasi MD. Item tidak dihapus: jejaknya tetap terbaca."""
    user = await require_permission(request, "order", "update")
    od = await _od_or_404(order_id, request)
    from services import special_order_fulfillment as ful
    from services import rnd_sample_service as smp
    from services import design_request_service as dreq
    from services import so_line_cancel_service as so_line
    so = await db.sales_orders.find_one({"id": od["linked_sales_order_id"]}, {"_id": 0}) if od.get("linked_sales_order_id") else None
    if so and so.get("status") in ("cancelled", "expired"):
        so = None
    # G1-H — data lama: pesanan khusus telanjur "Dikirim" saat kiriman pertama, padahal pesanan penjualannya baru sebagian.
    telanjur = od.get("status") == "shipped" and (so or {}).get("status") == "partially_shipped"
    try:
        item = p2.check_item_cancellable({**od, "status": "ready"} if telanjur else od, item_id)
    except p2.ODConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except p2.ODError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    reason = payload.reason.strip()
    from services import special_order_nilai as sn
    nilai_lama = sn.hitung(od, so)
    if so:
        try:
            await so_line.check(so, item_id)
        except so_line.SoLineError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    from services import special_order_permintaan as minta
    need = next((r for r in await minta.nilai(od) if r["key"] == item_id), None)
    live = (need or {}).get("active_docs") or []
    # Dokumen yang sudah ada penerimaan/bahan terkirim TIDAK dibatalkan (barang sudah datang/berjalan):
    # dibiarkan, dilaporkan, dan disebut di notifikasi MD untuk ditindaklanjuti di modul asalnya.
    cancellable = [d for d in live if not d.get("issued")]
    left_docs = [d.get("number") or d["id"] for d in live if d.get("issued")]
    if cancellable and not await ful._can(user, "cancel"):  # noqa: SLF001
        raise HTTPException(status_code=403, detail="Item punya PO/MKO aktif — membatalkannya butuh izin "
                                                    "od_fulfillment.cancel.")
    if need:   # P15.4 — cek sebelum apa pun diubah
        _tolak_gabungan(od, (await _rencana_batal(od, {**need, "active_docs": cancellable}))[1])
    own_ids = [x for x in [item.get("rnd_sample_id")] + list(item.get("sample_ids") or []) if x]
    samples = await db.md_samples.find({"$or": [{"special_order_id": order_id, "special_order_item_id": item_id},
                                                {"id": {"$in": own_ids}}],
                                        "status": {"$nin": ["cancelled", "decided"]}},
                                       {"_id": 0, "id": 1, "number": 1, "status": 1}).to_list(50)
    held = [s.get("number") or s["id"] for s in samples if s.get("status") == "pending_pic"]
    if held:
        raise HTTPException(status_code=409, detail=f"Sample {', '.join(held)} menunggu keputusan PIC uji ulang — "
                                                    "catat keputusan PIC dulu.")
    so_entry = None
    if so:
        try:
            so_entry = await so_line.cancel_line(so, item_id, reason, user)
        except so_line.SoLineError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    # PO/MKO aktif dibatalkan; PR yang belum jadi PO ikut dipensiunkan (tanpa ini PR yatim tetap hidup).
    docs = await _cancel_item_docs(od, {**need, "active_docs": cancellable}, reason, user, request, cascade_shared=False) \
        if need and (cancellable or need["prs"]) else []
    why = f"Item OD {od.get('number')} dibatalkan: {reason}"
    cancelled_samples = []
    for s in samples:
        try:
            await smp.cancel_sample(s["id"], why, user.get("name", ""))
        except HTTPException:   # G2-C — sementara itu dibatalkan orang lain: sudah sesuai tujuan, sisa langkahnya tetap jalan
            if ((await db.md_samples.find_one({"id": s["id"]}, {"_id": 0, "status": 1})) or {}).get("status") != "cancelled":
                raise
        cancelled_samples.append(s.get("number") or s["id"])
    cancelled_request = ""
    req_id = item.get("design_request_id") or ""
    if req_id:
        try:
            await dreq.cancel(req_id, user, why)
            cancelled_request = req_id
        except dreq.DesignRequestError:
            pass   # sudah selesai/dibatalkan — jejaknya tetap
    fresh = await _fresh(order_id)
    sets = p2.after_item_cancel_sets(fresh, item_id)
    stamp = now_iso()
    # G1-H — nilai semula barang ini & pesanannya: disebut di samping tanda "Batal" (sesudah ada SO: `line_cancellations`).
    semula = next((b for b in (nilai_lama["baris"] if not so else []) if b["item_id"] == item_id), {})
    nilai_batal = {"line_total": semula.get("line_total"), "grand_total_before": nilai_lama["grand_total"], "at": stamp} if semula else None
    note = f"Item {item.get('line_no')} ({item.get('description', '')}) dibatalkan — {reason}"
    res = await db.special_orders.update_one(
        {"id": order_id, "items": {"$elemMatch": {"id": item_id, "status": {"$ne": "cancelled"}}}},
        {"$set": {**sets, "items.$.status": "cancelled", "items.$.cancelled_at": stamp,
                  "items.$.cancelled_by": user.get("name", ""), "items.$.cancel_reason": reason,
                  "items.$.nilai_batal": nilai_batal,
                  "updated_at": stamp},
         "$push": {"status_history": {"status": fresh.get("status"), "timestamp": stamp,
                                      "user": user.get("email", ""), "note": note}}})
    if res.matched_count == 0:
        raise HTTPException(status_code=409, detail="Item ini baru saja dibatalkan pengguna lain. Muat ulang.")
    await perkiraan.segarkan(order_id)
    if so:   # G1-H — angka sisa kiriman ikut turun; bila yang tersisa sudah terkirim semua, statusnya ikut "Dikirim"/"Selesai"
        await p2.on_delivered(so["id"])
    await p2.mark_ready_if_all_received(order_id, "Sistem (batal item)")   # tinggal barang yang sudah tersedia → "Siap"
    await audit(user.get("name", ""), "special_order_item_cancelled", "special_order", order_id,
                {"item": item_id, "line_no": item.get("line_no"), "docs": docs, "left_docs": left_docs,
                 "samples": cancelled_samples, "design_request": cancelled_request,
                 "sales_order": (so or {}).get("number", ""), "so_line": so_entry}, reason=reason)
    # Keputusan owner 2026-10-21 — MD diberi tahu setiap item OD dibatalkan (alamat per orang, bukan siaran).
    try:
        from services import notification_service as notif
        extra = [f"SO {so.get('number')}: baris dibatalkan, total {rupiah(so_entry['grand_total_before'] or 0)} → "
                 f"{rupiah(so_entry['grand_total_after'] or 0)}" if so_entry else "",
                 f"dibatalkan: {', '.join(docs + cancelled_samples)}" if (docs or cancelled_samples) else "",
                 f"PERLU TINDAK LANJUT (sudah berjalan, tidak dibatalkan): {', '.join(left_docs)}" if left_docs else "",
                 f"SO sudah terbit → nota kredit {so_entry['credit_note']['number']} menunggu Finance"
                 if so_entry and so_entry.get("credit_note") else ""]
        await notif.create_addressed(
            roles=("md",), entity_id=od.get("entity_id", ""), notif_type="special_order_item_cancelled",
            title=f"Item {item.get('line_no')} {od.get('number')} dibatalkan",
            body=f"{item.get('description', '')} · {od.get('customer_name', '')}. Alasan: {reason}. "
                 + " · ".join(x for x in extra if x),
            severity="warning" if left_docs else "info", link="special-orders",
            ref=f"{order_id}:{item_id}")   # unik per item — ref sama per OD membuat pembatalan kedua tertelan dedupe
    except Exception as exc:  # noqa: BLE001
        logging.getLogger(__name__).warning("[cancel_item] notifikasi MD gagal diabaikan: %s", exc)
    return {"special_order": safe_doc(await _fresh(order_id)), "cancelled_docs": docs, "left_docs": left_docs,
            "cancelled_samples": cancelled_samples, "cancelled_design_request": cancelled_request,
            "sales_order_line": so_entry, "credit_note": (so_entry or {}).get("credit_note")}


@router.post("/special-orders/{order_id}/prepare-shipment")
async def prepare_shipment(order_id: str, request: Request) -> Dict[str, Any]:
    """Fase 4 — ulangi otomatisasi pengiriman: reservasi stok SO OD + tugas Surat Jalan."""
    user = await require_permission(request, "order", "update")
    await _od_or_404(order_id, request)
    try:
        res = await p2.on_goods_received(order_id)
    except p2.ODError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await audit(user.get("name", ""), "special_order_prepare_shipment", "special_order", order_id, res)
    return {"result": res, "special_order": await _fresh(order_id)}


@router.post("/special-orders/{order_id}/unlock-price")
async def unlock_price(order_id: str, payload: SpecialOrderReject, request: Request) -> Dict[str, Any]:
    user = await require_permission(request, "order", "update")
    od = await _od_or_404(order_id, request)
    try:
        await p2.unlock_price(od, user, payload.reason)
    except p2.ODError as exc:
        may = await has_permission(user, "od_pricing", "unlock")   # PR-T2 — tanpa izin buka kunci → 403
        raise HTTPException(status_code=400 if may else 403, detail=str(exc)) from exc
    await audit(user.get("name", ""), "special_order_price_unlocked", "special_order", order_id,
                {"number": od.get("number")}, reason=payload.reason)
    return await _fresh(order_id)


@router.post("/special-orders/{order_id}/approve")

async def approve_special_order_endpoint(
    order_id: str,
    payload: SpecialOrderApprove,
    request: Request
) -> Dict[str, Any]:
    """Approve special order (PO Custom) — PS-20: BERJENJANG sesuai matriks divisi.

    Tingkat 1 = Manager (admin juga boleh). Bila nilai pesanan ≥ ambang
    `approval.po_custom_direksi_min`, dibutuhkan tingkat 2 = **Direksi (admin)**.
    Transisi: pending_approval → (tingkat 2 menunggu) → confirmed.
    """
    await require_permission(request, "order", "approve")
    user = await current_user(request)

    await _od_or_404(order_id, request)   # G1-E — ada & milik PT yang ditugaskan ke pengguna
    special_order = safe_doc(await db.special_orders.find_one({"id": order_id}, {"_id": 0}))
    if not special_order:
        raise HTTPException(status_code=404, detail="Special order tidak ditemukan")

    # KP-T4 — siapa yang boleh memutus dibaca `amx.guard` dari Aturan Persetujuan (dulu nama peran persis).
    if not await can_approve_special_order(special_order):
        raise HTTPException(status_code=409, detail="Pesanan khusus ini tidak sedang menunggu persetujuan.")

    entity_id = special_order.get("entity_id", "")
    chain, _cfg = await amx.special_order_chain(special_order, entity_id)
    level = amx.pending_level(chain)
    if level is None:
        raise HTTPException(status_code=409, detail="Semua tingkat persetujuan sudah terpenuhi.")
    # Matriks persetujuan divisi (peran per tingkat + pemisahan tugas) — MENGIKAT.
    ev = await amx.guard("po_custom", user, special_order, entity_id,
                         amount=special_order.get("total_amount"), level=level,
                         action="approve")

    # 2026-10 — admin menyetujui SEMUA tingkat sekaligus.
    for lv in ([l for l in chain if l.get("status") == "pending"] if amx.is_admin(user) else [level]):
        lv["status"] = "approved"
        lv["approved_by"] = user.get("name", "")
        lv["approved_by_id"] = user.get("id", "")
        lv["approved_at"] = now_iso()
    nxt = amx.pending_level(chain)

    if nxt is not None:
        # Masih butuh tingkat berikutnya (Direksi) → tetap menunggu persetujuan.
        # INV-ATOMIC-01 — CAS: tingkat berjalan harus masih seperti yang dibaca (dua penyetuju paralel → satu menang).
        _cas_res = await db.special_orders.find_one_and_update(
            {"status": "pending_approval", "id": order_id,
             "approval_level_current": special_order.get("approval_level_current")},
            {"$set": {"approval_chain": chain,
                      "approval_level_current": nxt["level"],
                      "required_approval_role": (nxt.get("roles") or ["admin"])[0],
                      "updated_at": now_iso()},
             "$push": {"status_history": {
                 "status": "pending_approval",
                 "timestamp": now_iso(), "user": user.get("email", ""),
                 "note": (f"Disetujui tingkat {level['level']} ({level.get('label', '')}) — "
                          f"lanjut ke {nxt.get('label', '')}")}}})
        if not _cas_res:
            raise HTTPException(status_code=409, detail="Tingkat persetujuan sudah diputus pihak lain. Muat ulang.")
        await catat_tingkat("special_orders", _cas_res, level, nxt, user)
        await amx.record(stage="po_custom", action="approve", actor=user, doc=special_order,
                         entity_id=entity_id, level=level["level"],
                         level_label=level.get("label", ""),
                         outcome=f"disetujui tingkat {level['level']} — menunggu {nxt.get('label', '')}",
                         note=payload.notes or "", enforced=ev.get("enforced", True))
        await audit(user.get("name", ""), "special_order_approved_level", "special_order",
                    order_id, {"number": special_order.get("number"),
                               "level": level["level"], "next": nxt.get("label", "")},
                    reason=payload.notes or "")
        return await _fresh(order_id)

    try:
        # G2-C — jenjang dan status di satu tulisan, hanya bila tingkatnya masih seperti yang dibaca (persetujuan tingkat
        # lain yang masuk di antaranya dulu tertimpa).
        updated = await approve_special_order(
            order_id, user["email"], jenjang=special_order.get("approval_level_current"),
            ikut={"approval_chain": chain, "approval_level_current": 0, "approval_status": "approved"})
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await amx.record(stage="po_custom", action="approve", actor=user, doc=special_order,
                     entity_id=entity_id, level=level["level"],
                     level_label=level.get("label", ""),
                     outcome=f"disetujui penuh ({len(chain)} tingkat)",
                     note=payload.notes or "", enforced=ev.get("enforced", True))
    await audit(user.get("name", ""), "special_order_approved", "special_order", order_id,
                {"number": special_order.get("number"), "levels": len(chain)},
                reason=payload.notes or "")
    fresh = safe_doc(await db.special_orders.find_one({"id": order_id}, {"_id": 0})) or updated
    # ROUTING: printing → Permintaan Desain; labdip/handfeel → Permintaan Sample R&D (spesifikasi diwarisi)
    await routing.route_on_approve(fresh, user, entity_id)
    return await _fresh(order_id)


@router.post("/special-orders/{order_id}/reject")

async def reject_special_order_endpoint(
    order_id: str,
    payload: SpecialOrderReject,
    request: Request
) -> Dict[str, Any]:
    """Reject special order (manager/admin only) — PS-20: dijaga matriks divisi.
    
    Transitions: pending_approval → cancelled
    """
    await require_permission(request, "order", "approve")
    user = await current_user(request)
    
    await _od_or_404(order_id, request)   # G1-E — ada & milik PT yang ditugaskan ke pengguna
    # Check if user can reject
    special_order = safe_doc(await db.special_orders.find_one({"id": order_id}, {"_id": 0}))
    if not special_order:
        raise HTTPException(status_code=404, detail="Special order tidak ditemukan")
    
    if not await can_approve_special_order(special_order):   # KP-T4 — peran dari Aturan Persetujuan (`amx.guard`)
        raise HTTPException(status_code=409, detail="Pesanan khusus ini tidak sedang menunggu persetujuan.")
    entity_id = special_order.get("entity_id", "")
    chain, _cfg = await amx.special_order_chain(special_order, entity_id)
    level = amx.pending_level(chain) or (chain[0] if chain else None)
    ev = await amx.guard("po_custom", user, special_order, entity_id,
                         amount=special_order.get("total_amount"), level=level,
                         action="reject")
    try:
        updated = await reject_special_order(order_id, user["email"], payload.reason)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await amx.record(stage="po_custom", action="reject", actor=user, doc=special_order,
                     entity_id=entity_id, level=(level or {}).get("level", 1),
                     level_label=(level or {}).get("label", ""), outcome="ditolak",
                     note=payload.reason or "", enforced=ev.get("enforced", True))
    await audit(user.get("name", ""), "special_order_rejected", "special_order", order_id,
                {"number": special_order.get("number")}, reason=payload.reason or "")
    return await _fresh(order_id) if updated else updated


@router.post("/special-orders/{order_id}/status")

async def update_special_order_status(
    order_id: str,
    payload: SpecialOrderStatusUpdate,
    request: Request
) -> Dict[str, Any]:
    """Update special order status.
    
    Valid transitions:
    - confirmed → in_production (purchasing started)
    - in_production → ready (item produced/received)
    - ready → shipped (dispatched to customer)
    - shipped → done (delivered)
    """
    await require_permission(request, "order", "update")
    user = await current_user(request)
    od = await _od_or_404(order_id, request)   # P1-G — pagar yang sama dengan rute lain pesanan ini, untuk semua status
    if payload.status == "ready":   # G1-H — "Siap" dengan tangan memakai syarat yang sama; pesanan lama tanpa tahapan dinilai orangnya
        from services.special_order_status import belum_cukup
        kurang = await belum_cukup(od) if od.get("request_types") else []
        if kurang:
            raise HTTPException(status_code=400, detail=f"Belum bisa ditandai Siap: {', '.join(kurang)} belum tersedia cukup.")

    try:
        updated = await transition_special_order_status(
            order_id,
            payload.status,
            user["email"]
        )
        return updated
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/special-orders/{order_id}/create-pr")
async def create_pr_from_special_order(
    order_id: str,
    payload: SpecialOrderToPR,
    request: Request
) -> Dict[str, Any]:
    """Depth #2c — Jembatan Special Order → Purchase Requisition (pengadaan).

    Membuat PR (source=special_order) untuk item custom, lalu menggerakkan
    special order: confirmed → in_production (purchasing started).
    """
    await require_permission(request, "purchase_requisition", "create")
    user = await current_user(request)

    await _od_or_404(order_id, request)   # G1-E — ada & milik PT yang ditugaskan ke pengguna
    so = await db.special_orders.find_one({"id": order_id}, {"_id": 0})
    if not so:
        raise HTTPException(status_code=404, detail="Special order tidak ditemukan")
    if so["status"] not in ("confirmed", "in_production"):
        raise HTTPException(status_code=400,
                            detail="PR hanya bisa dibuat untuk special order yang sudah confirmed")
    if so.get("request_types") and not (so.get("pricing") or {}).get("locked"):
        raise HTTPException(status_code=400, detail="Kunci harga final (ACC pelanggan + margin) dulu sebelum membuat PR ke supplier.")
    from services import od_pricing_service as _odp
    _nego = await _odp.nego_block(so)   # UAT 24 Okt (P2.4) — nego harga diputus dulu, baru pengadaan
    if _nego:
        raise HTTPException(status_code=400, detail=_nego)

    ci = so.get("custom_item", {})
    from services import special_order_link as _odl
    _pid = await _odl.resolve_product_id(so)
    if _pid:
        await _odl.ensure_exclusive(_pid, so)
        so["linked_product_id"] = _pid
    pr_price_locked = float((so.get("pricing") or {}).get("cost_price") or 0)
    if payload.warehouse_id:   # E4.1 — gudang tujuan pengadaan harus boleh dipakai
        from services import warehouse_scope_service as whscope
        await whscope.assert_usable(payload.warehouse_id, so.get("entity_id", ""),
                                   action="menerima barang di sini",
                                   field_label="Gudang tujuan")
    # G1-H (X1-04) — estimasi per satuan dokumen dihitung layanan pemenuhan (kontrak, atau bahan + jasa makloon). Biaya
    # terkunci per SATUAN DASAR; dulu dipakai mentah sebagai harga per satuan pesanan. Tanpa kontrak → harga terkunci/target.
    cadangan = pr_price_locked or float(ci.get("target_price", 0) or 0)
    # L03 LN-033 — PR manual memakai layanan routing yang sama (jalur per item: purchase/makloon).
    from services import special_order_fulfillment as ful
    from services import special_order_makloon as mkl
    from services import special_order_permintaan as minta
    satu_barang = len(await ful.needs(so)) == 1
    rows = await ful.butuh_pr(so, payload.item_key)   # G1-H — dinilai per barang: PR barang lain tidak lagi menahan
    if not rows:
        raise HTTPException(status_code=400, detail="Barang ini sudah punya PR atau PO/order makloon yang berjalan." if payload.item_key else
                            "Semua barang di pesanan ini sudah punya PR atau PO/order makloon yang berjalan.")
    for n in rows:
        if n["product_id"] and not n["effective_route"]:
            raise HTTPException(status_code=400, detail=f"Item {n['line_no']}: pilih jalur pemenuhan (supplier/makloon) dulu di panel Pemenuhan.")
        if not n["product_id"] and n["effective_route"] == "makloon":
            raise HTTPException(status_code=400, detail=f"Item {n['line_no']}: jalur makloon butuh SKU hasil di katalog.")
        kurang = await mkl.halangan_pr(so, n)
        if kurang:
            raise HTTPException(status_code=400, detail=f"Item {n['line_no']}: {kurang}")
    wh_pr = payload.warehouse_id or await p2.default_warehouse_id(so.get("entity_id", ""))
    from services import atomic_claim as _saga
    await _saga.claim("special_orders", order_id, "special_order_create_pr",
                      precondition={"status": {"$in": ["confirmed", "in_production"]}}, actor=user.get("name", ""))
    prs = []
    try:
        so = {**(await db.special_orders.find_one({"id": order_id}, {"_id": 0})), "linked_product_id": so.get("linked_product_id")}
        for barang in await ful.butuh_pr(so, payload.item_key):   # dibaca ulang sesudah klaim
            async with minta.terkunci([(order_id, barang["key"])], user.get("name", "")):   # PR manual untuk barang ini menunggu giliran
                # G7-T3 — pesanannya dibaca lagi di bawah kunci: PO yang diketik di selanya tercatat di pesanan, bukan di PR
                so = {**(await db.special_orders.find_one({"id": order_id}, {"_id": 0})), "linked_product_id": so.get("linked_product_id")}
                n = next(iter(await ful.butuh_pr(so, barang["key"])), None)
                if not n:   # baru saja diminta atau dibeli orang lain
                    continue
                if not n["product_id"]:   # item non-katalog lama: deskripsi saja, hanya bisa dibeli
                    n = {**n, "description": ci.get("description") or n["description"] or f"Custom item {so.get('number')}"}
                est = 0 if not satu_barang else payload.est_price if payload.est_price > 0 else (
                    0 if n["product_id"] and n["cost_price"] > 0 else cadangan)
                await ful.pastikan_alasan(so, n, payload.route_reason, user)
                prs.append(await ful.ensure_pr(so, n, n["effective_route"] or "purchase", user, wh_pr,
                                               submit_now=payload.submit_now, est_price=est, susulan=True,
                                               notes=payload.notes, needed_by=payload.needed_by_date))
    except ValueError as e:   # PR yang sudah lahir tercatat di barangnya: mengulang tidak membuatnya dua kali
        await _saga.release("special_orders", order_id)
        raise _ful_http(e) from e
    except Exception:
        await _saga.release("special_orders", order_id)
        raise
    if not prs:
        await _saga.release("special_orders", order_id)
        raise HTTPException(status_code=409, detail="PR barang ini baru saja dibuat pengguna lain. Muat ulang halamannya.")
    pr = prs[0]
    utama = await db.purchase_requisitions.find_one({"id": so.get("linked_pr_id") or "-", "status": {"$nin": ["cancelled", "rejected"]}}, {"_id": 1})
    await db.special_orders.update_one({"id": order_id}, _saga.finish_set({
        **({} if utama else {"linked_pr_id": pr["id"], "linked_pr_number": pr["number"]}), "updated_at": now_iso()}))

    # Gerakkan ke in_production (purchasing started) bila masih confirmed
    if so["status"] == "confirmed":
        try:
            await transition_special_order_status(order_id, "in_production", user["email"])
        except ValueError as exc:
            logger.warning("[create_pr_from_special_order] efek samping gagal diabaikan: %s", exc)  # KN-C10

    await audit(user.get("name", ""), "special_order_pr_created", "special_order", order_id,
                {"pr_number": pr["number"], "pr_id": pr["id"], "pr_numbers": [x["number"] for x in prs]})

    so_updated = await db.special_orders.find_one({"id": order_id}, {"_id": 0})
    return {"pr": pr, "special_order": safe_doc(so_updated)}


@router.post("/special-orders/{order_id}/create-sku")
async def create_sku_endpoint(order_id: str, request: Request) -> Dict[str, Any]:
    """F3 (2.a) — Materialisasi Product SKU dari Special Order MTO (idempotent).

    Otomatis dijalankan saat approve; endpoint ini adalah fallback manual
    (mis. special order lama yang dibuat sebelum fitur auto-create).
    """
    await require_permission(request, "order", "approve")
    user = await current_user(request)
    ctx = await entity_ctx(request)

    so = await db.special_orders.find_one({"id": order_id}, {"_id": 0})
    if not so:
        raise HTTPException(status_code=404, detail="Special order tidak ditemukan")
    assert_entity_access(so, "special_orders", ctx)

    try:
        product = await create_sku_from_special_order(
            order_id, created_by=user.get("email", user.get("name", "system")))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    await audit(user.get("name", ""), "special_order_sku_created", "special_order", order_id,
                {"product_id": product["id"], "sku": product["sku"]})
    so_updated = await db.special_orders.find_one({"id": order_id}, {"_id": 0})
    return {"product": product, "special_order": safe_doc(so_updated)}


@router.post("/special-orders/{order_id}/convert-to-so")
async def convert_special_order_to_so(order_id: str, request: Request) -> Dict[str, Any]:
    """F3 — Konversi Special Order (MTO) menjadi Sales Order standar.

    Menutup loop MTO: produk custom yang sudah punya SKU dimasukkan ke jalur
    fulfillment standar. Reuse penuh logika `create_order` (pricing/reservasi/
    credit gate). `allow_backorder=True` agar tidak gagal bila stok MTO belum
    tersedia. Idempotent: tolak bila sudah pernah dikonversi.
    """
    await require_permission(request, "order", "create")
    user = await current_user(request)
    ctx = await entity_ctx(request)

    so = await db.special_orders.find_one({"id": order_id}, {"_id": 0})
    if not so:
        raise HTTPException(status_code=404, detail="Special order tidak ditemukan")
    assert_entity_access(so, "special_orders", ctx)

    if so.get("linked_sales_order_id"):
        raise HTTPException(
            status_code=400,
            detail=f"Special order sudah dikonversi ke SO {so.get('linked_sales_order_number')}")
    if so.get("status") not in ("confirmed", "in_production", "ready"):
        raise HTTPException(
            status_code=400,
            detail="Konversi hanya untuk special order yang sudah disetujui (confirmed/in_production/ready).")
    if (so.get("request_types") or p2.is_multi_item(so, await p2.multi_item_min())) and not (so.get("pricing") or {}).get("locked"):
        raise HTTPException(status_code=400, detail="Kunci harga final (ACC pelanggan + margin) dulu sebelum konversi ke SO.")

    # FE-01 — retry sesudah SO sempat lahir (mis. gagal sebelum tautan tersimpan): pakai SO yang sama, jangan buat lagi.
    prior = await db.sales_orders.find_one({"source_special_order_id": order_id, "status": {"$ne": "cancelled"}},
                                           {"_id": 0, "id": 1, "number": 1})
    if prior:
        await db.special_orders.update_one({"id": order_id, "linked_sales_order_id": {"$in": [None, ""]}}, {"$set": {
            "linked_sales_order_id": prior["id"], "linked_sales_order_number": prior["number"], "updated_at": now_iso()}})
        return {"special_order": safe_doc(await db.special_orders.find_one({"id": order_id}, {"_id": 0})),
                "sales_order": safe_doc(await db.sales_orders.find_one({"id": prior["id"]}, {"_id": 0})), "reused": True}

    if p2.is_multi_item(so, await p2.multi_item_min()):
        # FE-01 — setiap item membawa produk hasil, qty/satuan & harga terkunci-nya sendiri; tidak dilebur ke header.
        pr = so.get("pricing") or {}
        if pr.get("mode") != "items":
            raise HTTPException(status_code=409, detail="Harga Pesanan Khusus multi-item ini dikunci dengan format lama "
                                                        "(satu produk) — minta admin membuka kunci lalu kunci ulang agar semua item ikut ke SO.")
        lines = sorted(pr.get("items") or [], key=lambda ln: ln.get("line_no") or 0)
        if {ln.get("item_id") for ln in lines} != {i["id"] for i in so.get("items") or [] if i.get("status") != "cancelled"} or any(not ln.get("product_id") for ln in lines):
            raise HTTPException(status_code=409, detail="Rincian harga terkunci tidak sama dengan item Pesanan Khusus — "
                                                        "buka kunci lalu kunci ulang harga.")
        so_items = [SalesOrderItemIn(product_id=ln["product_id"], quantity=float(ln["quantity"]), unit=ln["unit"],
                                     special_order_item_id=ln["item_id"]) for ln in lines]
    else:
        # Pastikan SKU sudah ada (auto-create bila belum — mis. order lama sebelum fitur 2.a).
        # OD terstruktur: SKU eksklusif hasil R&D (pricing.product_id) MENANG atas SKU ad hoc lama.
        _pp = (so.get("pricing") or {}).get("product_id")
        if _pp and so.get("linked_product_id") != _pp:
            await db.special_orders.update_one({"id": order_id}, {"$set": {"linked_product_id": _pp, "linked_product_sku": so["pricing"].get("product_sku", "")}})
            so = await db.special_orders.find_one({"id": order_id}, {"_id": 0})
        if not so.get("linked_product_id"):
            try:
                await create_sku_from_special_order(
                    order_id, created_by=user.get("email", "system"))
            except ValueError as e:
                raise HTTPException(status_code=400, detail=str(e))
            so = await db.special_orders.find_one({"id": order_id}, {"_id": 0})
        ci = so.get("custom_item", {}) or {}
        so_items = [SalesOrderItemIn(
            product_id=so["linked_product_id"],
            quantity=float(ci.get("quantity", 1) or 1),
            unit=ci.get("unit", "meter"),
        )]

    addr = so.get("shipping_address", {}) or {}
    so_payload = SalesOrderCreate(
        customer_id=so["customer_id"],
        shipping_address_id=addr.get("id", ""),
        items=so_items,
        entity_id=so.get("entity_id", ""),
        allow_backorder=True,         # MTO: stok mungkin belum tersedia → backorder
        confirm_mixed_lot=True,       # item custom (per baris) — lewati gate mixed-lot
        lot_choice="split",           # G1-D — toko wajib satu lot: lot terbesar dulu, sisanya menunggu persetujuan toko
        source_special_order_id=order_id,
        payment_term_code=so.get("payment_term_code") or "",   # PP-10 — kosong (pesanan khusus lama): diambil dari tokonya saat ini
        sales_name=so.get("created_by", "Sales"),
        delivery_date=(await perkiraan.hitung(so))["tanggal"],   # G6-A — sales & gudang melihat tanggal yang sama
    )

    # Klaim atomik SESUDAH semua validasi: special_orders (belum tertaut SO) sebelum SO lahir.
    # Klik ganda / balapan → 409, bukan dua SO dari satu pesanan khusus.
    from services import atomic_claim as _saga
    from services.niat import pelaku
    lk = await _saga.claim("special_orders", order_id, "special_order_convert_to_so",
                           precondition={"linked_sales_order_id": {"$in": [None, ""]}},
                           actor=user.get("name", ""), niat={"pelaku": pelaku(user)})
    # Reuse penuh create_order (local import → hindari circular import).
    from routers.sales_orders import create_order as _create_sales_order
    from services.customer_order_guard import KONVERSI_PESANAN_KHUSUS, pesanan_lanjutan   # PLG-T10 — lanjutan OD
    try:
        from services import special_order_bayar as bayar
        with pesanan_lanjutan(KONVERSI_PESANAN_KHUSUS, bayar.warisan(so)):
            sales_order = await _create_sales_order(so_payload, request)
    except Exception:
        await _saga.release("special_orders", order_id, lk[_saga.LOCK]["token"])   # SO belum lahir → aman dilepas
        raise
    from services.special_order_service import tautkan_pesanan
    await tautkan_pesanan(lk, lk[_saga.LOCK]["niat"], sales_order)
    await db.special_orders.update_one({"id": order_id, "shipping_error": {"$regex": "^Pesanan penjualan belum terbentuk"}}, {"$set": {"shipping_error": ""}})

    so_updated = await db.special_orders.find_one({"id": order_id}, {"_id": 0})
    return {"special_order": safe_doc(so_updated), "sales_order": sales_order}
