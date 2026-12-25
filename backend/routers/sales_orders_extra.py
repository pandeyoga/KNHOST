"""Sales orders router (extra): read/preview/stats + lifecycle-action endpoints.

Dipisah dari `routers/sales_orders.py` (yang menyimpan create/get/update) agar tiap
file di bawah batas guardrail (<800 baris). Semua endpoint memakai prefix /api yang
sama; router ini DIREGISTER SEBELUM `sales_orders` di server.py agar path spesifik
(mis. /sales-orders/frequent-products) tetap match sebelum /sales-orders/{order_id}.
"""
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from db import db
from dependencies import has_permission, require_permission, audit
from core_utils import now_iso, new_id, safe_doc, strip_cost_fields
from schemas import (AllocationPreviewIn, RollReconcilePreviewIn, RepeatRestockIn, SoReallocateIn,
                     SoReleaseRollsIn, SoCancelIn)
from services import restock_service        # PS-21 — repeat/restock SO → PR
from services import sales_ownership        # FASE E-8 (E8.4/US11) — "Pesanan Saya"
from services import owner_scope            # G1-E — PT + cakupan pemilik satu pintu
from services import so_cancel_service      # BTP-2 — permintaan batal + persetujuan
from services import line_scope             # FASE L — pagar & penyaring lini produk
from services import definisi_penjualan as penjualan   # G5-A — satu definisi angka penjualan
from services import alert_ops_service as _alerts   # R5 — satu definisi Backorder (status) & baris pendingan
from pagination import is_paged, get_page_params, fetch_page, envelope, parse_sort
from services.cari_dokumen import saring_cari
from services.inventory_service import expire_old_reservations  # noqa: F401 — dipakai penjadwal (FIX-3b)
from services.roll_service import (
    release_order_rolls, set_order_rolls_status,
    deliver_order_rolls, compute_roll_reconcile, allocations_from_reserved_rolls,
    record_reservation_movements, rebuild_balance,
)
from services.config_service import get_allocation_policy
from services import so_approvals
from services.kota import kunci_kota
from services import baca_sekali   # G5-D — pengaturan & gudang sekali baca per pratinjau
from services.serempak import serempak
from services import alokasi_pesanan as ap, lot_checkout   # G1-D — satu pintu pencadangan roll pesanan (aturan lot toko)
from services.fulfillment_service import classify_lines
from services.so_status import stage_fields
from services.uom_service import to_base, load_fixed_factors
from entity_scope import (entity_ctx, resolve_list_scope, assert_entity_access, assert_active_entity_access,
                          resolve_requested_entity)
from services.sales_order_helpers import (
    norm_backorder as _norm_backorder,
    so_transition as _transition,
    compute_frequent_products as _compute_frequent_products,
)
logger = logging.getLogger(__name__)


router = APIRouter(prefix="/api")

#: N2-a — field yang boleh dipakai `?sort=` pada daftar pesanan (semua kolom daftar; tanpa field sensitif/tak berindeks).
ORDER_SORT_FIELDS = ("created_at", "updated_at", "number", "customer_name", "status", "grand_total", "sales_name")
#: G3-C (G1 parkir M3) — kolom urut bernilai uang: diabaikan (urutan bawaan) bila harga jual tersamar untuk pelaku.
ORDER_SORT_NOMINAL = ("grand_total",)


async def _urut_boleh(actor: Dict[str, Any]) -> tuple:
    from services.nominal import tersembunyi_untuk
    if "harga_jual" in await tersembunyi_untuk(actor):
        return tuple(f for f in ORDER_SORT_FIELDS if f not in ORDER_SORT_NOMINAL)
    return ORDER_SORT_FIELDS


@router.post("/sales-orders/preview-allocation")
async def preview_allocation(payload: AllocationPreviewIn, request: Request) -> Dict[str, Any]:
    """Sub-fase 1.4 — ATP & Fulfillment Modes (READ-ONLY).

    Mengklasifikasikan SUMBER PEMENUHAN per baris (from_stock / from_incoming /
    inter_company / backorder) + ATP per item SEBELUM order dibuat. Dipakai POS
    agar Sales tahu risiko pemenuhan. Tidak memutasi stok / tidak mereservasi.
    """
    await require_permission(request, "order", "view")
    # ── FASE E-0 (E0.8g / L21 — KRITIS) ─────────────────────────────────────
    # Dulu: `payload.entity_id` dipakai mentah, lalu jatuh ke `DEFAULT_ENTITY_ID`.
    # Akibatnya sales CV Kanda Suka mendapat pratinjau ATP MILIK PT Kain Suka Cita
    # ("Stok on-hand cukup, dapat langsung direservasi", 788 yard) padahal stok
    # entitasnya sendiri 7 yard → sales menjanjikan barang yang bukan miliknya.
    # Sekarang: entitas WAJIB dari konteks; `payload.entity_id` divalidasi ∈ allowed.
    ctx = await entity_ctx(request)
    entity_id = resolve_requested_entity(ctx, payload.entity_id)
    if not (payload.entity_id or "").strip() and payload.customer_id:
        cust = await db.customers.find_one({"id": payload.customer_id},
                                          {"_id": 0, "entity_id": 1})
        cust_ent = (cust or {}).get("entity_id")
        if cust_ent:
            # Pelanggan milik entitas lain tidak boleh dipakai sebagai pintu belakang.
            entity_id = resolve_requested_entity(ctx, cust_ent)
    # Sub-fase 1.13 — preview pakai base_quantity agar konsisten dengan create_order.
    # S-5 (Gelombang 2) — lookup produk terarah by id (aman utk katalog besar).
    _pids = list({it.product_id for it in payload.items})
    products = {p["id"]: p for p in await db.products.find(
        {"id": {"$in": _pids}}, {"_id": 0}).to_list(len(_pids) + 1)}
    fixed_factors = await load_fixed_factors()
    items = []
    for it in payload.items:
        prod = products.get(it.product_id, {})
        try:
            bq = to_base(prod, float(it.quantity or 0), it.unit, fixed_factors) if prod else float(it.quantity or 0)
        except Exception:  # noqa: BLE001 — preview read-only; jangan gagal keras
            bq = float(it.quantity or 0)
        items.append({"product_id": it.product_id, "quantity": bq, "unit": prod.get("base_unit", "meter")})
    return await classify_lines(items, entity_id)


def _tempat(payload: Any) -> Dict[str, Any]:
    """G1-D — kota pilihan, tempat ambil, dan cara ambil pada pratinjau: sama dengan yang dipakai saat pesanan disimpan."""
    return ap.tempat(kunci_kota(payload.fulfillment_city), payload.fulfillment_site_id.strip(), payload.fulfillment_method)


def _kota_pelanggan(customer: Optional[Dict[str, Any]]) -> str:
    if not customer:
        return ""
    from services.customer_identity import alamat_utama   # PLG-T3
    return (alamat_utama(customer) or {}).get("city") or customer.get("city", "")


@router.post("/sales-orders/preview-lots")
@baca_sekali.selama_jalan
async def preview_lots(payload: AllocationPreviewIn, request: Request) -> Dict[str, Any]:
    """Mixed-Lot Confirmation (READ-ONLY) — rencana LOT per baris sebelum order dibuat.

    Menerapkan allocation policy aktif (system→customer). Untuk tiap baris mengembalikan
    lot_mode (single/mixed), lot yang dipakai, qty terpenuhi/backorder, penjelasan, dan
    `requires_confirmation` (true bila kebijakan prefer_single tapi hasil lintas-lot).
    Tidak memutasi stok. Dipakai POS untuk dialog konfirmasi mixed-lot.
    """
    await require_permission(request, "order", "view")
    # FASE E-0 (L21) — entitas dari konteks; payload divalidasi ∈ allowed.
    ctx = await entity_ctx(request)
    entity_id = resolve_requested_entity(ctx, payload.entity_id)
    customer = await db.customers.find_one({"id": payload.customer_id}, {"_id": 0}) if payload.customer_id else None
    if not (payload.entity_id or "").strip() and (customer or {}).get("entity_id"):
        entity_id = resolve_requested_entity(ctx, customer["entity_id"])
    city = _kota_pelanggan(customer)
    policy = await get_allocation_policy(entity_id, customer)
    lot_ctx = ap.dari_checkout(order_id="", entity_id=entity_id, customer_id=payload.customer_id, kota_pelanggan=city,
                               kebijakan={**policy, **_tempat(payload)}, grade_wajib={})
    from services.muat_data import produk_untuk
    products = await produk_untuk(it.product_id for it in payload.items)
    prod_names = {pid: p.get("name", pid) for pid, p in products.items()}
    fixed_factors = await load_fixed_factors()

    def jumlah_dasar(it: Any) -> float:
        prod = products.get(it.product_id, {})
        try:
            return to_base(prod, float(it.quantity or 0), it.unit, fixed_factors) if prod else float(it.quantity or 0)
        except Exception:  # noqa: BLE001 — preview read-only
            return float(it.quantity or 0)
    lines = []
    requires_any = False
    for it, plan in zip(payload.items, await serempak(
            payload.items, lambda x: ap.pratinjau(lot_ctx, x.product_id, jumlah_dasar(x)))):   # G5-D — bersamaan
        plan["product_name"] = prod_names.get(it.product_id, it.product_id)
        requires_any = requires_any or plan["requires_confirmation"]
        lines.append(plan)
    return {
        "entity_id": entity_id,
        "policy": {"lot_mode": policy.get("lot_mode"), "lot_selection": policy.get("lot_selection"),
                   "location_pref": policy.get("location_pref")},
        "requires_confirmation": requires_any,
        # G1-D — toko "wajib satu lot" dan tidak ada satu lot yang cukup: pembuat pesanan harus memilih dulu
        "requires_lot_choice": any(x["lot_blocked_qty"] > ap.EPS for x in lines),
        **await lot_checkout.pilihan_layar(),
        "lines": lines,
    }


