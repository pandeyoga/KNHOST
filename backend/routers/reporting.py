"""Reporting router: Manager Dashboard KPIs.

F0-E — Multi-Entity: semua laporan ter-scope per entitas.
- `sales_orders` di-scope via `entity_id` (resolve_list_scope).
- `inventory_balances`/`inventory_movements` di-scope via `owner_entity_id`.
- `warehouses` SHARED (kapasitas fisik), tetapi stok per-entitas (balances ter-scope).
Param `entity_id`:
  - tidak diisi  → entitas AKTIF (header X-Entity-Id), atau semua-allowed bila view_all.
  - "all"        → semua entitas yang diizinkan (oversight admin/manager).
  - "<id>"       → entitas spesifik (harus ∈ allowed, else 403).
"""
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Request, Query
from db import db
from dependencies import require_permission
from entity_scope import entity_ctx, resolve_list_scope, resolve_scope_ids
from services import sales_ownership   # FASE E-8 (E8.4/US11) — "Pesanan Saya"
from pagination import get_page_params, is_paged, paginate_list
from services import line_scope        # K-06 — corong pesanan memakai pagar lini yang sama dengan daftar
from services.book_date import tanggal_buku
from services import definisi_penjualan as penjualan   # G5-A — satu definisi angka penjualan
from services.customer_activity import aktivitas_toko
logger = logging.getLogger(__name__)


router = APIRouter(prefix="/api")


async def _satuan_produk(pids: List[str]) -> Dict[str, str]:
    """Satuan dasar tiap produk (aturan yang sama dengan kartu angka dasbor) → {produk: "yard" / "kg" / keterangan kosong}."""
    from routers.dashboard import _units_for_products
    unit_of, tanpa = await _units_for_products(pids)
    return {**tanpa, **{p: u for p, u in unit_of.items() if u}}


@router.get("/reports/stock-aging")
async def stock_aging(request: Request, days_threshold: int = 30,
                      entity_id: Optional[str] = Query(None)) -> Any:
    """Products with no inventory movement in last N days (per entitas pemilik stok).
    G5-D — semua saldo diperiksa (dulu 1.000 saldo pertama). `page`/`page_size`/`q` = satu halaman (`items`, `total`)."""
    actor = await require_permission(request, "reports", "view")   # PR-T5 — dulu `product.view`; pemanggilnya layar Ringkasan
    ctx = await entity_ctx(request)
    bal_scope = resolve_list_scope("inventory_balances", {"on_hand_qty": {"$gt": 0}}, ctx, entity_id)
    balances = await db.inventory_balances.find(bal_scope, {
        "_id": 0, "product_id": 1, "warehouse_id": 1, "on_hand_qty": 1, "available_qty": 1, "reserved_qty": 1}).to_list(None)
    warehouses = {w["id"]: w for w in await db.warehouses.find({}, {"_id": 0, "id": 1, "name": 1, "city": 1}).to_list(None)}
    pids = list({b["product_id"] for b in balances})
    products = {p["id"]: p for p in await db.products.find(
        {"id": {"$in": pids}}, {"_id": 0, "id": 1, "name": 1, "sku": 1, "category": 1, "price": 1}).to_list(None)}
    # T-04: mutasi terakhir per (produk, gudang) dalam SATU agregasi, bukan find_one per saldo.
    mv_scope = resolve_list_scope("inventory_movements", {"product_id": {"$in": pids}}, ctx, entity_id)
    last_by_key = {
        (r["_id"]["p"], r["_id"]["w"]): r["last"]
        async for r in db.inventory_movements.aggregate([
            {"$match": mv_scope},
            {"$group": {"_id": {"p": "$product_id", "w": "$warehouse_id"}, "last": {"$max": "$timestamp"}}},
        ])
    }
    result = []
    for balance in balances:
        product = products.get(balance["product_id"], {})
        warehouse = warehouses.get(balance["warehouse_id"], {})
        last_movement_date = last_by_key.get((balance["product_id"], balance["warehouse_id"]))
        days_since = None
        if last_movement_date:
            try:
                last_dt = datetime.fromisoformat(last_movement_date.replace("Z", "+00:00"))
                days_since = (datetime.now(timezone.utc) - last_dt).days
            except Exception as exc:
                logger.warning("[stock_aging] efek samping gagal diabaikan: %s", exc)  # KN-C10
        is_aging = days_since is None or days_since >= days_threshold
        if is_aging:
            # UAT 24 Okt (audit UI tahap 2) — dulu "Unknown" (Inggris) untuk saldo yang produk/gudangnya tidak ada di master
            # (sisa data uji). Label Indonesia + penanda supaya layar bisa membedakannya dari produk sungguhan.
            result.append({
                "product_id": balance["product_id"],
                "product_name": product.get("name") or "Produk tidak terdaftar",
                "product_missing": not product,
                "sku": product.get("sku", ""),
                "category": product.get("category", ""),
                "warehouse_id": balance["warehouse_id"],
                "warehouse_name": warehouse.get("name") or "Gudang tidak terdaftar",
                "warehouse_city": warehouse.get("city", ""),
                "unit": "",
                "on_hand_qty": balance.get("on_hand_qty", 0),
                "available_qty": balance.get("available_qty", 0),
                "reserved_qty": balance.get("reserved_qty", 0),
                "last_movement_date": last_movement_date,
                "days_since_movement": days_since,
                "estimated_value": float(product.get("price") or 0) * float(balance.get("on_hand_qty") or 0),
            })
    result.sort(key=lambda x: 9999 if x["days_since_movement"] is None else x["days_since_movement"], reverse=True)
    jawab: Any = result
    hal = result
    if is_paged(request):
        page, page_size, q, _ = get_page_params(request)
        if q.strip():   # barangnya dicari dengan aturan katalog (kode dan nama seperti yang terlihat), atau nama gudangnya
            from services.katalog_service import lewat_cari
            cocok = {p["id"] async for p in db.products.find(await lewat_cari({"id": {"$in": pids}}, q.strip(), actor), {"_id": 0, "id": 1})}
            result = [r for r in result if r["product_id"] in cocok or q.strip().lower() in r["warehouse_name"].lower()]
        jawab = paginate_list(result, page, page_size)
        hal = jawab["items"]
    satuan = await _satuan_produk(list({r["product_id"] for r in hal}))   # G7-L7 — stok fisik ditulis bersama satuannya
    for r in hal:
        r["unit"] = satuan.get(r["product_id"], "")
    return jawab


