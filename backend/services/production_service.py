"""R6.4 — Produksi In-House (BOM + Work Order).

Koleksi (prefix mfg_*, SCOPED per entitas):
- `mfg_boms` (bom_): resep produksi in-house MULTI-komponen.
    output_product_id + components[{material_product_id, qty_per_unit}] + overhead_per_unit (opsional).
    `qty_per_unit` = kebutuhan bahan per 1 unit (base_unit) output.
- `mfg_work_orders` (wo_): perintah kerja.
    complete = KONSUMSI roll bahan (FEFO, owner+gudang) → PRODUKSI roll barang jadi (Roll-as-SSOT).

GL-safe (invarian INV-GL-DRIFT / GL-3): bahan & barang jadi memakai akun Persediaan 1-1300 yang
sama, sehingga transformasi bahan NET-0 di GL (subledger roll sudah menyeimbangkan). Hanya OVERHEAD
(opsional) yang menambah nilai persediaan → Dr 1-1300 / Cr 5-1100 (Overhead Diserap). Idempotent per WO.

Valuasi: konsumsi bahan pada unit_cost roll (WAC/landed-inclusive) — identik dengan basis GL-3.
Barang jadi dinilai (Σ nilai bahan + overhead) / qty → dibawa sebagai unit_cost roll output.
"""
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from db import db
from core_utils import new_id, now_iso, safe_doc
from services import harga_roll
from services import atomic_claim
from services import roll_service
from services import roll_state as _rs   # FIX-10 (SSOT-1) — satu penulis status roll
from services import gl_service

EPS = 0.005

BOM_ACTIVE, BOM_INACTIVE = "active", "inactive"
BOM_STATUSES = (BOM_ACTIVE, BOM_INACTIVE)

WO_DRAFT, WO_RELEASED, WO_COMPLETED, WO_CANCELLED = "draft", "released", "completed", "cancelled"
#: PP-06 — `wms_tasks.source_type` antrean QC hasil produksi sendiri.
QC_PRODUKSI = "work_order"
WO_OPEN = (WO_DRAFT, WO_RELEASED)


def _r(v: Any) -> float:
    return round(float(v or 0), 2)


async def _product(pid: str) -> Dict[str, Any]:
    if not pid:
        return {}
    return await db.products.find_one({"id": pid}, {"_id": 0}) or {}


async def _warehouse(wid: str) -> Dict[str, Any]:
    if not wid:
        return {}
    return await db.warehouses.find_one({"id": wid}, {"_id": 0}) or {}


async def _gudang_siap(warehouse_id: str, entity_id: str) -> None:
    """G2-D — SPK produksi hanya di gudang yang masih dipakai dan melayani PT-nya (aturan yang sama dengan PO dan penerimaan)."""
    from services.warehouse_scope_service import assert_usable
    await assert_usable(warehouse_id, entity_id, action="dipakai produksi", field_label="Gudang produksi")


# ═══ Validasi komponen BOM ═══════════════════════════════════════════════════
async def _validate_components(comps_in: List[Dict[str, Any]], output_pid: str) -> List[Dict[str, Any]]:
    if not comps_in:
        raise ValueError("Minimal satu komponen bahan diperlukan.")
    out: List[Dict[str, Any]] = []
    seen = set()
    for c in comps_in:
        mpid = (c.get("material_product_id") or "").strip()
        if not mpid:
            raise ValueError("material_product_id komponen wajib diisi.")
        if mpid == output_pid:
            raise ValueError("Bahan komponen tidak boleh sama dengan produk output.")
        if mpid in seen:
            raise ValueError("Komponen bahan duplikat pada BOM.")
        mp = await _product(mpid)
        if not mp:
            raise ValueError(f"Produk bahan '{mpid}' tidak ditemukan.")
        qpu = _r(c.get("qty_per_unit"))
        if qpu <= 0:
            raise ValueError("qty_per_unit tiap komponen harus > 0.")
        seen.add(mpid)
        out.append({
            "material_product_id": mpid,
            "sku": mp.get("sku", ""),
            "name": mp.get("name", ""),
            "unit": mp.get("base_unit", "meter"),
            "qty_per_unit": qpu,
        })
    return out


# ═══ BOM CRUD ════════════════════════════════════════════════════════════════
def bom_code(sku: str, version: int) -> str:
    """M27 (pemilik 16 Nov: "kenapa perlu nama BOM?") — identitas BOM = produk hasil + versi, dibuat sistem."""
    return f"BOM {sku or 'produk'} v{int(version or 1)}"


async def _next_bom_version(entity_id: str, out_pid: str) -> int:
    last = await db.mfg_boms.find({"entity_id": entity_id, "output_product_id": out_pid}, {"_id": 0, "version": 1}) \
        .sort("version", -1).limit(1).to_list(1)
    return int((last[0].get("version") if last else 0) or 0) + 1