@router.get("/sales-orders")
async def list_orders(request: Request, status: str = None, customer_id: str = None,
                     entity_id: str = None, mine: Optional[bool] = None,
                     line: str = "") -> Any:
    """Daftar pesanan.

    FASE E-8 (E8.4 · US11) — kepemilikan data sales. Sebelum ini penyaringan hanya
    per-badan-usaha, sehingga `sales2@` melihat 8 pesanan milik rekannya dan nol
    miliknya. Definisi "pesanan saya" ada di `services/sales_ownership.py` (satu
    tempat, dipakai daftar · ringkasan · detail · laporan) supaya angka ringkasan
    tidak pernah berbeda dari isi daftarnya.
    """
    actor = await require_permission(request, "order", "view")
    # FIX-3b (STK-11) — kedaluwarsa reservasi dijalankan job penjadwal `reservation_expiry` (GET tidak menulis).
    ctx = await entity_ctx(request)
    # REVISI SAMPEL — daftar SO biasa TIDAK memuat pesanan sample (SMP-); ada daftarnya sendiri.
    query = {"order_type": {"$ne": "sample"}}
    if status:
        # UI/UX 2026-06 — kartu pipeline daftar pesanan menyaring per TAHAP yang
        # mencakup beberapa status sekaligus; koma = $in.
        parts = [s.strip() for s in str(status).split(",") if s.strip()]
        query["status"] = parts[0] if len(parts) == 1 else {"$in": parts}
    if customer_id:
        query["customer_id"] = customer_id
    query = resolve_list_scope("sales_orders", query, ctx, entity_id)
    query = sales_ownership.apply_scope(query, actor, mine)
    # FASE L — pagar lini + chip `?line=`. Dipakai field TURUNAN `line_codes` (kepala
    # dokumen) supaya penyaringan memakai index, bukan membongkar `items[]`.
    query = line_scope.narrow(query, actor, line, field=line_scope.LINES_FIELD)
    # P2 — paginasi OPT-IN: hanya bila klien mengirim ?page/?page_size. Tanpa itu
    # endpoint tetap array telanjang (konsumen lama & gate verify_api_contract aman).
    # Pencarian dipindah ke server supaya "cari nomor/pelanggan/produk" tidak lagi
    # bergantung pada seluruh daftar hadir di memori peramban.
    if is_paged(request):
        page, page_size, qs, sort_raw = get_page_params(request)
        if qs:
            query = await saring_cari("sales_orders", query, qs,
                                      ["number", "customer_name", "sales_name", "items.sku", "items.product_name"])
        # N2-a — `sort` dibaca (dulu dibuang): daftar putih field; bawaan tetap terbaru dulu.
        sort_field, sort_dir = parse_sort(sort_raw, await _urut_boleh(actor))
        items, total = await fetch_page(db.sales_orders, query, page, page_size,
                                        sort_field=sort_field, sort_dir=sort_dir)
        rows = strip_cost_fields([_norm_backorder(safe_doc(o)) for o in items], actor.get("role"))
        return envelope(rows, total, page, page_size)
    sort_field, sort_dir = parse_sort(request.query_params.get("sort") or "", await _urut_boleh(actor))
    orders = await db.sales_orders.find(query, {"_id": 0}).sort(sort_field, sort_dir).to_list(200)
    # Defensif: bersihkan ObjectId yang mungkin ter-embed di sub-dokumen (mis. payments[])
    return strip_cost_fields([_norm_backorder(safe_doc(o)) for o in orders], actor.get("role"))


