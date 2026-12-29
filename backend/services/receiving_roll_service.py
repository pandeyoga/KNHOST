"""Kelahiran roll `receiving` saat penerimaan (GRN Fase 1: dipindah dari `routers/inbound_scan_label.py`).

Dua masukan:
- **label** (`create_label_roll`) — angka DEKLARASI dari label supplier; aktual dikonfirmasi belakangan.
- **hitung manual** (`create_counted_roll`) — angka AKTUAL dari timbangan/meteran; deklarasi kosong
  (dipakai layar Hitung GRN, Fase 2).
Keduanya menempel ke tugas inbound lewat CAS yang sama (`attach_roll_to_task`) + kompensasi saga.
"""
import logging
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from pymongo import ReturnDocument

import domain_registry as _dr
from core_utils import DEFAULT_ENTITY_ID, new_id, now_iso, safe_doc
from db import db
from services import pintu_status
from services.hitung_lantai import bisa_disatukan, lot_tertulis
from services.uom_service import METER_PER_YARD
from dependencies import audit

_LEN_FACTOR = {"meter": 1.0, "m": 1.0, "yard": METER_PER_YARD, "yd": METER_PER_YARD}


def to_meter(qty: float, unit: str) -> float:
    return float(qty or 0) * _LEN_FACTOR.get((unit or "meter").lower(), 1.0)


def from_meter(qty_m: float, unit: str) -> float:
    return float(qty_m or 0) / _LEN_FACTOR.get((unit or "meter").lower(), 1.0)


_to_meter, _from_meter = to_meter, from_meter


async def uom_engine():
    """IX-13 — faktor kanonik (uom_conversions + aturan pasangan) untuk semua hitung qty penerimaan."""
    from services.uom_rules_service import load_pair_rules
    from services.uom_service import load_fixed_factors
    return await load_fixed_factors(), await load_pair_rules()


def conv_qty(product: Dict[str, Any], qty: float, from_u: str, to_u: str, eng) -> float:
    """Konversi kanonik; unit tanpa faktor → 400 (bukan fallback identitas)."""
    from services.uom_service import convert
    return convert(product, float(qty or 0), from_u, to_u, eng[0], precision=6, pair_rules=eng[1])


async def receiving_cfg(key: str, entity_id: str) -> Any:
    """Kunci `receiving.*` HANYA lewat resolver (GRN Fase 0.2)."""
    from services.config_resolver import value_of
    return await value_of(f"receiving.{key}", {"entity_id": entity_id or ""})


_receiving_cfg = receiving_cfg


async def toleransi_label(entity_id: str) -> float:
    # KF-T3 — kunci ditulis utuh (sama dengan `receiving_cfg`): pemeriksa kesehatan pengaturan memindai badan pembacanya.
    from services.config_resolver import value_of
    return float(await value_of("receiving.label_variance_tolerance_percent", {"entity_id": entity_id or ""}) or 0)


async def build_receiving_roll(task: Dict[str, Any], product: Dict[str, Any], owner_entity_id: str,
                               actor: Dict[str, Any], *, length_base: float, weight_kg: float, lot: str,
                               supplier_lot: str, dye_lot: str, grade: str, supplier_id: str, supplier_name: str,
                               extra: Dict[str, Any]) -> Dict[str, Any]:
    """Susun + simpan roll `receiving` (+ RFID otomatis best-effort). `extra` = field khusus sumber."""
    from services.roll_service import next_roll_no
    task_id = task["id"]
    base_unit = product.get("base_unit") or "meter"
    # Audit dual name (22 Okt) — kode/nama/warna barang VERSI SUPPLIER ikut ke roll (label, stok, retur ke supplier).
    # Dulu hanya lot supplier & nama pemasok; kode barang supplier baru ada bila label supplier dipindai.
    sup_ident = {"supplier_sku": task.get("supplier_sku") or "", "supplier_item_name": task.get("supplier_item_name") or "",
                 "supplier_color": task.get("supplier_color") or ""}
    if supplier_id and not all(sup_ident.values()):
        si = await db.supplier_items.find_one({"supplier_id": supplier_id, "product_id": task["product_id"],
                                               "status": {"$ne": "inactive"}},
                                              {"_id": 0, "supplier_sku": 1, "supplier_item_name": 1, "supplier_color": 1}) or {}
        sup_ident = {k: v or si.get(k, "") for k, v in sup_ident.items()}
    roll_doc = {
        "id": new_id("roll"), "roll_no": await next_roll_no(),
        "product_id": task["product_id"], "owner_entity_id": owner_entity_id,
        "ownership_type": "internal", "consignor_ref": None,
        "warehouse_id": task["warehouse_id"], "bin_id": None, "bin_code": "",
        "lot": lot, "lot_id": "",
        "supplier_lot": supplier_lot, "dye_lot": dye_lot,
        "batch": task.get("batch") or "",
        "length_initial": length_base, "length_remaining": length_base, "unit": base_unit,
        "weight_kg": round(weight_kg, 3), "weight_unit": "kg",
        "secondary_measures": {"kg": round(weight_kg, 3)} if weight_kg > 0 else None,
        "grade": grade, "defects": [],
        **_dr.roll_domain_snapshot(product),
        "status": "receiving", "qc_task_id": None, "tracking_mode": "barcode",
        "earmarked_for": None, "location_type": "warehouse_bin", "reserved_ref": None,
        "unit_cost": None, "base_unit_cost": None, "landed_cost_total": 0.0, "landed_cost_refs": [],
        "acquired": {"via": "inbound", "ref_id": task.get("po_id") or task_id, "date": now_iso()},
        "supplier_id": supplier_id, "supplier_name": supplier_name, **sup_ident,
        "po_id": task.get("po_id") or "", "po_number": task.get("po_number", ""),
        "grn_task_id": task_id, "received_date": now_iso(),
        "vendor_bill_id": "", "supplier_invoice_no": "", "rfid_tag_id": None, "is_remnant": False,
        **extra,
        "journey": {"stage": "receiving", "routing": "store", "updated_at": now_iso()},
        "created_at": now_iso(), "updated_at": now_iso(),
        "created_by": actor.get("id") or "system", "created_by_name": actor["name"],
    }
    await db.inventory_rolls.insert_one(dict(roll_doc))

    # FASE SL — RFID Auto-Tag: EPC lahir bersama roll (best-effort; gagal → petugas tag manual).
    roll_doc["rfid_epc"] = ""
    if bool(await receiving_cfg("auto_rfid_on_scan", owner_entity_id)):
        try:
            from services import rfid_service as _rfid
            _tag = await _rfid.encode_tag(roll_doc["id"], [owner_entity_id], actor_name=actor["name"])
            roll_doc["rfid_tag_id"], roll_doc["tracking_mode"], roll_doc["rfid_epc"] = _tag["id"], "rfid", _tag["epc"]
        except HTTPException as exc:
            logging.getLogger(__name__).warning("Auto-RFID roll %s gagal: %s", roll_doc["roll_no"], exc.detail)
    return roll_doc