@router.get("/reports/reservation-funnel")
async def reservation_funnel(request: Request,
                             entity_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    """Orders grouped by status with conversion rates (per entitas).

    K-06 (keputusan pemilik 26 Okt 2026) — corong memakai POPULASI YANG SAMA dengan daftar Pesanan
    (`GET /sales-orders`): tanpa pesanan sample, cakupan badan usaha & kepemilikan sales yang sama, pagar lini
    peran. Dulu ikut menghitung pesanan sample (corong 405 vs daftar 373)."""
    actor = await require_permission(request, "order", "view")
    ctx = await entity_ctx(request)
    match = resolve_list_scope("sales_orders", {"order_type": {"$ne": "sample"}}, ctx, entity_id)
    match = sales_ownership.apply_scope(match, actor)
    match = line_scope.narrow(match, actor, "", field=line_scope.LINES_FIELD)
    sample_excluded = await db.sales_orders.count_documents(sales_ownership.apply_scope(
        resolve_list_scope("sales_orders", {"order_type": "sample"}, ctx, entity_id), actor))
    status_order = [
        "draft", "reserved", "waiting_approval", "approved", "confirmed",
        "partially_picked", "picked", "partially_shipped", "shipped", "done",
        "cancelled", "expired"
    ]
    pipeline = [
        {"$match": match},
        {"$group": {"_id": "$status", "count": {"$sum": 1}, "total_amount": {"$sum": "$total_amount"}}},
        {"$sort": {"_id": 1}}
    ]
    raw = await db.sales_orders.aggregate(pipeline).to_list(100)
    counts = {r["_id"]: {"count": r["count"], "total_amount": r.get("total_amount", 0)} for r in raw}
    total = sum(v["count"] for v in counts.values())
    active_total = sum(v["count"] for k, v in counts.items() if k not in ["cancelled", "expired"])
    funnel = []
    for status in status_order:
        if status in counts:
            funnel.append({
                "status": status,
                "count": counts[status]["count"],
                "percentage": round(counts[status]["count"] / total * 100, 1) if total > 0 else 0,
                "total_amount": round(counts[status].get("total_amount", 0), 0),
            })
    for status, data in counts.items():
        if status not in status_order:
            funnel.append({
                "status": status, "count": data["count"],
                "percentage": round(data["count"] / total * 100, 1) if total > 0 else 0,
                "total_amount": round(data.get("total_amount", 0), 0),
            })
    return {"funnel": funnel, "total_orders": total, "active_orders": active_total,
            "sample_excluded": sample_excluded,
            "scope_label": "Sama dengan daftar Pesanan: tanpa pesanan sample, cakupan badan usaha & sales Anda"}


@router.get("/reports/order-velocity")
async def order_velocity(request: Request, days: int = 30,
                         entity_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    """Orders per day for last N days + totals (per entitas).

    Fase 4 · R5 (keputusan pemilik #3, 26 Okt) — panel kecepatan di Pesanan › Dasbor kini boleh untuk SALES, dengan
    DATA MILIKNYA SAJA: pagar kepemilikan `sales_ownership` (sama dengan daftar, ringkasan, corong & pelanggan
    teratas) + pagar lini. Dulu endpoint ini tanpa pagar sales, sehingga panelnya hanya dibuka untuk peran Analitik.
    Admin/manajer tetap melihat seluruh cakupan PT."""
    actor = await require_permission(request, "order", "view")
    ctx = await entity_ctx(request)
    cutoff = _wib_start_utc(days - 1)
    scope = resolve_list_scope("sales_orders", {"created_at": {"$gte": cutoff}}, ctx, entity_id)
    scope = sales_ownership.apply_scope(scope, actor)
    scope = line_scope.narrow(scope, actor, "", field=line_scope.LINES_FIELD)
    owner_scoped = sales_ownership.is_owner_locked(actor)
    orders = await db.sales_orders.find(scope, {"_id": 0, "status": 1, "order_type": 1, "replacement_for_return": 1,
                                                "grand_total": 1, "total_amount": 1, "ppn_amount": 1,
                                                "created_at": 1}).to_list(None)
    # Build full day range
    all_days: Dict[str, Dict[str, Any]] = {}
    for i in range(days):
        day = _wib_day(_wib_start_utc(days - 1 - i))
        all_days[day] = {"date": day, "count": 0, "total_amount": 0.0, "cancelled": 0, "done": 0}
    for order in orders:
        day = _wib_day(order.get("created_at", ""))
        if day in all_days:
            all_days[day]["count"] += 1
            if penjualan.dihitung(order):   # G5-A — angka Pesanan (satu definisi)
                all_days[day]["total_amount"] += penjualan.nilai_pesanan(order)
            if order.get("status") == "cancelled":
                all_days[day]["cancelled"] += 1
            if order.get("status") == "done":
                all_days[day]["done"] += 1
    return {
        "velocity": list(all_days.values()),
        "total_orders": len(orders),
        "avg_per_day": round(len(orders) / days, 1) if days > 0 else 0,
        "total_revenue": round(sum(penjualan.nilai_pesanan(o) for o in orders if penjualan.dihitung(o)), 0),
        "period_days": days,
        # R5 — layar memberi label cakupan dari server (bukan menebak dari peran).
        "owner_scoped": owner_scoped,
        "scope_label": ("Pesanan milik Anda (pelanggan & tim Anda) · termasuk sample" if owner_scoped
                        else "Semua pesanan dalam cakupan PT · termasuk sample"),
    }


@router.get("/reports/top-customers")
async def top_customers(request: Request, limit: int = 10,
                        entity_id: Optional[str] = Query(None)) -> List[Dict[str, Any]]:
    """Top customers by revenue + order count (per entitas).

    FASE E-8 (E8.4 · US11) — ikut aturan kepemilikan: sales lapangan melihat pelanggan
    teratas **dari pesanannya sendiri**. Sebelumnya laporan ini membocorkan pelanggan
    & nilai belanja milik rekan satu PT, padahal daftar pesanannya sudah dibatasi —
    laporan adalah pintu belakang yang paling mudah terlupakan.
    """
    actor = await require_permission(request, "reports", "view")   # PR-T5 — dulu `order.view`
    ctx = await entity_ctx(request)
    # PLG-T7 — SATU definisi belanja (`customer_activity.saring_belanja`): tanpa draf/batal/kedaluwarsa/ditolak, sampel,
    # pengganti retur, dan toko walk-in bersama. Tanggal terakhir = belanja terakhir toko (WIB), sama dengan kartu pelanggan.
    match = resolve_list_scope("sales_orders", {}, ctx, entity_id)   # temuan lama #11
    match = sales_ownership.apply_scope(match, actor)
    walk_in = [c["id"] async for c in db.customers.find({"shared_walk_in": True}, {"_id": 0, "id": 1})]
    # PLG-AKHIR (M1) — pesanan tanpa pelanggan bukan belanja toko (dulu `akt[None]` → KeyError 500 bila masuk 10 besar)
    match = {"$and": [match, {"customer_id": {"$nin": [*walk_in, None, ""]}}]}
    result = await penjualan.nilai_per_pelanggan(match, limit=limit)   # G5-A — angka Pesanan (satu definisi)
    ids = [r["customer_id"] for r in result]
    hidup = {c["id"]: c.get("name") for c in await db.customers.find(
        {"id": {"$in": ids}}, {"_id": 0, "id": 1, "name": 1}).to_list(len(ids) + 1)}   # nama toko kini, bukan potret SO
    akt = await aktivitas_toko(ids)
    return [
        {
            "customer_id": r["customer_id"],
            "customer_name": hidup.get(r["customer_id"]) or r["customer_name"],
            "order_count": r["jumlah"],
            "total_revenue": round(r["nilai"], 0),
            "last_order_date": (akt.get(r["customer_id"]) or {}).get("last_order_at") or (
                tanggal_buku(r["terakhir"]) if r.get("terakhir") else None),
        }
        for r in result
    ]


@router.get("/reports/warehouse-utilization")
async def warehouse_utilization(request: Request,
                                entity_id: Optional[str] = Query(None)) -> List[Dict[str, Any]]:
    """Isi gudang: stok fisik per satuan (PT dalam cakupan) dan rak terisi dibanding jumlah rak (rak dipakai bersama
    semua PT). G3-A — `utilization_pct` = rak terisi ÷ jumlah rak; dulu jumlah kain ÷ `capacity` rak (beda satuan)."""
    await require_permission(request, "reports", "view")   # PR-T5 — dulu `warehouse.view`
    ctx = await entity_ctx(request)
    warehouses = await db.warehouses.find({}, {"_id": 0}).to_list(100)
    from services.location_service import isi_rak
    rak = await isi_rak(warehouses)
    result = []
    satuan: Dict[str, str] = {}
    for warehouse in warehouses:
        total_capacity = 0.0
        for zone in warehouse.get("zones", []):
            for rack in zone.get("racks", []):
                # G3 D4-WMS-03 — struktur baru menyimpan bin di rack.levels[].bins (legacy: rack.bins)
                bins = list(rack.get("bins") or []) + [b for lv in rack.get("levels") or [] for b in lv.get("bins") or []]
                for bin_ in bins:
                    total_capacity += float(bin_.get("capacity", 0) or 0)
        bal_scope = resolve_list_scope(
            "inventory_balances", {"warehouse_id": warehouse["id"]}, ctx, entity_id)
        balances = await db.inventory_balances.find(bal_scope, {"_id": 0}).to_list(None)
        on_hand_total = sum(float(b.get("on_hand_qty", 0)) for b in balances)
        baru = {b["product_id"] for b in balances} - satuan.keys()
        satuan.update(await _satuan_produk(list(baru)) if baru else {})
        per_satuan: Dict[str, float] = {}   # G7-L7 — yard dan kg tidak ditulis sebagai satu angka
        for b in balances:
            u = satuan.get(b["product_id"], "")
            per_satuan[u] = round(per_satuan.get(u, 0.0) + float(b.get("on_hand_qty", 0)), 2)
        reserved_total = sum(float(b.get("reserved_qty", 0)) for b in balances)
        available_total = sum(float(b.get("available_qty", 0)) for b in balances)
        # Product count
        product_ids = list({b["product_id"] for b in balances if float(b.get("on_hand_qty", 0)) > 0})
        products = await db.products.find(
            {"id": {"$in": product_ids}}, {"_id": 0, "id": 1, "name": 1, "sku": 1}
        ).to_list(100)
        isi = rak[warehouse["id"]]
        utilization_pct = round(isi["rak_terisi"] / isi["rak_total"] * 100, 1) if isi["rak_total"] else 0
        result.append({
            "warehouse_id": warehouse["id"],
            "warehouse_name": warehouse["name"],
            "warehouse_city": warehouse.get("city", ""),
            "total_capacity": total_capacity,
            "on_hand_qty": on_hand_total,
            "on_hand_by_unit": {u: q for u, q in per_satuan.items() if q > 0.004},
            "reserved_qty": reserved_total,
            "available_qty": available_total,
            "utilization_pct": utilization_pct,
            **isi,
            "product_count": len(product_ids),
            "products": products[:5],
            "lat": warehouse.get("lat"),
            "lng": warehouse.get("lng"),
        })
    return sorted(result, key=lambda x: x["utilization_pct"], reverse=True)


# Temuan lama #11 — "hari ini" menurut WIB (dulu tanggal UTC: pesanan 00.00–07.00 WIB salah hari). Saringan status dan
# rumus nilainya: `services/definisi_penjualan.py` (G5-A — satu definisi angka Pesanan untuk semua layar).
def _wib_start_utc(days_ago: int = 0) -> str:
    from services.analytics_time import now_wib
    d = (now_wib() - timedelta(days=days_ago)).replace(hour=0, minute=0, second=0, microsecond=0)
    return d.astimezone(timezone.utc).isoformat()


def _wib_day(iso: str) -> str:
    from services.analytics_time import WIB
    try:
        return datetime.fromisoformat(iso).astimezone(WIB).strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return (iso or "")[:10]


@router.get("/reports/summary")
async def dashboard_summary(request: Request,
                            entity_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    """Executive summary for manager dashboard (per entitas). PR-T5 — izin `reports.view` (dulu `order.view`): modul
    Laporan kini benar-benar membuka/menutup layar Ringkasan. Cakupan kepemilikan sales tetap berlaku."""
    actor = await require_permission(request, "reports", "view")
    ctx = await entity_ctx(request)
    today = _wib_start_utc()
    month_ago = _wib_start_utc(29)
    # Tanya KN F0.4 — sales hanya melihat angka pesanan miliknya.
    so_base = sales_ownership.apply_scope(resolve_list_scope("sales_orders", {}, ctx, entity_id), actor)
    # Today's orders
    orders_today = await db.sales_orders.count_documents({**so_base, "created_at": {"$gte": today}})
    # This month's revenue
    monthly_revenue = (await penjualan.total_pesanan({"$and": [so_base, {"created_at": {"$gte": month_ago}}]}))["nilai"]
    # Pending approvals — K-06 (26 Okt 2026): populasi sama dengan daftar Pesanan (tanpa pesanan sample).
    pending_approvals = await db.sales_orders.count_documents(
        {**so_base, "status": "waiting_approval", "order_type": {"$ne": "sample"}})
    # K-04 (keputusan pemilik 26 Okt 2026) — "Stok rendah" = definisi TUNGGAL (`services/stock_availability.py`):
    # per PRODUK per badan usaha, 0 < Tersedia < 100 satuan dasar; Tersedia = papan stok (roll siap jual, gudang
    # terdaftar, sesudah cadangan makloon). Dulu menghitung BARIS saldo per gudang (angka beda dengan layar lain).
    from services.stock_availability import low_stock_summary
    low = await low_stock_summary(resolve_scope_ids(ctx, entity_id), limit=0)
    low_stock = low["count"]
    # Cycle count pending (operasional gudang — global; tidak entity-scoped di codebase ini)
    pending_cc = await db.cycle_count_sessions.count_documents({"status": "submitted"})
    return {
        "orders_today": orders_today,
        "monthly_revenue": round(monthly_revenue, 0),
        "revenue_label": "Pesanan 30 hari", "revenue_basis": penjualan.KETERANGAN[penjualan.PESANAN],
        "pending_approvals": pending_approvals,
        "low_stock_items": low_stock,
        "low_stock_label": low["label"],
        "pending_cycle_counts": pending_cc,
    }
