"""§3-C Jual Sample — SATU alur dengan pesanan roll (keputusan pemilik 2026-09-16).

Baris SO ber-`is_sample=true`: harga dari master harga sample per INDUK produk (fallback
harga daftar) atau harga manual sales; TIDAK direservasi FEFO saat checkout — gudang
menerima tugas outbound bersubtipe `sample_cut` (permintaan potong) yang dipenuhi dengan
memindai roll induk (RFID/QR), memotong, dan mencatat panjang aktual. Potongan lahir
sebagai roll anak ber-`reserved_ref` SO sehingga packing → staging → dispatch → delivered
berjalan identik dengan baris roll biasa.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import HTTPException

import logging

from core_utils import new_id, now_iso, qty_num_id, rupiah, safe_doc
from db import db
from services import harga_roll
from services import pintu_status
from services import atomic_claim as _saga
from services.roll_service import rebuild_balance, tanda_belah
from services.roll_state import BEBAS, boleh_diambil, ditahan   # G3-C — roll yang ditahan siapa pun tidak dipotong untuk pesanan

logger = logging.getLogger(__name__)

REMNANT_THRESHOLD = 2.0   # sisa induk < 2 satuan → ditandai is_remnant

# REVISI SAMPEL (klien 17 Sep): woven maks 5 yard · knitting maks 2 kg per baris sample.
SAMPLE_BLOCKED_STAGES = ("yarn",)   # benang bukan kain → tidak dipotong jadi sample
SAMPLE_LIMITS = {"woven": {"max_qty": 5.0, "unit": "yard", "label": "woven"},
                 "knit": {"max_qty": 2.0, "unit": "kg", "label": "knitting"}}
# L06 LN-060 — tiga jenis sample. Batas = MAKSIMAL (bukan qty wajib); catalogue punya komposisi sendiri.
SAMPLE_KINDS = {
    "standard": {"label": "Standar", "limits": {"woven": 5.0, "knit": 2.0}},
    "hanger": {"label": "Hanger", "limits": {"woven": 0.5, "knit": 2.0}},
    "catalogue": {"label": "Katalog", "limits": {}},      # G2-19 — satu istilah di semua layar
}
# KF-T7 (#51) — isi katalog sample: yard per warna tersedia (dulu 1) dan tambahan satu warna soft (komponen TERPISAH,
# dulu 2) kini pengaturan `sales.sample_catalogue_base_qty` / `sales.sample_catalogue_soft_qty` per PT (`catalogue_qty`).
SAMPLE_BILLINGS = ("free", "paid")
# PR-T2 — penyetuju bayar sample = izin `sample_order.approve_payment` (daftar peran SAMPLE_PAYMENT_APPROVERS dihapus).


def norm_kind(kind: Optional[str]) -> str:
    k = (kind or "standard").strip().lower()
    if k not in SAMPLE_KINDS:
        raise HTTPException(status_code=400, detail=f"Jenis sample '{kind}' tidak dikenal (standar, hanger, atau katalog).")
    return k


def sample_limit_for(product: Dict[str, Any], kind: str = "standard") -> Dict[str, Any]:
    ft = str(product.get("fabric_type") or "woven").strip().lower()
    rule = SAMPLE_LIMITS.get(ft) or SAMPLE_LIMITS["woven"]
    max_qty = SAMPLE_KINDS.get(kind, SAMPLE_KINDS["standard"])["limits"].get(ft if ft in SAMPLE_LIMITS else "woven", rule["max_qty"])
    return {"fabric_type": ft, "fabric_label": rule["label"], "max_qty": max_qty, "kind": kind,
            "kind_label": SAMPLE_KINDS.get(kind, {}).get("label", kind),
            "limit_unit": rule["unit"], "base_unit": product.get("base_unit") or "yard"}


def assert_sample_qty(product: Dict[str, Any], base_qty: float, kind: str = "standard") -> None:
    lim = sample_limit_for(product, kind)
    if base_qty <= 0:
        raise HTTPException(status_code=400, detail=f"Sample {product.get('name')}: panjang/berat harus > 0.")
    if kind == "catalogue":
        return   # komposisi catalogue divalidasi build_catalogue (1 yd/warna + 2 yd soft)
    if base_qty > lim["max_qty"] + 0.0001:
        raise HTTPException(status_code=400, detail={
            "code": "SAMPLE_LIMIT", "product_id": product.get("id"), "max_qty": lim["max_qty"], "kind": kind,
            "message": (f"Sample {lim['kind_label'].lower()} {product.get('name')}: maks {qty_num_id(lim['max_qty'])} {lim['limit_unit']} "
                        f"untuk kain {lim['fabric_label']} (diminta {qty_num_id(base_qty)} {lim['base_unit']}). "
                        "Lebih dari itu jual sebagai ECER berbayar (pesanan biasa).")})


# ── L06 LN-061 — kemampuan cutting per lokasi ────────────────────────────────
ALL_CAPS = ("standard", "hanger", "catalogue")


def warehouse_caps(wh: Optional[Dict[str, Any]]) -> List[str]:
    caps = (wh or {}).get("cutting_caps")
    return list(ALL_CAPS) if caps is None else [c for c in caps if c in ALL_CAPS]


async def caps_map() -> Dict[str, List[str]]:
    return {w["id"]: warehouse_caps(w) async for w in db.warehouses.find({}, {"_id": 0, "id": 1, "cutting_caps": 1})}


async def warehouses_for(kind: str) -> List[str]:
    return [wid for wid, caps in (await caps_map()).items() if kind in caps]


def assert_location_kind(wh: Optional[Dict[str, Any]], kind: str) -> None:
    if kind not in warehouse_caps(wh):
        raise HTTPException(status_code=400, detail={
            "code": "LOCATION_KIND_NOT_ALLOWED", "warehouse_id": (wh or {}).get("id"),
            "message": f"Lokasi {(wh or {}).get('name', '?')} tidak diizinkan memotong sample {SAMPLE_KINDS[kind]['label'].lower()}."})


# ── L06 LN-060 — catalogue terurai: 1 yd per warna tersedia + 2 yd satu warna soft ──
async def _free_by_product(product_ids: List[str], entity_id: str, wh_ids: List[str]) -> Dict[str, float]:
    out: Dict[str, float] = {}
    q = {"product_id": {"$in": product_ids}, "status": "available", **BEBAS, "owner_entity_id": entity_id,
         "warehouse_id": {"$in": wh_ids}}
    async for r in db.inventory_rolls.find(q, {"_id": 0, "product_id": 1, "length_remaining": 1, "length_reserved": 1}):
        free = float(r.get("length_remaining") or 0) - float(r.get("length_reserved") or 0)
        out[r["product_id"]] = max(out.get(r["product_id"], 0.0), free)
    return out


async def catalogue_qty(entity_id: Optional[str]) -> Dict[str, float]:
    """KF-T7 — `{"base": yard per warna, "soft": tambahan warna soft}` katalog sample PT `entity_id`."""
    from services.nilai_pengaturan import nilai
    return {"base": float(await nilai("sales.sample_catalogue_base_qty", entity_id)),
            "soft": float(await nilai("sales.sample_catalogue_soft_qty", entity_id))}


def _yd(v: float) -> str:
    return f"{v:g}".replace(".", ",")


async def catalogue_templates_for(entity_id: str) -> List[Dict[str, Any]]:
    wh_ids = await warehouses_for("catalogue")
    base_qty = (await catalogue_qty(entity_id))["base"]
    pids = set()
    async for r in db.inventory_rolls.find({"status": "available", **BEBAS, "owner_entity_id": entity_id, "warehouse_id": {"$in": wh_ids}},
                                           {"_id": 0, "product_id": 1, "length_remaining": 1, "length_reserved": 1}):
        if float(r.get("length_remaining") or 0) - float(r.get("length_reserved") or 0) >= base_qty - 0.0001:
            pids.add(r["product_id"])
    tids = set()
    async for p in db.products.find({"id": {"$in": list(pids)}, "template_id": {"$nin": ["", None]}},
                                    {"_id": 0, "template_id": 1, "base_unit": 1}):
        if (p.get("base_unit") or "yard") == "yard":
            tids.add(p["template_id"])
    rows = await db.product_templates.find({"id": {"$in": list(tids)}}, {"_id": 0, "id": 1, "name": 1, "code": 1}).sort("name", 1).to_list(None)
    return rows


async def build_catalogue(template_id: str, entity_id: str, soft_product_id: str = "") -> Dict[str, Any]:
    prods = await db.products.find({"template_id": template_id}, {"_id": 0}).sort("color", 1).to_list(None)
    if not prods:
        raise HTTPException(status_code=404, detail="Artikel (template) tidak ditemukan / belum punya warna.")
    q = await catalogue_qty(entity_id)   # KF-T7 — isi katalog PT ini
    base_qty, soft_qty = q["base"], q["soft"]
    if any((p.get("base_unit") or "yard") != "yard" for p in prods):
        raise HTTPException(status_code=400, detail={"code": "CATALOGUE_UNIT",
                            "message": f"Katalog memakai {_yd(base_qty)} yard per warna — artikel ini bukan satuan "
                                       "yard (pakai sample standar/hanger)."})
    free = await _free_by_product([p["id"] for p in prods], entity_id, await warehouses_for("catalogue"))
    from services.versi_warna import satu_versi   # VP-3 — satu warna satu potong, bukan satu potong per pemasok
    prods = satu_versi(prods, free, base_qty - 0.0001, soft_product_id)
    avail = [p for p in prods if free.get(p["id"], 0) >= base_qty - 0.0001]
    if not avail:
        raise HTTPException(status_code=409, detail="Tidak ada warna artikel ini yang tersedia di lokasi katalog badan usaha ini.")
    soft = next((p for p in avail if p["id"] == soft_product_id), None) if soft_product_id else None
    if soft_product_id and not soft:
        raise HTTPException(status_code=400, detail="Warna soft harus salah satu warna yang tersedia.")
    if soft and free.get(soft["id"], 0) < base_qty + soft_qty - 0.0001:
        raise HTTPException(status_code=409, detail=f"Stok bebas {soft.get('color') or soft['name']} kurang dari "
                                                    f"{_yd(base_qty + soft_qty)} yard untuk warna soft.")

    def comp(p, role, qty):
        return {"product_id": p["id"], "sku": p.get("sku", ""), "product_name": p.get("name", ""),
                "color": p.get("color") or p.get("color_name") or "", "role": role, "quantity": qty, "unit": "yard"}
    base = [comp(p, "base", base_qty) for p in avail]
    return {"template_id": template_id, "base": base, "soft": comp(soft, "soft", soft_qty) if soft else None,
            "colors_total": len(prods), "colors_available": len(avail),
            "unavailable": [p.get("color") or p["name"] for p in prods if p not in avail],
            "total_qty": round(len(base) * base_qty + (soft_qty if soft else 0), 2)}


def catalogue_items(cat: Dict[str, Any]) -> Dict[str, float]:
    """Komponen → qty per produk (baris SO digabung per warna; komponen tetap tersimpan terpisah)."""
    out: Dict[str, float] = {}
    for c in cat["base"] + ([cat["soft"]] if cat.get("soft") else []):
        out[c["product_id"]] = round(out.get(c["product_id"], 0.0) + c["quantity"], 2)
    return out


async def sample_price_for(product: Dict[str, Any], entity_id: str = "", customer_id: str = "", length: float = 0.0) -> Dict[str, Any]:
    """Harga sample per satuan: harga sample artikelnya, dan bila belum ada, harga jual yang berlaku di PT dan toko itu (PG-768)."""
    master = await db.sample_price_master.find_one({"template_id": product.get("template_id")}, {"_id": 0}) if product.get("template_id") else None
    if master and float(master.get("price_per_unit") or 0) > 0:
        return {"price_per_unit": float(master["price_per_unit"]), "source": "master_sampel", "unit": product.get("base_unit") or "yard"}
    from services import customer_price_service as cps
    h = (await cps.untuk_pesanan(entity_id, customer_id, {product["id"]: float(length or 0)}, {product["id"]: product}))[product["id"]]
    return {"price_per_unit": float(h["price"] or 0), "source": "harga_daftar", "unit": product.get("base_unit") or "yard"}


async def suggest_roll(product_id: str, length: float, entity_ids: List[str],
                       wh_ids: Optional[List[str]] = None, dengan_draf: bool = False) -> Optional[Dict[str, Any]]:
    """FIFO: roll available tertua yang cukup panjang BEBAS (sisa − reservasi potong ≥ panjang), di lokasi yang
    diizinkan. FIX-3b (CUT-1) — dulu sisa fisik saja → roll yang panjangnya sudah dipesan SO lain ikut disarankan.
    P1-B (S-10) — roll di draf perbaikan tidak disarankan (`dengan_draf=True`: ikut dihitung, untuk tahu kainnya ada atau tidak)."""
    q: Dict[str, Any] = {"product_id": product_id, "status": "available", **BEBAS, "active_movement": None,
                         "$expr": {"$gte": [{"$subtract": ["$length_remaining", {"$ifNull": ["$length_reserved", 0]}]},
                                            length - 0.001]}}
    if entity_ids:
        q["owner_entity_id"] = {"$in": entity_ids}
    if wh_ids is not None:
        q["warehouse_id"] = {"$in": wh_ids}
    from services import hak_roll   # G5-B — bagian yang sudah dijanjikan ke pesanan yang menunggu tidak dipotong
    from services.roll_service import free_length
    per_pt: Dict[str, Any] = {}
    rolls = await db.inventory_rolls.find(q, {"_id": 0}, sort=[("created_at", 1)]).to_list(5000)
    if not dengan_draf:
        from services.repair_order_service import di_draf
        draf = await di_draf(r["id"] for r in rolls)
        rolls = [r for r in rolls if r["id"] not in draf]
    for r in rolls:
        pt = r.get("owner_entity_id") or ""
        if pt not in per_pt:
            per_pt[pt] = await hak_roll.hitung([product_id], pt)
        if free_length(r) - per_pt[pt].lain(r["id"]) + 0.001 >= length:
            return r
    return None


async def resolve_sample_price(product: Dict[str, Any], manual_price: Optional[float], entity_id: str = "", customer_id: str = "",
                               length: float = 0.0) -> Dict[str, Any]:
    """Harga per satuan dasar untuk baris sample: manual sales (>0) menang, lalu master, lalu daftar."""
    if manual_price is not None and float(manual_price) > 0:
        return {"price_per_unit": round(float(manual_price), 2), "source": "manual_sampel", "unit": product.get("base_unit") or "yard"}
    return await sample_price_for(product, entity_id, customer_id, length)


async def annotate_sample_line(item: Dict[str, Any], entity_id: str) -> None:
    """Tandai baris SO sebagai permintaan potong: tanpa reservasi, saran roll FIFO dicatat.
    L06 LN-061 — hanya lokasi yang diizinkan untuk jenis sampelnya; lokasi pilihan (API/UI) divalidasi sama.
    Stok hanya ada di PT lain → `awaiting_internal` (pembelian internal dulu, tidak dipotong menyeberang owner)."""
    kind = item.get("sample_kind") or "standard"
    allowed = await warehouses_for(kind)
    want = (item.get("cut_warehouse_id") or "").strip()
    if want:
        assert_location_kind(await db.warehouses.find_one({"id": want}, {"_id": 0}), kind)
        allowed = [want]
    qty = float(item.get("base_quantity") or 0)
    sug = await suggest_roll(item["product_id"], qty, [entity_id] if entity_id else [], allowed)
    status, other = "requested", None
    # kain sendiri yang hanya tersisa di draf perbaikan: gudang yang memilih rollnya, bukan dialihkan ke PT lain
    if not sug and entity_id and not await suggest_roll(item["product_id"], qty, [entity_id], allowed, dengan_draf=True):
        other = await db.inventory_rolls.find_one(
            {"product_id": item["product_id"], "status": "available", **BEBAS, "length_remaining": {"$gte": qty},
             "owner_entity_id": {"$nin": [entity_id, None, ""]}, "warehouse_id": {"$in": allowed}},
            {"_id": 0, "owner_entity_id": 1, "warehouse_id": 1, "roll_no": 1}, sort=[("created_at", 1)])
        status = "awaiting_internal" if other else "requested"
    item.update({
        "is_sample": True, "fulfillment_mode": "sample_cut", "sample_kind": kind,
        "reserved_qty": 0.0, "backorder_qty": 0.0, "sample_cut_status": status,
        "suggested_roll_id": (sug or {}).get("id"), "suggested_roll_no": (sug or {}).get("roll_no"),
        "suggested_warehouse_id": (sug or other or {}).get("warehouse_id") or (want or None),
        "source_owner_entity_id": (other or {}).get("owner_entity_id") or "",
    })


async def request_internal_supply(order: Dict[str, Any], actor: Dict[str, Any]) -> List[Dict[str, Any]]:
    """L06 LN-061-T01 — baris sample bersumber stok PT lain → draf pembelian internal tertaut SO (ownership dulu)."""
    from services import interco_service as ic
    by_seller: Dict[str, List[Dict[str, Any]]] = {}
    for it in order.get("items", []):
        if it.get("is_sample") and it.get("sample_cut_status") == "awaiting_internal" and it.get("source_owner_entity_id"):
            by_seller.setdefault(it["source_owner_entity_id"], []).append(
                {"product_id": it["product_id"], "quantity": float(it.get("base_quantity") or 0)})
    out = []
    for seller, items in by_seller.items():
        try:
            doc = await ic.create({"seller_entity_id": seller, "buyer_entity_id": order.get("entity_id"), "items": items,
                                   "source_order_id": order["id"], "source_order_number": order.get("number", ""),
                                   "notes": f"Pembelian internal untuk sample {order.get('number', '')} (stok milik PT lain)."},
                                  actor=actor.get("name", ""), actor_user=actor)
            buyer = (doc or {}).get("buyer") or {}
            out.append({"seller_entity_id": seller, "pair_id": (doc or {}).get("pair_id", ""),
                        "interco_id": buyer.get("id", ""), "number": buyer.get("number", ""), "status": buyer.get("status", "")})
        except Exception as exc:  # noqa: BLE001 — pesanan tetap sah; pembelian internal bisa dibuat manual
            out.append({"seller_entity_id": seller, "error": str(exc)})
    if out:
        await db.sales_orders.update_one({"id": order["id"]}, {"$set": {"internal_supply": out}})
    return out


async def _fallback_warehouse(product_id: str, entity_id: str) -> Optional[str]:
    any_roll = await db.inventory_rolls.find_one(
        {"product_id": product_id, "owner_entity_id": entity_id, "status": "available"}, {"_id": 0, "warehouse_id": 1})
    if any_roll:
        return any_roll.get("warehouse_id")
    wh = await db.warehouses.find_one({}, {"_id": 0, "id": 1})
    return (wh or {}).get("id")


# ── Yang dipotong: jenis, banyak potong, dan ukurannya ──────────────────────────────────────────────────────────────
KUNCI_BARIS = "sample_line"      # `wms_tasks`: baris pesanan yang dipotong (`rencana_kirim.kunci_baris`); satu barang bisa dua baris, dua jenis


def baris_tugas(order: Dict[str, Any], task: Dict[str, Any]) -> tuple:
    """(urutan, baris) contoh di pesanannya yang dikerjakan tugas ini. Tugas lama tidak menyebut barisnya: dikenali dari
    hasil potongnya, lalu dari jumlahnya, lalu baris contoh barang itu yang pertama."""
    from services.rencana_kirim import kunci_baris
    isi = [(n, k, it) for n, (k, it) in enumerate(kunci_baris(order.get("items"))) if it.get("is_sample") and it.get("product_id") == task.get("product_id")]
    roll, jumlah = task.get("roll_id"), float(task.get("quantity") or 0)
    isi.sort(key=lambda x: (x[1] != task.get(KUNCI_BARIS), not (roll and x[2].get("child_roll_id") == roll), abs(float(x[2].get("base_quantity") or x[2].get("quantity") or 0) - jumlah) > 0.001, x[0]))
    return (isi[0][0], isi[0][2]) if isi else (None, {})


def rincian_potong(order: Dict[str, Any], task: Dict[str, Any], dipotong: Optional[float] = None) -> Dict[str, Any]:
    """Yang harus dipotong untuk satu tugas: `{jenis, label, potong: [{ukuran, unit, soft}], teks}`. Dibaca dari pesanannya, jadi jenis yang diubah
    sales sebelum dipotong langsung terlihat; sesudah dipotong dibekukan di tugasnya (`sample_potong`). `dipotong` = panjang sebenarnya."""
    if task.get("sample_potong"):
        return task["sample_potong"]
    _n, item = baris_tugas(order, task)
    jenis = item.get("sample_kind") or ("catalogue" if order.get("catalogue") else "standard")
    unit, cat = task.get("unit") or "", order.get("catalogue") or {}
    potong = [{"ukuran": round(float(c.get("quantity") or 0), 2), "unit": c.get("unit") or unit, "soft": soft} for soft, isi in ((False, cat.get("base") or []), (True, [cat["soft"]] if cat.get("soft") else []))
              for c in isi if c.get("product_id") == task.get("product_id")] if jenis == "catalogue" else []
    jumlah = round(float((task.get("quantity") if dipotong is None else dipotong) or 0), 2)
    if len(potong) < 2:      # satu potongan: ukurannya jumlah tugasnya sendiri, atau yang benar-benar dipotong
        potong = [{"ukuran": jumlah, "unit": unit, "soft": bool(potong and potong[0]["soft"])}]
    label = (SAMPLE_KINDS.get(jenis) or {}).get("label", jenis)
    return {"jenis": jenis, "label": label, "potong": potong,
            "teks": f"{label}, " + " dan ".join(f"1 potong {qty_num_id(p['ukuran'])} {p['unit']}".strip() + (" (soft)" if p["soft"] else "") for p in potong)
            + (f", jumlah {qty_num_id(jumlah)} {unit}".rstrip() if len(potong) > 1 else "")}


async def tandai_potong(tasks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Tugas potong contoh membawa `sample_potong`, satu kueri untuk semuanya; tugas lain tidak disentuh. Hanya membaca."""
    kena = [t for t in tasks if t.get("task_subtype") == "sample_cut"]
    ids = list({t["order_id"] for t in kena if t.get("order_id") and not t.get("sample_potong")})
    pesanan = {o["id"]: o async for o in db.sales_orders.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "items": 1, "catalogue": 1})} if ids else {}
    for t in kena:
        t["sample_potong"] = rincian_potong(pesanan.get(t.get("order_id")) or {}, t)
    return tasks


