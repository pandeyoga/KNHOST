"""Fulfillment status engine (Sub-fase 1.8).

- recompute_so_status: turunkan status SO dari progres task outbound (otomatis).
  confirmed → partially_picked → picked → partially_shipped → shipped (→ done manual).
- create_outbound_tasks_for_order: satu tugas ambil per alokasi dan per baris contoh yang belum punya (`belum_bertugas`).
- Pesanan masuk gudang hanya lewat `so_lifecycle_service.lepas_ke_gudang`; tugas yang kurang dilengkapi `lahirkan_tugas`.

Semua qty dalam BASE UNIT (konsisten Roll-as-SSOT & UOM-safe untuk Sub-fase 1.13).
"""
from typing import Any, Dict, List, Optional, Set, Tuple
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


def belum_bertugas(order: Dict[str, Any], tugas: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """P2-B — (alokasi, baris contoh) yang tugas ambilnya belum pernah lahir; tugas yang dibatalkan tetap terhitung pernah.
    Alokasi hasil potong contoh lahir dari tugasnya sendiri. Tugas lama yang tidak menyebut alokasinya menutup alokasi barang
    itu sampai jumlahnya habis, supaya barang yang sama tidak diambil dua kali. Pesanan yang sisanya sudah ditutup tidak menunggu
    apa pun lagi: yang tugasnya tidak pernah lahir ikut tertutup."""
    if order.get("closed_short"):
        return [], []
    bertanda, lama, contoh = {t.get("allocation_id") for t in tugas} - {None, ""}, {}, []
    for t in tugas:
        if t.get("task_subtype") == "sample_cut":
            contoh.append(t.get("line_product_id") or t.get("product_id"))
        elif not t.get("allocation_id"):
            lama[t.get("product_id")] = lama.get(t.get("product_id"), 0.0) + float(t.get("quantity") or 0)
    alok = []
    for a in order.get("allocations") or []:
        if a.get("source") == "sample_cut" or a.get("id") in bertanda or not float(a.get("quantity") or 0) > EPS:
            continue
        if lama.get(a.get("product_id"), 0.0) > EPS:
            lama[a["product_id"]] -= float(a["quantity"])
            continue
        alok.append(a)
    baris = []
    for i in order.get("items") or []:
        if i.get("is_sample") and i["product_id"] in contoh:
            contoh.remove(i["product_id"])
        elif i.get("is_sample"):
            baris.append(i)
    return alok, baris


async def ikuti_alokasi_berjalan(order_id: str) -> None:
    """P2-B — tugas yang sudah mulai diambil sementara sebagian rollnya pindah gudang: jumlahnya mengikuti alokasinya, tidak pernah di
    bawah yang sudah diambil. Dulu tugas itu meminta barang yang sudah tidak ada di gudangnya. Hanya tugas tunggal alokasinya."""
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "allocations": 1}) or {}
    per: Dict[str, List[Dict[str, Any]]] = {}
    async for t in db.wms_tasks.find({"order_id": order_id, "flow_type": "outbound", "status": {"$ne": "cancelled"}}, {"_id": 0}):
        per.setdefault(t.get("allocation_id") or "", []).append(t)
    for a in order.get("allocations") or []:
        for t in per.get(a.get("id"), []) if len(per.get(a.get("id"), [])) == 1 else []:
            jumlah = round(max(float(a.get("quantity") or 0), _task_picked(t)), 2)
            if jumlah < float(t.get("quantity") or 0) - EPS and not float(t.get("shipped_qty") or 0):
                await db.wms_tasks.update_one({"id": t["id"], "status": t["status"], "quantity": t["quantity"], "picked_qty": t.get("picked_qty")},
                                              {"$set": {"quantity": jumlah, "updated_at": now_iso()}})


async def kurang_tugas(order: Dict[str, Any]) -> bool:
    """Ada barang pesanan ini yang dipegang tetapi tidak pernah diminta diambil gudang."""
    return any(belum_bertugas(order, await db.wms_tasks.find(
        {"order_id": order["id"], "flow_type": "outbound"}, {"_id": 0}).to_list(None)))