async def attach_roll_to_task(task: Dict[str, Any], roll_doc: Dict[str, Any], *, task_qty: float, over: bool,
                              tol_close: float, supplier_lot: str, actor: Dict[str, Any],
                              scan_entry_extra: Dict[str, Any], audit_extra: Dict[str, Any]) -> Dict[str, Any]:
    """CAS tugas inbound (+$inc received_qty & qty_rolls_scanned); kalah → roll dihapus (kompensasi) + 409."""
    task_id = task["id"]
    expected = float(task.get("expected_qty") or 0)
    new_received = round(float(task.get("received_qty") or 0) + task_qty, 2)
    # INV-ATOMIC-01 — received_qty & qty_rolls_scanned di-$inc (bukan $set nilai yang dibaca
    # tadi) supaya dua pemindai pada satu tugas tidak saling menimpa; status berprasyarat hidup.
    upd: Dict[str, Any] = {
        "updated_at": now_iso(),
        "over_receipt": bool(over), "receive_within_tolerance": not over,
        "receive_mode": "scan_label",
    }
    _inc: Dict[str, Any] = {"received_qty": task_qty, "qty_rolls_scanned": 1}
    if not task.get("supplier_lot") and supplier_lot:
        upd["supplier_lot"] = supplier_lot
    if task["status"] == "waiting_goods":
        upd["status"] = "receiving"
    if expected > 0 and new_received >= expected * (1 - tol_close / 100):
        upd["status"] = "qc_check"
    scan_entry = {"id": new_id("scan"), "actual_qty": task_qty,
                  "lot": supplier_lot, "roll_id": roll_doc["id"], "roll_no": roll_doc["roll_no"],
                  **scan_entry_extra, "actor": actor["name"], "timestamp": now_iso()}
    updated = await pintu_status.ambil(
        "wms_tasks", {"id": task_id, "status": {"$in": ["waiting_goods", "receiving", "qc_check"]}},
        {"$set": upd, "$inc": _inc, "$push": {"scan_log": scan_entry}},
        projection={"_id": 0})
    if not updated:
        # IX-12 — kompensasi kelahiran roll LENGKAP: tag dimatikan DULU (crash di tengah meninggalkan
        # roll + tag retired, bukan tag aktif tanpa roll; sisa yatim disapu retire_orphan_tags), lalu roll
        # dihapus. Counter tugas tidak disentuh (attach tak pernah berhasil); klaim supplier dicabut pemanggil.
        await retire_roll_tag(roll_doc, "attach_gagal")
        await db.inventory_rolls.delete_one({"id": roll_doc["id"], "status": "receiving"})
        raise HTTPException(status_code=409, detail="Tugas penerimaan sudah selesai/berubah — pindaian dibatalkan. Muat ulang.")
    if updated.get("status") == "qc_check" and float(updated.get("quantity") or 0) != float(updated.get("received_qty") or 0):
        await db.wms_tasks.update_one({"id": task_id}, {"$set": {"quantity": updated.get("received_qty")}})
    await audit(actor["name"], "inbound_scan_label", "wms_task", task_id, {
        "roll_no": roll_doc["roll_no"], "supplier_lot": supplier_lot, "task_qty": task_qty, **audit_extra})
    return safe_doc(updated)


# ── BM-1: roll yang tertinggal karena server mati di tengah ─────────────────────────────────────────────────────────────
MASA_CATAT = 60      # detik; lebih muda dari ini bisa jadi masih dikerjakan orang lain (sama dengan umur `kunci_pesanan`)


def sudah_lama(pada: Any) -> bool:
    from datetime import datetime, timedelta, timezone
    return str(pada or "") < (datetime.now(timezone.utc) - timedelta(seconds=MASA_CATAT)).isoformat()