@router.get("/sales-orders/stats/summary")
async def get_orders_stats(request: Request, entity_id: str = None,
                           mine: Optional[bool] = None,
                           line: str = "") -> Dict[str, Any]:
    """Get statistics summary for orders monitoring."""
    actor = await require_permission(request, "order", "view")
    # FIX-3b (STK-11) — kedaluwarsa reservasi dijalankan job penjadwal `reservation_expiry` (GET tidak menulis).

    # Multi-Entity (RC-7/INV-4): scope identik dgn GET /sales-orders agar
    # total_orders & by_status SELALU konsisten dengan list (tanpa header = entitas
    # AKTIF; X-Entity-Id:all = semua entitas yang diizinkan).
    # FASE E-8 (E8.4) — kepemilikan sales ikut dipakai di sini karena alasan yang sama:
    # kartu "12 pesanan" di atas daftar yang berisi 0 baris adalah bug yang membuat
    # pengguna berhenti percaya pada angka.
    ctx = await entity_ctx(request)
    scope = resolve_list_scope("sales_orders", {"order_type": {"$ne": "sample"}}, ctx, entity_id)
    scope = sales_ownership.apply_scope(scope, actor, mine)
    # FASE L — kartu ringkasan WAJIB memakai penyaring lini yang sama dengan daftarnya;
    # kalau tidak, kartu "12 pesanan" berdiri di atas daftar berisi 3 baris (kelas bug
    # yang sudah pernah menghancurkan kepercayaan pada angka beranda).
    scope = line_scope.narrow(scope, actor, line, field=line_scope.LINES_FIELD)

    # Count by status
    # Keputusan pemilik K-03 (26 Okt) — kartu tahap di layar Pesanan menampilkan nilai TERMASUK PPN (sama dengan
    # kolom "Total (termasuk PPN)" daftar) → `grand_total` per status; `total_amount` (bruto) tetap untuk konsumen lama.
    pipeline = [
        {"$match": scope},
        {"$group": {"_id": "$status", "count": {"$sum": 1}, "total_amount": {"$sum": "$total_amount"},
                    "grand_total": {"$sum": {"$ifNull": ["$grand_total", "$total_amount"]}}}}
    ]
    status_counts = {doc["_id"]: {"count": doc["count"], "total_amount": doc["total_amount"],
                                  "grand_total": round(float(doc.get("grand_total") or 0), 2)}
                     for doc in await db.sales_orders.aggregate(pipeline).to_list(100)}

    # Reserved qty across all products — G3 D4-ORDER-01: tanpa batas 200 dokumen.
    reserved_orders = await db.sales_orders.find(
        {**scope, "status": {"$in": ["reserved", "waiting_approval", "approved"]}},
        {"_id": 0, "allocations": 1, "reservation_expires_at": 1}
    ).to_list(None)

    total_reserved_qty = sum(
        alloc.get("quantity", 0)
        for order in reserved_orders
        for alloc in order.get("allocations", [])
    )

    # Expiring soon (dalam `notif.reservation_expiry_warn_hours` jam ke depan — bawaan 24 — belum lewat). KF-T7 — satu
    # jendela dengan pemberitahuan "reservasi mendekati kedaluwarsa" (`notification_service`).
    from services.nilai_pengaturan import nilai
    _jam = int(await nilai("notif.reservation_expiry_warn_hours"))
    _n = datetime.now(timezone.utc)

    def _exp(o):
        try:
            dt = datetime.fromisoformat(str(o["reservation_expires_at"]).replace("Z", "+00:00"))
            dt = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            return False
        return _n < dt < _n + timedelta(hours=_jam)
    expiring_soon = sum(1 for order in reserved_orders if order.get("reservation_expires_at") and _exp(order))

    # KN-D18 — dihitung di SERVER atas SELURUH pesanan ter-scope (bukan 20 baris halaman pertama). G5-A (keputusan
    # pemilik #2) — angkanya = Pesanan (`definisi_penjualan`: tanpa PPN, tanpa batal), sama dengan Dasbor Penjualan;
    # dulu memakai total termasuk PPN dari status terpenuhi saja.
    _now = datetime.now(timezone.utc)
    revenue: Dict[str, Any] = {}
    periods: Dict[str, Any] = {}
    # G3-C — "pelanggan teratas" menurut omzet membocorkan peringkat nilai bila harga jual tersamar: urut jumlah pesanan.
    from services.nominal import tersembunyi_untuk
    top_urut = "jumlah" if "harga_jual" in await tersembunyi_untuk(actor) else "nilai"
    for key, days in (("7d", 7), ("30d", 30), ("90d", 90)):
        cutoff = (_now - timedelta(days=days)).isoformat()
        pscope = {**scope, "created_at": {"$gte": cutoff}}
        jual = await penjualan.total_pesanan(pscope)
        cnt, gt = jual["jumlah"], jual["nilai"]
        revenue[key] = {"count": cnt, "grand_total": gt}
        # G3 D4-ORDER-01 — seluruh widget periode dihitung di SERVER pada scope yang sama.
        top = await penjualan.nilai_per_pelanggan(pscope, limit=5, urut=top_urut)
        by_status = {d["_id"]: d["n"] for d in await db.sales_orders.aggregate([
            {"$match": pscope}, {"$group": {"_id": "$status", "n": {"$sum": 1}}}]).to_list(100)}
        periods[key] = {
            "orders": sum(by_status.values()), "by_status": by_status,
            "fulfilled_count": cnt, "revenue": gt,
            "avg_order_value": round(gt / cnt, 2) if cnt else 0.0,
            "top_customers": [{"customer_id": t["customer_id"], "name": t["customer_name"], "count": t["jumlah"],
                               "revenue": t["nilai"]} for t in top],
        }

    return {
        "by_status": status_counts,
        "total_reserved_qty": total_reserved_qty,
        "expiring_soon_count": expiring_soon,
        "expiring_soon_hours": _jam,   # KF-T7 — jendela "segera berakhir" yang dipakai (pengaturan)
        # P2 — kartu "Backorder" di layar Pesanan dulu dihitung dari SELURUH daftar yang
        # ada di memori peramban (`orders.filter(o => o.has_backorder)`). Begitu daftarnya
        # dipaginasi, angka itu akan diam-diam mengecil mengikuti isi halaman. Dihitung di
        # server supaya kartu & daftar tidak pernah bercerita beda.
        # Fase 4 · R5 (keputusan pemilik #2) — Backorder = SO berstatus Menunggu stok SAJA (sama dengan tab & saringan
        # daftar `status=waiting_stock`). Dulu `has_backorder` → kartu 19 vs daftar 14 (ikut 3 dipesan + 2 BATAL).
        # SO hidup lain yang masih punya baris pendingan disebut terpisah (`partial_backorder_count`, keterangan kartu).
        "backorder_count": await db.sales_orders.count_documents({**scope, "status": _alerts.BACKORDER_STATUS}),
        "partial_backorder_count": await db.sales_orders.count_documents(
            {**scope, **_alerts.pending_stock_query(),
             "status": {"$nin": [_alerts.BACKORDER_STATUS, *_alerts.SO_CLOSED_STATUSES]}}),
        "backorder_basis": "Pending = pesanan yang seluruhnya menunggu barang (sama dengan tab & daftar)",
        "total_orders": await db.sales_orders.count_documents(scope),
        "revenue": revenue,
        "periods": periods,
        # K-06 + B2 (keputusan pemilik 26 Okt 2026) — KPI "Menunggu persetujuan" = SO `waiting_approval` SAJA
        # (dulu + reserved + approved = "Belum diproses"). Populasi = daftar Pesanan (tanpa sample, cakupan sama).
        "pending_count": int((status_counts.get("waiting_approval") or {}).get("count", 0)),
        "pending_basis": "Pesanan berstatus Menunggu persetujuan · semua tanggal · tanpa pesanan sample",
        "avg_basis": penjualan.KETERANGAN["rata_rata"],
        "revenue_basis": penjualan.KETERANGAN[penjualan.PESANAN],
    }


@router.get("/sales-orders/frequent-products")
async def frequent_products(request: Request, customer_id: str = "", limit: int = 8) -> List[Dict[str, Any]]:
    """EPIC5 — "Sering dibeli customer ini" (reorder). Logika di services.sales_order_helpers."""
    actor = await require_permission(request, "order", "view")
    return await _compute_frequent_products(customer_id, limit, actor)


@router.get("/sales-orders/{order_id}/journey")
async def order_journey(order_id: str, request: Request) -> Dict[str, Any]:
    """FASE E-8 (E8.14 · US12) — **PERJALANAN PESANAN**, read-only.

    Satu endpoint untuk pertanyaan "pesanan saya di mana?" — tahapan dipesan →
    diverifikasi → disetujui → dikonfirmasi → disiapkan → dikirim → diterima →
    ditagih → dibayar, plus **sumber pemenuhan** bila kekurangannya diambil dari PT
    lain / dipesan ulang ke supplier.

    Sengaja TIDAK memberi akses layar gudang: sebelumnya menu "Operasi Gudang" dipasang
    untuk sales supaya bisa memantau, padahal `/api/wms/tasks` menolaknya 403 — menu
    mati yang mengajari pengguna bahwa galat itu wajar. Di sini sales membaca HASILnya.
    """
    actor = await require_permission(request, "order", "view")
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    if not order:
        raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan")
    assert_entity_access(order, "sales_orders", await entity_ctx(request))  # IDOR entitas
    await sales_ownership.assert_may_open_tagih(order, actor)   # IDOR pemilik; G2-B putaran 1 (b2-I4) — + penagih
    from services import order_journey_service as journey_svc
    return await journey_svc.journey(order)


@router.post("/sales-orders/preview-roll-reconcile")
async def preview_roll_reconcile(payload: RollReconcilePreviewIn, request: Request) -> List[Dict[str, Any]]:
    """SALES REVAMP V2 (C2) — opsi genapkan roll (round up/down/cut) per baris per-yard."""
    actor = await require_permission(request, "order", "view")
    can_cut = await has_permission(actor, "order", "exact_cut")
    ctx = await entity_ctx(request)
    # FASE E-0 (L21) — `all_entities=true` membocorkan nomor roll & kode lot PT lain
    # (mis. `RL-632A10`, `KSC/LOT-2608-0026`) → hanya untuk peran lintas-entitas.
    selling = resolve_requested_entity(ctx, payload.entity_id)
    # Peran non-lintas-entitas yang meminta all_entities diturunkan diam-diam ke entitas sendiri
    # (dulu 403 → lembar pembulatan sales tidak pernah terbuka bila konteks lokal basi).
    all_ent = bool(payload.all_entities) and ctx.is_cross_entity
    # G1-D — aturan lot toko + kota pilihan ikut menentukan roll yang disarankan (daftar roll ini masuk keranjang)
    policy, city = None, ""
    if payload.customer_id or payload.fulfillment_city:
        await owner_scope.pagari_pelanggan(actor, payload.customer_id)
        customer = await db.customers.find_one({"id": payload.customer_id}, {"_id": 0}) if payload.customer_id else None
        city = _kota_pelanggan(customer)
        policy = {**await get_allocation_policy(selling, customer), **_tempat(payload)}
    out: List[Dict[str, Any]] = []
    for it in payload.items:
        target = float(it.base_quantity or it.quantity or 0)
        rec = await compute_roll_reconcile(it.product_id, target, selling, all_entities=all_ent, policy=policy, city=city)
        rec["can_exact_cut"] = can_cut  # W2-REQ-09 — potong roll hanya peran ber-izin
        out.append(rec)
    return out


@router.get("/sales-orders/{order_id}/restock-state")
async def restock_state(order_id: str, request: Request) -> Dict[str, Any]:
    """PS-21(a) — kandidat repeat/restock + status pendingan + PR terkait order ini."""
    await require_permission(request, "order", "view")
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order tidak ditemukan")
    await owner_scope.pagari(order, "sales_orders", await entity_ctx(request))
    try:
        return await restock_service.order_restock_state(order_id)
    except restock_service.RestockError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/sales-orders/{order_id}/repeat-restock")