async def create_sample_cut_tasks(order: Dict[str, Any], actor_name: str, init_status: str, stages: List[str],
                                  warehouses: Dict[str, Any], method: str, hold_until: str, semua: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """Tugas outbound bersubtipe `sample_cut` per baris sample (dipanggil saat SO confirmed). `semua` = seluruh baris pesanannya, bila `order["items"]`
    hanya yang belum bertugas."""
    from services.rencana_kirim import kunci_baris
    kunci = {id(it): k for k, it in kunci_baris(semua or order.get("items"))}
    created: List[Dict[str, Any]] = []
    for item in order.get("items", []):
        if not item.get("is_sample"):
            continue
        wid = item.get("suggested_warehouse_id") or await _fallback_warehouse(item["product_id"], order.get("entity_id", ""))
        wh = warehouses.get(wid, {})
        now = now_iso()
        # Trial 22 Okt (D7) — tugas potong = SATUAN DASAR produk (panjang potong dikurangkan langsung dari roll).
        # Baris lama tanpa base_unit/base_quantity dikonversi dari satuan barisnya (dulu dipakai mentah).
        cut_unit = item.get("base_unit")
        cut_qty = float(item.get("base_quantity") or 0)
        if not cut_unit or cut_qty <= 0:
            prod = await db.products.find_one({"id": item["product_id"]}, {"_id": 0}) or {}
            cut_unit = prod.get("base_unit") or item.get("unit") or "meter"
            cut_qty = float(item.get("quantity") or 0)
            if (item.get("unit") or cut_unit) != cut_unit:
                from services import uom_rules_service as _uomr
                cut_qty = (await _uomr.convert_with_trail(prod, cut_qty, item.get("unit"), cut_unit))["base_qty"]
        task = {
            "id": new_id("wms"), "entity_id": order.get("entity_id"),
            "flow_type": "outbound", "source_type": "sales_order", "task_subtype": "sample_cut",
            "order_type": order.get("order_type") or "regular", "sample_billing": order.get("sample_billing") or "",
            "order_id": order["id"], "order_number": order["number"], "customer_name": order.get("customer_name"),
            "allocation_id": None, "line_product_id": item["product_id"], KUNCI_BARIS: kunci.get(id(item), item["product_id"]),
            "product_id": item["product_id"], "product_name": item.get("product_name", ""), "sku": item.get("sku", ""),
            "quantity": round(float(cut_qty), 2),
            "picked_qty": 0.0, "shipped_qty": 0.0, "unit": cut_unit,
            "warehouse_id": wid, "warehouse_name": wh.get("name", ""), "warehouse_city": wh.get("city", ""),
            "suggested_roll_id": item.get("suggested_roll_id"), "suggested_roll_no": item.get("suggested_roll_no"),
            "bin_id": "", "batch": "", "lot": "", "roll_id": "",
            "status": init_status, "stages": stages, "scan_log": [],
            "fulfillment_method": method, "hold_until": hold_until,
            "created_by": actor_name, "created_at": now, "updated_at": now,
        }
        await db.wms_tasks.insert_one(task)
        from services import doc_refs_service as _refs
        await _refs.safe_link(("picking_task", task["id"]), ("sales_order", order["id"]), "parent", note="permintaan potong sample untuk SO")
        created.append(safe_doc(task))
    return created


async def _resolve_roll(product_id: str, sku: str, take: float, unit: str, roll_id: str, epc: str,
                        entity_id: str = "", order_id: str = "") -> Dict[str, Any]:
    if epc and not roll_id:
        from services.epc import try_canonical
        from services.rfid_service import LIVE_TAG_STATUSES   # FIX-3b (RFID-2) — tag pensiun bukan identitas roll
        tag = await db.rfid_tags.find_one({"epc": try_canonical(epc) or epc.strip(),
                                           "status": {"$in": list(LIVE_TAG_STATUSES)}}, {"_id": 0})
        if tag:
            roll_id = tag.get("roll_id")
        else:   # label QR berisi NOMOR ROLL (tanpa RFID) → cari roll_no
            by_no = await db.inventory_rolls.find_one({"roll_no": epc.strip()}, {"_id": 0, "id": 1})
            if not by_no:
                raise HTTPException(status_code=404, detail={"code": "TAG_UNKNOWN", "message": "Kode tidak dikenal (bukan EPC tag maupun nomor roll) — periksa label atau pilih roll manual."})
            roll_id = by_no["id"]
    roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0}) if roll_id else None
    if not roll and roll_id:
        roll = await db.inventory_rolls.find_one({"roll_no": roll_id}, {"_id": 0})
    if not roll:
        raise HTTPException(status_code=404, detail="Roll tidak ditemukan")
    if roll.get("product_id") != product_id:
        raise HTTPException(status_code=400, detail={"code": "ROLL_WRONG_PRODUCT", "message": f"Roll {roll.get('roll_no')} bukan produk {sku} — ambil roll produk yang benar."})
    from services import pemegang_roll, roll_state   # PP-06 — kalimatnya menyebut bengkel, retur, pesanan, atau tahanannya
    berhak = await pemegang_roll.berhak({"type": "sales_order", "id": order_id})
    if ditahan(roll) or roll.get("status") != "available":
        raise HTTPException(status_code=409, detail={"code": "ROLL_NOT_AVAILABLE", "message": await pemegang_roll.alasan([roll], milik=[x for x in berhak if x != order_id])
                            or f"Roll {roll.get('roll_no')} berstatus {roll_state.label(roll.get('status') or '')}. Ambil roll lain."})
    if (roll.get("earmarked_for") or {}).get("id"):
        await pemegang_roll.tolak([roll], milik=berhak)
    if entity_id and roll.get("owner_entity_id") and roll.get("owner_entity_id") != entity_id:
        raise HTTPException(status_code=400, detail={"code": "ROLL_WRONG_ENTITY", "message": f"Roll {roll.get('roll_no')} milik badan usaha lain — pesanan sample ini milik {entity_id}."})
    if float(roll.get("length_remaining") or 0) < take:
        raise HTTPException(status_code=400, detail={"code": "ROLL_TOO_SHORT", "message": f"Sisa roll {roll.get('length_remaining')} < {take} {unit}."})
    # FIX-3b (CUT-1, B3a DUP-4) — panjang BEBAS (sisa − reservasi potong SO lain) yang menentukan, satu fungsi
    # `roll_service.free_length` untuk semua potong.
    from services.roll_service import free_length
    free = free_length(roll)
    if free + 0.001 < take:
        from services.makloon_roll_lock import hold_text, roll_locked_qty   # FIX-9 — kunci makloon menyebut MKO/PR
        held = (f"dipegang dokumen lain ({hold_text(roll)})" if roll_locked_qty(roll) > 0
                else "dipesan pesanan lain (reservasi potong)")
        raise HTTPException(status_code=409, detail={"code": "ROLL_LENGTH_RESERVED", "message": (
            f"Roll {roll.get('roll_no')} sisa {roll.get('length_remaining')} {unit}, tetapi {roll.get('length_reserved')} "
            f"sudah {held} — panjang bebas {qty_num_id(free)} < {qty_num_id(take)}. Pilih roll lain.")})
    from services import hak_roll   # G5-B — bagian yang sudah dijanjikan ke pesanan yang menunggu (`sisakan` untuk CAS-nya)
    return {**roll, "sisakan": (await hak_roll.tolak({roll["id"]: take})).get(roll["id"], 0.0)}