async def cabut_tanda_basi(order_id: str) -> None:
    """C5 — `tugas_tertahan` dicabut bila tidak ada lagi barang pesanan ini yang menunggu tugas (jumlahnya diturunkan, barisnya dibatalkan)."""
    from services import syarat_kirim
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or {}
    if not syarat_kirim.tertunda(order):
        return
    tugas = await db.wms_tasks.find({"order_id": order_id, "flow_type": "outbound"}, {"_id": 0}).to_list(None)
    jalan = {t.get("allocation_id") for t in tugas if t.get("status") != "cancelled"}
    ditunggu = set(order[syarat_kirim.TERTAHAN].get("alokasi") or []) - jalan
    if not any(belum_bertugas(order, tugas)) and not any(a.get("id") in ditunggu for a in order.get("allocations") or []):
        await syarat_kirim.bereskan(order_id)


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
    # P2-B — barang yang tugasnya belum lahir ikut dihitung: dulu total = jumlah tugas, jadi pesanan 300 yang servernya mati saat
    # dilepas ke gudang dianggap terkirim penuh (dan ditagih 300) begitu satu-satunya tugas 100 keluar.
    alok, contoh = belum_bertugas(order, tasks)
    belum = round(sum(float(x.get("quantity") or 0) for x in alok)
                  + sum(float(i.get("base_quantity") or i.get("quantity") or 0) for i in contoh), 2)
    # abaikan task dibatalkan
    tasks = [t for t in tasks if t.get("status") != "cancelled"]
    task_total = round(sum(float(t.get("quantity", 0) or 0) for t in tasks), 2)
    picked = round(sum(_task_picked(t) for t in tasks), 2)
    shipped = round(sum(float(t.get("shipped_qty", 0) or 0) for t in tasks), 2)
    # Trial 22 Okt (E4) — sisa backorder ikut dihitung: SO 1.000 (800 teralokasi + 200 backorder) yang 800-nya terkirim
    # = "Dikirim sebagian", bukan "Dikirim" 800/800 seolah selesai.
    backorder = open_backorder_qty(order)
    total = round(task_total + belum + backorder, 2)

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
    """Tugas ambil yang belum lahir pada pesanan yang sudah di gudang, di bawah kuncinya. Aman ditekan lagi: yang sudah ada
    tidak dibuat dua kali, dan pesanan lama yang tugasnya kurang dilengkapi (P2-B)."""
    from services import atomic_claim as saga
    from services import niat
    from services import syarat_kirim
    from services.pesanan_tuntas import kunci_pesanan   # jumlahnya dibaca di sini: koreksi yang terhenti dituntaskan dulu
    async with kunci_pesanan(order_id, "membuat tugas ambil"):
        order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or {}
        if order and (syarat_kirim.tertunda(order) or await kurang_tugas(order)):   # C5 — syarat bayarnya dinilai sebelum niatnya ditulis
            await syarat_kirim.pastikan_tugas(order, actor)
        kunci = await saga.claim("sales_orders", order_id, "outbound_tasks_from_order", actor=actor["name"], niat={"pelaku": niat.pelaku(actor)})
        return await niat.jalankan("sales_orders", kunci, _lahirkan_tugas)