async def repeat_restock(order_id: str, payload: RepeatRestockIn,
                         request: Request) -> Dict[str, Any]:
    """PS-21(a) — 1 klik dari SO: buat **PR** (jalur PR→PO) + notifikasi MD.

    Barang yang belum tersedia tetap tercatat sebagai **pendingan (backorder)**
    pada order — tidak ada koleksi pendingan baru (R3).
    """
    actor = await require_permission(request, "order", "update")
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order tidak ditemukan")
    await owner_scope.pagari(order, "sales_orders", await entity_ctx(request), ubah=True)
    if payload.warehouse_id:   # E4.1 — gudang tujuan restock harus boleh dipakai
        from services import warehouse_scope_service as whscope
        await whscope.assert_usable(payload.warehouse_id, order.get("entity_id", ""),
                                   action="meminta barang masuk ke sini",
                                   field_label="Gudang tujuan")
    try:
        return await restock_service.request_repeat_restock(
            order_id, payload.items, actor, reason=payload.reason, notes=payload.notes,
            warehouse_id=payload.warehouse_id, needed_by_date=payload.needed_by_date,
            submit_now=payload.submit_now)
    except restock_service.RestockError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/sales-orders/{order_id}/submit-for-approval")
async def submit_for_approval(order_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "order", "update")
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    if not order:
        raise HTTPException(status_code=404, detail="Order tidak ditemukan")
    await owner_scope.pagari(order, "sales_orders", await entity_ctx(request), ubah=True)  # S#074 IDOR
    if order.get("status") == "waiting_approval":
        # F-09 — dulu jatuh ke 409 INVALID_TRANSITION ("tahap Reserved ... order_submitted") SESUDAH
        # pending_approvals ditulis. Tolak lebih dulu dan tunjukkan langkah yang benar.
        s0 = so_approvals.summarize(order)
        if s0["has_pending"]:
            labels = ", ".join(sorted({so_approvals.TYPE_LABELS.get(t, t) for t in s0["pending_types"]}))
            msg = (f"Pesanan {order.get('number')} sudah diajukan dan menunggu keputusan ({labels}). "
                   "Putuskan di Pusat Persetujuan — tidak perlu mengajukan ulang.")
        elif s0["has_rejected"]:
            msg = (f"Pesanan {order.get('number')} sudah diajukan, tetapi ada persetujuan yang DITOLAK. "
                   "Ajukan ulang harga khusus/kredit dari detail pesanan (pengajuan baru menggantikan yang "
                   "ditolak), lalu putuskan di Pusat Persetujuan.")
        else:
            # Tanpa entri menunggu, baris Pusat Persetujuan tidak punya tombol keputusan.
            msg = (f"Pesanan {order.get('number')} sudah diajukan dan semua persetujuan sudah diputus. "
                   "Manajer tinggal menyetujui pesanan dari detail pesanan — tidak perlu mengajukan ulang.")
        raise HTTPException(status_code=409, detail={
            "code": "ALREADY_WAITING_APPROVAL", "message": msg,
            "pending_types": s0["pending_types"], "rejected_count": s0["rejected_count"]})
    from services.so_lifecycle_service import submit_core
    return await submit_core(order, actor)




async def advance_so_if_all_approved(order_id: str, actor_name: str) -> Optional[Dict[str, Any]]:
    """F5 — SO naik ke Approved HANYA bila SEMUA pending_approvals = approved."""
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    if not order or not so_approvals.all_approved(order):
        return None
    if order.get("status") not in ("reserved", "waiting_approval", "waiting_stock"):
        return None
    result = await _transition(order_id, ["reserved", "waiting_approval", "waiting_stock"], "approved",
                               actor_name, "order_approved", {"approved_by": actor_name})
    await set_order_rolls_status(order_id, "committed")
    # LB-T2 — wajib bayar dulu (CBD/DP): tahan sebelum gudang + kode bayar sejak disetujui (B1).
    from services import pay_hold_service as _phs
    if await _phs.start(result, {"name": actor_name}):
        result = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0})) or result
    return result


@router.post("/sales-orders/{order_id}/approve")
async def approve_order(order_id: str, request: Request) -> Dict[str, Any]:
    # F5/RBAC — APPROVE butuh permission order.approve (sales TIDAK punya → 403).
    actor = await require_permission(request, "order", "approve")
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    if not order:
        raise HTTPException(status_code=404, detail="Order tidak ditemukan")
    await owner_scope.pagari(order, "sales_orders", await entity_ctx(request), ubah=True)  # S#074 IDOR
    # G6-B — nilai yang disetujui = isi pesanan terbaru: koreksi yang sedang berjalan ditunggu dulu
    from services.kunci_pesanan import kunci_pesanan
    async with kunci_pesanan(order_id, "setujui pesanan"):
        result, sudah = await _setujui_pesanan(safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0})) or order, actor)
    if sudah:
        return result
    # Fase 5 — auto-kirim WhatsApp bila ada aturan aktif (best-effort, non-blocking).
    try:
        from services import delivery_service as _ds
        await _ds.dispatch_event("sales_order", order_id, "approved",
                                 order.get("entity_id"), actor["name"])
    except Exception as exc:  # noqa: BLE001
        logger.warning("[approve_order] efek samping gagal diabaikan: %s", exc)  # KN-C10
    # Trial 22 Okt (E8) — sudah diperiksa Admin Sales → langsung dilepas ke gudang sesudah ACC terakhir.
    from services import so_release_service as _rel
    if await _rel.auto_release(order_id, actor):
        return strip_cost_fields(safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0})), actor.get("role"))
    return result


async def _setujui_pesanan(order: Dict[str, Any], actor: Dict[str, Any]) -> tuple:
    """Isi `approve_order` sambil memegang kunci pesanannya → (pesanan, sudah disetujui sebelumnya)."""
    order_id = order["id"]
    # Fase 4 · R8 — SO mati: dulu entri `nilai` ditandai disetujui DULU baru transisi menolak (409) → keputusan basi
    # tertulis di pesanan batal/kedaluwarsa. Tolak sebelum menyentuh apa pun.
    dead = so_approvals.closed_order_message(order)
    if dead:
        raise HTTPException(status_code=409, detail={"code": "SO_CLOSED", "message": dead,
                                                     "order_status": order.get("status")})
    # KP-T4 — persetujuan nilai/validasi pesanan dari Aturan Persetujuan (dulu peringkat `required_approval_role`).
    from routers.so_approvals import so_entry_kind
    from services import approval_policy_service as _aps
    _entry = next((p for p in (order.get("pending_approvals") or [])
                   if p.get("type") == "nilai" and p.get("status") == "pending"), None)
    if _entry or order.get("required_approval_role"):   # tanpa tuntutan apa pun = cukup izin (perilaku lama)
        _kind, _amt = await so_entry_kind(order, _entry or {"type": "nilai"})
        await _aps.assert_can_decide(_kind, order.get("entity_id"), _amt, actor)
    # G2-C — pesanan sample berbayar: menyetujui pesanannya = menyetujui bayarnya, dengan aturan yang sama dengan Pusat Persetujuan.
    _bayar = next((p for p in (order.get("pending_approvals") or [])
                   if p.get("type") == "pembayaran_sampel" and p.get("status") == "pending"), None)
    if _bayar:
        _kind, _amt = await so_entry_kind(order, _bayar)
        await _aps.assert_can_decide(_kind, order.get("entity_id"), _amt, actor)
    # KF-T6 — pembuat pesanan ≠ penyetuju nilai dari `kontrol.nilai_pesanan.*` (bawaan satu orang; `created_by` = id).
    from services import dual_control as _dc
    await _dc.tolak_bila_pelaku_sama("nilai_pesanan", order, actor, order.get("entity_id", ""),
                                     nominal=float(order.get("grand_total") or 0),
                                     pengaju=[order.get("created_by_id"), order.get("created_by")])
    # F5 — blokir bila masih ada approval harga/kredit menunggu (putuskan dulu di Pusat Persetujuan).
    summ = so_approvals.summarize(order)
    blockers = sorted({t for t in summ["pending_types"] if t in ("kredit", "special_price", "makloon")})
    if blockers:
        names = ", ".join({"kredit": "kredit", "special_price": "harga khusus",
                           "makloon": "stok cadangan makloon"}[b] for b in blockers)
        raise HTTPException(status_code=409, detail={
            "code": "APPROVAL_PENDING",
            "message": f"Masih ada persetujuan {names} yang menunggu keputusan. "
                       f"Putuskan dulu di Pusat Persetujuan / detail SO sebelum menyetujui pesanan.",
            "pending_types": summ["pending_types"]})
    # KN-D02 — persetujuan yang DITOLAK (kredit/harga khusus) memblokir jalur cadangan
    # `_transition` juga; dulu hanya `all_approved()` yang menghormatinya sehingga SO yang
    # permintaan kreditnya ditolak tetap bisa 'approved' dan mengunci stok.
    if summ.get("has_rejected"):
        raise HTTPException(status_code=409, detail={
            "code": "APPROVAL_REJECTED",
            "message": "Ada permintaan persetujuan yang DITOLAK pada pesanan ini — pesanan tidak bisa "
                       "disetujui. Ajukan ulang harga khusus/kredit dari detail pesanan; pengajuan baru "
                       "menggantikan yang ditolak."})
    if order.get("status") == "approved" and not _entry and not _bayar:   # already_approved → idempoten (T-11), tidak ada yang ditulis
        return order, True
    # G2-C — kunci yang sama dengan `decide_approval`, dan hanya bila isi pesanan masih seperti yang diperiksa di atas.
    # Dulu daftar persetujuannya ditulis utuh tanpa syarat: penolakan yang masuk di antaranya hilang dan pesanan naik.
    from services import atomic_claim as _saga
    kunci = (await _saga.claim_terbaca("sales_orders", order, "so_approve", actor=actor["name"]))[_saga.LOCK]["token"]
    try:
        pa = list(order.get("pending_approvals") or [])
        ikut: Dict[str, Any] = {}
        for p in pa:
            if p.get("type") in ("nilai", "pembayaran_sampel") and p.get("status") == "pending":
                p.update({"status": "approved", "decided_by": actor["name"],
                          "decided_by_id": actor["id"], "decided_at": now_iso()})
                if p["type"] == "pembayaran_sampel":
                    ikut = so_approvals.isian_bayar_sampel(order, p)
        res = await db.sales_orders.update_one({"id": order_id, f"{_saga.LOCK}.token": kunci},
                                               {"$set": {"pending_approvals": pa, "updated_at": now_iso(), **ikut}})
        if not res.matched_count:
            await _saga.tolak_kalah("sales_orders", order_id)
        result = await advance_so_if_all_approved(order_id, actor["name"])
        if result is None:
            # T-11 (audit 2026-09) — SO mungkin SUDAH naik ke approved lewat jalur otomatis
            # (so_approvals.py saat approval kredit/harga terakhir diputuskan). Pesanan sudah
            # disetujui → hasil tercapai → idempoten 200, bukan 409 INVALID_TRANSITION.
            kini = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
            if kini and kini.get("status") == "approved":   # already_approved → idempoten (T-11)
                return kini, True
            result = await _transition(order_id, ["reserved", "waiting_approval"], "approved",
                                       actor["name"], "order_approved", {"approved_by": actor["name"]})
            await set_order_rolls_status(order_id, "committed")
            from services import pay_hold_service as _phs
            if await _phs.start(result, actor):   # LB-T2 — tahan sebelum gudang + kode bayar sejak disetujui (B1)
                result = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0})) or result
        return result, False
    finally:
        await _saga.release("sales_orders", order_id, kunci)