async def _reprice_order_line(order: Dict[str, Any], product_id: str, take: float, actor_name: str, note: str, urutan: Optional[int] = None) -> None:
    """Panjang aktual ≠ permintaan → qty baris & total pesanan dihitung ulang (pola eskalasi gudang). `urutan` = baris yang dipotong (`baris_tugas`);
    tanpa itu baris contoh barang itu yang pertama."""
    items = [dict(i) for i in order.get("items", [])]
    if urutan is None:
        urutan = baris_tugas(order, {"product_id": product_id})[0]
    if urutan is not None:
        items[urutan].update({"quantity": take, "base_quantity": take})
    from services.config_service import compute_order_pricing
    from services.tax_config_service import potret_dokumen
    pricing = await compute_order_pricing(items, order.get("entity_id"), 0,
                                          tax_override=(order.get("tax_override") or "").strip().lower() or None,
                                          snapshot=potret_dokumen(order))   # TX-T1
    await db.sales_orders.update_one({"id": order["id"]}, {"$set": {
        "items": pricing["items"], "total_amount": pricing["total_amount"],
        "items_discount_total": pricing["items_discount_total"], "order_discount_amount": pricing["order_discount_amount"],
        "discount_total": pricing["discount_total"], "net_subtotal": pricing["net_subtotal"],
        "dpp": pricing["dpp"], "dpp_nilai_lain": pricing.get("dpp_nilai_lain", False),
        "effective_rate": pricing.get("effective_rate", pricing["ppn_rate"]), "ppn_amount": pricing["ppn_amount"],
        "grand_total": pricing["grand_total"], "approval_amount": pricing["grand_total"], "updated_at": now_iso()},
        "$push": {"timeline": {"event": "qty_adjusted", "label": "Panjang sample disesuaikan saat potong",
                               "actor": actor_name, "at": now_iso(), "note": note}}})
    await _segarkan_tagihan(order["id"], actor_name)