async def lanjutkan_tugas(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> List[Dict[str, Any]]:
    from services import niat
    from services.pesanan_tuntas import kunci_pesanan
    async with kunci_pesanan(doc["id"], "meneruskan tugas ambil"):
        return await niat.teruskan("sales_orders", doc, "outbound_tasks_from_order", _lahirkan_tugas)


async def _lahirkan_tugas(order: Dict[str, Any], n: Dict[str, Any]) -> List[Dict[str, Any]]:
    lahir = await create_outbound_tasks_for_order(order["id"], n["pelaku"]["name"], lengkapi=True, lolos=True)
    await recompute_so_status(order["id"])
    return lahir


async def create_outbound_tasks_for_order(order_id: str, actor_name: str,
                                          only_products: Optional[Set[str]] = None,
                                          only_alloc_ids: Optional[Set[str]] = None, lengkapi: bool = False,
                                          lolos: bool = False) -> List[Dict[str, Any]]:
    """Tugas ambil untuk alokasi dan baris contoh pesanan ini yang belum bertugas (`belum_bertugas`), jadi aman diulang.

    `only_products` — hanya alokasi produk ini. `only_alloc_ids` — hanya alokasi ini, juga yang tugas lamanya sudah dibatalkan
    (pesanannya diubah).

    C5 — syarat bayarnya belum terpenuhi: tidak ada yang dibuat, pesanannya ditandai (`syarat_kirim.tahan_tugas`), dan tugas yang
    sudah ada tidak disentuh. `lolos` = sudah dinilai pintunya sebelum niatnya ditulis (`lepas_ke_gudang`, `lahirkan_tugas`).

    `lengkapi` (G7-T2) — pembuatannya mungkin sempat terputus: tautan tugas yang sudah ada dirapikan juga.

    G4-A — pesanan yang dipecah: alokasinya dibagi per kiriman dulu, lalu tiap tugas ikut cara & tanggal kirimannya."""
    from services import rencana_tugas as _rt
    lahir = await _rt.bagi(order_id)
    if only_alloc_ids:
        only_alloc_ids = {*only_alloc_ids, *(x for ids in lahir.values() for x in ids)}
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    from services import doc_refs_service as _refs
    from services import syarat_kirim
    if not order or syarat_kirim.berakhir(order):   # C5 — juga yang sisanya sudah ditutup: yang tertahan ikut tertutup
        if syarat_kirim.tertunda(order):
            await syarat_kirim.bereskan(order_id)
        return []
    ada = await db.wms_tasks.find({"order_id": order_id, "flow_type": "outbound"},
                                  {"_id": 0, "id": 1, "allocation_id": 1, "task_subtype": 1, "line_product_id": 1, "product_id": 1,
                                   "quantity": 1, "status": 1}).to_list(None)
    for t in ada if lengkapi else []:   # tautan tugas terakhir mungkin belum sempat tertulis
        await _refs.safe_link(("picking_task", t["id"]), ("sales_order", order_id), "parent", note="pengambilan untuk SO")
    alokasi, contoh = belum_bertugas(order, ada)
    hidup = {t.get("allocation_id") for t in ada if t.get("status") != "cancelled"}
    ditahan = set((order.get(syarat_kirim.TERTAHAN) or {}).get("alokasi") or [])   # C5 — yang tertahan sebelumnya ikut turun
    if only_alloc_ids:
        alokasi = [a for a in order.get("allocations") or [] if a.get("id") in (only_alloc_ids | ditahan) - hidup]
    elif ditahan:
        dapat = {a.get("id") for a in alokasi}
        alokasi += [a for a in order.get("allocations") or [] if a.get("id") in ditahan - hidup - dapat]
    if not (alokasi or contoh):
        await _tugas_beres(order)
        return []
    if not lolos and await syarat_kirim.tahan_tugas(order, [a.get("id") for a in alokasi], actor_name):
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
    for alloc in alokasi:
        if only_products and alloc["product_id"] not in only_products:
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
    if contoh:
        from services import sample_sale_service as _smp
        created.extend(await _smp.create_sample_cut_tasks(
            {**order, "items": contoh}, actor_name, init_status, stages, warehouses, method, pickup_date if hold else "", semua=order.get("items")))
    await _tugas_beres(order)
    return created


async def _tugas_beres(order: Dict[str, Any]) -> None:
    """C5 — semua tugas yang boleh lahir sudah ada: dicatat di pesanan khususnya, lalu tanda tertahannya dicabut. Tanda itu dicabut paling
    akhir, jadi yang terputus sebelum sampai di sini diulang."""
    from services import syarat_kirim
    if order.get("source_special_order_id"):
        from services.special_order_phase2 import catat_tugas_gudang
        await catat_tugas_gudang(order)
    await syarat_kirim.bereskan(order["id"])
