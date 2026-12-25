"""Fulfillment status engine (Sub-fase 1.8).

- recompute_so_status: turunkan status SO dari progres task outbound (otomatis).
  confirmed → partially_picked → picked → partially_shipped → shipped (→ done manual).
- create_outbound_tasks_for_order: buat task outbound (idempotent) saat order confirmed.

Semua qty dalam BASE UNIT (konsisten Roll-as-SSOT & UOM-safe untuk Sub-fase 1.13).
"""
from typing import Any, Dict, List, Optional, Set
from db import db
from services import pintu_status
from core_utils import new_id, now_iso, safe_doc

EPS = 0.01
# Status SO yang TIDAK boleh di-override oleh recompute otomatis
TERMINAL_SO = {"done", "cancelled", "expired"}
# Status SO sebelum fase fulfillment (jangan di-recompute sampai confirmed)
PRE_FULFILL = {"draft", "reserved", "waiting_approval", "approved", "waiting_stock"}


def _task_picked(t: Dict[str, Any]) -> float:
    return min(float(t.get("picked_qty", 0) or 0), float(t.get("quantity", 0) or 0))


def open_backorder_qty(order: Dict[str, Any], product_id: str = "") -> float:
    """Trial 22 Okt (E4) — sisa backorder (satuan dasar) yang belum teralokasi; `product_id` kosong = semua produk."""
    return round(sum(float(b.get("backorder_qty", 0) or 0) for b in order.get("backorders") or []
                     if b.get("status") != "fulfilled" and (not product_id or b.get("product_id") == product_id)), 2)


async def recompute_so_status(order_id: str) -> str:
    """Hitung ulang status SO dari task outbound. Return status final (atau lama bila tak berubah).

    G7-T (SKM-01) — tulisannya bersyarat status yang dibaca dan tidak menyentuh pesanan yang sedang dibatalkan: dulu
    pindai-ambil di sela pembatalan menghidupkan lagi pesanan yang rollnya sudah dilepas."""
    for _ in range(5):
        hasil = await _recompute_so_status(order_id)
        if hasil is not None:
            return hasil
    return (await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "status": 1}) or {}).get("status") or ""


async def _recompute_so_status(order_id: str) -> Optional[str]:
    """Satu percobaan; None = pesanan berubah sejak dibaca (ulangi)."""
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    if not order:
        return ""
    cur = order.get("status")
    if cur in TERMINAL_SO or cur in PRE_FULFILL or (order.get("saga_lock") or {}).get("action") == "order_cancel":
        return cur  # jangan ganggu pre-confirm / terminal

    tasks = await db.wms_tasks.find(
        {"order_id": order_id, "flow_type": "outbound"}, {"_id": 0}
    ).to_list(500)
    # abaikan task dibatalkan
    tasks = [t for t in tasks if t.get("status") != "cancelled"]
    task_total = round(sum(float(t.get("quantity", 0) or 0) for t in tasks), 2)
    picked = round(sum(_task_picked(t) for t in tasks), 2)
    shipped = round(sum(float(t.get("shipped_qty", 0) or 0) for t in tasks), 2)
    # Trial 22 Okt (E4) — sisa backorder ikut dihitung: SO 1.000 (800 teralokasi + 200 backorder) yang 800-nya terkirim
    # = "Dikirim sebagian", bukan "Dikirim" 800/800 seolah selesai.
    backorder = open_backorder_qty(order)
    total = round(task_total + backorder, 2)

    if total <= 0:
        new_status = "confirmed"
    elif shipped + EPS >= total:
        new_status = "shipped"
    elif shipped > EPS:
        new_status = "partially_shipped"
    elif picked + EPS >= total:
        new_status = "picked"
    elif picked > EPS:
        new_status = "partially_picked"
    else:
        new_status = "confirmed"

    fulfillment = {"total_qty": total, "picked_qty": picked, "shipped_qty": shipped,
                   "backorder_qty": backorder, "remaining_qty": round(max(total - shipped, 0), 2)}
    set_doc = {"fulfillment": fulfillment, "updated_at": now_iso()}
    if new_status != cur:
        set_doc["status"] = new_status
    # F4 — sinkronkan stage + sub_status (turunan dari status fulfillment final).
    from services.so_status import stage_fields
    set_doc.update(stage_fields({**order, **set_doc}))
    res = await pintu_status.tulis("sales_orders", {"id": order_id, "status": cur, "saga_lock.action": {"$ne": "order_cancel"}},
                                   {"$set": set_doc})
    return new_status if res.matched_count else None


