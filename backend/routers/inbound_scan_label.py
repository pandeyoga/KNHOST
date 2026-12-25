"""FASE SL — Penerimaan berbasis SCAN LABEL SUPPLIER (Scan – Konfirmasi – Tempel – Bin).

Prinsip: manusia hanya mengonfirmasi/mengoreksi PENGUKURAN FISIK; semua IDENTITAS
(nomor roll supplier, lot, kode barang, warna, produk, bin) datang dari scan + master.
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request
from pymongo import ReturnDocument

from core_utils import DEFAULT_ENTITY_ID, now_iso, safe_doc
from db import db
from services import pintu_status
from dependencies import audit, require_permission
from entity_scope import assert_entity_access, entity_ctx, resolve_scope_ids
from schemas_scan_label import (ConfirmMeasureIn, LabelPatternIn, LabelPatternTestIn,
                                PutawayIn, ScanLabelIn, TagRfidIn)
from services import label_decoder_service as ldec

router = APIRouter(prefix="/api")

from services.receiving_roll_service import (  # noqa: E402 — GRN Fase 1: satu sumber helper
    from_meter as _from_meter, receiving_cfg as _receiving_cfg, to_meter as _to_meter)
from services.inbound_complete_service import grade_or_400 as _grade_or_400  # noqa: E402


async def _tolerance_pct(entity_id: str) -> float:
    # KF-T3 — kunci ditulis utuh (sama dengan `receiving_cfg`): pemeriksa kesehatan pengaturan memindai badan pembacanya.
    from services.config_resolver import value_of
    return float(await value_of("receiving.label_variance_tolerance_percent", {"entity_id": entity_id or ""}) or 0)


async def _load_task(task_id: str, request: Request, perm: str = "update") -> Dict[str, Any]:
    await require_permission(request, "wms", perm)
    task = safe_doc(await db.wms_tasks.find_one({"id": task_id}, {"_id": 0}))
    if not task:
        raise HTTPException(status_code=404, detail="Inbound task tidak ditemukan")
    assert_entity_access(task, "wms_tasks", await entity_ctx(request))
    if task.get("flow_type") != "inbound":
        raise HTTPException(status_code=400, detail="Task ini bukan inbound task")
    return task


def _roll_view(r: Dict[str, Any]) -> Dict[str, Any]:
    unit = r.get("unit") or "meter"
    length = float(r.get("length_initial") or 0)
    length_m = _to_meter(length, unit)
    r["length_m"] = round(length_m, 2)
    r["length_yd"] = round(_from_meter(length_m, "yard"), 2)
    return safe_doc(r)


async def _attach_epc(rolls: List[Dict[str, Any]]) -> None:
    ids = [r.get("rfid_tag_id") for r in rolls if r.get("rfid_tag_id")]
    tags = {t["id"]: t.get("epc", "") for t in await db.rfid_tags.find(
        {"id": {"$in": ids}}, {"_id": 0, "id": 1, "epc": 1}).to_list(len(ids) or 1)} if ids else {}
    for r in rolls:
        r["rfid_epc"] = tags.get(r.get("rfid_tag_id") or "", "")


# ═══════════════════════════════════════════════════════════════════════════
# POLA LABEL SUPPLIER (master)
# ═══════════════════════════════════════════════════════════════════════════
@router.get("/suppliers/{supplier_id}/label-pattern")
async def get_label_pattern(supplier_id: str, request: Request) -> Dict[str, Any]:
    await require_permission(request, "supplier", "view")
    sup = await db.suppliers.find_one({"id": supplier_id}, {"_id": 0, "label_pattern": 1, "name": 1, "entity_id": 1})
    if not sup:
        raise HTTPException(status_code=404, detail="Supplier tidak ditemukan")
    assert_entity_access(sup, "suppliers", await entity_ctx(request))   # P18 AUTH-02 IDOR
    return {"supplier_id": supplier_id, "supplier_name": sup.get("name", ""),
            "pattern": ldec.normalize_pattern(sup.get("label_pattern")),
            "formats": list(ldec.FORMATS), "fields": list(ldec.FIELDS),
            "default_gs1_ai_map": ldec.DEFAULT_GS1_MAP}


@router.put("/suppliers/{supplier_id}/label-pattern")
async def put_label_pattern(supplier_id: str, payload: LabelPatternIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "supplier", "update")
    sup = await db.suppliers.find_one({"id": supplier_id}, {"_id": 0, "id": 1, "entity_id": 1})
    if not sup:
        raise HTTPException(status_code=404, detail="Supplier tidak ditemukan")
    assert_entity_access(sup, "suppliers", await entity_ctx(request))   # FIX-1 (G-SCOPE-01) — supplier PT lain
    pattern = ldec.normalize_pattern(payload.model_dump())
    await db.suppliers.update_one({"id": supplier_id},
                                  {"$set": {"label_pattern": pattern, "updated_at": now_iso()}})
    await audit(actor["name"], "supplier_label_pattern_updated", "supplier", supplier_id, pattern)
    return {"supplier_id": supplier_id, "pattern": pattern}


@router.post("/suppliers/label-pattern/test")
async def test_label_pattern(payload: LabelPatternTestIn, request: Request) -> Dict[str, Any]:
    """Uji 'scan contoh' — murni decoder, tidak menulis apa pun."""
    await require_permission(request, "supplier", "view")
    try:
        decoded = ldec.decode(payload.raw, payload.pattern.model_dump() if payload.pattern else None)
    except ldec.LabelDecodeError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "decoded": decoded}


# ═══════════════════════════════════════════════════════════════════════════
# SCAN LABEL → roll `receiving`
# ═══════════════════════════════════════════════════════════════════════════
@router.get("/inbound/tasks/{task_id}/scanned-rolls")
async def list_scanned_rolls(task_id: str, request: Request) -> Dict[str, Any]:
    task = await _load_task(task_id, request, "view")
    rolls = await db.inventory_rolls.find({"grn_task_id": task_id}, {"_id": 0}).sort("created_at", 1).to_list(500)
    po = await db.purchase_orders.find_one({"id": task.get("po_id")}, {"_id": 0, "supplier_id": 1, "entity_id": 1}) or {}
    sup = await db.suppliers.find_one({"id": po.get("supplier_id", "")}, {"_id": 0, "label_pattern": 1, "name": 1}) or {}
    wh = await db.warehouses.find_one({"id": task.get("warehouse_id")}, {"_id": 0}) or {}
    from services.location_service import flatten_bins
    bins = [{"id": b["bin_id"], "code": b.get("code", ""), "rack": b.get("rack", ""), "zone": b.get("zone", ""),
             "level": b.get("level", ""), "path": b.get("path", ""), "function": b.get("function")}
            for b in flatten_bins(wh)]
    scanned = [r for r in rolls if r.get("status") == "receiving" or r.get("scan_source")]
    await _attach_epc(scanned)
    product = await db.products.find_one({"id": task.get("product_id")}, {"_id": 0, "name": 1, "sku": 1}) or {}
    from services import supplier_item_service as sis
    pattern_items = await sis.label_pattern_candidates(
        supplier_id=po.get("supplier_id", ""), product_id=task.get("product_id", ""),
        entity_id=po.get("entity_id") or task.get("entity_id") or "")
    return {
        "task_id": task_id, "rolls": [_roll_view(r) for r in scanned],
        "product_name": product.get("name", ""), "sku": product.get("sku", ""),
        "count": len(scanned),
        "sum_task_qty": round(sum(float(r.get("declared_task_qty") or 0) if not r.get("measure_confirmed")
                                  else float(r.get("actual_task_qty") or r.get("declared_task_qty") or 0)
                                  for r in scanned), 2),
        "tolerance_pct": await _tolerance_pct(po.get("entity_id") or task.get("entity_id") or ""),
        "label_pattern": ldec.normalize_pattern(sup.get("label_pattern")),
        # FASE SL — pola khusus per Barang Supplier (dicoba lebih dulu saat scan)
        "item_label_patterns": [{"supplier_item_id": it["id"], "supplier_sku": it["supplier_sku"],
                                 "format": (it.get("label_pattern") or {}).get("format", "auto")}
                                for it in pattern_items],
            "supplier_name": sup.get("name", ""), "supplier_id": po.get("supplier_id", ""), "bins": bins,
    }


@router.post("/inbound/tasks/{task_id}/scan-label")
async def scan_label(task_id: str, payload: ScanLabelIn, request: Request) -> Dict[str, Any]:
    """Decode label → cocokkan Supplier Item → validasi PO → roll `receiving` (idempoten)."""
    actor = await require_permission(request, "wms", "update")
    task = await _load_task(task_id, request)
    # FIX-3a (B2a FLW-IN-01) — daftar-izin status asal (dulu daftar-larang: `qc_rejected`/`escalated` lolos sampai CAS).
    from services import inbound_task_state as _its
    _its.assert_can(task, "scan_label")
    from services.receiving_roll_service import create_label_roll, resolve_label_input
    from services.goods_receipt_service import guard_legacy_receiving
    await guard_legacy_receiving(task)
    li = await resolve_label_input(task, payload.raw, payload.manual)
    manual, decoded = payload.manual, li["decoded"]
    res = await create_label_roll(task=task, decoded=decoded, sitem=li["sitem"], product=li["product"], po=li["po"],
                                  sup=li["sup"], supplier_id=li["supplier_id"],
                                  owner_entity_id=li["owner_entity_id"], actor=actor, manual=manual)
    return {"roll": _roll_view(res["roll"]), "task": res["task"], "decoded": decoded}


@router.post("/inbound/rolls/{roll_id}/confirm-measure")
async def confirm_measure(roll_id: str, payload: ConfirmMeasureIn, request: Request) -> Dict[str, Any]:
    """Hanya panjang/berat AKTUAL & grade; selisih vs deklarasi > toleransi → flag QC."""
    actor = await require_permission(request, "wms", "update")
    roll = safe_doc(await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0}))
    if not roll or not roll.get("grn_task_id"):
        raise HTTPException(status_code=404, detail="Roll hasil scan tidak ditemukan")
    task = await _load_task(roll["grn_task_id"], request)
    if roll.get("status") != "receiving":
        raise HTTPException(status_code=400, detail="Roll sudah masuk stok — ukuran dikoreksi lewat penyesuaian stok.")
    if roll.get("grn_id"):   # KN-E08 — roll GRN diukur ulang dari layar GRN (sebelum rekonsiliasi)
        raise HTTPException(status_code=409, detail="Roll ini milik Kedatangan Barang (GRN) — ukur ulang dari layar GRN.")
    from services.goods_receipt_service import guard_legacy_receiving
    await guard_legacy_receiving(task)
    if payload.grade:
        payload.grade = _grade_or_400(payload.grade)
    tol = await _tolerance_pct(roll.get("owner_entity_id") or "")
    base_unit = roll.get("unit") or "meter"
    task_unit = task.get("unit") or base_unit
    decl_len = float(roll.get("declared_length") or 0)
    decl_wt = float(roll.get("declared_weight_kg") or 0)
    act_len = decl_len if payload.actual_length is None else float(payload.actual_length)
    act_wt = decl_wt if payload.actual_weight_kg is None else float(payload.actual_weight_kg)
    if act_len <= 0 and act_wt <= 0:
        raise HTTPException(status_code=400, detail="Panjang atau berat aktual harus lebih dari 0.")

    def _pct(a: float, d: float) -> Optional[float]:
        return None if d <= 0 else round(abs(a - d) / d * 100, 2)

    var_len, var_wt = _pct(act_len, decl_len), _pct(act_wt, decl_wt)
    worst = max([v for v in (var_len, var_wt) if v is not None] or [0.0])
    flagged = worst > tol
    variance = {"length_declared": decl_len, "length_actual": act_len, "length_pct": var_len,
                "weight_declared": decl_wt, "weight_actual": act_wt, "weight_pct": var_wt,
                "tolerance_pct": tol, "flagged": flagged,
                "message": (f"Selisih label vs aktual {worst:g}% > toleransi {tol:g}% — masuk QC."
                            if flagged else "Dalam toleransi."), "confirmed_by": actor["name"],
                "confirmed_at": now_iso()}
    from services.receiving_roll_service import conv_qty, uom_engine
    product = await db.products.find_one({"id": roll.get("product_id")}, {"_id": 0}) or {"base_unit": base_unit}
    new_task_qty = round(act_wt if task_unit.lower() == "kg"
                         else conv_qty(product, act_len, base_unit, task_unit, await uom_engine()), 2)  # IX-13
    prev_task_qty = float(roll.get("actual_task_qty") if roll.get("actual_task_qty") is not None
                          else roll.get("declared_task_qty") or 0)
    upd = {"length_initial": round(act_len, 2), "length_remaining": round(act_len, 2),
           "weight_kg": round(act_wt, 3), "secondary_measures": {"kg": round(act_wt, 3)} if act_wt > 0 else None,
           "grade": payload.grade or roll.get("grade") or "A", "defects": list(payload.defects or []),
           "measure_confirmed": True, "label_variance": variance, "needs_qc": flagged,
           "actual_task_qty": new_task_qty, "updated_at": now_iso()}
    # INV-ATOMIC-01 — CAS: roll wajib masih 'receiving' & ukuran aktual seperti yang dibaca;
    # selisih ke tugas ditulis $inc (bukan $set hasil baca) supaya konfirmasi paralel tak saling timpa.
    updated = await db.inventory_rolls.find_one_and_update(
        {"id": roll_id, "status": "receiving", "actual_task_qty": roll.get("actual_task_qty")},
        {"$set": upd}, projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not updated:
        raise HTTPException(status_code=409, detail="Roll sudah dikonfirmasi/berubah oleh proses lain. Muat ulang.")
    await _attach_epc([updated])
    delta = round(new_task_qty - prev_task_qty, 2)
    t_upd: Dict[str, Any] = {"updated_at": now_iso()}
    t_inc: Dict[str, Any] = {}
    if delta:
        new_recv = round(float(task.get("received_qty") or 0) + delta, 2)
        t_inc["received_qty"] = delta
        from services.config_service import get_effective_settings
        _s = await get_effective_settings(roll.get("owner_entity_id") or None)
        _tol_recv = float((_s.get("purchasing", {}) or {}).get("receive_tolerance_percent", 2.0) or 0)
        _exp = float(task.get("expected_qty") or 0)
        if _exp > 0 and new_recv >= _exp * (1 - _tol_recv / 100):
            t_upd["status"], t_upd["quantity"] = "qc_check", new_recv
        elif task.get("status") == "qc_check":
            t_upd["status"] = "receiving"
    if flagged:
        t_upd["needs_review"] = True
        t_upd["label_variance_flagged"] = int(task.get("label_variance_flagged") or 0) + 1
    _t_ops: Dict[str, Any] = {"$set": t_upd}
    if t_inc:
        _t_ops["$inc"] = t_inc
    task_after = await pintu_status.ambil(
        "wms_tasks", {"id": task["id"], "status": {"$in": ["waiting_goods", "receiving", "qc_check"]}}, _t_ops,
        projection={"_id": 0})
    await audit(actor["name"], "inbound_confirm_measure", "inventory_roll", roll_id, variance,
                "FASE SL — konfirmasi ukuran aktual vs label supplier")
    return {"roll": _roll_view(updated), "task": safe_doc(task_after)}


@router.post("/inbound/rolls/{roll_id}/putaway")
async def putaway_scanned_roll(roll_id: str, payload: PutawayIn, request: Request) -> Dict[str, Any]:
    """Scan bin tujuan (dari master zona/rak/bin) — bukan ketik."""
    actor = await require_permission(request, "wms", "update")
    roll = safe_doc(await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0}))
    if not roll or not roll.get("grn_task_id"):
        raise HTTPException(status_code=404, detail="Roll hasil scan tidak ditemukan")
    task = await _load_task(roll["grn_task_id"], request)
    from services import location_scope
    from services import placement_rules as pr
    from services.location_service import place_roll
    await location_scope.assert_warehouse(actor, task["warehouse_id"], "menempatkan roll di gudang ini")
    wh = await db.warehouses.find_one({"id": task["warehouse_id"]}, {"_id": 0}) or {}
    node = pr.resolve_bin(wh, payload.bin_id or payload.bin_code)   # P02 DEV-F01 — resolver bersama modern/legacy
    if not node:
        raise HTTPException(status_code=400, detail=(
            f"Bin '{payload.bin_code or payload.bin_id}' tidak ada di master gudang {wh.get('name', task['warehouse_id'])}. "
            f"Scan label bin yang terpasang di rak."))
    if roll.get("status") != "receiving":
        raise HTTPException(status_code=409, detail="Roll sudah bukan tahap penerimaan — tidak bisa dialokasikan bin.")
    roll = {**roll, "warehouse_id": roll.get("warehouse_id") or task["warehouse_id"]}
    ov = {"reason": payload.override_reason} if (payload.override_reason or "").strip() else None
    placed = await place_roll(roll, wh, node, actor=actor, override=ov, cas={"status": "receiving"},
                              extra_set={"journey.stage": "putaway", "journey.updated_at": now_iso()},
                              extra_status_ok=("receiving",))
    found = {**node["bin"], "zone": node["zone"].get("name", ""), "rack": node["rack"].get("name", ""),
             "level": (node["level"] or {}).get("name", ""), "path": node["path"]}
    updated = safe_doc(await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0}))
    await _attach_epc([updated])
    await db.wms_tasks.update_one({"id": task["id"]}, {"$set": {"bin_id": found["id"], "updated_at": now_iso()}})
    await audit(actor["name"], "inbound_putaway_bin", "inventory_roll", roll_id,
                {"bin_id": found["id"], "bin_code": found.get("code", ""), "capacity_override": placed.get("capacity_override")})
    return {"roll": _roll_view(updated), "bin": found}


@router.post("/inbound/rolls/{roll_id}/tag")
async def tag_scanned_roll(roll_id: str, payload: TagRfidIn, request: Request) -> Dict[str, Any]:
    """Tautkan EPC RFID ke roll hasil scan (EPC sistem, atau EPC yang dibaca handheld/printer)."""
    actor = await require_permission(request, "wms", "scan")
    roll = safe_doc(await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0}))
    if not roll or not roll.get("grn_task_id"):
        raise HTTPException(status_code=404, detail="Roll hasil scan tidak ditemukan")
    ctx = await entity_ctx(request)
    from services import location_scope
    await location_scope.assert_dokumen(ctx, "inventory_rolls", roll_id, "memasang tag pada roll di gudang ini")   # P1-G
    from services import rfid_service as _rfid
    tag = await _rfid.encode_tag(roll_id, resolve_scope_ids(ctx, None), payload.epc or None, actor["name"])
    # Paket B (20 Des) — asal EPC dicatat: EPC dari handheld = chip lain → label RFID ber-EPC sama tidak pernah dicetak
    epc_source = "manual" if payload.epc else "system"
    await db.rfid_tags.update_one({"id": tag["id"]}, {"$set": {"epc_source": epc_source}})
    await audit(actor["name"], "rfid_tag_encoded", "rfid_tag", tag["id"],
                {"epc": tag["epc"], "roll_id": roll_id, "source": "inbound_scan_label", "epc_source": epc_source})
    updated = safe_doc(await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0}))
    updated["rfid_epc"] = tag["epc"]
    return {"roll": _roll_view(updated), "tag": tag}


@router.delete("/inbound/rolls/{roll_id}/scan")
async def undo_scan(roll_id: str, request: Request) -> Dict[str, Any]:
    """Batalkan scan yang salah (hanya roll `receiving`, sebelum GR ditutup)."""
    actor = await require_permission(request, "wms", "update")
    roll = safe_doc(await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0}))
    if not roll or roll.get("status") != "receiving":
        raise HTTPException(status_code=400, detail="Hanya roll yang masih 'receiving' yang bisa dibatalkan.")
    task = await _load_task(roll["grn_task_id"], request)
    if roll.get("grn_id"):
        raise HTTPException(status_code=409, detail="Roll ini milik Kedatangan Barang (GRN) — batalkan dari layar GRN.")
    from services.receiving_roll_service import undo_receiving_roll
    t = await undo_receiving_roll(roll, task)
    await audit(actor["name"], "inbound_scan_undone", "wms_task", task["id"],
                {"roll_no": roll.get("roll_no"), "supplier_roll_no": roll.get("supplier_roll_no")})
    return {"task": safe_doc(t)}


@router.get("/inbound/scan-label/stats")
async def scan_label_stats(request: Request, supplier_id: str = "") -> List[Dict[str, Any]]:
    """% roll yang labelnya tidak terbaca (manual override) & selisih label vs aktual per supplier."""
    await require_permission(request, "wms", "view")
    match: Dict[str, Any] = {"scan_source": {"$exists": True, "$ne": None}}
    if supplier_id:
        match["supplier_id"] = supplier_id
    rows = await db.inventory_rolls.aggregate([
        {"$match": match},
        {"$group": {"_id": {"supplier_id": "$supplier_id", "supplier_name": "$supplier_name"},
                    "total": {"$sum": 1},
                    "manual": {"$sum": {"$cond": [{"$ifNull": ["$manual_override", False]}, 1, 0]}},
                    "flagged": {"$sum": {"$cond": [{"$eq": ["$label_variance.flagged", True]}, 1, 0]}},
                    "confirmed": {"$sum": {"$cond": [{"$eq": ["$measure_confirmed", True]}, 1, 0]}}}},
        {"$sort": {"total": -1}},
    ]).to_list(200)
    return [{"supplier_id": r["_id"].get("supplier_id", ""), "supplier_name": r["_id"].get("supplier_name", ""),
             "total_rolls": r["total"], "manual_override": r["manual"],
             "manual_pct": round(r["manual"] / r["total"] * 100, 1) if r["total"] else 0,
             "variance_flagged": r["flagged"],
             "variance_pct": round(r["flagged"] / r["total"] * 100, 1) if r["total"] else 0,
             "confirmed": r["confirmed"]} for r in rows]