async def roll_di_tugasnya(rolls: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """→ (yang sudah masuk ke tugas terimanya, yang belum). Mencatat roll = roll ditulis, lalu tugasnya ditambah: yang belum masuk tugas belum terhitung,
    entah sedang dikerjakan orang lain atau tertinggal karena servernya mati di antaranya."""
    masuk: set = set()
    async for t in db.wms_tasks.find({"id": {"$in": list({r.get("grn_task_id") for r in rolls})}}, {"_id": 0, "scan_log.roll_id": 1}):
        masuk |= {e.get("roll_id") for e in t.get("scan_log") or []}
    return [r for r in rolls if r["id"] in masuk], [r for r in rolls if r["id"] not in masuk]


async def buang_tertinggal(roll: Dict[str, Any]) -> None:
    """Buang roll yang belum pernah masuk ke tugasnya, beserta tag dan pegangan nomor labelnya, supaya bisa dicatat ulang."""
    tag = roll.get("rfid_tag_id") or (await db.rfid_tags.find_one({"roll_id": roll["id"], "status": "active"}, {"_id": 0, "id": 1}) or {}).get("id")
    await retire_roll_tag({**roll, "rfid_tag_id": tag}, "attach_gagal")
    await db.inventory_rolls.delete_one({"id": roll["id"], "status": "receiving"})
    await _lepas_nomor_label(roll)


def _pegang_nomor(supplier_id: str, lot: str, nomor: str) -> str:
    """Nomor roll pemasok bisa mulai dari 1 lagi di lot lain, jadi lotnya ikut."""
    return f"{supplier_id}|{(lot or '').strip().upper()}|{nomor}"


async def _lepas_nomor_label(roll: Dict[str, Any]) -> None:
    if nomor := roll.get("supplier_roll_no"):
        sid = roll.get("supplier_id") or ""
        await db.supplier_roll_claims.delete_many({"_id": {"$in": [_pegang_nomor(sid, x, nomor) for x in {roll.get("supplier_lot") or "", ""}] + [f"{sid}|{nomor}"]}})


async def wajib_label_baru(supplier_id: str, nomor: str, lot: str) -> None:
    """409 bila label ini sudah diterima: nomor DAN lotnya sama. Label tanpa lot tidak bisa dibedakan, jadi nomornya saja cukup untuk menolak."""
    async for dup in db.inventory_rolls.find({"supplier_id": supplier_id, "supplier_roll_no": nomor}, {"_id": 0}):
        lama = lot_tertulis(dup).upper()
        if lama and lot and lama != lot.strip().upper():
            continue
        if dup.get("status") == "receiving" and sudah_lama(dup.get("created_at")) and (await roll_di_tugasnya([dup]))[1]:
            await buang_tertinggal(dup)
            continue
        raise HTTPException(status_code=409, detail={
            "code": "DUPLICATE", "message": f"Roll pemasok {nomor}{f' lot {lama}' if lama else ''} sudah diterima sebagai {dup.get('roll_no')}."})


async def _pegang_label(supplier_id: str, nomor: str, lot: str, task_id: str) -> str:
    """KN-E16 — klaim atomik nomor label: memeriksa lalu menyisip kalah oleh pindai ganda. → id pegangannya; dilepas pemanggil bila labelnya batal dicatat."""
    from pymongo.errors import DuplicateKeyError
    klaim = _pegang_nomor(supplier_id, lot, nomor)
    try:
        await db.supplier_roll_claims.insert_one({"_id": klaim, "task_id": task_id, "at": now_iso()})
    except DuplicateKeyError:
        lama = await db.supplier_roll_claims.find_one({"_id": klaim}) or {}
        # Rollnya tidak ada (`wajib_label_baru` sudah lolos) dan pegangannya sudah lama: server mati sebelum labelnya tercatat.
        ambil = sudah_lama(lama.get("at")) and (await db.supplier_roll_claims.update_one({"_id": klaim, "at": lama.get("at")}, {
            "$set": {"task_id": task_id, "at": now_iso()}})).modified_count
        if not ambil:
            raise HTTPException(status_code=409, detail={"code": "DUPLICATE", "message": f"Roll pemasok {nomor} sedang dicatat orang lain."})
    return klaim


def _lot_dari(roll: Dict[str, Any], lot: str) -> Dict[str, Any]:
    """Lot yang tertulis di jawaban mengganti lot roll yang hanya cadangan dari surat jalannya. Yang sudah ditulis orang tidak diubah."""
    return {"supplier_lot": lot, "lot": lot, "dye_lot": lot, "lot_tertulis": lot} if lot and not lot_tertulis(roll) else {}


async def lekatkan_label(roll: Dict[str, Any], decoded: Dict[str, Any], sitem: Dict[str, Any], supplier_id: str,
                         actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """BM-1 — nomor label pemasok dilekatkan ke roll yang sudah diukur tanpa label: tidak ada roll baru dan ukurannya tetap yang diukur. Lot yang kosong
    (atau hanya cadangan dari surat jalan) diisi dari labelnya. Label yang sudah tercatat ditolak pemanggilnya (`wajib_label_baru`). None = roll itu sudah berlabel atau bukan lagi sedang dihitung."""
    nomor, lot = (decoded.get("roll_no") or "").strip(), (decoded.get("lot") or "").strip()
    klaim = await _pegang_label(supplier_id, nomor, lot, roll.get("grn_task_id") or "")
    try:
        isi = {"supplier_roll_no": nomor, "supplier_id": roll.get("supplier_id") or supplier_id, "supplier_item_id": roll.get("supplier_item_id") or sitem.get("id") or "",
               "supplier_sku": roll.get("supplier_sku") or sitem.get("supplier_sku") or decoded.get("supplier_sku") or "",
               "supplier_color_code": roll.get("supplier_color_code") or decoded.get("color_code") or sitem.get("supplier_color_code") or "",
               "declared_length_label": decoded.get("length") or None, "declared_length_unit": decoded.get("length_unit") or "yard", "raw_label": decoded.get("raw", ""),
               "label_dilekatkan": {"by_id": actor.get("id") or "", "by": actor["name"], "at": now_iso()}, "updated_at": now_iso(),
               **_lot_dari(roll, lot)}
        baru = await db.inventory_rolls.find_one_and_update({"id": roll["id"], "status": "receiving", "supplier_roll_no": {"$in": [None, ""]}}, {"$set": isi},
                                                            projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    except Exception:
        await db.supplier_roll_claims.delete_one({"_id": klaim})
        raise
    if not baru:
        await db.supplier_roll_claims.delete_one({"_id": klaim})
        return None
    await audit(actor["name"], "inbound_label_attached", "inventory_roll", roll["id"], {"roll_no": roll.get("roll_no"), "supplier_roll_no": nomor, "supplier_lot": lot})
    return safe_doc(baru)


async def create_label_roll(*, task: Dict[str, Any], decoded: Dict[str, Any], sitem: Dict[str, Any],
                            product: Dict[str, Any], po: Dict[str, Any], sup: Dict[str, Any], supplier_id: str,
                            owner_entity_id: str, actor: Dict[str, Any], manual: Any = None,
                            grn_fields: Optional[Dict[str, Any]] = None,
                            enforce_over_po: bool = True) -> Dict[str, Any]:
    """Masukan LABEL: deklarasi dari label → roll `receiving` + tugas diperbarui. Return {roll, task}.

    GRN: `grn_fields` ({grn_id, grn_line_no}) ikut ke roll; `enforce_over_po=False` → lebih-PO jadi selisih GRN."""
    base_unit = product.get("base_unit") or "meter"
    task_unit = task.get("unit") or base_unit
    supplier_roll_no = (decoded.get("roll_no") or "").strip()
    if not supplier_roll_no:
        raise HTTPException(status_code=400, detail={
            "code": "NO_ROLL_NO",
            "message": "Label tidak memuat nomor roll supplier. Gunakan 'Label tidak terbaca' dan "
                       "masukkan nomor roll dari label fisik.", "decoded": decoded})
    tertulis = (decoded["lot_tertulis"] if "lot_tertulis" in decoded else decoded.get("lot") or "").strip()     # lot di labelnya sendiri, tanpa cadangan
    await wajib_label_baru(supplier_id, supplier_roll_no, tertulis)

    # ── qty deklarasi (label) → satuan task & base unit ────────────────────
    length_label = float(decoded.get("length") or 0)
    label_unit = decoded.get("length_unit") or "yard"
    weight_kg = float(decoded.get("weight_kg") or 0)
    from services.uom_service import kg_per_base_unit, load_fixed_factors
    factors = await load_fixed_factors()
    kgpb = kg_per_base_unit(product, factors)
    eng = await uom_engine()
    # IX-13 — semua qty dinormalisasi ke BASE UNIT produk lewat konverter kanonik
    length_bq = conv_qty(product, length_label, label_unit, base_unit, eng) if length_label > 0 else 0.0
    if length_bq <= 0 and weight_kg > 0 and kgpb > 0:
        length_bq = weight_kg / kgpb
    if length_bq <= 0 and weight_kg <= 0:
        conv = float(sitem.get("conv_factor") or 0)
        if conv > 0 and (sitem.get("supplier_uom") or "").lower() in ("roll", "rol", "rll", "gulung"):
            length_bq = conv
    length_m = length_bq
    if length_m <= 0 and weight_kg <= 0:
        raise HTTPException(status_code=400, detail={
            "code": "NO_QTY", "message": "Label tidak memuat panjang/berat. Gunakan 'Label tidak terbaca' "
                                         "dan isi panjang dari label fisik.", "decoded": decoded})
    length_base = round(length_bq, 2)
    if weight_kg <= 0 and kgpb > 0:
        weight_kg = round(length_base * kgpb, 3)
    task_qty = round(weight_kg if task_unit.lower() == "kg" else conv_qty(product, length_bq, base_unit, task_unit, eng), 2)

    # ── pagar PO: qty belum lewat (toleransi kedatangan) ───────────────────
    from services.config_service import get_effective_settings
    settings = await get_effective_settings(owner_entity_id)
    tol_recv = float((settings.get("purchasing", {}) or {}).get("receive_tolerance_percent", 2.0) or 0)
    block_over = bool(await _receiving_cfg("block_over_remaining", owner_entity_id))
    expected = float(task.get("expected_qty") or 0)
    new_received = round(float(task.get("received_qty") or 0) + task_qty, 2)
    over = expected > 0 and new_received > expected * (1 + tol_recv / 100)
    from services.pdf_resolvers import fmt_num
    if over and block_over and enforce_over_po:      # jumlahnya bisa tertinggal bila server mati di tengah pembatalan: hitung ulang dulu sebelum menolak
        task = await hitung_ulang_tugas(task["id"])
        new_received = round(float(task.get("received_qty") or 0) + task_qty, 2)
        over = new_received > expected * (1 + tol_recv / 100)
    if over and block_over and enforce_over_po:
        raise HTTPException(status_code=400, detail={
            "code": "OVER_PO", "message": (f"Roll ini membuat jumlah diterima {fmt_num(new_received)} {task_unit}, melebihi pesanan "
                                          f"{fmt_num(expected)} {task_unit} (kelonggaran {fmt_num(tol_recv)}%). Minta persetujuan "
                                          f"atasan bila kirimannya memang lebih."), "decoded": decoded})

    claim_id = await _pegang_label(supplier_id, supplier_roll_no, tertulis, task.get("id") or "")
    supplier_lot = (decoded.get("lot") or "").strip()
    try:
        return await _create_label_roll_claimed(
            task=task, decoded=decoded, sitem=sitem, product=product, po=po, sup=sup, supplier_id=supplier_id,
            owner_entity_id=owner_entity_id, actor=actor, manual=manual, grn_fields=grn_fields,
            supplier_roll_no=supplier_roll_no, supplier_lot=supplier_lot, length_base=length_base,
            weight_kg=weight_kg, length_label=length_label, label_unit=label_unit, task_qty=task_qty,
            over=over, tol_recv=tol_recv)
    except Exception:
        await db.supplier_roll_claims.delete_one({"_id": claim_id})
        raise


def _dibuatkan_nomor(manual: Any, task: Dict[str, Any]) -> bool:
    """Roll tanpa label di Terima per PO: nomornya dibuatkan HP (`PO-T…`), jadi yang dicatat hasil ukurnya. Aplikasi HP yang belum diperbarui belum mengirim tandanya."""
    return bool(manual and (manual.tanpa_label or (manual.reason == "no_barcode" and manual.supplier_roll_no.upper().startswith(f"{task.get('po_number') or 'ROLL'}-T".upper()))))


async def _create_label_roll_claimed(*, task, decoded, sitem, product, po, sup, supplier_id, owner_entity_id, actor,
                                     manual, grn_fields, supplier_roll_no, supplier_lot, length_base, weight_kg,
                                     length_label, label_unit, task_qty, over, tol_recv) -> Dict[str, Any]:
    roll_doc = await build_receiving_roll(
        task, product, owner_entity_id, actor, length_base=length_base, weight_kg=weight_kg,
        lot=supplier_lot or task.get("lot") or "", supplier_lot=supplier_lot,
        dye_lot=supplier_lot or task.get("dye_lot") or "", grade=sitem.get("expected_grade") or "A",
        supplier_id=supplier_id, supplier_name=po.get("supplier_name") or sup.get("name", ""),
        extra={
            # ── alias supplier (telusur balik dye lot / komplain warna) ───────────
            "supplier_roll_no": supplier_roll_no,
            "supplier_sku": sitem.get("supplier_sku") or decoded.get("supplier_sku") or "",
            "supplier_item_name": sitem.get("supplier_item_name") or "",
            "supplier_color_code": (decoded.get("color_code") or sitem.get("supplier_color_code") or ""),
            "supplier_item_id": sitem.get("id") or "",
            # ── deklarasi label vs aktual ───────────────────────────────────────────
            "declared_length": length_base, "declared_length_label": length_label or None,
            "declared_length_unit": label_unit, "declared_weight_kg": round(weight_kg, 3), "declared_weight_label": float(decoded.get("weight_kg") or 0) or None,
            "lot_tertulis": (decoded["lot_tertulis"] if "lot_tertulis" in decoded else supplier_lot) or "", "tanpa_label": _dibuatkan_nomor(manual, task),
            "declared_task_qty": task_qty, "actual_task_qty": None,
            "measure_confirmed": False, "label_variance": None,
            "scan_source": decoded.get("format", "manual"), "raw_label": decoded.get("raw", ""),
            "manual_override": ({"reason": manual.reason, "note": manual.reason_note, "by": actor["name"],
                                 "at": now_iso()} if manual else None),
            **(grn_fields or {}),
        })

    try:
        updated = await attach_roll_to_task(
            task, roll_doc, task_qty=task_qty, over=over, tol_close=tol_recv, supplier_lot=supplier_lot, actor=actor,
            scan_entry_extra={"scan_type": "label", "supplier_roll_no": supplier_roll_no,
                              "format": roll_doc["scan_source"], "manual": bool(manual)},
            audit_extra={"supplier_roll_no": supplier_roll_no, "format": roll_doc["scan_source"], "manual": bool(manual)})
    except Exception:
        await retire_roll_tag(roll_doc, "scan_dibatalkan")
        raise
    return {"roll": roll_doc, "task": updated}


async def konfirmasi_ukuran(roll: Dict[str, Any], task: Dict[str, Any], actor: Dict[str, Any], *, panjang: Optional[float] = None, berat: Optional[float] = None,
                            grade: str = "", cacat: Any = None, lot: str = "", jejak: Optional[Dict[str, Any]] = None) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    """Hasil ukur mengganti ukuran di label pada roll yang masih `receiving` (kosong = ukuran di label). Selisihnya disimpan di `label_variance`; lewat toleransi = periksa mutu.
    Dipakai Terima per PO dan Kedatangan. → (roll, tugas)."""
    base_unit = roll.get("unit") or "meter"
    task_unit = task.get("unit") or base_unit
    tol = await toleransi_label(roll.get("owner_entity_id") or "")
    decl_len = float(roll.get("declared_length") or 0)
    decl_wt = float(roll.get("declared_weight_kg") or 0)
    act_len = decl_len if panjang is None else float(panjang)
    act_wt = decl_wt if berat is None else float(berat)
    if base_unit.lower() == "kg":      # kain kilo: "panjang" dan beratnya satu angka; yang dipakai yang diubah orangnya, berat lebih dulu
        diubah = [float(x) for x, kini in ((berat, roll.get("weight_kg")), (panjang, roll.get("length_initial"))) if x and abs(float(x) - float(kini or 0)) > 0.0005]
        act_len = act_wt = (diubah or [act_wt or act_len])[0]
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
    from services.receiving_uom_service import barang_tugas
    product = await barang_tugas({**task, "product_id": roll.get("product_id")}) or {"base_unit": base_unit}   # PP-11 — isi satuan menurut PO
    new_task_qty = round(act_wt if task_unit.lower() == "kg"
                         else conv_qty(product, act_len, base_unit, task_unit, await uom_engine()), 2)  # IX-13
    from services import grade_service
    from services.roll_service import tulis_hasil_ukur
    mutu, riwayat_mutu = grade_service.tulisan(roll, grade or roll.get("grade") or "A", "receiving_count", "Hasil hitung barang datang", actor)
    upd = {**mutu, "weight_kg": round(act_wt, 3), "secondary_measures": {"kg": round(act_wt, 3)} if act_wt > 0 else None, "defects": list(cacat or []),
           "measure_confirmed": True, "label_variance": variance, "needs_qc": flagged,
           "actual_task_qty": new_task_qty, "updated_at": now_iso(), **(jejak or {}),
           **_lot_dari(roll, lot)}
    # INV-ATOMIC-01 — CAS di pintunya: roll wajib masih 'receiving' & ukuran aktual seperti yang dibaca; jumlah di tugasnya dihitung ulang dari rollnya.
    updated = await tulis_hasil_ukur(roll, act_len, upd, riwayat_mutu)
    if not updated:
        raise HTTPException(status_code=409, detail="Roll sudah dikonfirmasi/berubah oleh proses lain. Muat ulang.")
    task_after = await hitung_ulang_tugas(updated["grn_task_id"])
    await audit(actor["name"], "inbound_confirm_measure", "inventory_roll", roll["id"], variance,
                "FASE SL — konfirmasi ukuran aktual vs label supplier")
    return updated, task_after


async def satukan(label_id: str, ukur_id: str, milik: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """BM-1 — satu roll yang tercatat dua (dari label dan dari ukuran) menjadi satu: nomor labelnya tetap, ukuran dan mutunya dari hasil ukur, lalu roll hasil ukurnya
    dibatalkan. Ukurannya dipindah lebih dulu, jadi bila servernya mati di antaranya rollnya masih tercatat dua dan bisa disatukan lagi. `milik` = saringan rollnya."""
    ada = {r["id"]: r for r in await db.inventory_rolls.find({**milik, "id": {"$in": [label_id, ukur_id]}, "status": "receiving"}, {"_id": 0}).to_list(None)}
    a, b = ada.get(label_id), ada.get(ukur_id)
    if not a or not b or not bisa_disatukan(a, b):
        raise HTTPException(status_code=409, detail="Kedua roll itu sudah berubah atau tidak bisa disatukan. Muat ulang, lalu periksa daftar rollnya.")
    task = safe_doc(await db.wms_tasks.find_one({"id": a["grn_task_id"]}, {"_id": 0})) or {}
    diukur = b.get("diukur") or {"panjang": b.get("declared_length_label") or not b.get("declared_weight_label"), "berat": b.get("declared_weight_label")}
    kilo = (a.get("unit") or "").lower() == "kg"      # yang tercetak di label dan tidak diukur orangnya tetap dipakai
    baru, _ = await konfirmasi_ukuran(
        a, task, actor, panjang=b["length_initial"] if kilo or diukur["panjang"] or not a.get("declared_length_label") else None,
        berat=b.get("weight_kg") if kilo or diukur["berat"] or not a.get("declared_weight_label") else a["declared_weight_label"], grade=b.get("grade") or "", lot=lot_tertulis(b),
        jejak={"ukur_dilekatkan": {"by_id": actor.get("id") or "", "by": actor["name"], "at": now_iso()}, "disatukan_dari": {"id": b["id"], "roll_no": b.get("roll_no") or ""},
               **({"grn_expected_seq": b["grn_expected_seq"]} if b.get("grn_expected_seq") and not a.get("grn_expected_seq") else {})})
    try:
        await undo_receiving_roll(b, safe_doc(await db.wms_tasks.find_one({"id": b["grn_task_id"]}, {"_id": 0})) or {})
    except HTTPException as exc:      # keburu dibatalkan orang lain: tinggal satu roll juga
        if exc.status_code != 409:
            raise
    return baru


def _jumlah_roll(r: Dict[str, Any]) -> float:
    return float(r["actual_task_qty"] if r.get("actual_task_qty") is not None else r.get("declared_task_qty") or 0)


async def hitung_ulang_tugas(task_id: str) -> Dict[str, Any]:
    """Jumlah diterima di satu tugas terima = jumlah roll yang sudah masuk ke tugasnya, ditambah yang diterima tanpa roll (pindai lama, jumlah saja). Dipanggil sesudah tiap
    batal dan ukur ulang, saat Selesai hitung, dan saat penerimaan diselesaikan; yang tertinggal karena server mati ikut beres. Mencatat roll baru tidak perlu: roll dan
    jumlahnya masuk ke tugas dalam satu tulisan (`attach_roll_to_task`). Tugas yang tidak pernah punya roll tidak disentuh. → tugas terbaru."""
    from services.config_service import get_effective_settings
    for _ in range(10):
        t = safe_doc(await db.wms_tasks.find_one({"id": task_id}, {"_id": 0})) or {}
        log = t.get("scan_log") or []
        masuk = list({e["roll_id"] for e in log if e.get("scan_type") in ("label", "count") and e.get("roll_id")})
        if not masuk or t.get("status") not in ("waiting_goods", "receiving", "qc_check"):
            return t
        rolls = await db.inventory_rolls.find({"id": {"$in": masuk}, "grn_task_id": task_id}, {"_id": 0}).to_list(None)
        jumlah = round(sum(map(_jumlah_roll, rolls)) + sum(float(e.get("actual_qty") or 0) for e in log if e.get("scan_type") == "receive"), 2)
        s = await get_effective_settings((rolls[0].get("owner_entity_id") if rolls else "") or t.get("entity_id") or None)
        cukup = float(t.get("expected_qty") or 0) * (1 - float((s.get("purchasing", {}) or {}).get("receive_tolerance_percent", 2.0) or 0) / 100)
        status = "waiting_goods" if jumlah <= 0.0001 and not rolls else "qc_check" if 0 < cukup <= jumlah else "receiving"      # KN-E09 — roll terakhir batal: menunggu barang lagi
        ditandai = sum(bool((r.get("label_variance") or {}).get("flagged")) for r in rolls)
        isi = {"received_qty": jumlah, "qty_rolls_scanned": len(rolls), "updated_at": now_iso(), **({"status": status} if status != t["status"] else {}), **({"quantity": jumlah} if status == "qc_check" else {}),
               **({"needs_review": True, "label_variance_flagged": max(ditandai, int(t.get("label_variance_flagged") or 0))} if ditandai else {})}
        # Hanya bila tugasnya belum berubah sejak dibaca: hitungan orang lain (`hitung_ke`) atau roll yang baru masuk (`received_qty`, isi `scan_log`).
        sesudah = await pintu_status.ambil(
            "wms_tasks", {"id": task_id, "status": t["status"], "hitung_ke": t.get("hitung_ke"), "received_qty": t.get("received_qty"), "scan_log": {"$size": len(log)}},
            {"$set": isi, "$inc": {"hitung_ke": 1}}, projection={"_id": 0})
        if sesudah:
            hilang = set(masuk) - {r["id"] for r in rolls}      # rollnya sudah dibatalkan: tagnya tidak boleh tertinggal aktif
            async for tag in db.rfid_tags.find({"roll_id": {"$in": list(hilang)}, "status": "active"}, {"_id": 0, "id": 1}):
                await retire_roll_tag({"rfid_tag_id": tag["id"]}, "roll_dibatalkan")
            return safe_doc(sesudah)
    raise HTTPException(status_code=409, detail="Tugas terima ini sedang dikerjakan orang lain. Coba lagi sebentar.")


async def tugas_roll_batal(roll_id: str) -> Optional[str]:
    """Id tugas terima yang pernah mencatat roll ini padahal rollnya sudah tidak ada: batalnya terputus atau sudah dikerjakan orang lain."""
    if await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0, "id": 1}):
        return None
    return (await db.wms_tasks.find_one({"scan_log": {"$elemMatch": {"roll_id": roll_id, "scan_type": {"$in": ["label", "count"]}}}}, {"_id": 0, "id": 1}) or {}).get("id")


async def ukuran_hitung(task: Dict[str, Any], product: Dict[str, Any], length: float, length_unit: str, weight_kg: float) -> Tuple[float, float, float]:
    """Yang diketik orang saat mengukur → (panjang satuan dasar, berat kg, jumlah dalam satuan tugas). Yang kosong dihitung dari pasangannya; 400 bila keduanya kosong."""
    from services.uom_service import kg_per_base_unit, load_fixed_factors
    base_unit = product.get("base_unit") or "meter"
    task_unit = task.get("unit") or base_unit
    kgpb = kg_per_base_unit(product, await load_fixed_factors())
    lu = (length_unit or "").strip() or base_unit
    # 23 Okt — hanya angka PANJANG berisi yang ditolak bila satuannya kg. Kain rajut (satuan dasar kg) dihitung
    # lewat kolom Kg saja; dulu satuan kosong/“kg” ikut ditolak walau panjang 0 → kain kg tak bisa dihitung sama sekali.
    if length and lu.lower() == "kg":
        raise HTTPException(status_code=400, detail="Berat diisi di kolom Kg, bukan di kolom panjang.")
    length_base = round(conv_qty(product, float(length or 0), lu, base_unit, await uom_engine()), 2) if length else 0.0
    if length_base <= 0 and weight_kg > 0 and kgpb > 0:
        length_base = round(weight_kg / kgpb, 2)
    if length_base <= 0 and weight_kg <= 0:
        raise HTTPException(status_code=400, detail="Isi panjang atau berat roll yang dihitung.")
    if weight_kg <= 0 and kgpb > 0:
        weight_kg = round(length_base * kgpb, 3)
    task_qty = round(weight_kg if task_unit.lower() == "kg"
                     else conv_qty(product, length_base, base_unit, task_unit, await uom_engine()), 2)  # IX-13
    return length_base, weight_kg, task_qty


async def create_counted_roll(*, task: Dict[str, Any], product: Dict[str, Any], owner_entity_id: str,
                              actor: Dict[str, Any], length: float = 0.0, weight_kg: float = 0.0,
                              lot: str = "", grade: str = "A", supplier_id: str = "", supplier_name: str = "",
                              extra: Optional[Dict[str, Any]] = None, length_unit: str = "") -> Dict[str, Any]:
    """Masukan HITUNG MANUAL: panjang / berat AKTUAL dari gudang, deklarasi kosong. Return {roll, task}.

    Trial 22 Okt (D2) — `length` dalam `length_unit` (kosong = satuan dasar produk). Dulu angka yang diketik di
    kolom "Panjang (meter)" (satuan SJ/PO) disimpan mentah sebagai satuan dasar (yard) → selisih palsu ±8,6%.
    """
    length_base, weight_kg, task_qty = await ukuran_hitung(task, product, length, length_unit, weight_kg)
    grade = _dr.require_grade(grade, "A")
    roll_doc = await build_receiving_roll(
        task, product, owner_entity_id, actor, length_base=length_base, weight_kg=weight_kg,
        lot=lot or task.get("lot") or "", supplier_lot=lot, dye_lot=lot or task.get("dye_lot") or "", grade=grade,
        supplier_id=supplier_id, supplier_name=supplier_name,
        extra={"declared_length": None, "declared_weight_kg": None, "declared_task_qty": None,
               "actual_task_qty": task_qty, "measure_confirmed": True, "label_variance": None,
               "scan_source": "count", **(extra or {})})
    updated = await attach_roll_to_task(
        task, roll_doc, task_qty=task_qty, over=False, tol_close=0.0, supplier_lot=lot, actor=actor,
        scan_entry_extra={"scan_type": "count", "format": "count", "manual": True},
        audit_extra={"format": "count", "manual": True})
    return {"roll": roll_doc, "task": updated}


async def resolve_label_input(task: Dict[str, Any], raw: str, manual: Any = None) -> Dict[str, Any]:
    """Decode label (atau fallback manual) → Barang Supplier yang sah untuk tugas ini; 400 bila tidak."""
    from services import label_decoder_service as ldec
    po = safe_doc(await db.purchase_orders.find_one({"id": task.get("po_id")}, {"_id": 0})) or {}
    supplier_id = po.get("supplier_id", "") or task.get("supplier_id", "")
    sup = safe_doc(await db.suppliers.find_one({"id": supplier_id}, {"_id": 0})) or {}
    from services.receiving_uom_service import barang_tugas
    product = await barang_tugas(task, po)
    owner_entity_id = po.get("entity_id") or task.get("entity_id") or DEFAULT_ENTITY_ID

    from services import supplier_item_service as sis
    if manual:
        decoded = {"supplier_sku": "", "gtin": "", "lot": manual.lot.strip(),
                   "roll_no": manual.supplier_roll_no.strip(), "length": manual.declared_length or None,
                   "length_unit": "meter" if manual.length_unit.lower().startswith("m") else "yard",
                   "weight_kg": manual.declared_weight_kg or None, "color_code": manual.color_code.strip(),
                   "format": "manual", "raw": raw or ""}
        sitem = await sis.get_item(manual.supplier_item_id) if manual.supplier_item_id else None
        if sitem is None:
            sitem = await sis.resolve_for_product(supplier_id=supplier_id, product_id=task["product_id"],
                                                  entity_id=owner_entity_id) or {}
    else:
        # FASE SL — pola per Barang Supplier dicoba lebih dulu (supplier campur-label), lalu pola supplier.
        pattern_items = await sis.label_pattern_candidates(
            supplier_id=supplier_id, product_id=task["product_id"], entity_id=owner_entity_id)
        candidates = [(f"item:{it['supplier_sku']}", it["label_pattern"]) for it in pattern_items]
        candidates.append(("supplier", sup.get("label_pattern")))
        try:
            decoded = ldec.decode_first(raw, candidates)
        except ldec.LabelDecodeError as exc:
            raise HTTPException(status_code=400, detail={"code": "UNDECODABLE", "message": str(exc)}) from exc
        sitem = None
        if decoded.get("supplier_sku"):
            sitem = await sis.lookup(supplier_sku=decoded["supplier_sku"], supplier_id=supplier_id,
                                     entity_id=owner_entity_id)
        if sitem is None and decoded.get("gtin"):
            flt: Dict[str, Any] = {"barcode": decoded["gtin"]}
            if supplier_id:
                flt["supplier_id"] = supplier_id
            sitem = safe_doc(await db.supplier_items.find_one(flt, {"_id": 0}))
        if sitem is None and not decoded.get("supplier_sku") and not decoded.get("gtin") \
                and str(decoded.get("pattern_source", "")).startswith("item:"):
            # Label tanpa kode barang tetapi cocok pola khusus barang → barang tersirat dari polanya.
            sitem = next((it for it in pattern_items
                          if f"item:{it['supplier_sku']}" == decoded["pattern_source"]), None)
            if sitem:
                decoded["supplier_sku"] = sitem["supplier_sku"]
        if sitem is None:
            other = await sis.lookup(supplier_sku=decoded["supplier_sku"], entity_id=owner_entity_id) \
                if decoded.get("supplier_sku") else None
            if other:
                raise HTTPException(status_code=400, detail={
                    "code": "NOT_IN_TASK",
                    "message": (f"Kode '{decoded['supplier_sku']}' adalah barang '{other.get('supplier_item_name') or other.get('sku')}' "
                                f"dari supplier {other.get('supplier_name') or 'lain'} — bukan barang PO ini "
                                f"({task.get('sku')}). Pilih tugas penerimaan yang sesuai atau eskalasi."),
                    "decoded": decoded})
            raise HTTPException(status_code=400, detail={
                "code": "UNMAPPED",
                "message": (f"Barang '{decoded.get('supplier_sku') or decoded.get('gtin') or '?'}' tidak ada di PO / "
                            f"belum dipetakan ke produk kami. Eskalasi ke purchasing untuk memetakan "
                            f"kode supplier ini di master Barang Supplier."),
                "decoded": decoded})
    sitem = sitem or {}
    if sitem and sitem.get("product_id") != task["product_id"]:
        raise HTTPException(status_code=400, detail={
            "code": "NOT_IN_TASK",
            "message": (f"Label ini barang '{sitem.get('supplier_item_name') or sitem.get('supplier_sku')}' "
                        f"({sitem.get('sku')}), bukan barang tugas ini ({task.get('sku')}). "
                        f"Pilih tugas penerimaan yang sesuai atau eskalasi."),
            "decoded": decoded})
    return {"decoded": decoded, "sitem": sitem, "product": product, "po": po, "sup": sup,
            "supplier_id": supplier_id, "owner_entity_id": owner_entity_id}


async def retire_roll_tag(roll: Dict[str, Any], reason: str) -> None:
    """KN-E21 — roll yang dihapus tidak boleh meninggalkan tag RFID aktif (EPC terkunci)."""
    if roll.get("rfid_tag_id"):
        await db.rfid_tags.update_one({"id": roll["rfid_tag_id"], "status": "active"}, {"$set": {
            "status": "retired", "retired_at": now_iso(), "retire_reason": reason}})


async def undo_receiving_roll(roll: Dict[str, Any], task: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Batalkan roll `receiving`: hapus rollnya, lalu hitung ulang jumlah di tugasnya. Return tugas terbaru."""
    # INV-ATOMIC-01 — hapus berprasyarat status: dua "batalkan" bersamaan → satu yang menang.
    _del = await db.inventory_rolls.delete_one({"id": roll["id"], "status": "receiving"})
    if _del.deleted_count == 0:
        raise HTTPException(status_code=409, detail="Roll sudah dibatalkan/berubah oleh proses lain.")
    await retire_roll_tag(roll, "roll_dibatalkan")
    await _lepas_nomor_label(roll)
    return await hitung_ulang_tugas(roll.get("grn_task_id") or task.get("id") or "")