async def _segarkan_tagihan(order_id: str, actor_name: str) -> None:
    """G2-fix (tinjauan akhir uang M-2) — nilai pesanan berubah → jadwal tagihan & kode bayar disegarkan."""
    from services import billing_schedule_service as _bss
    await _bss.kait_aman("panjang sample disesuaikan", _bss.on_order_changed, order_id, {"id": "", "name": actor_name})


async def payment_after_reprice(order_id: str, actor_name: str) -> Optional[Dict[str, Any]]:
    """F-15 (uji pra-UAT 2026-10-21, keputusan owner Q-04) — sample berbayar yang SUDAH disetujui lalu panjang
    aktualnya mengubah tagihan: selisih ≤ toleransi (`sales.sample_payment_tolerance_pct`, bawaan 5 %) → tagihan
    disetujui ikut disesuaikan otomatis (tercatat); di atasnya → persetujuan ulang Finance/Admin Sample dan kiriman
    sample ditahan (`syarat_kirim.periksa`) sampai disetujui."""
    o = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    if not o or o.get("sample_billing") != "paid" or o.get("sample_payment_status") != "approved":
        return None
    base = float(o.get("sample_payment_approved_amount") or 0)
    if base <= 0:   # pesanan lama: nilai yang disetujui = nominal entri persetujuan pembayaran
        base = max((float(p.get("amount") or 0) for p in o.get("pending_approvals") or []
                    if p.get("type") == "pembayaran_sampel" and p.get("status") == "approved"), default=0.0)
    new = round(float(o.get("grand_total") or 0), 2)
    if base <= 0 or abs(new - base) < 0.5:
        return None
    from services.config_resolver import value_of
    try:
        tol = float(await value_of("sales.sample_payment_tolerance_pct", {"entity_id": o.get("entity_id") or ""}) or 0)
    except Exception:  # noqa: BLE001
        tol = 5.0
    pct = round(abs(new - base) / base * 100, 2)
    adj = {"from": base, "to": new, "pct": pct, "tolerance_pct": tol, "auto": pct <= tol + 1e-9,
           "by": actor_name, "at": now_iso()}
    sign = "+" if new > base else "−"
    if adj["auto"]:
        await db.sales_orders.update_one({"id": order_id}, {
            "$set": {"sample_payment_approved_amount": new, "updated_at": now_iso()},
            "$push": {"sample_payment_adjustments": adj,
                      "timeline": {"event": "sample_payment_auto_adjusted", "actor": actor_name, "at": now_iso(),
                                   "label": "Tagihan sample disesuaikan otomatis",
                                   "note": f"{rupiah(base)} → {rupiah(new)} ({sign}{qty_num_id(pct)}% ≤ toleransi {qty_num_id(tol)}%)"}}})
        return adj
    from services import so_approvals
    entry = so_approvals.make_approval(
        "pembayaran_sampel", required_role="finance",
        reason=(f"Panjang aktual mengubah tagihan sample {rupiah(base)} → {rupiah(new)} ({sign}{qty_num_id(pct)}% > toleransi "
                f"{qty_num_id(tol)}%) — perlu persetujuan ulang Finance/Admin Sample."),
        requested_by=actor_name, requested_by_id="", amount=new)
    await db.sales_orders.update_one({"id": order_id}, {
        "$set": {"sample_payment_status": "reapproval_required", "approval_required": True,
                 "required_approval_role": "finance", "updated_at": now_iso()},
        "$push": {"sample_payment_adjustments": adj, "pending_approvals": entry,
                  "timeline": {"event": "sample_payment_reapproval_required", "actor": actor_name, "at": now_iso(),
                               "label": "Tagihan sample berubah melewati toleransi — perlu persetujuan ulang",
                               "note": f"{rupiah(base)} → {rupiah(new)} ({sign}{qty_num_id(pct)}% > {qty_num_id(tol)}%)"}}})
    try:
        from services import notification_service as notif
        for role in ("finance", "sample_admin"):
            await notif.create_notification(
                notif_type="sample_payment_reapproval", ref=f"sample_reapprove:{order_id}:{role}:{new}",
                title=f"Persetujuan ulang bayar sample {o.get('number', '')}",
                body=f"{o.get('customer_name', '')} · {rupiah(base)} → {rupiah(new)} ({sign}{qty_num_id(pct)}%). Kiriman ditahan sampai disetujui.",
                severity="warning", link="sample-orders", entity_id=o.get("entity_id"), recipient_role=role)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[payment_after_reprice] notifikasi gagal diabaikan: %s", exc)
    return adj