async def lahirkan_tugas(order_id: str, actor: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Tugas ambil pesanan ini, di bawah kuncinya: dua permintaan serentak tidak sama-sama lolos cek "belum ada tugas" (409)."""
    from services import atomic_claim as saga
    from services import niat
    kunci = await saga.claim("sales_orders", order_id, "outbound_tasks_from_order", actor=actor["name"], niat={"pelaku": niat.pelaku(actor)})
    return await niat.jalankan("sales_orders", kunci, _lahirkan_tugas)


async def lanjutkan_tugas(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> List[Dict[str, Any]]:
    from services import niat
    return await niat.teruskan("sales_orders", doc, "outbound_tasks_from_order", _lahirkan_tugas)


async def _lahirkan_tugas(order: Dict[str, Any], n: Dict[str, Any]) -> List[Dict[str, Any]]:
    """G7-T2 — `kosong` = belum ada satu pun saat dimulai: yang ada sesudah server mati berarti lahir dari permintaan ini, jadi yang
    belum lahir dilengkapi (dulu sisanya tidak pernah lahir)."""
    from services import atomic_claim as saga
    langkah = order[saga.LOCK].get("langkah") or {}
    if "kosong" not in langkah:
        ada = await db.wms_tasks.find_one({"order_id": order["id"], "flow_type": "outbound"}, {"_id": 1})
        await saga.catat("sales_orders", order, kosong=not ada)
    lahir = await create_outbound_tasks_for_order(order["id"], n["pelaku"]["name"], lengkapi=langkah.get("kosong", False))
    await recompute_so_status(order["id"])
    return lahir


async def create_outbound_tasks_for_order(order_id: str, actor_name: str,
                                          only_products: Optional[Set[str]] = None,
                                          only_alloc_ids: Optional[Set[str]] = None, lengkapi: bool = False) -> List[Dict[str, Any]]:
    """Buat task outbound dari allocations order (idempotent: skip bila sudah ada).

    `only_products` — hanya alokasi produk ini, walau order sudah punya tugas lain (OD multi-item: PO item
    berikutnya tiba setelah tugas item pertama lahir). Pemanggil wajib memastikan produk itu belum bertugas.

    `lengkapi` (G7-T2) — pembuatan tugas pesanan ini sempat terputus: hanya yang belum lahir.

    G4-A — pesanan yang dipecah: alokasinya dibagi per kiriman dulu, lalu tiap tugas ikut cara & tanggal kirimannya."""
    from services import rencana_tugas as _rt
    lahir = await _rt.bagi(order_id)
    if only_alloc_ids:
        only_alloc_ids = {*only_alloc_ids, *(x for ids in lahir.values() for x in ids)}
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    if not order:
        return []
    existing = await db.wms_tasks.count_documents({"order_id": order_id, "flow_type": "outbound"})
    from services import doc_refs_service as _refs
    if existing > 0 and lengkapi:
        ada = await db.wms_tasks.find({"order_id": order_id, "flow_type": "outbound"},
                                      {"_id": 0, "id": 1, "allocation_id": 1, "task_subtype": 1, "line_product_id": 1}).to_list(None)
        for t in ada:   # tautan tugas terakhir mungkin belum sempat tertulis
            await _refs.safe_link(("picking_task", t["id"]), ("sales_order", order_id), "parent", note="pengambilan untuk SO")
        only_alloc_ids = {a.get("id") for a in order.get("allocations") or []} - {t.get("allocation_id") for t in ada} or {"-"}
        contoh = [t.get("line_product_id") for t in ada if t.get("task_subtype") == "sample_cut"]
        sisa = []
        for i in order.get("items") or []:
            if i.get("is_sample") and i["product_id"] in contoh:
                contoh.remove(i["product_id"])
            else:
                sisa.append(i)
        order["items"] = sisa
    if existing > 0 and not (only_products or only_alloc_ids):
        return []
    from services.muat_data import produk_untuk
    products = await produk_untuk(a.get("product_id") for a in order.get("allocations") or [])
    warehouses = {w["id"]: w for w in await db.warehouses.find({}, {"_id": 0}).to_list(100)}
    stages = ["created", "picking", "packing", "staging", "dispatched"]
    # Order Pengambilan (pickup) terjadwal → HOLD task picking sampai pickup_date tiba.
    method = (order.get("fulfillment_method") or "kirim").strip().lower()
    pickup_date = (order.get("pickup_date") or "").strip()
    hold = False
    if method == "ambil" and pickup_date:
        from datetime import datetime
        from services.analytics_time import now_wib
        try:
            hold = datetime.fromisoformat(pickup_date).date() > now_wib().date()   # tanggal WIB, bukan UTC
        except Exception:  # noqa: BLE001
            hold = False
    init_status = "scheduled" if hold else "created"
    from services import rencana_kirim as _rk
    rencana = _rk.baca(order)
    created: List[Dict[str, Any]] = []
    for alloc in order.get("allocations", []):
        if only_products and alloc["product_id"] not in only_products:
            continue
        if only_alloc_ids and alloc.get("id") not in only_alloc_ids:
            continue
        product = products.get(alloc["product_id"], {})
        warehouse = warehouses.get(alloc["warehouse_id"], {})
        item = next((i for i in order.get("items", []) if i["product_id"] == alloc["product_id"]), {})
        task = {
            "id": new_id("wms"), "entity_id": order.get("entity_id"),
            "flow_type": "outbound", "source_type": "sales_order",
            "order_id": order_id, "order_number": order["number"],
            "allocation_id": alloc.get("id"),
            "product_id": alloc["product_id"], "product_name": product.get("name", ""),
            "sku": product.get("sku", ""), "quantity": round(float(alloc["quantity"]), 2),
            "picked_qty": 0.0, "shipped_qty": 0.0,
            # Trial 22 Okt (D6) — qty alokasi = SATUAN DASAR produk → label pun satuan dasar (dulu satuan baris SO:
            # SO "100 meter" utk produk yard tampil "109,36 meter" di gudang & Surat Jalan).
            "unit": product.get("base_unit") or item.get("base_unit") or item.get("unit") or "meter",
            "warehouse_id": alloc["warehouse_id"], "warehouse_name": warehouse.get("name", ""),
            "warehouse_city": warehouse.get("city", ""),
            "bin_id": "", "batch": "", "lot": "", "roll_id": "",
            "stages": stages, "scan_log": [],
            **_rt.isian_tugas(order, alloc, rencana),
            "created_by": actor_name, "created_at": now_iso(), "updated_at": now_iso(),
        }
        await db.wms_tasks.insert_one(task)
        # FASE G-4 — tugas pengambilan LAHIR dari SO → tautkan dua arah saat itu juga,
        # supaya penelusuran (dan Surat Jalan yang lahir dari tugas ini) tidak buntu.
        await _refs.safe_link(("picking_task", task["id"]), ("sales_order", order_id),
                              "parent", note="pengambilan untuk SO")
        created.append(safe_doc(task))
    # §3-C — baris "Jual sebagai sample" → tugas potong (outbound bersubtipe sample_cut).
    if order.get("has_sample") or any(i.get("is_sample") for i in order.get("items", [])):
        from services import sample_sale_service as _smp
        created.extend(await _smp.create_sample_cut_tasks(
            order, actor_name, init_status, stages, warehouses, method, pickup_date if hold else ""))
    return created