async def set_primary_bom(bom_id: str, scope: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """M27 — satu BOM UTAMA per produk hasil (per PT); Rute Produk & perintah kerja memakai BOM utama."""
    cur = await get_bom(bom_id, scope)
    if not cur:
        return None
    if str(cur.get("status") or BOM_ACTIVE) != BOM_ACTIVE:
        raise ValueError("Hanya BOM aktif yang bisa dijadikan utama.")
    await db.mfg_boms.update_many({"entity_id": cur.get("entity_id"), "output_product_id": cur.get("output_product_id"),
                                   "id": {"$ne": bom_id}}, {"$set": {"is_primary": False}})
    await db.mfg_boms.update_one({"id": bom_id}, {"$set": {"is_primary": True, "updated_at": now_iso()}})
    return await get_bom(bom_id, scope)


async def _ensure_primary(entity_id: str, out_pid: str) -> None:
    """Bila produk tidak punya BOM utama aktif, versi aktif terbaru menjadi utama."""
    if await db.mfg_boms.count_documents({"entity_id": entity_id, "output_product_id": out_pid,
                                         "status": BOM_ACTIVE, "is_primary": True}):
        return
    top = await db.mfg_boms.find({"entity_id": entity_id, "output_product_id": out_pid, "status": BOM_ACTIVE},
                                 {"_id": 0, "id": 1}).sort([("version", -1), ("created_at", -1)]).limit(1).to_list(1)
    if top:
        await db.mfg_boms.update_one({"id": top[0]["id"]}, {"$set": {"is_primary": True}})


async def primary_bom_for(entity_id: str, product_ids: List[str]) -> Optional[Dict[str, Any]]:
    """BOM aktif untuk produk hasil: utama dulu, lalu versi terbaru (dulu `find_one` sembarang)."""
    rows = await db.mfg_boms.find({"entity_id": entity_id, "status": BOM_ACTIVE, "output_product_id": {"$in": product_ids}},
                                  {"_id": 0}).sort([("is_primary", -1), ("version", -1), ("created_at", -1)]) \
        .limit(1).to_list(1)
    return rows[0] if rows else None


async def backfill_bom_versions() -> int:
    """M27 — BOM lama: beri versi per produk (urut dibuat) + kode sistem, dan tetapkan BOM utama. Idempoten."""
    todo = await db.mfg_boms.find({"version": {"$exists": False}}, {"_id": 0}).sort("created_at", 1).to_list(None)
    seen: Dict[Any, int] = {}
    for b in todo:
        key = (b.get("entity_id"), b.get("output_product_id"))
        if key not in seen:
            seen[key] = await _next_bom_version(*key) - 1
        seen[key] += 1
        await db.mfg_boms.update_one({"id": b["id"]}, {"$set": {
            "version": seen[key], "code": bom_code(b.get("output_sku", ""), seen[key])}})
    for ent, pid in seen:
        await _ensure_primary(ent, pid)
    return len(todo)


async def create_bom(payload: Dict[str, Any], entity_id: str, actor_name: str = "") -> Dict[str, Any]:
    out_pid = (payload.get("output_product_id") or "").strip()
    op = await _product(out_pid)
    if not op:
        raise ValueError("Produk output tidak ditemukan.")
    version = await _next_bom_version(entity_id, out_pid)
    code = bom_code(op.get("sku", ""), version)
    # M27 — nama tidak lagi diisi bebas: nama = kode sistem (field `name` dipertahankan untuk pembaca lama).
    name = code
    components = await _validate_components(payload.get("components") or [], out_pid)
    overhead = _r(payload.get("overhead_per_unit"))
    if overhead < 0:
        raise ValueError("overhead_per_unit tidak boleh negatif.")
    doc = {
        "id": new_id("bom"),
        "entity_id": entity_id,
        "name": name,
        "code": code,
        "version": version,
        "is_primary": False,
        "output_product_id": out_pid,
        "output_sku": op.get("sku", ""),
        "output_name": op.get("name", ""),
        "output_unit": op.get("base_unit", "meter"),
        "overhead_per_unit": overhead,
        "components": components,
        "status": BOM_ACTIVE,
        "notes": (payload.get("notes") or "").strip(),
        "created_by": actor_name,
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    await db.mfg_boms.insert_one(dict(doc))
    if payload.get("is_primary"):
        await set_primary_bom(doc["id"])
    else:
        await _ensure_primary(entity_id, out_pid)   # BOM pertama produk ini otomatis utama
    return safe_doc(await get_bom(doc["id"]) or doc)


async def list_boms(scope: Optional[Dict[str, Any]], status: Optional[str] = None,
                    output_product_id: Optional[str] = None) -> List[Dict[str, Any]]:
    q: Dict[str, Any] = {**(scope or {})}
    if status:
        q["status"] = status
    if output_product_id:
        q["output_product_id"] = output_product_id
    return await db.mfg_boms.find(q, {"_id": 0}).sort([("output_sku", 1), ("is_primary", -1), ("version", -1),
                                                       ("created_at", -1)]).to_list(None)


async def get_bom(bom_id: str, scope: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    return await db.mfg_boms.find_one({"id": bom_id, **(scope or {})}, {"_id": 0})


async def update_bom(bom_id: str, patch: Dict[str, Any],
                     scope: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    cur = await get_bom(bom_id, scope)
    if not cur:
        return None
    upd: Dict[str, Any] = {"updated_at": now_iso()}
    # M27 — nama/kode BOM dibuat sistem; `name` di patch diabaikan (tidak bisa diisi bebas lagi).
    if patch.get("notes") is not None:
        upd["notes"] = str(patch["notes"]).strip()
    if patch.get("status") is not None:
        if patch["status"] not in BOM_STATUSES:
            raise ValueError("status BOM harus 'active' atau 'inactive'.")
        upd["status"] = patch["status"]
    if patch.get("overhead_per_unit") is not None:
        ov = _r(patch["overhead_per_unit"])
        if ov < 0:
            raise ValueError("overhead_per_unit tidak boleh negatif.")
        upd["overhead_per_unit"] = ov
    if patch.get("components") is not None:
        upd["components"] = await _validate_components(patch["components"], cur["output_product_id"])
    if upd.get("status") == "inactive":
        upd["is_primary"] = False
    res = await db.mfg_boms.find_one_and_update(
        {"id": bom_id, **(scope or {})}, {"$set": upd}, return_document=True)
    if res:
        res.pop("_id", None)
        if patch.get("is_primary") and str(res.get("status") or BOM_ACTIVE) == BOM_ACTIVE:
            res = await set_primary_bom(bom_id, scope) or res
        else:
            await _ensure_primary(res.get("entity_id"), res.get("output_product_id"))
            res = await get_bom(bom_id, scope) or res
    return res


async def delete_bom(bom_id: str, scope: Optional[Dict[str, Any]] = None) -> bool:
    used = await db.mfg_work_orders.count_documents({"bom_id": bom_id, "status": {"$in": list(WO_OPEN)}})
    if used:
        raise ValueError("BOM dipakai Work Order yang masih terbuka — batalkan/selesaikan dulu.")
    res = await db.mfg_boms.delete_one({"id": bom_id, **(scope or {})})
    return res.deleted_count > 0


# ═══ Ketersediaan & rencana bahan ════════════════════════════════════════════
_FREE = {"$subtract": ["$length_remaining", {"$ifNull": ["$length_reserved", 0]}]}


def eligible_material_q(product_id: str, warehouse_id: str, owner_entity_id: str) -> Dict[str, Any]:
    """IX-11 — kontrak kelayakan bahan produksi: owner+gudang, available, TIDAK ditahan QC."""
    return {"product_id": product_id, "warehouse_id": warehouse_id, "owner_entity_id": owner_entity_id,
            "status": "available", **_rs.BEBAS, "length_remaining": {"$gt": 0}}


async def _available_qty(product_id: str, warehouse_id: str, owner_entity_id: str) -> float:
    """Panjang BEBAS (sisa − reservasi panjang) pada roll yang layak produksi, dan tidak lebih dari Tersedia gudang itu
    (G2-D — pintu saldo bersama: bahan yang dicadangkan untuk SPK makloon tidak dipakai produksi)."""
    from services.stock_figures import available_by_owner
    agg = await db.inventory_rolls.aggregate([
        {"$match": eligible_material_q(product_id, warehouse_id, owner_entity_id)},
        {"$group": {"_id": None, "total": {"$sum": {"$max": [_FREE, 0]}}}},
    ]).to_list(1)
    bebas = float(agg[0]["total"]) if agg else 0.0
    if bebas <= 0:
        return 0.0
    bersama = (await available_by_owner([product_id], [warehouse_id], semua_mutu=True)).get((product_id, owner_entity_id))
    return _r(min(bebas, bersama["qty"])) if bersama else 0.0   # tidak ada di pintu bersama (mis. gudang nonaktif) = tidak tersedia


def frozen_components(wo: Dict[str, Any]) -> List[Dict[str, Any]]:
    """GN-06 — resep yang DIBEKUKAN di WO (bukan BOM terbaru). WO lama: dari material_plan awal."""
    return wo.get("bom_components") or [
        {k: p.get(k) for k in ("material_product_id", "sku", "name", "unit", "qty_per_unit")}
        for p in (wo.get("material_plan") or [])]


async def _material_plan(bom: Dict[str, Any], planned_qty: float,
                         warehouse_id: str, entity_id: str) -> List[Dict[str, Any]]:
    plan: List[Dict[str, Any]] = []
    for c in bom.get("components", []):
        need = _r(c["qty_per_unit"] * planned_qty)
        avail = await _available_qty(c["material_product_id"], warehouse_id, entity_id)
        plan.append({
            "material_product_id": c["material_product_id"], "sku": c.get("sku", ""),
            "name": c.get("name", ""), "unit": c.get("unit", "meter"),
            "qty_per_unit": c["qty_per_unit"], "required_qty": need,
            "available_qty": avail, "sufficient": avail + EPS >= need,
        })
    return plan


# ═══ Nomor WO ════════════════════════════════════════════════════════════════
async def _next_wo_number(entity_id: Optional[str] = None) -> str:
    """KN-A12 — sequence ATOMIK bersama (find_one_and_update $inc), bukan 'nomor tertinggi + 1'.
    KP-T5 — `entity_id` = PT dokumennya (N1): bawaan tetap deret bersama; berlaku bila grup memilih per PT."""
    from core_utils import next_doc_number
    return await next_doc_number("mfg_work_orders", "wo_number", "WO-", width=5, entity_id=entity_id or None,
                                 scheme="shared", kind="wo")


# ═══ Work Order — CRUD & transisi ════════════════════════════════════════════
async def create_work_order(payload: Dict[str, Any], entity_id: str,
                            actor_name: str = "") -> Dict[str, Any]:
    bom = await get_bom((payload.get("bom_id") or "").strip(), {"entity_id": entity_id})
    if not bom:
        raise ValueError("BOM tidak ditemukan pada entitas ini.")
    if bom.get("status") != BOM_ACTIVE:
        raise ValueError("BOM non-aktif tidak bisa dijadikan Work Order.")
    planned_qty = _r(payload.get("planned_qty"))
    if planned_qty <= 0:
        raise ValueError("Jumlah produksi (planned_qty) harus > 0.")
    warehouse_id = (payload.get("warehouse_id") or "").strip()
    wh = await _warehouse(warehouse_id)
    if not wh:
        raise ValueError("Gudang produksi tidak ditemukan.")
    await _gudang_siap(warehouse_id, entity_id)
    from services.placement_rules import tolak_bila_melanggar   # ATURAN-GUDANG — hasilnya lahir di gudang ini, jadi dinilai sebelum perintah kerjanya dibuat
    await tolak_bila_melanggar(warehouse_id, [{"product_id": bom["output_product_id"], "owner_entity_id": entity_id}], saran="Pilih gudang lain.")
    plan = await _material_plan(bom, planned_qty, warehouse_id, entity_id)
    doc = {
        "id": new_id("wo"),
        "wo_number": await _next_wo_number(entity_id),   # KP-T5 — PT dokumen (N1)
        "entity_id": entity_id,
        "bom_id": bom["id"],
        "bom_name": bom.get("code") or bom.get("name", ""),
        "output_product_id": bom["output_product_id"],
        "output_sku": bom.get("output_sku", ""),
        "output_name": bom.get("output_name", ""),
        "output_unit": bom.get("output_unit", "meter"),
        "warehouse_id": warehouse_id,
        "warehouse_name": wh.get("name", ""),
        "planned_qty": planned_qty,
        "overhead_per_unit": _r(bom.get("overhead_per_unit")),
        "bom_components": [dict(c) for c in bom.get("components", [])],
        "bom_version_at": bom.get("updated_at") or bom.get("created_at", ""),
        "material_plan": plan,
        "status": WO_DRAFT,
        "notes": (payload.get("notes") or "").strip(),
        "consumed": [],
        "produced_roll_ids": [],
        "produced_qty": 0.0,
        "material_cost": 0.0,
        "overhead_cost": 0.0,
        "total_cost": 0.0,
        "unit_cost": 0.0,
        "je_id": "",
        "created_by": actor_name,
        "created_at": now_iso(),
        "released_at": "",
        "completed_at": "",
    }
    await db.mfg_work_orders.insert_one(dict(doc))
    return safe_doc(doc)


async def list_work_orders(scope: Optional[Dict[str, Any]], status: Optional[str] = None,
                           bom_id: Optional[str] = None) -> List[Dict[str, Any]]:
    q: Dict[str, Any] = {**(scope or {})}
    if status:
        q["status"] = status
    if bom_id:
        q["bom_id"] = bom_id
    return await db.mfg_work_orders.find(q, {"_id": 0}).sort("created_at", -1).to_list(2000)


async def get_work_order(wo_id: str, scope: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    wo = await db.mfg_work_orders.find_one({"id": wo_id, **(scope or {})}, {"_id": 0})
    if wo and wo.get("status") in WO_OPEN:
        # refresh ketersediaan (informatif) atas resep BEKU WO
        wo["material_plan"] = await _material_plan({"components": frozen_components(wo)}, wo.get("planned_qty", 0),
                                                   wo.get("warehouse_id", ""), wo.get("entity_id", ""))
        if wo["status"] == WO_RELEASED:
            wo["roll_bahan"] = await _roll_bahan(wo)
    return wo


async def _roll_bahan(wo: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    """PP-06 (PG-1047) — roll yang boleh dipakai per bahan, yang tertua dulu: petugas menandai roll yang memang dipakainya."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    for c in frozen_components(wo):
        rows = await db.inventory_rolls.find(
            eligible_material_q(c["material_product_id"], wo.get("warehouse_id", ""), wo.get("entity_id", "")),
            {"_id": 0, "id": 1, "roll_no": 1, "lot": 1, "bin_code": 1, "unit": 1, "length_remaining": 1, "length_reserved": 1}
        ).sort([("created_at", 1), ("length_remaining", -1)]).to_list(300)   # daftar: pilihan roll bahan di layar, yang tertua dulu
        out[c["material_product_id"]] = [{**r, "bebas": _r(float(r.get("length_remaining") or 0) - float(r.get("length_reserved") or 0))}
                                         for r in rows if float(r.get("length_remaining") or 0) - float(r.get("length_reserved") or 0) > EPS]
    return out


async def release_work_order(wo_id: str, scope: Optional[Dict[str, Any]] = None,
                             actor_name: str = "") -> Dict[str, Any]:
    wo = await db.mfg_work_orders.find_one({"id": wo_id, **(scope or {})}, {"_id": 0})
    if not wo:
        raise ValueError("Work Order tidak ditemukan.")
    if wo["status"] == WO_RELEASED:
        return wo
    if wo["status"] != WO_DRAFT:
        raise ValueError(f"Work Order status '{wo['status']}' tidak bisa dirilis.")
    await _gudang_siap(wo["warehouse_id"], wo["entity_id"])
    comps = frozen_components(wo)
    plan = await _material_plan({"components": comps}, wo["planned_qty"], wo["warehouse_id"], wo["entity_id"])
    res = await db.mfg_work_orders.update_one(
        {"id": wo_id, "status": WO_DRAFT, atomic_claim.LOCK: {"$exists": False}},
        {"$set": {"status": WO_RELEASED, "bom_components": comps, "material_plan": plan,
                  "released_at": now_iso(), "released_by": actor_name, "updated_at": now_iso()}})
    if res.modified_count != 1:
        raise HTTPException(status_code=409, detail="Work Order berubah bersamaan — muat ulang layar.")
    return await db.mfg_work_orders.find_one({"id": wo_id}, {"_id": 0})


async def cancel_work_order(wo_id: str, scope: Optional[Dict[str, Any]] = None,
                            actor_name: str = "", reason: str = "") -> Dict[str, Any]:
    wo = await db.mfg_work_orders.find_one({"id": wo_id, **(scope or {})}, {"_id": 0})
    if not wo:
        raise ValueError("Work Order tidak ditemukan.")
    if wo["status"] == WO_CANCELLED:
        return wo
    if wo["status"] == WO_COMPLETED:
        raise ValueError("Work Order yang sudah selesai tidak bisa dibatalkan.")
    res = await db.mfg_work_orders.update_one(
        {"id": wo_id, "status": {"$in": list(WO_OPEN)}, atomic_claim.LOCK: {"$exists": False}},
        {"$set": {"status": WO_CANCELLED, "cancel_reason": reason, "cancelled_by": actor_name,
                  "cancelled_at": now_iso(), "updated_at": now_iso()}})
    if res.modified_count != 1:
        raise HTTPException(status_code=409, detail="Work Order sedang diselesaikan/berubah — tidak bisa dibatalkan sekarang.")
    return await db.mfg_work_orders.find_one({"id": wo_id}, {"_id": 0})


# ═══ Konsumsi roll bahan (FEFO) — mirror cycle_count (Roll-as-SSOT safe) ══════
class MaterialShortage(Exception):
    """Stok layak berkurang di tengah konsumsi (balapan/hold) — kontribusi operasi ini dibalik."""


async def _consume_material(product_id: str, warehouse_id: str, owner_entity_id: str,
                            need: float, wo_id: str, op_id: str, pilihan: Optional[List[str]] = None) -> Tuple[float, float, List[str]]:
    """GN-06/IX-11 — kurangi roll layak (FEFO) sebesar `need` dengan CAS panjang BEBAS per roll.

    Tiap potongan dicatat sebagai movement ber-`operation_id` (dasar kompensasi/resume).
    Return (qty, nilai, lot_ids_bahan); kurang → MaterialShortage (pemanggil membalik operasi).
    `pilihan` (PP-06) = hanya roll-roll ini, menurut urutan yang ditandai petugas.
    """
    need = _r(need)
    if need <= EPS:
        return 0.0, 0.0, []
    q = {**eligible_material_q(product_id, warehouse_id, owner_entity_id), **({"id": {"$in": pilihan}} if pilihan else {})}
    consumed_qty, value, lot_ids = 0.0, 0.0, []
    from services import hak_roll   # G5-B — yang sudah tiba untuk pesanan yang menunggu bukan bahan produksi
    hak = await hak_roll.hitung([product_id], owner_entity_id)
    dipakai: Dict[str, float] = {}
    for _attempt in range(3):
        # W2-024 — iterasi kursor UTUH (tanpa cap 5000); postcondition consumed==need di bawah.
        cursor = db.inventory_rolls.find(q, {"_id": 0}).sort(
            [("created_at", 1), ("length_remaining", -1)])
        if pilihan:
            cursor = _urut_pilihan(await cursor.to_list(None), pilihan)
        async for r in cursor:
            if need - consumed_qty <= EPS:
                break
            free = float(r.get("length_remaining") or 0) - float(r.get("length_reserved") or 0)
            sisih = hak.lain(r["id"])
            take = round(min(free - sisih, need - consumed_qty), 2)
            if take <= EPS:
                continue
            uc = harga_roll.satuan(r)
            # G3 V3-PROD-01 — WRITE-AHEAD: movement `pending` lahir SEBELUM roll dikurangi; CAS roll
            # menulis penanda `op_marks` di update yang SAMA → recovery tahu pasti efek mana yang terjadi.
            mov_id = new_id("mov")
            await db.inventory_movements.insert_one({
                "id": mov_id, "product_id": product_id, "warehouse_id": warehouse_id,
                "owner_entity_id": owner_entity_id, "movement_type": "production_consume",
                "quantity": -take, "unit": r.get("unit", "meter"), "lot": r.get("lot", ""),
                "lot_id": r.get("lot_id", ""), "roll_id": r["id"], "unit_cost": uc,
                "qty_rolls": 1, "source_document": wo_id, "operation_id": op_id, "timestamp": now_iso(),
                "pending": True, "wal": True,
            })
            stages = [{"$set": {"length_remaining": {"$round": [{"$subtract": ["$length_remaining", take]}, 2]},
                                "op_marks": {"$concatArrays": [{"$ifNull": ["$op_marks", []]}, [mov_id]]},
                                "updated_at": now_iso()}}]
            if float(r.get("length_remaining") or 0) - take <= EPS:
                # FIX-10 (SSOT-1) — roll HABIS → `consumed` lewat roll_state (CAS panjang persis seperti dibaca supaya
                # keputusan "habis" sama dengan hasil tulisan; dulu `$cond` di pipeline tanpa jejak status).
                won = await _rs.transition(
                    r["id"], "consumed", from_=q["status"], action="production_consume",
                    reason=f"bahan produksi terpakai habis ({wo_id})", ref={"type": "work_order", "id": wo_id},
                    extra_filter={**{k: v for k, v in q.items() if k not in ("status", "id")},
                                  "length_remaining": r["length_remaining"], "$expr": {"$gte": [_FREE, take + sisih - EPS]}, **harga_roll.syarat(r)},
                    pipeline=stages, rebuild=False, return_doc=True,
                    projection={"_id": 0, "id": 1})   # saldo dibangun ulang sesudah putaran
            else:
                won = await db.inventory_rolls.find_one_and_update(
                    {**q, "id": r["id"], "$expr": {"$gte": [_FREE, take + sisih - EPS]}, **harga_roll.syarat(r)},
                    stages, projection={"_id": 0, "id": 1})
            if not won:
                await db.inventory_movements.delete_one({"id": mov_id, "pending": True})
                continue  # roll berubah/di-hold bersamaan — dicoba lagi di putaran berikut
            await db.inventory_movements.update_one({"id": mov_id}, {"$unset": {"pending": ""}})
            value += take * uc
            if r.get("lot_id") and r["lot_id"] not in lot_ids:
                lot_ids.append(r["lot_id"])
            consumed_qty = round(consumed_qty + take, 2)
            dipakai[r["id"]] = round(dipakai.get(r["id"], 0.0) + take, 2)
        if need - consumed_qty <= EPS:
            break
    await roll_service.rebuild_balance(product_id, warehouse_id, owner_entity_id)
    if need - consumed_qty > EPS:
        raise MaterialShortage(f"Stok bahan {product_id} tidak cukup saat dikonsumsi: butuh {need:g}, "
                               f"terambil {consumed_qty:g} (dipakai proses lain/ditahan QC).")
    if hak.bagian and not await hak_roll.masih_boleh(product_id, owner_entity_id, dipakai):
        raise MaterialShortage(f"Stok bahan {product_id} baru saja diambil proses lain dan sisanya untuk pesanan yang menunggu.")
    return round(consumed_qty, 2), round(value, 2), lot_ids


async def _urut_pilihan(rows: List[Dict[str, Any]], pilihan: List[str]):
    for r in sorted(rows, key=lambda r: pilihan.index(r["id"])):
        yield r


async def reconcile_pending_consumes(op_id: str) -> None:
    """G3 V3-PROD-01 — movement `pending` sisa crash: penanda di roll ada → efek terjadi (lunasi);
    tidak ada → efek tak pernah terjadi (hapus movement)."""
    async for m in db.inventory_movements.find({"operation_id": op_id, "movement_type": "production_consume",
                                                "pending": True}, {"_id": 0, "id": 1, "roll_id": 1}):
        if await db.inventory_rolls.find_one({"id": m["roll_id"], "op_marks": m["id"]}, {"_id": 1}):
            await db.inventory_movements.update_one({"id": m["id"]}, {"$unset": {"pending": ""}})
        else:
            await db.inventory_movements.delete_one({"id": m["id"], "pending": True})


async def _restore_consumed(m: Dict[str, Any], op_id: str, flt: Dict[str, Any], sets: Dict[str, Any]) -> int:
    """FIX-10 (SSOT-1) — kembalikan panjang bahan; roll yang sempat `consumed` (habis) kembali `available` lewat
    roll_state (CAS + jejak). Dulu satu pipeline `$cond` status. Hasil: jumlah roll yang ditulis (0/1)."""
    cur = await db.inventory_rolls.find_one(flt, {"_id": 0, "status": 1})
    if not cur:
        return 0
    if cur.get("status") == "consumed":
        n = await _rs.transition(m["roll_id"], "available", from_="consumed", action="production_reverse",
                                 reason=f"operasi produksi dibalik ({op_id}) — bahan kembali",
                                 ref={"type": "production_operation", "id": op_id},
                                 extra_filter={k: v for k, v in flt.items() if k != "id"},
                                 pipeline=[{"$set": sets}], rebuild=False)   # saldo segmen dibangun pemanggil
        if n:
            return n
    res = await db.inventory_rolls.update_one({**flt, "status": {"$ne": "consumed"}}, [{"$set": sets}])
    return res.modified_count


async def reverse_operation(op_id: str) -> float:
    """Balik HANYA kontribusi operasi `op_id`. G3 V3-PROD-02 — restore roll + cabut penanda `op_marks`
    dalam SATU update ber-syarat penanda; movement baru ditandai reversed SESUDAH itu, sehingga retry
    setelah gagal di tahap mana pun tidak melewatkan restore dan tidak menggandakannya."""
    await reconcile_pending_consumes(op_id)
    restored, segs = 0.0, set()
    async for m in db.inventory_movements.find(
            {"operation_id": op_id, "movement_type": "production_consume", "reversed": {"$ne": True}}, {"_id": 0}):
        qty = -float(m["quantity"])
        if not m.get("wal"):  # movement lama (sebelum write-ahead) — pola lama, satu kali lewat klaim reversed
            mark = await db.inventory_movements.update_one(
                {"id": m["id"], "reversed": {"$ne": True}}, {"$set": {"reversed": True, "reversed_at": now_iso()}})
            if mark.modified_count != 1:
                continue
            await _restore_consumed(m, op_id, {"id": m["roll_id"]},
                                    {"length_remaining": {"$round": [{"$add": ["$length_remaining", qty]}, 2]}})
        else:
            n = await _restore_consumed(m, op_id, {"id": m["roll_id"], "op_marks": m["id"]}, {
                "length_remaining": {"$round": [{"$add": ["$length_remaining", qty]}, 2]},
                "op_marks": {"$filter": {"input": "$op_marks", "as": "t", "cond": {"$ne": ["$$t", m["id"]]}}}, "updated_at": now_iso()})
            if n != 1:
                qty = 0.0  # penanda sudah dicabut oleh percobaan sebelumnya — restore sudah terjadi
        # restore sudah pasti terjadi tepat sekali → movement pembalik (id deterministik) + tandai reversed
        await db.inventory_movements.update_one(
            {"id": f"rev_{m['id']}"},
            {"$setOnInsert": {
                **{k: m.get(k) for k in ("product_id", "warehouse_id", "owner_entity_id", "unit", "lot", "lot_id",
                                         "roll_id", "unit_cost", "source_document", "operation_id")},
                "id": f"rev_{m['id']}", "movement_type": "production_consume_reversal",
                "quantity": -float(m["quantity"]), "qty_rolls": 1, "reverses": m["id"],
                "timestamp": now_iso()}}, upsert=True)
        await db.inventory_movements.update_one({"id": m["id"]}, {"$set": {"reversed": True, "reversed_at": now_iso()}})
        restored += qty
        segs.add((m["product_id"], m["warehouse_id"], m["owner_entity_id"]))
    for seg in segs:
        await roll_service.rebuild_balance(*seg)
    return round(restored, 2)


# ═══ Selesaikan WO — konsumsi bahan → produksi barang jadi ═══════════════════
async def lanjutkan_selesai(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    """G7-T2 — hasil produksi yang servernya mati di tengah: bahan yang sempat terambil dikembalikan dulu, lalu dihitung dari awal."""
    from services import niat as _niat

    async def kerja(wo: Dict[str, Any], n: Dict[str, Any]) -> Dict[str, Any]:
        comp = wo.get("completion") or {}
        if comp.get("op_id") and comp.get("stage") not in ("consumed", "output", "done"):
            await reverse_operation(comp["op_id"])
        return await complete_work_order(wo["id"], None, **n["isian"])
    return await _niat.teruskan("mfg_work_orders", doc, "complete", kerja)


def _isian_hasil(wo: Dict[str, Any], hasil: Optional[List[float]], bahan: Optional[List[Dict[str, Any]]]) -> Tuple[List[float], Dict[str, Dict[str, Any]]]:
    """PP-06 (PG-416, PG-1047) — panjang tiap roll jadi, dan pemakaian tiap bahan: `{product_id: {qty, roll_ids}}`. Kosong = menurut rencana."""
    roll_jadi = [_r(x) for x in hasil or []] or [_r(wo["planned_qty"])]
    if any(x <= EPS for x in roll_jadi):
        raise ValueError("Panjang setiap roll hasil harus lebih dari nol. Hapus baris yang kosong.")
    if len(roll_jadi) > 200:
        raise ValueError("Paling banyak 200 roll hasil sekali selesai.")
    pakai: Dict[str, Dict[str, Any]] = {}
    isi = {b["material_product_id"]: b for b in bahan or []}
    for c in frozen_components(wo):
        b = isi.pop(c["material_product_id"], {})
        qty = _r(c["qty_per_unit"] * _r(wo["planned_qty"])) if b.get("qty") in (None, "") else _r(b["qty"])
        if qty <= EPS:
            raise ValueError(f"Jumlah {c.get('name') or 'bahan'} yang dipakai harus lebih dari nol.")
        pakai[c["material_product_id"]] = {"qty": qty, "roll_ids": list(dict.fromkeys(b.get("roll_ids") or []))}
    if isi:
        raise ValueError("Ada bahan yang bukan bagian resep perintah kerja ini. Muat ulang lalu isi lagi.")
    return roll_jadi, pakai


async def _pilihan_cukup(wo: Dict[str, Any], c: Dict[str, Any], pakai: Dict[str, Any]) -> None:
    """Roll bahan yang ditandai petugas masih bebas dan panjangnya cukup; sebabnya kalimat yang sama dengan layar lain."""
    from services import pemegang_roll
    rows = await db.inventory_rolls.find({"id": {"$in": pakai["roll_ids"]}}, {"_id": 0}).to_list(None)
    sebagian = [r["id"] for r in rows if r.get("status") == "available"]   # sebagian panjangnya boleh sudah dipesan: sisanya dihitung di bawah
    for kelompok, lewat in (([r for r in rows if r["id"] not in sebagian], ()), ([r for r in rows if r["id"] in sebagian], ("makloon", "pesanan", "dokumen", "pindah"))):
        if sebab := await pemegang_roll.alasan(kelompok, abaikan=lewat):
            raise ValueError(sebab)
    layak = {r["id"] async for r in db.inventory_rolls.find(
        {**eligible_material_q(c["material_product_id"], wo["warehouse_id"], wo["entity_id"]), "id": {"$in": pakai["roll_ids"]}}, {"_id": 0, "id": 1})}
    if kurang := [r for r in pakai["roll_ids"] if r not in layak]:
        no = next((r.get("roll_no") for r in rows if r["id"] == kurang[0]), kurang[0])
        raise ValueError(f"Roll {no} tidak bisa dipakai: bukan bahan ini di gudang produksinya, atau sudah tidak tersedia. Pilih roll lain.")
    bebas = _r(sum(float(r.get("length_remaining") or 0) - float(r.get("length_reserved") or 0) for r in rows))
    if bebas + EPS < pakai["qty"]:
        raise ValueError(f"Roll {c.get('name') or 'bahan'} yang ditandai hanya {bebas:g} {c.get('unit', '')}, sedangkan yang dipakai {pakai['qty']:g}. "
                         "Tandai roll lain juga, atau perbaiki jumlahnya.")


async def _buka_qc(wo: Dict[str, Any], roll_ids: List[str], actor_name: str) -> Dict[str, Any]:
    """PP-06 (PG-416) — hasil produksi sendiri masuk antrean QC yang sama dengan barang datang: satu tugas dan satu SPK Inspeksi. Aman diulang."""
    from services import inbound_qc_common as iqc
    tid = f"wms_{wo['id']}"
    rolls = await db.inventory_rolls.find({"id": {"$in": roll_ids}}, {"_id": 0}).to_list(None)
    await db.inventory_rolls.update_many({"id": {"$in": roll_ids}, "status": "quarantine"}, {"$set": {"qc_task_id": tid, "updated_at": now_iso()}})
    qty = _r(sum(float(r.get("length_remaining") or 0) for r in rolls))
    wh = await db.warehouses.find_one({"id": wo["warehouse_id"]}, {"_id": 0, "name": 1, "city": 1}) or {}
    await db.wms_tasks.update_one({"id": tid}, {"$setOnInsert": {
        "id": tid, "entity_id": wo["entity_id"], "owner_entity_id": wo["entity_id"], "flow_type": "inbound", "source_type": QC_PRODUKSI,
        "task_subtype": "production_output", "wo_id": wo["id"], "wo_number": wo.get("wo_number", ""), "supplier_name": "Produksi sendiri",
        "po_id": "", "po_number": "", "product_id": wo["output_product_id"], "product_name": wo.get("output_name", ""), "sku": wo.get("output_sku", ""),
        "unit": wo.get("output_unit") or (rolls[0].get("unit") if rolls else ""), "warehouse_id": wo["warehouse_id"],
        "warehouse_name": wh.get("name", ""), "warehouse_city": wh.get("city", ""), "expected_rolls": len(rolls), "qty_rolls": len(rolls),
        "quantity": qty, "received_qty": qty, "expected_qty": qty, "quarantine_qty": qty, "lot": rolls[0].get("lot", "") if rolls else "",
        "lot_ids": sorted({r.get("lot_id") for r in rolls if r.get("lot_id")}), "status": "qc_pending", "stages": ["qc_pending", "completed"],
        "qc_status": "pending", "scan_log": [], "escalation": None, "bin_id": "", "batch": "", "roll_id": "",
        "created_by": actor_name, "created_at": now_iso(), "updated_at": now_iso()}}, upsert=True)
    task = await db.wms_tasks.find_one({"id": tid}, {"_id": 0})
    return {"task_id": tid, **await iqc.ensure_inspection(task, {"name": actor_name, "id": ""})}


async def complete_work_order(wo_id: str, scope: Optional[Dict[str, Any]] = None, actor_name: str = "",
                              hasil: Optional[List[float]] = None, bahan: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """GN-06/IX-11 — klaim WO (released, tanpa kunci) → konsumsi CAS (resep beku, bahan layak) →
    output → JE, tiap tahap durable di `completion` sehingga retry melanjutkan, bukan menggandakan.
    PP-06 — `hasil` = panjang tiap roll jadi yang sungguh keluar dari mesin; `bahan` = jumlah dan roll bahan yang sungguh dipakai. Kosong =
    menurut rencana. Hasilnya menunggu QC bila `purchasing.qc_on_receipt` menyala, sama dengan barang PO dan makloon."""
    wo = await db.mfg_work_orders.find_one({"id": wo_id, **(scope or {})}, {"_id": 0})
    if not wo:
        raise ValueError("Work Order tidak ditemukan.")
    if wo["status"] == WO_COMPLETED:
        return wo  # idempotent
    if wo["status"] == WO_CANCELLED:
        raise ValueError("Work Order dibatalkan — tidak bisa diselesaikan.")
    if wo["status"] == WO_DRAFT:
        raise ValueError("Work Order masih draft — rilis dulu agar resep & rencana bahan dibekukan.")
    comps = frozen_components(wo)
    if not comps:
        raise ValueError("Work Order tidak punya resep bahan yang dibekukan.")
    entity_id, warehouse_id = wo["entity_id"], wo["warehouse_id"]
    # PK-37 (K-03) — PERIKSA periode buku hari ini sebelum klaim & konsumsi bahan (HTTP 409; ValueError = 400 di router).
    from services.book_date import periksa_periode_dokumen_409
    await periksa_periode_dokumen_409(entity_id, None, jenis="hasil produksi")
    roll_jadi, pakai = _isian_hasil(wo, hasil, bahan)
    produced = _r(sum(roll_jadi))
    stage = (wo.get("completion") or {}).get("stage", "")

    if stage not in ("consumed", "output"):
        await _gudang_siap(warehouse_id, entity_id)
        for c in comps:  # fail-fast 400 sebelum klaim & mutasi
            need = pakai[c["material_product_id"]]["qty"]
            if pakai[c["material_product_id"]]["roll_ids"]:
                await _pilihan_cukup(wo, c, pakai[c["material_product_id"]])
            avail = await _available_qty(c["material_product_id"], warehouse_id, entity_id)
            if avail + EPS < need:
                from services import hak_roll   # G5-B — sebutkan pesanan yang berhak atas selebihnya
                hak = await hak_roll.hitung([c["material_product_id"]], entity_id)
                if untuk := [b["roll_id"] for b in hak.bagian if b["warehouse_id"] == warehouse_id]:
                    raise hak_roll.galat_jumlah(hak, untuk, avail, need, c.get("unit", ""))
                raise ValueError(f"Stok bahan {c.get('name') or c['material_product_id']} tidak cukup: "
                                 f"butuh {need:g} {c.get('unit', '')}, tersedia {avail:g} (roll ditahan QC/dipesan tidak dihitung).")

    wo = await atomic_claim.claim("mfg_work_orders", wo_id, "complete", precondition={"status": WO_RELEASED},
                                  actor=actor_name, niat={"isian": {"actor_name": actor_name, "hasil": roll_jadi, "bahan": [
                                      {"material_product_id": k, **v} for k, v in pakai.items()]}})
    comp = dict(wo.get("completion") or {})
    try:
        if comp.get("stage") not in ("consumed", "output"):
            if comp.get("op_id"):
                await reverse_operation(comp["op_id"])  # sisa percobaan yang mati di tengah konsumsi
            comp = {"op_id": new_id("wop"), "stage": "consuming", "started_at": now_iso()}
            await db.mfg_work_orders.update_one({"id": wo_id}, {"$set": {"completion": comp}})
            consumed: List[Dict[str, Any]] = []
            try:
                for c in comps:
                    need = pakai[c["material_product_id"]]["qty"]
                    qty, val, lots_in = await _consume_material(c["material_product_id"], warehouse_id, entity_id, need, wo_id,
                                                                comp["op_id"], pakai[c["material_product_id"]]["roll_ids"])
                    consumed.append({"material_product_id": c["material_product_id"], "sku": c.get("sku", ""),
                                     "name": c.get("name", ""), "unit": c.get("unit", "meter"),
                                     "qty": qty, "value": round(val, 2), "lot_ids": lots_in})
            except MaterialShortage as exc:
                await reverse_operation(comp["op_id"])
                await db.mfg_work_orders.update_one({"id": wo_id}, {"$unset": {"completion": "", atomic_claim.LOCK: ""}})
                raise HTTPException(status_code=409, detail=f"{exc} Tidak ada stok yang berubah.") from exc
            from services import inbound_qc_common as iqc
            comp.update({"stage": "consumed", "consumed": consumed, "qc": await iqc.qc_on_receipt_enabled(entity_id)})
            await db.mfg_work_orders.update_one({"id": wo_id}, {"$set": {"completion": comp}})

        consumed = comp["consumed"]
        material_cost = round(sum(float(c["value"]) for c in consumed), 2)
        material_lot_ids: List[str] = []
        for c in consumed:
            material_lot_ids.extend([lot for lot in c.get("lot_ids", []) if lot not in material_lot_ids])
        overhead_cost = round(_r(wo.get("overhead_per_unit")) * produced, 2)
        total_cost = round(material_cost + overhead_cost, 2)
        unit_cost = round(total_cost / produced, 4)

        ada = await db.inventory_rolls.find_one({"acquired.via": "production_output", "acquired.ref_id": wo_id}, {"_id": 0, "id": 1, "lot": 1}, sort=[("id", 1)]) or {}
        lot, pertama = ada.get("lot") or "", ada.get("id") or f"roll_{wo_id}"
        rolls: List[Dict[str, Any]] = []
        for i, panjang in enumerate(roll_jadi):
            # G7-T2 — id tetap: diteruskan sesudah server mati menuntaskan roll yang sama, beserta mutasi dan saldonya
            r = await roll_service.create_inbound_roll(
                wo["output_product_id"], warehouse_id, entity_id, panjang, roll_id=f"roll_{wo_id}_{i + 1}" if i else pertama,
                acquired_via="production_output", ref_id=wo_id, created_by=actor_name or "System", lot=lot,
                unit_cost=unit_cost, lot_source="production", status="quarantine" if comp.get("qc") else "available",
                lot_source_ref={"type": "work_order", "id": wo_id, "number": wo.get("wo_number", "")},
                parent_lot_ids=material_lot_ids)
            lot = lot or r.get("lot") or ""      # semua roll satu perintah kerja satu lot
            rolls.append(r)
        roll = rolls[0]
        comp.update({"stage": "output", "roll_id": roll["id"], "roll_ids": [r["id"] for r in rolls]})
        await db.mfg_work_orders.update_one({"id": wo_id}, {"$set": {"completion": comp}})
        if comp.get("qc"):
            comp["qc_tugas"] = await _buka_qc(wo, comp["roll_ids"], actor_name)

        je = await gl_service.post_production_output(
            wo_id=wo_id, entity_id=entity_id, overhead=overhead_cost, label=wo.get("wo_number", ""))
        if not je and overhead_cost > EPS:
            je = await db.journal_entries.find_one(
                {"source_type": "production_output", "source_id": wo_id}, {"_id": 0, "id": 1})
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 — kunci dibiarkan (terlihat di Kunci Saga), retry melanjutkan tahap
        await atomic_claim.mark_failed("mfg_work_orders", wo_id, str(exc))
        raise

    await db.mfg_work_orders.update_one({"id": wo_id}, atomic_claim.finish_set({
        "status": WO_COMPLETED, "consumed": consumed, "completion": {**comp, "stage": "done"},
        "produced_roll_ids": comp["roll_ids"], "produced_qty": produced, "qc": comp.get("qc_tugas") or {},
        "output_lot_id": roll.get("lot_id", ""), "output_lot_number": roll.get("lot", ""),
        "input_lot_ids": material_lot_ids,
        "material_cost": material_cost, "overhead_cost": overhead_cost,
        "total_cost": total_cost, "unit_cost": unit_cost,
        "je_id": (je or {}).get("id", ""), "completed_by": actor_name,
        "completed_at": now_iso(), "updated_at": now_iso()}))
    return await db.mfg_work_orders.find_one({"id": wo_id}, {"_id": 0})


# ═══ Ringkasan (dashboard produksi) ══════════════════════════════════════════
async def summary(scope: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    q = {**(scope or {})}
    wos = await db.mfg_work_orders.find(q, {"_id": 0}).to_list(5000)
    by_status: Dict[str, int] = {}
    produced_value = 0.0
    produced_qty = 0.0
    for w in wos:
        by_status[w.get("status", "?")] = by_status.get(w.get("status", "?"), 0) + 1
        if w.get("status") == WO_COMPLETED:
            produced_value += _r(w.get("total_cost"))
            produced_qty += _r(w.get("produced_qty"))
    boms = await db.mfg_boms.count_documents(q)
    return {
        "boms": boms,
        "work_orders": len(wos),
        "by_status": by_status,
        "completed": by_status.get(WO_COMPLETED, 0),
        "open": by_status.get(WO_DRAFT, 0) + by_status.get(WO_RELEASED, 0),
        "produced_qty": round(produced_qty, 2),
        "produced_value": round(produced_value, 2),
        "generated_at": now_iso(),
    }