async def cut_sample_task(task_id: str, payload: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    task = await db.wms_tasks.find_one({"id": task_id}, {"_id": 0})
    if not task:
        raise HTTPException(status_code=404, detail="Tugas tidak ditemukan")
    if task.get("task_subtype") != "sample_cut":
        raise HTTPException(status_code=400, detail="Tugas ini bukan permintaan potong sample")
    if task.get("status") == "scheduled":
        raise HTTPException(status_code=400, detail="Tugas pengambilan masih di-hold (terjadwal). Rilis dulu sebelum memotong.")
    if task.get("status") not in ("created", "picking") or float(task.get("picked_qty") or 0) > 0:
        raise HTTPException(status_code=409, detail=f"Sample sudah dipotong / tugas berstatus {task.get('status')}")
    order = await db.sales_orders.find_one({"id": task.get("order_id")}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan")
    requested = round(float(task.get("quantity") or 0), 2)
    take = round(float(payload.get("actual_length") or requested), 2)
    if take <= 0:
        raise HTTPException(status_code=400, detail="Panjang aktual potongan harus > 0")
    unit = task.get("unit") or "meter"
    roll = await _resolve_roll(task["product_id"], task.get("sku", ""), take, unit,
                               (payload.get("roll_id") or "").strip(), (payload.get("epc") or "").strip(),
                               entity_id=order.get("entity_id") or "", order_id=order["id"])
    from services.lingkup_gudang import wajib_di_gudang   # G3-A — roll yang dipotong ada di gudang tempat bekerja
    await wajib_di_gudang(actor, roll.get("warehouse_id"), "memotong roll di gudang ini")
    from services import registration_freeze as _rfz   # PREP-B K-OPN-03 — area beku pendaftaran awal
    await _rfz.assert_movable(action="potong sample", roll=roll)
    reason = (payload.get("reason") or "").strip()
    off_suggestion = bool(task.get("suggested_roll_id")) and roll["id"] != task.get("suggested_roll_id")
    if off_suggestion and not reason:
        raise HTTPException(status_code=400, detail={"code": "REASON_REQUIRED",
                            "message": f"Roll ini bukan saran FIFO ({task.get('suggested_roll_no')}). Isi alasan mengapa roll lain dipotong."})
    # INV-ATOMIC-01 — klaim tugas SEBELUM roll dipotong / SO ditulis.
    from services import niat as _niat
    klaim = await _saga.claim("wms_tasks", task_id, "sample_cut", precondition={"status": {"$in": ["created", "picking"]}}, actor=actor.get("name", ""), niat={
        "sisakan": roll.pop("sisakan", 0.0), "roll": {k: v for k, v in roll.items() if k not in ("status_history", "belah_tertunda")}, "take": take,
        "requested": requested, "unit": unit, "anak": new_id("roll"), "alokasi": new_id("alloc"), "epc": (payload.get("epc") or "").strip(),
        "alasan": reason if off_suggestion else "", "pelaku": _niat.pelaku(actor), "at": now_iso(), "potong": rincian_potong(order, task, take),
        "baris": baris_tugas(order, task)[0]})
    return await _niat.jalankan("wms_tasks", klaim, _tuntaskan_potong)


async def lanjutkan_potong(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    from services import niat as _niat
    return await _niat.teruskan("wms_tasks", doc, "sample_cut", _tuntaskan_potong)


async def _tuntaskan_potong(task: Dict[str, Any], n: Dict[str, Any]) -> Dict[str, Any]:
    """G7-T2 — semua tulisan sesudah klaim; potongan, alokasi, dan mutasinya ber-id tetap di niatnya, jadi aman diulang. Dulu server
    yang mati di tengahnya meninggalkan potongan yang tidak tercatat di pesanannya."""
    from services import niat as _niat
    from services.return_intake_service import catat_mutasi
    from services.roll_service import apply_remnant_rule, lahirkan_potongan   # FIX-3b (CUT-4) — satu aturan sisa potong SO & sample
    roll, take, unit, now, actor = n["roll"], n["take"], n["unit"], n["at"], n["pelaku"]
    roll = await harga_roll.terbaru(roll) or roll   # niatnya memuat roll yang dibaca sebelum tugasnya dikunci
    order = await db.sales_orders.find_one({"id": task["order_id"]}, {"_id": 0})
    child = {**roll, "id": n["anak"], "length_initial": take, "length_remaining": take, "status": "reserved",
             "reserved_ref": {"type": "sales_order", "id": order["id"]}, "earmarked_for": None,
             "is_remnant": False, "is_sample_cut": True, "sample_jenis": (n.get("potong") or {}).get("label", ""), "parent_roll_id": roll["id"], "parent_roll_no": roll.get("roll_no"),
             "created_at": now, "updated_at": now}
    tanda = tanda_belah(child, roll, order["id"])
    if not await db.inventory_rolls.find_one({"$or": [{"id": child["id"]}, {"id": roll["id"], "belah_tertunda.id": child["id"]}]}, {"_id": 1}):
        # FIX-3b (CUT-1, STM-OUT-6) — CAS terhadap PANJANG BEBAS (sisa − reservasi potong SO lain) dan pengurangan +
        # pembulatan dalam SATU update (pipeline) — dulu filter hanya sisa fisik lalu pembulatan ditulis terpisah tanpa CAS.
        if not await db.inventory_rolls.find_one_and_update(
                {"id": roll["id"], "status": "available", "active_movement": None, **harga_roll.syarat(roll),
                 **boleh_diambil(order["id"], order.get("customer_id")),   # PP-06 — sisihan toko lain tidak dipotong
                 "$expr": {"$gte": [{"$subtract": ["$length_remaining", {"$ifNull": ["$length_reserved", 0]}]}, take + n["sisakan"] - 0.001]}},
                [{"$set": {"length_remaining": {"$round": [{"$subtract": ["$length_remaining", take]}, 2]},
                           "length_initial": {"$round": [{"$subtract": [{"$ifNull": ["$length_initial", "$length_remaining"]}, take]}, 2]},
                           "belah_tertunda": {"$concatArrays": [{"$ifNull": ["$belah_tertunda", []]}, [{"$literal": tanda}]]},   # G7-T
                           "updated_at": now_iso()}}], projection={"_id": 0, "id": 1}):
            raise _niat.belum_berubah(HTTPException(status_code=409, detail=(
                "Roll baru saja dipakai proses lain / panjang bebasnya sudah dipesan pesanan lain — pindai ulang.")))
    await apply_remnant_rule(roll["id"], roll["product_id"], roll.get("owner_entity_id") or "", actor.get("name") or "")
    child = await lahirkan_potongan(child, roll, tanda["basis"])   # P-1: potongan lahir TANPA tag
    await catat_mutasi({
        "product_id": roll["product_id"], "warehouse_id": roll["warehouse_id"],
        "owner_entity_id": roll.get("owner_entity_id"), "movement_type": "sample_cut", "quantity": 0.0,
        "cut_length": take, "unit": unit, "roll_id": child["id"], "parent_roll_id": roll["id"], "qty_rolls": 1,
        "lot": roll.get("lot") or "", "lot_id": roll.get("lot_id") or "",
        "source_document": order["number"], "reference_id": order["id"], "timestamp": now, "created_by": actor.get("name", "")},
        (task["id"], child["id"], "potong"))
    await rebuild_balance(roll["product_id"], roll["warehouse_id"], roll.get("owner_entity_id") or order.get("entity_id"))

    urutan = n["baris"] if n.get("baris") is not None else baris_tugas(order, task)[0]
    payment_adj, langkah = None, task[_saga.LOCK].get("langkah") or {}
    if abs(take - n["requested"]) > 0.005 and not langkah.get("harga"):
        catatan = f"{task.get('product_name')}: {qty_num_id(n['requested'])} → {qty_num_id(take)} {unit} (roll {roll.get('roll_no')})"
        if any(e.get("event") == "qty_adjusted" and e.get("note") == catatan and str(e.get("at") or "") >= now for e in order.get("timeline") or []):
            await _segarkan_tagihan(order["id"], actor.get("name", ""))   # nilainya sudah tersimpan sebelum server mati
        else:
            await _reprice_order_line(order, task["product_id"], take, actor.get("name", ""), catatan, urutan)
        payment_adj = await payment_after_reprice(order["id"], actor.get("name", ""))   # F-15
        await _saga.catat("wms_tasks", task, harga=True)
    alloc = {"id": n["alokasi"], "product_id": roll["product_id"], "warehouse_id": roll["warehouse_id"],
             "quantity": take, "roll_ids": [child["id"]], "lots": [roll.get("lot")] if roll.get("lot") else [],
             "lot": roll.get("lot"), "source": "sample_cut"}
    await db.sales_orders.update_one({"id": order["id"], "allocations.id": {"$ne": alloc["id"]}}, {"$push": {"allocations": alloc}})
    # barang yang sama bisa dua baris contoh: yang ditandai baris tugas ini, dikenali dari jenis dan jumlahnya sesudah dihitung ulang
    baris = ((await db.sales_orders.find_one({"id": order["id"]}, {"_id": 0, "items": 1}) or {}).get("items") or []) if urutan is not None else []
    ciri = {k: baris[urutan].get(k) for k in ("sample_kind", "quantity")} if urutan is not None and urutan < len(baris) else {}
    await db.sales_orders.update_one(
        {"id": order["id"], "items": {"$elemMatch": {"product_id": task["product_id"], "is_sample": True, "child_roll_id": {"$in": [None, "", child["id"]]}, **ciri}}},
        {"$set": {"items.$.reserved_qty": take, "items.$.sample_cut_status": "cut", "items.$.cut_roll_id": roll["id"],
                  "items.$.cut_roll_no": roll.get("roll_no"), "items.$.child_roll_id": child["id"], "items.$.child_roll_no": child.get("roll_no"),
                  "items.$.cut_by": actor.get("name", ""), "items.$.cut_at": now,
                  "items.$.off_suggestion_reason": n["alasan"], "updated_at": now}})
    updated = task
    if task["status"] != "packing":
        updated = await pintu_status.ambil(
            "wms_tasks", {"id": task["id"], **_saga.milik(task)},
            {"$set": {"status": "packing", "picked_qty": take, "quantity": take, "roll_id": child["id"],
                      "allocation_id": alloc["id"], "warehouse_id": roll["warehouse_id"], "lot": roll.get("lot") or "",
                      "parent_roll_id": roll["id"], "parent_roll_no": roll.get("roll_no"), "child_roll_no": child.get("roll_no"),
                      "off_suggestion_reason": n["alasan"], "cut_by": actor.get("name", ""), "cut_at": now, "updated_at": now,
                      **({"sample_potong": n["potong"]} if n.get("potong") else {})},      # sejak ini tidak ikut berubah lagi
             "$push": {"scan_log": {"id": new_id("scan"), "scan_type": "cut", "actual_qty": take, "epc": n["epc"],
                                    "roll_id": roll["id"], "roll_no": roll.get("roll_no"), "actor": actor.get("name", ""), "timestamp": now}}},
            aktor=actor, catatan="Sample dipotong", hanya_dari=task["status"])
        if not updated:
            await _saga.tolak_kalah("wms_tasks", task["id"])
    from services.fulfillment_status import recompute_so_status
    await recompute_so_status(order["id"])
    parent = await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0, "length_remaining": 1}) or {}
    updated = safe_doc(updated)
    updated.pop(_saga.LOCK, None)
    return {"task": updated, "cut": {
        "cut_roll_no": roll.get("roll_no"), "child_roll_no": child.get("roll_no"), "child_roll_id": child["id"],
        "length": take, "unit": unit, "requested_length": n["requested"], "customer_name": order.get("customer_name"),
        "product_name": task.get("product_name"), "sku": task.get("sku"), "sales_order_number": order.get("number"), "sample_potong": n.get("potong"),
        "parent_remaining": round(float(parent.get("length_remaining") or 0), 2)}, "payment_adjustment": payment_adj}


async def cut_order_samples(order_id: str, warehouse_id: str, lines: List[Dict[str, Any]],
                            actor: Dict[str, Any]) -> Dict[str, Any]:
    """Trial 22 Okt (A2) — paket potong: potong SEMUA baris sample satu pesanan di satu gudang sekaligus (roll saran FIFO,
    panjang = diminta kecuali diisi). Dulu catalogue 9 warna = 9 tugas yang dipotong satu per satu. Tiap baris tetap
    berjejak sendiri (roll induk → roll anak); kegagalan satu baris tidak membatalkan baris lain."""
    flt: Dict[str, Any] = {"order_id": order_id, "task_subtype": "sample_cut", "status": {"$in": ["created", "picking"]},
                           "picked_qty": {"$in": [0, 0.0, None]}}
    if warehouse_id:
        flt["warehouse_id"] = warehouse_id
    tasks = await db.wms_tasks.find(flt, {"_id": 0}).to_list(200)
    want = {str(x.get("task_id")): x for x in lines or [] if x.get("task_id")}
    done, failed = [], []
    for t in tasks:
        if want and t["id"] not in want:
            continue
        body = {"roll_id": t.get("suggested_roll_id"),
                "actual_length": float((want.get(t["id"]) or {}).get("actual_length") or 0) or None}
        # Roll saran dicatat saat pesanan dibuat; bila kini sudah terikat pesanan lain / habis, pilih ulang FIFO di gudang
        # yang sama (alasan tercatat otomatis) — dulu baris itu gagal dan harus dipotong manual.
        cur = await db.inventory_rolls.find_one({"id": body["roll_id"]}, {"_id": 0, "status": 1, "length_remaining": 1})             if body["roll_id"] else None
        need = float(body["actual_length"] or t.get("quantity") or 0)
        if not cur or cur.get("status") != "available" or float(cur.get("length_remaining") or 0) < need:
            alt = await suggest_roll(t["product_id"], need, [t.get("entity_id")] if t.get("entity_id") else [],
                                     [t["warehouse_id"]] if t.get("warehouse_id") else None)
            if alt:
                body.update({"roll_id": alt["id"], "reason": f"Roll saran {t.get('suggested_roll_no') or '-'} sudah tidak "
                                                              f"tersedia — dipilih ulang FIFO ({alt.get('roll_no')})"})
            else:
                body["roll_id"] = ""
        if not body["roll_id"]:
            failed.append({"task_id": t["id"], "product_name": t.get("product_name", ""),
                           "error": "Tidak ada roll tersedia yang cukup panjang di gudang ini — potong manual (pindai roll)."})
            continue
        try:
            res = await cut_sample_task(t["id"], body, actor)
            done.append(res["cut"])
        except HTTPException as exc:
            d = exc.detail
            failed.append({"task_id": t["id"], "product_name": t.get("product_name", ""),
                           "error": d.get("message") if isinstance(d, dict) else str(d)})
    return {"cut": done, "failed": failed}