@router.post("/sales-orders/{order_id}/confirm")
async def confirm_order(order_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "order", "confirm")
    _pre = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    if _pre:
        await owner_scope.pagari(_pre, "sales_orders", await entity_ctx(request), ubah=True)  # IDOR
    from services.so_lifecycle_service import confirm_core
    return await confirm_core(order_id, actor)




@router.post("/sales-orders/{order_id}/mark-delivered")
async def mark_delivered(order_id: str, request: Request) -> Dict[str, Any]:
    """Sub-fase 1.8 — tandai order TERKIRIM/DITERIMA (shipped → done).
    Roll in_transit_sales → 'delivered' (keluar dari owned_qty).

    FASE E-8 (E8.6 · keputusan pemilik E8.10b#3) — dipagari izin TERSENDIRI
    `order.deliver`, bukan `order.update`. Yang boleh: **gudang** (yang benar-benar
    menyerahkan barang) dan **Admin Sales** (yang menerima konfirmasi pelanggan) —
    plus manajer/admin. DICABUT dari `sales`: orang yang mengejar target tidak boleh
    menyatakan sendiri barangnya sudah diterima pelanggan.
    """
    actor = await require_permission(request, "order", "deliver")
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    if not order:
        raise HTTPException(status_code=404, detail="Order tidak ditemukan")
    from entity_scope import pastikan_akses   # S#074 IDOR; G3-A — petugas gudang: PT mana pun yang barangnya dari gudangnya
    await pastikan_akses(order, "sales_orders", await entity_ctx(request))
    if order["status"] != "shipped":
        raise HTTPException(status_code=409,
                            detail=f"Hanya order 'shipped' yang bisa ditandai diterima (saat ini '{order['status']}').")
    # FIX-3b (STM-OUT-6) — CAS SO dulu, baru roll dipindah (dulu roll `delivered` walau transisi kalah).
    result = await _transition(order_id, ["shipped"], "done", actor["name"], "order_delivered",
                               {"delivered_at": now_iso()})
    delivered = await deliver_order_rolls(order_id)
    await audit(actor["name"], "order_delivered", "sales_order", order_id, {"rolls_delivered": delivered})
    try:
        from services import special_order_phase2 as _p2
        await _p2.on_delivered(order_id)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[mark_delivered] efek samping gagal diabaikan: %s", exc)  # KN-C10
    return strip_cost_fields(result, actor.get("role"))


@router.post("/sales-orders/{order_id}/items/{product_id}/reallocate")
async def reallocate_line_rolls(order_id: str, product_id: str, payload: SoReallocateIn,
                                request: Request) -> Dict[str, Any]:
    """ALOKASI MANUAL — Admin Sales MENGGANTI roll pilihan sistem untuk 1 baris pesanan.
    Izin `inventory.pegging` (keputusan pemenuhan — sales lapangan tidak punya).
    Hanya sebelum pesanan dikonfirmasi/dipicking. Roll pengganti wajib milik entitas
    pesanan; kebutuhan lintas-PT tetap lewat Keputusan Pemenuhan (dokumen antar-PT)."""
    actor = await require_permission(request, "inventory", "pegging")
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    if not order:
        raise HTTPException(status_code=404, detail="Order tidak ditemukan")
    await owner_scope.pagari(order, "sales_orders", await entity_ctx(request), ubah=True)
    # FIX-3b (STM-OUT-4) — `draft` (reservasi sudah dilepas) TIDAK boleh memegang roll lewat Ganti Roll: pesanan draf
    # yang lalu dibatalkan/ditinggal mengunci stok tanpa terlihat sebagai alokasi.
    if order["status"] not in ["reserved", "waiting_approval", "approved", "waiting_stock"]:
        raise HTTPException(status_code=409, detail=(
            "Roll hanya bisa diganti sebelum pesanan dikonfirmasi/dipicking."
            + (" Pesanan draf tidak memegang roll — ajukan ulang pesanan dulu." if order["status"] == "draft" else "")))
    item = next((i for i in order.get("items", []) if i.get("product_id") == product_id), None)
    if not item:
        raise HTTPException(status_code=404, detail="Baris produk tidak ada di pesanan ini.")
    if not payload.roll_lines:
        raise HTTPException(status_code=400, detail="Pilih minimal satu roll.")

    # FIX-3b (STM-OUT-3) — roll yang dipegang = `reserved` ATAU `committed` (SO `approved` sudah meng-commit roll);
    # dulu hanya `reserved` terlihat → roll committed tetap terkunci di luar alokasi (yatim) + reservasi ganda.
    held_status = "committed" if order["status"] == "approved" else "reserved"
    current = await db.inventory_rolls.find(
        {"reserved_ref.id": order_id, "product_id": product_id, "status": {"$in": ["reserved", "committed"]}},
        {"_id": 0}).to_list(1000)
    cur_by_id = {r["id"]: r for r in current}
    # WM-02 — reservasi panjang (belum dipotong) milik baris ini ikut dihitung sebagai "roll lama".
    from services.roll_service import pending_cuts, _recompute_reserved_stage
    pend = [p for p in await pending_cuts(order_id) if p["product_id"] == product_id]
    pend_by_roll: Dict[str, List[Dict[str, Any]]] = {}
    for p_ in pend:
        pend_by_roll.setdefault(p_["roll_id"], []).append(p_)
    keep_ids, new_lines, keep_pend = set(), [], set()
    for ln in payload.roll_lines:
        if ln.roll_id in cur_by_id:
            keep_ids.add(ln.roll_id)   # roll lama dipertahankan apa adanya (panjang reserve tetap)
            continue
        if ln.roll_id in pend_by_roll:
            keep_pend.add(ln.roll_id)  # reservasi potong lama dipertahankan
            continue
        roll = await db.inventory_rolls.find_one({"id": ln.roll_id}, {"_id": 0})
        if not roll:
            raise HTTPException(status_code=404, detail=f"Roll {ln.roll_id} tidak ditemukan.")
        if roll.get("owner_entity_id") != order.get("entity_id"):
            raise HTTPException(status_code=400,
                                detail=f"Roll {roll.get('roll_no', ln.roll_id)} milik entitas lain — "
                                       "ambil lewat Keputusan Pemenuhan (antar-PT), bukan Ganti Roll.")
        new_lines.append({"roll_id": ln.roll_id, "take_qty": round(float(ln.take_qty or 0), 2)})
    # P04 IMP-05/IMP-11 — revalidasi grade vs aturan pelanggan & BS terpisah sebelum reservasi.
    from services import sales_p04_service as _p04
    try:
        await _p04.assert_rolls_allowed(order, product_id, [ln["roll_id"] for ln in new_lines])
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    from services import bs_penjualan as _bsp   # BSK — karung utuh; baris kiloan: Σ berat = jumlah baris (422)
    await _bsp.periksa_ganti_roll(item, new_lines, [cur_by_id[i] for i in keep_ids])
    lot_ctx = await ap.dari_pesanan(order)   # G1-D — lot roll yang dipertahankan = acuan; lot lain butuh persetujuan toko
    lot_tetap = await ap.kelompok_roll(lot_ctx, [*keep_ids, *keep_pend])
    await ap.periksa_roll(lot_ctx, product_id, [ln["roll_id"] for ln in new_lines], acuan=lot_tetap)

    # T-01 Opsi B (INV-ATOMIC-01) — klaim SO sebelum roll baru direservasi/roll lama dilepas;
    # dua "Ganti Roll" bersamaan pada baris yang sama tidak saling menimpa. Kunci dicabut finish_set.
    from services import atomic_claim as _saga, so_override_service as _mesin
    klaim = await _saga.claim_terbaca("sales_orders", order, "so_line_reallocate",   # G1-D — hitungan dari isi lama ditolak
                              precondition={"status": order["status"]}, actor=actor["name"],
                              niat={"pegang": await _mesin.pegangan(order_id, product_id)})   # G6-B — mati di tengah → dikembalikan
    # Urutan aman: reserve roll BARU dulu (atomik, rollback internal saat gagal),
    # baru lepas roll lama — gagal di tengah tidak meninggalkan baris tanpa reservasi.
    try:
        newly = await ap.cadangkan_roll(lot_ctx, product_id, new_lines, acuan=lot_tetap)
    except HTTPException:
        await _saga.release("sales_orders", order_id)   # belum ada tulisan turunan → aman dilepas
        raise
    if newly and held_status == "committed":
        # FIX-3b (STM-OUT-3) — SO sudah disetujui: roll pengganti langsung `committed` seperti roll lama.
        from services import roll_state as _rs   # FIX-10 (SSOT-1) — satu penulis status roll
        for r in newly:
            if not r.get("pending_cut"):
                await _rs.transition(r["id"], "committed", from_="reserved", actor=actor["name"], action="reallocate",
                                     reason="Ganti Roll — SO sudah disetujui", ref={"type": "sales_order", "id": order_id},
                                     extra_filter={"reserved_ref.id": order_id}, rebuild=False)   # saldo di bawah
                r["status"] = "committed"
            else:
                await db.inventory_rolls.update_one(
                    {"id": r["id"]}, {"$set": {"length_reservations.$[x].status": "committed", "updated_at": now_iso()}},
                    array_filters=[{"x.id": r.get("reservation_id")}])
    dropped = [r for r in current if r["id"] not in keep_ids]
    segments = set()
    from services import roll_state as _rs   # FIX-10 (SSOT-1)
    for r in dropped:
        res_d = await _rs.transition(r["id"], "available", from_=r["status"], actor=actor["name"], action="reallocate",
                                     reason="Ganti Roll — roll lama dilepas", ref={"type": "sales_order", "id": order_id},
                                     extra_filter={"reserved_ref.id": order_id}, extra_set={"reserved_ref": None},
                                     rebuild=False)   # saldo segmen di bawah
        if res_d:   # FIX-3b (B3a SCH-6) — pelepasan Ganti Roll kini bermutasi
            await db.inventory_movements.insert_one({
                "id": new_id("mov"), "product_id": product_id, "warehouse_id": r["warehouse_id"],
                "owner_entity_id": r["owner_entity_id"], "movement_type": "release_reservation",
                "quantity": round(float(r.get("length_remaining", 0) or 0), 2), "unit": r.get("unit", "meter"),
                "lot": r.get("lot", ""), "roll_id": r["id"], "qty_rolls": 1, "source_document": order_id,
                "timestamp": now_iso(), "note": f"Ganti Roll oleh {actor['name']}"})
        segments.add((r["warehouse_id"], r["owner_entity_id"]))
    warehouses = {w["id"]: w for w in await db.warehouses.find({}, {"_id": 0}).to_list(100)}
    for roll_id, lst in pend_by_roll.items():
        if roll_id in keep_pend:
            continue
        ids = [p_["reservation_id"] for p_ in lst]
        await db.inventory_rolls.update_one(
            {"id": roll_id},
            [{"$set": {"length_reservations": {"$filter": {"input": "$length_reservations", "as": "r",
                                                           "cond": {"$not": [{"$in": ["$$r.id", ids]}]}}}}},
             _recompute_reserved_stage()])
        segments.add((lst[0]["warehouse_id"], lst[0]["owner_entity_id"]))
    kept_pending = [{"id": p_["roll_id"], "roll_no": p_["roll_no"], "warehouse_id": p_["warehouse_id"],
                     "owner_entity_id": p_["owner_entity_id"], "length_remaining": p_["qty"], "lot": p_["lot"],
                     "pending_cut": True, "reservation_id": p_["reservation_id"]}   # F-05 — tautan potong
                    for rid_ in keep_pend for p_ in pend_by_roll[rid_]]
    final_rolls = [cur_by_id[i] for i in keep_ids] + kept_pending + newly
    for r in final_rolls:
        segments.add((r["warehouse_id"], r["owner_entity_id"]))
    for wid, oid in segments:
        await rebuild_balance(product_id, wid, oid)
    if newly:
        await record_reservation_movements(product_id, newly, order_id, warehouses)

    reserved_qty = round(sum(float(r.get("length_remaining", 0) or 0) for r in final_rolls), 2)
    base_qty = round(float(item.get("base_quantity") or item.get("quantity") or 0), 2)
    backorder_qty = round(base_qty - reserved_qty, 2)
    if backorder_qty < 0.01:
        backorder_qty = 0.0
    item["reserved_qty"] = reserved_qty
    item["backorder_qty"] = backorder_qty
    if item.get("qty_rolls") is not None:
        item["qty_rolls"] = len(final_rolls)
    if item.get("roll_lines"):   # L02 LN-021-T03 — detail SO mengikuti versi alokasi terbaru
        item["roll_lines"] = [{"roll_id": r["id"], "take_qty": round(float(r.get("length_remaining", 0) or 0), 2)}
                              for r in final_rolls]

    allocations = [a for a in order.get("allocations", []) if a.get("product_id") != product_id]
    new_allocs = allocations_from_reserved_rolls(product_id, final_rolls, warehouses, status="allocated")
    for a in new_allocs:
        a["allocation_explanation"] = (f"Dialokasikan MANUAL oleh {actor['name']} "
                                       f"({len(final_rolls)} roll) — menggantikan pilihan sistem.")
    allocations.extend(new_allocs)
    backorders = [b for b in order.get("backorders", []) if b.get("product_id") != product_id]
    if backorder_qty > 0.01:
        backorders.append(ap.baris_kekurangan(item, order.get("entity_id"), ap.kota_kirim(order), reserved_qty,
                                              backorder_qty, await ap.penanda_segar(lot_ctx, order, product_id, backorder_qty)))
    update = {
        "items": order["items"], "allocations": allocations, "backorders": backorders,
        "has_backorder": any(float(b.get("backorder_qty", 0) or 0) > 0.01 for b in backorders),
        "is_split_warehouse": len({a["warehouse_id"] for a in allocations}) > 1,
        "has_mixed_lot": any(a.get("lot_mode") == "mixed" for a in allocations),
        "updated_at": now_iso(),
    }
    total_reserved = round(sum(float(i.get("reserved_qty", 0) or 0) for i in order["items"]), 2)
    if order["status"] in ("reserved", "waiting_stock"):
        update["status"] = "reserved" if total_reserved > 0.01 else "waiting_stock"
    update.update(stage_fields({**order, **update}))
    saved = await ap.simpan_pesanan({"id": order_id, **_saga.milik(klaim)}, _saga.finish_set(update), hanya_dari=klaim["status"])
    await audit(actor["name"], "so_line_reallocated", "sales_order", order_id,
                {"product_id": product_id, "kept": len(keep_ids), "new": len(newly),
                 "released": len(dropped), "reserved_qty": reserved_qty,
                 "backorder_qty": backorder_qty})
    return strip_cost_fields(_norm_backorder(saved), actor.get("role"))


@router.post("/sales-orders/{order_id}/items/{product_id}/release-rolls")
async def release_line_rolls(order_id: str, product_id: str, payload: SoReleaseRollsIn,
                             request: Request) -> Dict[str, Any]:
    """AS-03 — Admin Sales MELEPAS SEBAGIAN roll ter-reserve pada satu baris SO pendingan.
    Status SO TETAP (tidak jadi draft); kekurangan tercatat sebagai backorder; jejak
    siapa/kapan/alasan disimpan di `reservation_releases`. Izin `inventory.pegging`."""
    actor = await require_permission(request, "inventory", "pegging")
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    if not order:
        raise HTTPException(status_code=404, detail="Order tidak ditemukan")
    await owner_scope.pagari(order, "sales_orders", await entity_ctx(request), ubah=True)
    if order["status"] not in ["reserved", "waiting_approval", "approved", "waiting_stock"]:
        raise HTTPException(status_code=409,
                            detail="Reservasi hanya bisa dilepas sebagian sebelum pesanan dikonfirmasi/dipicking.")
    item = next((i for i in order.get("items", []) if i.get("product_id") == product_id), None)
    if not item:
        raise HTTPException(status_code=404, detail="Baris produk tidak ada di pesanan ini.")
    current = await db.inventory_rolls.find(   # FIX-3b (STM-OUT-3) — roll `committed` (SO approved) ikut terlihat
        {"reserved_ref.id": order_id, "product_id": product_id, "status": {"$in": ["reserved", "committed"]}},
        {"_id": 0}).to_list(1000)
    cur_by_id = {r["id"]: r for r in current}
    wanted = [rid for rid in dict.fromkeys(payload.roll_ids) if rid]
    if not wanted:
        raise HTTPException(status_code=400, detail="Pilih minimal satu roll yang akan dilepas.")
    missing = [rid for rid in wanted if rid not in cur_by_id]
    if missing:
        raise HTTPException(status_code=400,
                            detail=f"{len(missing)} roll tidak sedang ter-reserve untuk baris ini.")
    dropped = [cur_by_id[rid] for rid in wanted]
    kept = [r for r in current if r["id"] not in set(wanted)]
    reason = payload.reason.strip()
    # T-01 Opsi B (INV-ATOMIC-01) — klaim SO sebelum roll dilepas + mutasi ditulis; tulisan akhir finish_set.
    from services import atomic_claim as _saga
    klaim = await _saga.claim_terbaca("sales_orders", order, "so_rolls_release_partial",
                              precondition={"status": order["status"]}, actor=actor["name"])
    segments = set()
    released_qty = 0.0
    from services import roll_state as _rs   # FIX-10 (SSOT-1)
    for r in dropped:
        await _rs.transition(r["id"], "available", from_=r["status"], actor=actor["name"], action="release_partial",
                             reason=f"lepas reservasi sebagian: {reason}", ref={"type": "sales_order", "id": order_id},
                             extra_filter={"reserved_ref.id": order_id}, extra_set={"reserved_ref": None},
                             rebuild=False)   # saldo segmen di bawah
        qty = round(float(r.get("length_remaining", 0) or 0), 2)
        released_qty = round(released_qty + qty, 2)
        segments.add((r["warehouse_id"], r["owner_entity_id"]))
        await db.inventory_movements.insert_one({
            "id": new_id("mov"), "product_id": product_id, "warehouse_id": r["warehouse_id"],
            "owner_entity_id": r["owner_entity_id"], "movement_type": "release_reservation",
            "quantity": qty, "unit": r.get("unit", "meter"), "lot": r.get("lot", ""),
            "roll_id": r["id"], "qty_rolls": 1, "source_document": order_id, "timestamp": now_iso(),
            "note": f"Lepas reservasi sebagian oleh {actor['name']}: {reason}",
        })
    for wid, oid in segments:
        await rebuild_balance(product_id, wid, oid)
    warehouses = {w["id"]: w for w in await db.warehouses.find({}, {"_id": 0}).to_list(100)}
    lot_ctx = await ap.dari_pesanan(order)
    reserved_qty = round(sum(float(r.get("length_remaining", 0) or 0) for r in kept), 2)
    base_qty = round(float(item.get("base_quantity") or item.get("quantity") or 0), 2)
    backorder_qty = round(base_qty - reserved_qty, 2)
    if backorder_qty < 0.01:
        backorder_qty = 0.0
    item["reserved_qty"] = reserved_qty
    item["backorder_qty"] = backorder_qty
    if item.get("qty_rolls") is not None:
        item["qty_rolls"] = len(kept)
    allocations = [a for a in order.get("allocations", []) if a.get("product_id") != product_id]
    if kept:
        new_allocs = allocations_from_reserved_rolls(product_id, kept, warehouses, status="allocated")
        for a in new_allocs:
            a["allocation_explanation"] = (f"{len(dropped)} roll dilepas sebagian oleh {actor['name']} "
                                           f"({released_qty:g}) — {len(kept)} roll dipertahankan.")
        allocations.extend(new_allocs)
    backorders = [b for b in order.get("backorders", []) if b.get("product_id") != product_id]
    if backorder_qty > 0.01:
        backorders.append(ap.baris_kekurangan(item, order.get("entity_id"), ap.kota_kirim(order), reserved_qty,
                                              backorder_qty, await ap.penanda_segar(lot_ctx, order, product_id, backorder_qty)))
    entry = {
        "id": new_id("rel"), "product_id": product_id, "sku": item.get("sku", ""),
        "product_name": item.get("product_name", ""),
        "roll_ids": wanted, "roll_nos": [r.get("roll_no", "") for r in dropped],
        "qty": released_qty, "unit": item.get("unit", ""),
        "by": actor["name"], "by_id": actor.get("id", ""), "at": now_iso(), "reason": reason,
    }
    update = {
        "items": order["items"], "allocations": allocations, "backorders": backorders,
        "has_backorder": any(float(b.get("backorder_qty", 0) or 0) > 0.01 for b in backorders),
        "is_split_warehouse": len({a["warehouse_id"] for a in allocations}) > 1,
        "has_mixed_lot": any(a.get("lot_mode") == "mixed" for a in allocations),
        "updated_at": now_iso(),
    }
    update.update(stage_fields({**order, **update}))
    saved = await ap.simpan_pesanan({"id": order_id, **_saga.milik(klaim)}, {**_saga.finish_set(update), "$push": {"reservation_releases": entry}},
                                    hanya_dari=klaim["status"])
    await audit(actor["name"], "so_rolls_released_partial", "sales_order", order_id,
                {"product_id": product_id, "released": len(dropped), "kept": len(kept),
                 "qty": released_qty, "reserved_qty": reserved_qty, "backorder_qty": backorder_qty},
                reason=reason)
    return strip_cost_fields(_norm_backorder(saved), actor.get("role"))


@router.post("/sales-orders/{order_id}/release-reservation")
async def release_reservation(order_id: str, request: Request) -> Dict[str, Any]:
    """Manually release reservation without cancelling order (set to draft)."""
    actor = await require_permission(request, "order", "update")
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    if not order:
        raise HTTPException(status_code=404, detail="Order tidak ditemukan")
    await owner_scope.pagari(order, "sales_orders", await entity_ctx(request), ubah=True)  # S#074 IDOR
    if order["status"] not in ["reserved", "waiting_approval", "approved", "waiting_stock"]:
        raise HTTPException(status_code=409, detail="Order tidak dalam status yang di-reserve")
    # T-01 Opsi B (INV-ATOMIC-01) — klaim SO sebelum roll dilepas; tulisan akhir mencabut kunci.
    from services import atomic_claim as _saga
    order = await _saga.claim("sales_orders", order_id, "release_reservation",
                              precondition={"status": order["status"]}, actor=actor["name"])
    # Release reservations di level ROLL (KN_15)
    await release_order_rolls(order_id)
    # Update order to draft status
    update_data = {
        "status": "draft",
        "allocations": [],
        "backorders": [],
        "has_backorder": False,
        "updated_at": now_iso()
    }
    # F4 — sinkronkan stage/sub_status untuk status baru (draft → Reserved/...).
    update_data.update(stage_fields({**order, **update_data}))
    order = await ap.simpan_pesanan({"id": order_id, **_saga.milik(order)}, _saga.finish_set(update_data), hanya_dari=order["status"])
    await audit(actor["name"], "reservation_released", "sales_order", order_id,
                {"status": "draft", "note": "Reservasi dilepas manual"})
    return strip_cost_fields(order, actor.get("role"))


class _PerpanjangIn(BaseModel):
    batas_lama: str = ""   # batas yang sedang dilihat penekan; berbeda dengan yang tersimpan = sudah diubah orang lain


@router.post("/sales-orders/{order_id}/extend-reservation")
async def extend_reservation(order_id: str, request: Request, payload: Optional[_PerpanjangIn] = None) -> Dict[str, Any]:
    """G5-C — perpanjang batas tahan barang (Keep) sebuah pesanan sebanyak `sales.reservation_days` dari sekarang."""
    from services import keep_pending as kp
    actor = await require_permission(request, "order", "update")
    order = await owner_scope.ambil_dokumen(request, "sales_orders", order_id, aktor=actor, ubah=True,
                                            tidak_ada="Pesanan tidak ditemukan")
    return await kp.perpanjang(order, actor, batas_lama=payload.batas_lama if payload else "",
                               lewat_umur=await has_permission(actor, "order", "verify"))


@router.post("/sales-orders/{order_id}/cancel")
async def cancel_order(order_id: str, request: Request, payload: Optional[SoCancelIn] = None) -> Any:
    """Batalkan pesanan — BTP-2: lewat `so_cancel_service.submit` (rancangan 2026-11-25 §5.4). Tanpa persetujuan atau
    disetujui sendiri → 200 hasil batal (bentuk lama); wajib disetujui orang lain → **202** + permintaan, supaya klien
    lama tidak membaca "sudah batal"."""
    actor = await require_permission(request, "order", "cancel")
    return await _submit_cancel_action(order_id, "cancel", request, actor, payload, "Alasan pembatalan")


@router.post("/sales-orders/{order_id}/close-remaining")
async def close_remaining_order(order_id: str, request: Request, payload: Optional[SoCancelIn] = None) -> Any:
    """BTP-4 — tutup sisa pesanan yang dikirim sebagian (rancangan 2026-11-25 §5.6): jumlah turun ke yang terkirim,
    nilai = yang dibukukan per Surat Jalan, kelebihan uang → titipan. Pintu & aturan persetujuan sama dengan batal
    (A1-1): langsung/disetujui sendiri → 200 hasil; wajib disetujui orang lain → **202** + permintaan."""
    actor = await require_permission(request, "order", "cancel")
    return await _submit_cancel_action(order_id, "close_remaining", request, actor, payload, "Alasan tutup sisa")


async def _submit_cancel_action(order_id: str, action: str, request: Request, actor: Dict[str, Any],
                                payload: Optional[SoCancelIn], label: str) -> Any:
    await _cancel_target(order_id, request, actor)   # sales hanya membatalkan/menutup sisa SO miliknya
    from input_rules import require_reason   # FIX-3b — K-14 dihitung HURUF (validator bersama)
    reason = require_reason((payload.reason if payload else "") or "", label=label)
    code, body = await so_cancel_service.submit(order_id, action, actor, reason)
    body = strip_cost_fields(body, actor.get("role"))
    if code == 202:
        return JSONResponse(status_code=202, content=jsonable_encoder(body))
    return body


async def _cancel_target(order_id: str, request: Request, actor: Dict[str, Any]) -> Dict[str, Any]:
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    if not order:
        raise HTTPException(status_code=404, detail="Order tidak ditemukan")
    assert_entity_access(order, "sales_orders", await entity_ctx(request))  # S#074 IDOR
    sales_ownership.assert_may_open(order, actor)
    return order


class _CancelDecisionIn(BaseModel):
    decision: str = ""   # approve | reject
    note: str = ""       # wajib (K-14) saat menolak


@router.get("/sales-orders/cancel-requests")
async def list_cancel_requests(request: Request, status: str = "pending",
                               entity_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """BTP-2 — antrean permintaan batal/tutup sisa untuk penyetuju (Ruling R1), tercakup PT aktor."""
    actor = await require_permission(request, "order", "approve_cancel")
    q = resolve_list_scope("sales_orders", {}, await entity_ctx(request), entity_id)
    return await so_cancel_service.list_requests(sales_ownership.apply_scope(q, actor), status)


@router.get("/sales-orders/{order_id}/cancel-check")
async def cancel_check(order_id: str, request: Request, action: str = "cancel") -> Dict[str, Any]:
    """BTP-2 — untuk dialog Batalkan/Tutup sisa: perlu persetujuan? alasannya? pengaju boleh menyetujui sendiri?"""
    actor = await require_permission(request, "order", "cancel")
    order = await _cancel_target(order_id, request, actor)
    return await so_cancel_service.check(order, action, actor)


@router.post("/sales-orders/{order_id}/cancel-request/decision")
async def decide_cancel_request(order_id: str, body: _CancelDecisionIn, request: Request) -> Dict[str, Any]:
    """BTP-2 — setujui/tolak permintaan batal/tutup sisa. Pemeriksa server izin `order.approve_cancel`; aturan memutus
    lengkap (rentang nominal, bukan sales pesanan, bukan pengaju) di `so_cancel_service.can_decide`."""
    actor = await require_permission(request, "order", "approve_cancel")
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "id": 1, "entity_id": 1, "number": 1,
                                                              "created_by": 1, "sales_id": 1, "sales_team": 1})
    if not order:
        raise HTTPException(status_code=404, detail="Order tidak ditemukan")
    # Memutus = menulis atas nama PT pesanan: dokumen wajib milik PT AKTIF (mode gabungan → pagar penugasan).
    assert_active_entity_access(order, "sales_orders", await entity_ctx(request))
    sales_ownership.assert_may_open(order, actor)   # cakupan data peran (sama dengan daftar antrean)
    out = await so_cancel_service.decide(order_id, actor, body.decision, body.note)
    return strip_cost_fields(out, actor.get("role"))


@router.post("/sales-orders/{order_id}/cancel-request/withdraw")
async def withdraw_cancel_request(order_id: str, request: Request) -> Dict[str, Any]:
    """BTP-2 — tarik permintaan yang menunggu (pengaju atau pemegang `order.cancel` atas pesanan itu)."""
    actor = await require_permission(request, "order", "cancel")
    await _cancel_target(order_id, request, actor)
    return await so_cancel_service.withdraw(order_id, actor)


# ─── F-10 (keputusan owner Q-02, 2026-10-21) — gerbang bayar-sebelum-kirim termin CBD/DP ─────────────────────────
class _GateReason(BaseModel):
    reason: str = ""


async def _gate_order(order_id: str, request: Request, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Pesanan ada + PT penugasan + pemilik (G1-E). Pagar pemilik hanya untuk pemegang `order.view`: sopir/gudang yang masuk
    lewat izin pengiriman tetap melihat seluas badan usahanya (keputusan pemilik 2 Sep, `routers/logistics.py`)."""
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan")
    assert_entity_access(order, "sales_orders", await entity_ctx(request))
    if await has_permission(actor, "order", "view"):
        await owner_scope.pagari_dokumen(actor, "sales_orders", order)
    return order


@router.get("/sales-orders/{order_id}/dispatch-payment-gate")
async def dispatch_payment_gate_status(order_id: str, request: Request) -> Dict[str, Any]:
    """Status gerbang termin (CBD/DP) untuk detail SO & Barang Keluar: wajib dibayar, sudah dibayar, pengecualian."""
    from dependencies import require_any_permission
    actor = await require_any_permission(request, [("order", "view"), ("wms", "view")])
    from services import dispatch_payment_gate as gate
    return await gate.evaluate(await _gate_order(order_id, request, actor))


@router.post("/sales-orders/{order_id}/dispatch-payment-release")
async def dispatch_payment_release(order_id: str, body: _GateReason, request: Request) -> Dict[str, Any]:
    """Pengecualian berizin: kirim walau termin belum terbayar (alasan wajib, teraudit)."""
    actor = await require_permission(request, "order", "release_unpaid")
    from services import dispatch_payment_gate as gate
    return await gate.release(await _gate_order(order_id, request, actor), body.reason, actor)


@router.post("/sales-orders/{order_id}/dispatch-payment-release/revoke")
async def dispatch_payment_release_revoke(order_id: str, body: _GateReason, request: Request) -> Dict[str, Any]:
    """Cabut pengecualian kirim (alasan wajib, teraudit)."""
    actor = await require_permission(request, "order", "release_unpaid")
    from services import dispatch_payment_gate as gate
    return await gate.revoke(await _gate_order(order_id, request, actor), body.reason, actor)


@router.get("/sales-orders/{order_id}/pod-progress")
async def pod_progress(order_id: str, request: Request) -> Dict[str, Any]:
    """F-06 — berapa Surat Jalan SO ini yang sudah ber-POD (SO tertutup otomatis saat semuanya ber-POD)."""
    from dependencies import require_any_permission
    actor = await require_any_permission(request, [("order", "view"), ("logistics", "view")])
    await _gate_order(order_id, request, actor)
    from services import so_delivery_service as sod
    return await sod.pod_progress(order_id)
