"""RFID router (Fase 5 — SIMULATOR).

Endpoint prefix /api. Perizinan:
- GET (baca)            → wms:view
- encode/retire/scan    → wms:scan  (warehouse/manager/admin)
- device write & seed   → role admin (infra)
"""
from typing import Any, Dict, Optional
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from core_utils import safe_doc, new_id, now_iso
from db import db
from dependencies import audit, has_permission, require_permission
from entity_scope import entity_ctx, resolve_scope_ids, assert_entity_access
import services.rfid_service as rfid

router = APIRouter(prefix="/api")


# ─── Payloads ────────────────────────────────────────────────────────────────
class EncodePayload(BaseModel):
    roll_id: str
    epc: Optional[str] = None


class AutoEncodePayload(BaseModel):
    warehouse_id: Optional[str] = None


class DevicePayload(BaseModel):
    code: Optional[str] = None
    name: str
    type: str                      # gate | fixed_reader | handheld
    direction: Optional[str] = None  # in | out (gate saja)
    warehouse_id: str
    location: Optional[str] = None
    status: Optional[str] = None
    test_device: Optional[bool] = None   # FIX-3b (K-B2b-09) — perangkat uji (simulator hanya di sini)


class DevicePatch(BaseModel):
    name: Optional[str] = None
    status: Optional[str] = None
    location: Optional[str] = None
    direction: Optional[str] = None
    type: Optional[str] = None
    enabled: Optional[bool] = None
    test_device: Optional[bool] = None   # FIX-3b (K-B2b-09)


class GateSimPayload(BaseModel):
    device_id: str
    roll_id: str


class ReaderScanPayload(BaseModel):
    device_id: str


class PrintJobPayload(BaseModel):
    roll_ids: list[str]
    kind: str = "rfid_tag"      # rfid_tag (encode EPC) | qr_label (QR nomor roll, tanpa encode)
    source: str = ""            # Paket A — asal dokumen (po:<id> | lot:<id> | grn:<tugas> | reg:<sesi> | cut:<roll> | …)
    printer_id: str = Field("", max_length=80)   # G1-B — printer tujuan (gudang mana pun); kosong = printer gudang roll


class PrintPreviewPayload(BaseModel):
    """Paket A — dialog konfirmasi: `roll_ids` (urutan pilihan) ATAU `source` (roll dokumen dalam urutan dokumen)."""
    roll_ids: list[str] = Field(default_factory=list, max_length=2000)
    source: str = Field("", max_length=160)
    printer_id: str = Field("", max_length=80)   # G1-B — kesiapan & antrean printer tujuan yang dipilih


class MarkPrintedPayload(BaseModel):
    reason: str = Field("", max_length=500)


class RollScanPayload(BaseModel):
    code: str
    warehouse_id: Optional[str] = None
    bin_id: Optional[str] = None
    scanned_at: Optional[str] = None   # diisi HP saat offline (waktu pindai asli)


class VerifyScanPayload(BaseModel):
    epcs: list[str]
    source: str = "manual"   # RF-07 — manual | simulated (device hanya lewat /rfid/ingest)


class RoutingPayload(BaseModel):
    roll_ids: list[str]
    routing: str  # store | cross_dock


# ─── FIX-1 — cakupan lokasi kerja di daftar & aksi RFID ────────────────────────
async def _wh_filter(ctx, warehouse_id: Optional[str]):
    """B3a SCP-2 — daftar RFID (ringkasan, tag, roll belum bertag, lokasi, job cetak, opname RFID) dulu tanpa lokasi.
    Kini ikut cakupan tampilan (lokasi kerja bawaan; petugas berpagar tak bisa melebar)."""
    from services import location_scope
    return location_scope.warehouse_filter(await location_scope.view_for(ctx), warehouse_id)


async def _assert_doc_wh(ctx, coll: str, doc_id: str, action: str) -> None:
    """Aksi tulis / detail by-id: gudang dokumen RFID harus di lokasi tugas petugas berpagar (STM-IN-02)."""
    from services import location_scope
    await location_scope.assert_dokumen(ctx, coll, doc_id, action)


def _roll_out(roll: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """SCP-1 — HPP roll tidak ikut ke peran non-biaya (dulu `safe_doc(roll)` mentah, beda dengan /inventory/rolls)."""
    from core_utils import strip_cost_fields
    return strip_cost_fields(safe_doc(roll), (actor or {}).get("role"))


# ─── Summary ─────────────────────────────────────────────────────────────────
@router.get("/rfid/summary")
async def get_summary(request: Request, warehouse_id: Optional[str] = None,
                      entity_id: Optional[str] = None) -> Dict[str, Any]:
    await require_permission(request, "wms", "view")
    ctx = await entity_ctx(request)
    scope = resolve_scope_ids(ctx, entity_id)
    return await rfid.rfid_summary(scope, await _wh_filter(ctx, warehouse_id))


# ─── Tags ────────────────────────────────────────────────────────────────────
async def _cari_roll(q: str, *lain: str) -> Optional[Dict[str, Any]]:
    """Kotak cari daftar roll dan tag: nomor roll, lot, atau barang, dicari di semuanya, bukan di baris yang kebetulan sudah dimuat. `lain` = kolom
    tambahan daftar itu. None = tidak sedang mencari."""
    if not q.strip():
        return None
    from pagination import search_pattern
    from services.cari_dokumen import id_barang
    from services.field_visibility import pelaku_boleh_lihat
    rx = {"$regex": search_pattern(q), "$options": "i"}
    return {"$or": [{"roll_no": rx}, *([{"lot": rx}] if await pelaku_boleh_lihat("lot") else []), *({k: rx} for k in lain), {"product_id": {"$in": await id_barang(q)}}]}


@router.get("/rfid/tags")
async def get_tags(request: Request, warehouse_id: Optional[str] = None,
                   status: Optional[str] = None, entity_id: Optional[str] = None,
                   limit: int = 1000, skip: int = 0, q: str = "") -> Dict[str, Any]:
    """FIX-5 (B3b LST-01/03) — `skip`/`limit` (1–2.000, bawaan 1.000) + `total`/`truncated` sungguhan
    (dulu label tab "(1000)" = panjang potongan)."""
    await require_permission(request, "wms", "view")
    ctx = await entity_ctx(request)
    scope = resolve_scope_ids(ctx, entity_id)
    from pagination import clamp_limit, window_meta
    lim, sk = clamp_limit(limit, 1000, 2000), clamp_limit(skip, 0, 10 ** 7, minimum=0)
    wh, cari = await _wh_filter(ctx, warehouse_id), await _cari_roll(q, "epc", "last_seen_location")
    tags = await rfid.list_tags(scope, wh, status, limit=lim, skip=sk, cari=cari)
    return {"count": len(tags), "tags": tags, **window_meta(await rfid.count_tags(scope, wh, status, cari), len(tags), sk, lim)}


@router.get("/rfid/lookup")
async def lookup_code(request: Request, code: str = Query(..., min_length=1),
                      record: bool = Query(True), warehouse_id: Optional[str] = Query(None),
                      bin_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    """Pindai label (QR = nomor roll) ATAU tag EPC → satu roll. Untuk HP gudang tanpa RFID.
    `record=true` (bawaan) mencatat jejak pindai ke `roll_scans` (append-only) + `last_scan` di roll."""
    actor = await require_permission(request, "wms", "view")
    return await cari_roll(request, actor, code, record=record, warehouse_id=warehouse_id, bin_id=bin_id)


async def cari_roll(request: Request, actor: Dict[str, Any], code: str, *, record: bool = True,
                    warehouse_id: Optional[str] = None, bin_id: Optional[str] = None) -> Dict[str, Any]:
    """Isi `GET /rfid/lookup`; izinnya diperiksa pintunya (gudang, dan kartu roll aplikasi mutu G3-C)."""
    code = code.strip()
    from services.epc import try_canonical
    # FIX-3b (RFID-2) — hanya tag HIDUP yang menunjuk roll; EPC tag pensiun tidak lagi mengembalikan roll lama.
    tag = await db.rfid_tags.find_one({"epc": try_canonical(code) or code,
                                       "status": {"$in": list(rfid.LIVE_TAG_STATUSES)}}, {"_id": 0})
    roll = await db.inventory_rolls.find_one({"id": tag["roll_id"]}, {"_id": 0}) if tag else None
    via = "rfid" if roll else "label"
    if not roll:
        roll = await db.inventory_rolls.find_one({"$or": [{"roll_no": code}, {"id": code}]}, {"_id": 0})
    if not roll:
        raise HTTPException(status_code=404, detail={"code": "CODE_UNKNOWN", "message": "Tidak ada roll dengan nomor atau tag ini. Cocokkan dengan nomor di labelnya."})
    ctx = await entity_ctx(request)
    # FIX-1 (B3a SCP-1, P0) — pagar memakai DOKUMEN ROLL ASLI. Dulu dict sintetis `{"entity_id": owner}` sementara
    # field cakupan roll = `owner_entity_id` (dan lokasi = `warehouse_id`) → kedua cek lolos: petugas Soreang/Kanda
    # membaca roll KSC Jakarta & HPP roll Cipta Sandang.
    from services import bawa_transit
    if ctx.warehouse_ids is None or not await bawa_transit.menuju(roll, actor):      # ALUR-KIRIM — yang sedang dibawa ke gudangnya boleh dipindai penerimanya
        assert_entity_access(roll, "inventory_rolls", ctx)
    product = await db.products.find_one({"id": roll.get("product_id")}, {"_id": 0, "name": 1, "sku": 1})
    # Sesi 11 — pindai → aksi: tugas WMS terbuka yang menyentuh roll ini (ambil / terima / potong).
    ors: list = [{"roll_id": roll["id"]}, {"suggested_roll_id": roll["id"]}, {"roll_ids": roll["id"]}, {"roll_id": roll.get("roll_no")}]
    ref = roll.get("reserved_ref") or roll.get("earmarked_for") or {}
    if isinstance(ref, dict) and ref.get("id"):
        # roll dicadangkan untuk SO/transfer → tugas ambil (outbound) atas dokumen itu & produk yang sama
        ors.append({"order_id": ref["id"], "product_id": roll.get("product_id")})
        ors.append({"transfer_id": ref["id"], "product_id": roll.get("product_id")})
    open_tasks = await db.wms_tasks.find(
        {"status": {"$nin": ["completed", "shipped", "dispatched", "cancelled", "done"]}, "$or": ors},
        {"_id": 0, "id": 1, "flow_type": 1, "status": 1, "product_name": 1, "product_id": 1, "customer_name": 1,
         "order_number": 1, "po_number": 1, "task_subtype": 1, "quantity": 1, "unit": 1}).sort("created_at", -1).to_list(5)
    last_scan = roll.get("last_scan")
    if record:
        scan = {"id": new_id("rscan"), "roll_id": roll["id"], "roll_no": roll.get("roll_no"), "code": code, "via": via,
                "owner_entity_id": roll.get("owner_entity_id"),
                "by": actor.get("name", ""), "by_user_id": actor.get("id"), "warehouse_id": warehouse_id or roll.get("warehouse_id"),
                "bin_id": (bin_id or "").strip() or None,
                "roll_warehouse_id": roll.get("warehouse_id"), "roll_status": roll.get("status"), "at": now_iso()}
        await db.roll_scans.insert_one(dict(scan))
        last_scan = {k: scan[k] for k in ("at", "by", "via", "warehouse_id", "bin_id")}
        await db.inventory_rolls.update_one({"id": roll["id"]}, {"$set": {"last_scan": last_scan}})
    from services import rfid_print_service as rps
    hist = await rps.roll_print_history(roll)
    label = {k: hist[k] for k in ("prints_count", "last_printed_qty", "label_outdated", "current_qty", "epc")}
    return {"via": via, "roll": _roll_out(roll, actor), "product_name": (product or {}).get("name"), "sku": (product or {}).get("sku"),
            "tagged": bool(roll.get("rfid_tag_id")), "open_tasks": open_tasks, "last_scan": last_scan, "label": label}


class BrowserLabelPrintPayload(BaseModel):
    channel: str = "browser"


async def _roll_in_scope(roll_id: str, request: Request) -> Dict[str, Any]:
    roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0})
    if not roll:
        raise HTTPException(status_code=404, detail="Roll tidak ditemukan")
    ctx = await entity_ctx(request)
    assert_entity_access(roll, "inventory_rolls", ctx)   # FIX-1 (SCP-1) — dokumen roll asli, bukan dict sintetis
    return roll


@router.get("/rfid/rolls/{roll_id}/print-history")
async def get_roll_print_history(roll_id: str, request: Request) -> Dict[str, Any]:
    """LN-042-T03 — histori cetak label roll: EPC tetap, qty tiap cetak, qty terkini ERP, label basi."""
    await require_permission(request, "wms", "view")
    from services import rfid_print_service as rps
    return await rps.roll_print_history(await _roll_in_scope(roll_id, request))


@router.post("/rfid/rolls/{roll_id}/label-prints")
async def post_browser_label_print(roll_id: str, payload: BrowserLabelPrintPayload, request: Request) -> Dict[str, Any]:
    """LN-042-T03 — catat cetak/cetak ulang label QR dari browser (qty = saldo ERP saat cetak; roll/EPC tidak berubah)."""
    actor = await require_permission(request, "wms", "scan")
    roll = await _roll_in_scope(roll_id, request)
    from services import rfid_print_service as rps
    tag = await db.rfid_tags.find_one({"id": roll.get("rfid_tag_id")}, {"_id": 0, "epc": 1}) if roll.get("rfid_tag_id") else None
    item = {"roll_id": roll["id"], "roll_no": roll.get("roll_no"), "epc": (tag or {}).get("epc"),
            "qty": float(roll.get("length_remaining") or 0), "unit": roll.get("unit", "")}
    rows = await rps.record_label_prints([item], kind="qr_label", channel=(payload.channel or "browser")[:20], actor_name=actor["name"])
    await audit(actor["name"], "roll_label_printed", "inventory_roll", roll["id"],
                {"qty": item["qty"], "reprint": rows[0]["reprint"], "print_seq": rows[0]["print_seq"]})
    return {**rows[0], "history": await rps.roll_print_history(roll)}


@router.post("/rfid/roll-scans")
async def post_roll_scan(payload: RollScanPayload, request: Request) -> Dict[str, Any]:
    """Catat jejak pindai (dipakai antrean offline HP; online memakai GET /rfid/lookup)."""
    actor = await require_permission(request, "wms", "view")
    code = payload.code.strip()
    roll = await db.inventory_rolls.find_one({"$or": [{"roll_no": code}, {"id": code}]}, {"_id": 0})
    via = "label"
    if not roll:
        from services.epc import try_canonical
        tag = await db.rfid_tags.find_one({"epc": try_canonical(code) or code.upper(), "status": "active"}, {"_id": 0})
        roll = await db.inventory_rolls.find_one({"id": tag["roll_id"]}, {"_id": 0}) if tag else None
        via = "rfid"
    if not roll:
        raise HTTPException(status_code=404, detail={"code": "CODE_UNKNOWN", "message": f"Kode '{code}' tidak dikenal"})
    ctx = await entity_ctx(request)
    assert_entity_access(roll, "inventory_rolls", ctx)   # FIX-1 (SCP-1) — dokumen roll asli, bukan dict sintetis
    if payload.warehouse_id:
        from services import location_scope   # FIX-1 — pindai dicatat di gudang lokasi tugas saja
        await location_scope.assert_warehouse(actor, payload.warehouse_id, "mencatat pindai roll di gudang ini")
        from services import warehouse_scope_service as whscope
        # E4.1 — pindai di gudang khusus badan usaha lain tidak boleh dicatat sebagai lokasi
        await whscope.assert_usable(payload.warehouse_id, ctx.pt_izin_gudang, action="mencatat pindai roll di gudang ini")
    at = payload.scanned_at or now_iso()
    scan = {"id": new_id("rscan"), "roll_id": roll["id"], "roll_no": roll.get("roll_no"), "code": code, "via": via,
            "owner_entity_id": roll.get("owner_entity_id"), "by": actor.get("name", ""), "by_user_id": actor.get("id"),
            "warehouse_id": payload.warehouse_id or roll.get("warehouse_id"), "bin_id": (payload.bin_id or "").strip() or None,
            "roll_warehouse_id": roll.get("warehouse_id"), "roll_status": roll.get("status"), "at": at, "offline": bool(payload.scanned_at)}
    await db.roll_scans.insert_one(dict(scan))
    last = {k: scan[k] for k in ("at", "by", "via", "warehouse_id", "bin_id")}
    # last_scan hanya maju (pindai offline lama tidak menimpa pindai yang lebih baru)
    await db.inventory_rolls.update_one({"id": roll["id"], "$or": [{"last_scan": None}, {"last_scan.at": {"$lt": at}}]}, {"$set": {"last_scan": last}})
    return {"ok": True, "roll_no": roll.get("roll_no"), "scan_id": scan["id"], "message": f"Pindai {roll.get('roll_no')} tercatat"}


@router.get("/rfid/roll-scans/{roll_id}")
async def get_roll_scans(roll_id: str, request: Request, limit: int = Query(15, ge=1, le=100)) -> Dict[str, Any]:
    """Riwayat pindai QR/RFID satu roll dari HP gudang (terbaru dulu)."""
    await require_permission(request, "wms", "view")
    roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0, "owner_entity_id": 1, "warehouse_id": 1, "last_scan": 1})
    if not roll:
        raise HTTPException(status_code=404, detail="Roll tidak ditemukan")
    assert_entity_access(roll, "inventory_rolls", await entity_ctx(request))   # FIX-1 (SCP-1)
    rows = await db.roll_scans.find({"roll_id": roll_id}, {"_id": 0}).sort("at", -1).to_list(limit)
    return {"count": len(rows), "scans": rows, "last_scan": roll.get("last_scan")}


@router.get("/rfid/printer-status")
async def printer_status(request: Request, warehouse_id: Optional[str] = None) -> Dict[str, Any]:
    """Status printer label per gudang: online/offline (heartbeat ≤ 5 menit), label menunggu, job tertua."""
    await require_permission(request, "wms", "view")
    ctx = await entity_ctx(request)
    scope = resolve_scope_ids(ctx, None)
    warehouse_id = await _wh_filter(ctx, warehouse_id)   # FIX-1 (UI-55) — printer & antrean per lokasi kerja
    q_dev: Dict[str, Any] = {"type": "printer"}
    if warehouse_id:
        q_dev["warehouse_id"] = warehouse_id
    devices = await db.rfid_devices.find(q_dev, rfid.DEVICE_SECRET_PROJECTION).to_list(200)
    from services import rfid_printer_tujuan as tujuan
    from services.rfid_print_plan import printer_row   # Paket A — satu definisi online/siap (dipakai dialog cetak juga)
    q_job: Dict[str, Any] = {"status": {"$in": ["queued", "printing", "needs_review"]}, **tujuan.gudang_q(warehouse_id)}
    if scope:
        q_job["owner_entity_id"] = {"$in": scope}
    open_jobs = await db.rfid_print_jobs.find(q_job, {"_id": 0, "id": 1, "job_number": 1, "kind": 1, "item_count": 1,
                                                      "warehouse_id": 1, "warehouse_name": 1, "created_at": 1, "status": 1,
                                                      "target_device_id": 1, "target_warehouse_id": 1,
                                                      "review_open": 1, "counts.pending": 1}).sort("created_at", 1).to_list(1000)
    # G1-B — label dari gudang ini yang ditujukan ke printer gudang lain: printer itu ikut ditampilkan di gudangnya
    kurang = {j["target_device_id"] for j in open_jobs if j.get("target_device_id")} - {d["id"] for d in devices}
    if kurang:
        devices += await db.rfid_devices.find({"id": {"$in": sorted(kurang)}, "type": "printer"},
                                              rfid.DEVICE_SECRET_PROJECTION).to_list(200)
    queued = [j for j in open_jobs if j.get("status") == "queued"]
    now = datetime.now(timezone.utc)
    by_wh: Dict[str, Dict[str, Any]] = {}

    def _baris(wid: Optional[str]) -> Dict[str, Any]:
        return by_wh.setdefault(wid or "-", {"warehouse_id": wid, "printers": [], "queued_jobs": 0, "queued_labels": 0,
                                             "oldest_queued_at": None})

    def _gudang_cetak(j: Dict[str, Any]) -> Optional[str]:   # tempat labelnya akan keluar
        return (j.get("target_warehouse_id") if j.get("target_device_id") else None) or j.get("warehouse_id")
    for d in devices:
        # PREP-F — kesehatan PRINTER (dari connector) terpisah dari heartbeat CONNECTOR; PRN-ERP B1 — kemampuan
        # (bawaan hanya tag RFID 70 × 22). Online ≤ 5 mnt, kesehatan segar ≤ 2 mnt (`printer_row`).
        _baris(d.get("warehouse_id"))["printers"].append(printer_row(d, now))
    hidup = {p["id"] for w in by_wh.values() for p in w["printers"] if p["online"]}
    for j in queued:
        w = _baris(_gudang_cetak(j))
        w["queued_jobs"] += 1
        # PRN-ERP K-A — label yang benar-benar menunggu (item dibatalkan tidak dihitung)
        w["queued_labels"] += int((j.get("counts") or {}).get("pending", j.get("item_count")) or 0)
        if not w["oldest_queued_at"] or j["created_at"] < w["oldest_queued_at"]:
            w["oldest_queued_at"] = j["created_at"]
        if j.get("target_device_id") and j["target_device_id"] not in hidup:
            w["menunggu_menyala"] = True   # G1-B — printer tujuannya sendiri mati (walau printer lain di situ hidup)
        elif not j.get("target_device_id"):
            w["tanpa_tujuan"] = True
    for j in open_jobs:  # PREP-F — job sedang dicetak & butir tindak lanjut per gudang
        w = _baris(_gudang_cetak(j))
        w["printing_jobs"] = w.get("printing_jobs", 0) + (1 if j.get("status") == "printing" else 0)
        w["review_items"] = w.get("review_items", 0) + int(j.get("review_open") or 0)
    names = {x["id"]: x.get("name") for x in await db.warehouses.find({}, {"_id": 0, "id": 1, "name": 1}).to_list(200)}
    rows = []
    for w in by_wh.values():
        online = any(p["online"] for p in w["printers"])
        w["warehouse_name"] = names.get(w["warehouse_id"], w["warehouse_id"])
        w["online_printers"] = sum(1 for p in w["printers"] if p["online"])
        # label menunggu tapi printernya mati: printer tujuannya, atau (tanpa tujuan) semua printer gudang itu
        w["stuck"] = bool(w.pop("menunggu_menyala", False)) | bool(w.pop("tanpa_tujuan", False) and not online)
        rows.append(w)
    rows.sort(key=lambda r: (not r["stuck"], -r["queued_labels"]))
    return {"count": len(rows), "warehouses": rows, "total_queued_labels": sum(r["queued_labels"] for r in rows),
            "stuck_warehouses": sum(1 for r in rows if r["stuck"]), "as_of": now_iso()}


@router.get("/rfid/labels")
async def labels_for_document(request: Request, po_id: Optional[str] = None, lot_id: Optional[str] = None,
                              task_id: Optional[str] = None) -> Dict[str, Any]:
    """Cetak massal label QR: semua roll satu PO / lot / tugas penerimaan (hanya-baca)."""
    await require_permission(request, "wms", "view")
    if not (po_id or lot_id or task_id):
        raise HTTPException(status_code=400, detail="Sebutkan po_id, lot_id, atau task_id")
    ctx = await entity_ctx(request)
    scope = resolve_scope_ids(ctx, "all")   # PO / lot / tugasnya disebut: PT penugasan, bukan PT aktif
    q: Dict[str, Any] = {"owner_entity_id": {"$in": scope}} if scope else {}
    if ctx.warehouse_ids is not None:   # G3-A — label hanya untuk roll di gudang tempat kerjanya
        q["warehouse_id"] = {"$in": list(ctx.warehouse_ids)}
    if po_id:
        q["po_id"] = po_id
    if lot_id:
        q["lot_id"] = lot_id
    if task_id:
        q["$or"] = [{"acquired.ref_id": task_id}, {"inbound_task_id": task_id}, {"qc_task_id": task_id}]
    rolls = await db.inventory_rolls.find(q, {"_id": 0, "id": 1, "roll_no": 1, "product_id": 1, "length_initial": 1, "length_remaining": 1,
                                             "unit": 1, "grade": 1, "lot": 1, "supplier_lot": 1, "dye_lot": 1, "warehouse_id": 1, "status": 1}).sort("roll_no", 1).to_list(None)
    pids = list({r.get("product_id") for r in rolls})
    names = {p["id"]: p.get("name") for p in await db.products.find({"id": {"$in": pids}}, {"_id": 0, "id": 1, "name": 1}).to_list(len(pids) or 1)}
    po = await db.purchase_orders.find_one({"id": po_id}, {"_id": 0, "po_number": 1}) if po_id else None
    for r in rolls:
        r["product_name"] = names.get(r.get("product_id"))
        r["length"] = r.get("length_remaining", r.get("length_initial"))
        r["lot"] = r.get("lot") or r.get("supplier_lot")
    return {"count": len(rolls), "rolls": rolls, "po_number": (po or {}).get("po_number")}


@router.get("/rfid/untagged-rolls")
async def get_untagged(request: Request, warehouse_id: Optional[str] = None,
                       entity_id: Optional[str] = None, limit: int = 500, skip: int = 0, q: str = "") -> Dict[str, Any]:
    """FIX-7 (B3b LST-01) — `skip`/`limit` (bawaan 500 = batas lama, maks 2.000) + `total/truncated/skip/limit`
    sungguhan (dulu 500 roll tanpa penanda; jumlah layar dari ringkasan). `q` = nomor roll, lot, atau barang, dicari di semuanya (PP-05).
    ADAPTASI P5 — tiap roll membawa `source_key`/`source_label` (dokumen asal; resolver pratinjau/job cetak)."""
    await require_permission(request, "wms", "view")
    ctx = await entity_ctx(request)
    scope = resolve_scope_ids(ctx, entity_id)
    from pagination import clamp_limit, window_meta
    from services import rfid_print_plan as plan
    lim, sk = clamp_limit(limit, 500, 2000), clamp_limit(skip, 0, 10 ** 7, minimum=0)
    wh, cari = await _wh_filter(ctx, warehouse_id), await _cari_roll(q)
    if cari:
        cari["$or"] += await plan.roll_dokumen(q)
    rolls = await plan.attach_sources(await rfid.untagged_rolls(scope, wh, limit=lim, skip=sk, cari=cari))
    return {"count": len(rolls), "rolls": rolls,
            **window_meta(await rfid.count_untagged_rolls(scope, wh, cari), len(rolls), sk, lim)}


@router.post("/rfid/tags/encode")
async def post_encode(payload: EncodePayload, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "wms", "scan")
    ctx = await entity_ctx(request)
    scope = resolve_scope_ids(ctx, None)
    await _assert_doc_wh(ctx, "inventory_rolls", payload.roll_id, "memasang tag pada roll di gudang ini")   # FIX-1
    tag = await rfid.encode_tag(payload.roll_id, scope, payload.epc, actor["name"])
    # Paket B — asal EPC dicatat: EPC ketikan/pindaian = chip lain (tidak pernah dicetak ulang ber-EPC sama)
    tag["epc_source"] = "manual" if payload.epc else "system"
    await db.rfid_tags.update_one({"id": tag["id"]}, {"$set": {"epc_source": tag["epc_source"]}})
    await audit(actor["name"], "rfid_tag_encoded", "rfid_tag", tag["id"],
                {"epc": tag["epc"], "roll_id": payload.roll_id, "epc_source": tag["epc_source"]})
    return tag


@router.post("/rfid/tags/auto-encode")
async def post_auto_encode(payload: AutoEncodePayload, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "wms", "scan")
    ctx = await entity_ctx(request)
    scope = resolve_scope_ids(ctx, None)
    from services import location_scope   # FIX-1 — tanpa gudang = semua gudang lokasi tugas (bukan semua gudang PT)
    if payload.warehouse_id:
        await location_scope.assert_warehouse(actor, payload.warehouse_id, "memasang tag massal di gudang ini")
    res = await rfid.auto_encode(scope, payload.warehouse_id or await _wh_filter(ctx, None), actor["name"])
    await audit(actor["name"], "rfid_auto_encode", "rfid_tag", "batch", {"encoded": res["encoded"]})
    return res


@router.delete("/rfid/tags/{tag_id}")
async def delete_tag(tag_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "wms", "scan")
    ctx = await entity_ctx(request)
    scope = resolve_scope_ids(ctx, None)
    await _assert_doc_wh(ctx, "rfid_tags", tag_id, "mencabut tag di gudang ini")   # FIX-1
    res = await rfid.retire_tag(tag_id, scope)
    await audit(actor["name"], "rfid_tag_retired", "rfid_tag", tag_id, {})
    return res


# ─── Devices ─────────────────────────────────────────────────────────────────
@router.get("/rfid/devices")
async def get_devices(request: Request, warehouse_id: Optional[str] = None, limit: int = 500,
                      skip: int = 0) -> Dict[str, Any]:
    """FIX-7 (B3b LST-01) — `skip`/`limit` (bawaan 500 = batas lama, maks 1.000) + `total/truncated` sungguhan."""
    await require_permission(request, "wms", "view")
    # FIX-1 (audit B1b UI-55) — pemilih gate/perangkat ikut lokasi kerja (petugas Soreang dulu melihat gate Jakarta &
    # gate uji). Layar master perangkat admin (tanpa lokasi kerja / "Semua lokasi") tetap melihat semuanya.
    _ctx = await entity_ctx(request)
    from pagination import clamp_limit, window_meta
    lim, sk = clamp_limit(limit, 500, 1000), clamp_limit(skip, 0, 10 ** 7, minimum=0)
    wh = await _wh_filter(_ctx, warehouse_id)
    devs = await rfid.list_devices(wh, limit=lim, skip=sk)
    # FIX-3a (K-B3b-09) — layar menyembunyikan tombol detak manual/simulasi bila mode simulasi RFID PT aktif mati.
    return {"count": len(devs), "devices": devs, "rfid_simulation": await rfid.simulation_on(_ctx.active_entity_id or ""),
            **window_meta(await rfid.count_devices(wh), len(devs), sk, lim)}


@router.post("/rfid/devices")
async def post_device(payload: DevicePayload, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "rfid_device", "configure")
    _ctx = await entity_ctx(request)   # FIX-3a (FRM-12) — mode simulasi RFID PT aktif menentukan detak simulasi
    dev = await rfid.create_device(payload.model_dump(), actor["name"], sim_entity=_ctx.active_entity_id or "")
    await audit(actor["name"], "rfid_device_created", "rfid_device", dev["id"], {"code": dev["code"]})
    return dev


@router.patch("/rfid/devices/{device_id}")
async def patch_device(device_id: str, payload: DevicePatch, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "rfid_device", "configure")
    _ctx = await entity_ctx(request)   # FIX-3a (FRM-12)
    dev = await rfid.update_device(device_id, payload.model_dump(exclude_none=True), sim_entity=_ctx.active_entity_id or "")
    await audit(actor["name"], "rfid_device_updated", "rfid_device", device_id, {})
    return dev


@router.delete("/rfid/devices/{device_id}")
async def del_device(device_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "rfid_device", "configure")
    res = await rfid.delete_device(device_id)
    await audit(actor["name"], "rfid_device_deleted", "rfid_device", device_id, {})
    return res


@router.post("/rfid/devices/seed-defaults")
async def post_seed_devices(request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "rfid_device", "configure")
    res = await rfid.seed_default_devices(actor["name"])
    await audit(actor["name"], "rfid_devices_seeded", "rfid_device", "batch", {"created": res["created"]})
    return res


# ─── Reads / Gate / Scan ─────────────────────────────────────────────────────
@router.get("/rfid/reads")
async def get_reads(request: Request, device_id: Optional[str] = None, result: Optional[str] = None,
                    read_type: Optional[str] = None, warehouse_id: Optional[str] = None,
                    limit: int = 100, before: Optional[str] = None) -> Dict[str, Any]:
    """UX-01 — filter di SERVER (read_type=gate → gate_in|gate_out) + cursor `before` (timestamp)."""
    await require_permission(request, "wms", "view")
    # W2-010 — scope owner roll dari sesi server (registry `rfid_reads`), apa pun filter caller.
    from entity_scope import entity_ctx as _ectx, resolve_list_scope as _rls
    ctx = await _ectx(request)
    scope, warehouse_id = _rls("rfid_reads", {}, ctx), await _wh_filter(ctx, warehouse_id)   # P1-B — lokasi kerja, sama dengan `/rfid/passages`
    from pagination import clamp_limit   # FIX-5 (B3b LST-03) — `limit=-1` dulu → `to_list(-1)` → 500
    limit = clamp_limit(limit, 100, 300)
    reads = await rfid.list_reads(device_id, result, read_type, warehouse_id, limit, before, scope=scope)
    return {"count": len(reads), "reads": reads,
            "next_before": reads[-1]["timestamp"] if len(reads) == limit and reads else None}


@router.get("/rfid/gate/{device_id}/status")
async def get_gate_status(device_id: str, request: Request) -> Dict[str, Any]:
    await require_permission(request, "wms", "view")
    from services import rfid_ingest_service as ing
    await _assert_doc_wh(await entity_ctx(request), "rfid_devices", device_id, "melihat gate gudang ini")
    return await ing.gate_status(device_id)


@router.get("/rfid/passages")
async def get_passages(request: Request, device_id: Optional[str] = None, warehouse_id: Optional[str] = None,
                       limit: int = 30, before: Optional[str] = None) -> Dict[str, Any]:
    await require_permission(request, "wms", "view")
    from services import rfid_ingest_service as ing
    from pagination import clamp_limit   # FIX-5 (B3b LST-03)
    limit = clamp_limit(limit, 30, 100)
    rows = await ing.list_passages(device_id, await _wh_filter(await entity_ctx(request), warehouse_id), limit, before)
    return {"count": len(rows), "passages": rows,
            "next_before": rows[-1]["last_at"] if rows and len(rows) == min(limit, 100) else None}


@router.post("/rfid/passages/{passage_id}/acknowledge")
async def post_passage_ack(passage_id: str, payload: Dict[str, Any], request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "wms", "scan")
    note = str(payload.get("note") or "").strip()
    if len(note) < 5:
        raise HTTPException(status_code=400, detail="Catatan tindak lanjut alarm wajib (min. 5 karakter).")
    from services import rfid_ingest_service as ing
    await _assert_doc_wh(await entity_ctx(request), "rfid_passages", passage_id, "menindaklanjuti alarm gate gudang ini")   # FIX-1
    p = await ing.acknowledge_passage(passage_id, actor["name"], note)
    await audit(actor["name"], "rfid_passage_acknowledged", "rfid_passage", passage_id,
                {"verdict": p.get("verdict"), "red": p.get("red_count")}, reason=note)
    return p


@router.post("/rfid/gate/simulate")
async def post_gate_simulate(payload: GateSimPayload, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "wms", "scan")
    ctx = await entity_ctx(request)
    scope = resolve_scope_ids(ctx, None)
    read = await rfid.gate_simulate(payload.device_id, payload.roll_id, scope)
    if read.get("result") == "red":
        await audit(actor["name"], "rfid_gate_alert", "rfid_read", read["id"],
                    {"reason": read.get("reason"), "roll_id": payload.roll_id})
    return read


@router.post("/rfid/reader/scan")
async def post_reader_scan(payload: ReaderScanPayload, request: Request) -> Dict[str, Any]:
    await require_permission(request, "wms", "scan")
    ctx = await entity_ctx(request)
    scope = resolve_scope_ids(ctx, None)
    return await rfid.reader_scan(payload.device_id, scope, sim_entity=ctx.active_entity_id or "")   # FIX-3a (FRM-13)


# ─── Locations ───────────────────────────────────────────────────────────────
@router.get("/rfid/locations")
async def get_locations(request: Request, warehouse_id: Optional[str] = None,
                        entity_id: Optional[str] = None, limit: int = 1000, skip: int = 0, q: str = "") -> Dict[str, Any]:
    """FIX-7 (B3b LST-01) — `skip`/`limit` (bawaan 1.000 = batas lama, maks 2.000) + `total/truncated` sungguhan
    (jumlah tag aktif di cakupan; dulu 1.000 tanpa penanda)."""
    await require_permission(request, "wms", "view")
    ctx = await entity_ctx(request)
    scope = resolve_scope_ids(ctx, entity_id)
    from pagination import clamp_limit, window_meta
    lim, sk = clamp_limit(limit, 1000, 2000), clamp_limit(skip, 0, 10 ** 7, minimum=0)
    wh, cari = await _wh_filter(ctx, warehouse_id), await _cari_roll(q, "epc", "last_seen_location")
    if cari:      # rak yang tercatat ada di rollnya, bukan di tagnya
        from pagination import search_pattern
        rx = {"$regex": search_pattern(q), "$options": "i"}
        rak = [b async for b in db.inventory_rolls.find({"bin_code": rx, "owner_entity_id": {"$in": scope}, "rfid_tag_id": {"$nin": [None, ""]}}, {"_id": 0, "id": 1})]
        cari["$or"].append({"roll_id": {"$in": [b["id"] for b in rak]}})
    items = await rfid.rfid_locations(scope, wh, limit=lim, skip=sk, cari=cari)
    return {"count": len(items), "items": items,
            **window_meta(await rfid.count_tags(scope, wh, "active", cari), len(items), sk, lim)}


# ─── FASE R1 — Print Jobs & Verifikasi ───────────────────────────────────────
@router.get("/rfid/print-jobs")
async def get_print_jobs(request: Request, warehouse_id: Optional[str] = None,
                         status: Optional[str] = None, entity_id: Optional[str] = None, limit: int = 100,
                         skip: int = 0, source: Optional[str] = None, kind: Optional[str] = None,
                         source_in: Optional[str] = None) -> Dict[str, Any]:
    """FIX-7 (B3b LST-01) — `skip`/`limit` (bawaan 100 = batas lama, maks 500) + `total/truncated` sungguhan.
    Paket A — `source` (job satu dokumen, panel progres dibuka ulang dari dokumen) & `kind`. Review M-10 — `source_in`
    (dipisah koma, ≤ 100): job beberapa dokumen dalam SATU kueri (layar berisi banyak tombol dokumen)."""
    await require_permission(request, "wms", "view")
    ctx = await entity_ctx(request)
    from services import rfid_print_service as rps
    from pagination import clamp_limit, window_meta
    lim, sk = clamp_limit(limit, 100, 500), clamp_limit(skip, 0, 10 ** 7, minimum=0)
    scope, wh = resolve_scope_ids(ctx, entity_id), await _wh_filter(ctx, warehouse_id)
    src = [x.strip()[:160] for x in (source_in or "").split(",") if x.strip()][:100] or source
    jobs = await rps.list_print_jobs(scope, wh, status, limit=lim, skip=sk, source=src, kind=kind)
    return {"count": len(jobs), "jobs": jobs,
            **window_meta(await rps.count_print_jobs(scope, wh, status, src, kind), len(jobs), sk, lim)}


@router.post("/rfid/print-jobs/preview")
async def post_print_job_preview(payload: PrintPreviewPayload, request: Request) -> Dict[str, Any]:
    """Paket A — simulasi TANPA efek untuk dialog konfirmasi "Cetak label RFID": keputusan per roll (EPC baru / EPC
    yang ada / dilewati + alasan) dalam urutan cetak, gudang & printer tujuan + statusnya, antrean di depan, pratinjau
    label pertama (profil printer). Tidak membuat tag, EPC, atau job."""
    actor = await require_permission(request, "wms", "scan")
    ctx = await entity_ctx(request)
    from services import location_scope
    from services import rfid_print_plan as plan
    if not payload.roll_ids and not payload.source.strip():
        raise HTTPException(status_code=400, detail="Sebutkan roll_ids atau dokumen (source)")
    # FIX-1 / review M-2 — gudang di luar lokasi tugas (atau roll di luar PT) diblokir TANPA isi roll/EPC/pratinjau.
    # KODE Task 8 — roll berlabel kode lama di tag hidup = ganti tag (EPC baru): izin wms.approve (sama dengan Ganti tag)
    return await plan.preview(payload.roll_ids, payload.source, resolve_scope_ids(ctx, None),
                              allowed_warehouses=await location_scope.warehouse_ids_for(actor),
                              boleh_ganti_tag=await has_permission(actor, "wms", "approve"),
                              printer_id=payload.printer_id.strip() or None)


@router.get("/rfid/print-candidates")
async def get_print_candidates(request: Request, warehouse_id: Optional[str] = None,
                               entity_id: Optional[str] = None,
                               limit: int = Query(500, ge=1, le=2000), q: str = "") -> Dict[str, Any]:
    """Paket B — roll ber-tag yang label RFID-nya belum pernah dicetak (tag `pending_print`, atau tag aktif ber-EPC
    sistem tanpa bukti chip). Melengkapi `/rfid/untagged-rolls` di "Cetak & Verifikasi" (kueri roll tanpa tag tetap).
    ADAPTASI P5 — tiap roll membawa `source_key`/`source_label` (dokumen asal; resolver pratinjau/job cetak)."""
    await require_permission(request, "wms", "view")
    ctx = await entity_ctx(request)
    from services import rfid_print_plan as plan
    scope, cari = resolve_scope_ids(ctx, entity_id), await _cari_roll(q)
    dokumen = await plan.roll_dokumen(q) if cari else []
    if dokumen:
        ids = await db.inventory_rolls.distinct("id", {"owner_entity_id": {"$in": scope}, "length_remaining": {"$gt": 0}, "$or": dokumen})
        cari["$or"] += [{"roll_id": {"$in": ids}}, {"id": {"$in": ids}}]      # daftarnya gabungan tag dan roll
    res = await plan.tagged_candidates(scope, await _wh_filter(ctx, warehouse_id), limit, cari=cari)
    await plan.attach_sources(res["rolls"])
    return res


@router.get("/rfid/retag-candidates")
async def get_retag_candidates(request: Request, warehouse_id: Optional[str] = None, entity_id: Optional[str] = None,
                               q: str = Query("", max_length=80),
                               limit: int = Query(500, ge=1, le=500)) -> Dict[str, Any]:
    """KODE Task 8 (pengendali 22 Des) — panel "Ganti tag (EPC baru)": roll yang PUNYA tag RFID hidup, dicari per nomor
    roll / lot / produk / artikel, di cakupan PT & lokasi tugas (`_wh_filter`). Izin sama dengan ganti tag (wms.approve)."""
    await require_permission(request, "wms", "approve")
    ctx = await entity_ctx(request)
    from services import rfid_print_plan as plan
    return await plan.retag_candidates(resolve_scope_ids(ctx, entity_id), await _wh_filter(ctx, warehouse_id), q, limit)


@router.post("/rfid/print-jobs")
async def post_print_job(payload: PrintJobPayload, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "wms", "scan")
    ctx = await entity_ctx(request)
    from services import rfid_print_service as rps
    # FIX-1 / review M-3 — job cetak hanya untuk gudang lokasi tugas petugas berpagar (sama dengan pratinjau).
    from services import location_scope
    if await location_scope.warehouse_ids_for(actor) is not None:
        whs = sorted({r.get("warehouse_id") or "" async for r in db.inventory_rolls.find(
            {"id": {"$in": list(dict.fromkeys(payload.roll_ids))}}, {"_id": 0, "warehouse_id": 1})})
        for wh in whs:
            await location_scope.assert_warehouse(actor, wh, "membuat job cetak label di gudang ini")
    # G1-B — printer tujuan boleh di gudang mana pun (tidak dibatasi lokasi tugas); printer mati = label menunggu
    from services import rfid_printer_tujuan as tujuan
    jenis = "qr_label" if payload.kind == "qr_label" else "rfid_tag"
    ke = await tujuan.tujuan_pilihan(payload.printer_id, jenis)
    if jenis == "qr_label":
        job = await rps.create_qr_label_job(payload.roll_ids, resolve_scope_ids(ctx, None), actor["name"],
                                            source=payload.source, tujuan=ke, user_id=actor["id"])
    else:   # Paket A — asal dokumen ikut job tag RFID (dulu dibuang)
        # KODE Task 8 (R-T8a) — roll berlabel kode lama di tag hidup diganti tagnya (EPC baru, satu job "Ganti tag")
        # hanya bagi pemegang wms.approve (sama dengan "Ganti tag"); tanpa izin roll itu dilewati `butuh_izin_ganti_tag`.
        job = await rps.create_print_job(payload.roll_ids, resolve_scope_ids(ctx, None), actor["name"],
                                         source=payload.source,
                                         ganti_tag_kode=await has_permission(actor, "wms", "approve"),
                                         tujuan=ke, user_id=actor["id"])
    if ke:
        await tujuan.ingat_printer(actor["id"], jenis, ke["target_device_id"])
    # Satu audit per job: job tag biasa = `rfid_print_job_created`; job ganti tag (kode berubah) = `rfid_tags_replaced`
    # + daftar roll (EPC lama → baru), sama dengan `POST /rfid/rolls/replace-tag`.
    if job.get("replaced") is not None:   # jawaban = job ganti tag itu sendiri (semua roll kode berubah)
        await audit(actor["name"], "rfid_tags_replaced", "rfid_print_job", job["id"],
                    rps.retag_audit(job, job["replaced"], job.get("ditolak") or []), reason=rps.KODE_RETAG_NOTE)
    else:
        await audit(actor["name"], "rfid_print_job_created", "rfid_print_job", job["id"],
                    {"job_number": job["job_number"], "items": job["item_count"], "kind": job.get("kind"),
                     "source": job.get("source") or "", "skipped": len(job.get("skipped") or []),
                     **({"reason_code": job["reason_code"]} if job.get("reason_code") else {})})
    ganti = job.get("retag_job")
    if ganti:   # KODE Task 8 — job ganti tag yang dibuat bersama job tag biasa juga diaudit (satu baris + daftar roll)
        await audit(actor["name"], "rfid_tags_replaced", "rfid_print_job", ganti["id"],
                    {**rps.retag_audit(ganti, ganti["replaced"], ganti.get("ditolak") or []), "with_job": job["id"]},
                    reason=rps.KODE_RETAG_NOTE)
    return rps.public_job(job)   # PRN-ERP M9 — tanpa ZPL ber-^RFW di jawaban pengguna


@router.get("/rfid/print-jobs/{job_id}")
async def get_print_job(job_id: str, request: Request) -> Dict[str, Any]:
    """Paket A — + konteks panel progres: printer gudang & peringatan, posisi antrean, izin Tandai Tercetak, progres C5.
    G1-B — `bisa_batal`: pengguna ini boleh membatalkan label job ini yang belum mulai dicetak."""
    actor = await require_permission(request, "wms", "view")
    ctx = await entity_ctx(request)
    from services import rfid_print_plan as plan
    from services import rfid_print_service as rps
    from services import rfid_print_ulang
    await _assert_doc_wh(ctx, "rfid_print_jobs", job_id, "membuka job cetak gudang ini")   # FIX-1
    job = await rps.get_print_job(job_id, resolve_scope_ids(ctx, None))
    return rps.public_job({**job, **await plan.job_context(job),   # PRN-ERP M9
                           "bisa_batal": await rfid_print_ulang.boleh_batal(actor, job)})


@router.get("/rfid/print-jobs/{job_id}/zpl")
async def get_print_job_zpl(job_id: str, request: Request):
    await require_permission(request, "wms", "view")
    ctx = await entity_ctx(request)
    from fastapi.responses import PlainTextResponse
    from services import rfid_print_service as rps
    await _assert_doc_wh(ctx, "rfid_print_jobs", job_id, "mengunduh job cetak gudang ini")   # FIX-1
    job = await rps.get_print_job(job_id, resolve_scope_ids(ctx, None))
    # PRN-ERP P6 — job RFID diunduh TANPA blok chip (^RS/^RFW/^RFR/^HV): kirim manual di samping connector = dua chip
    # ber-EPC sama. Nama berkas & header ikut menyatakannya.
    no_chip = rps.zpl_without_chip(job)
    name = f"{job.get('job_number', job_id)}{'-tanpa-chip' if no_chip else ''}.zpl"
    return PlainTextResponse(rps.job_zpl(job), headers={
        "Content-Disposition": f"attachment; filename={name}",
        "X-KN-ZPL-Chip": "removed" if no_chip else "none"})


@router.post("/rfid/print-jobs/{job_id}/mark-printed")
async def post_mark_printed(job_id: str, request: Request, payload: Optional[MarkPrintedPayload] = None) -> Dict[str, Any]:
    """Paket A (pemilik 20 Des) — job tag RFID: izin PERSETUJUAN (`wms.approve`) dan ditolak bila printer RFID gudang
    itu aktif (`PRINTER_ACTIVE`: biarkan printer menulis & membaca balik chip). Job Label QR / teks: izin pindai (tetap)."""
    actor = await require_permission(request, "wms", "scan")
    ctx = await entity_ctx(request)
    from services import rfid_print_service as rps
    await _assert_doc_wh(ctx, "rfid_print_jobs", job_id, "menandai cetak job gudang ini")   # FIX-1
    kind = ((await db.rfid_print_jobs.find_one({"id": job_id}, {"_id": 0, "kind": 1})) or {}).get("kind") or "rfid_tag"
    if kind in rps.RFID_WRITE_KINDS:
        actor = await require_permission(request, "wms", "approve")
    reason = ((payload.reason if payload else "") or "").strip()
    job = await rps.mark_printed(job_id, resolve_scope_ids(ctx, None), actor["name"], reason=reason)
    await audit(actor["name"], "rfid_print_job_printed", "rfid_print_job", job_id, {"via": "manual", "kind": kind},
                reason=reason)
    return rps.public_job(job)   # PRN-ERP M9


@router.post("/rfid/print-jobs/{job_id}/verify/start")
async def post_verify_start(job_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "wms", "scan")
    ctx = await entity_ctx(request)
    from services import rfid_print_service as rps
    await _assert_doc_wh(ctx, "rfid_print_jobs", job_id, "memverifikasi job cetak gudang ini")   # FIX-1
    return await rps.start_verify(job_id, resolve_scope_ids(ctx, None), actor["name"])


@router.post("/rfid/verify-sessions/{session_id}/scan")
async def post_verify_scan(session_id: str, payload: VerifyScanPayload, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "wms", "scan")
    ctx = await entity_ctx(request)
    from services import rfid_print_service as rps
    if payload.source == "device":
        raise HTTPException(status_code=400, detail="Scan berlabel device hanya lewat /rfid/ingest (X-Device-Key)")
    await _assert_doc_wh(ctx, "rfid_verify_sessions", session_id, "memindai sesi verifikasi gudang ini")   # FIX-1
    return await rps.scan_session(session_id, payload.epcs, resolve_scope_ids(ctx, "all"),   # PP-18 — PT penugasan: sesinya memuat semua PT di gudang itu
                                  ["print_verify", "cycle_count"], payload.source, actor["name"])


@router.post("/rfid/verify-sessions/{session_id}/complete")
async def post_verify_complete(session_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "wms", "scan")
    ctx = await entity_ctx(request)
    from services import rfid_print_service as rps
    await _assert_doc_wh(ctx, "rfid_verify_sessions", session_id, "menyelesaikan sesi verifikasi gudang ini")   # FIX-1
    sess = await rps.complete_verify(session_id, resolve_scope_ids(ctx, None))
    from services import rfid_live   # ulasan akhir M3 — sinyal ikut membawa id job (rincian job terbuka di layar lain)
    rfid_live.verifikasi_cetak_selesai(session_id, sess)
    await audit(actor["name"], "rfid_verify_completed", "rfid_verify_session", session_id,
                {"result": sess.get("result"), "missing": len(sess.get("missing", [])),
                 "extra": len(sess.get("extra", []))})
    return sess


@router.post("/rfid/rolls/set-routing")
async def post_set_routing(payload: RoutingPayload, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "wms", "update")
    ctx = await entity_ctx(request)
    from services import rfid_print_service as rps
    if ctx.warehouse_ids is not None:   # FIX-1 — rute roll hanya untuk roll di lokasi tugas
        from services import location_scope
        async for r in db.inventory_rolls.find({"id": {"$in": list(payload.roll_ids)}}, {"_id": 0, "warehouse_id": 1}):
            await location_scope.assert_warehouse(actor, r.get("warehouse_id") or "", "mengatur rute roll di gudang ini")
    res = await rps.set_routing(payload.roll_ids, payload.routing,
                                resolve_scope_ids(ctx, None), actor["name"])
    await audit(actor["name"], "roll_routing_set", "inventory_roll", "bulk",
                {"routing": payload.routing, "rolls": len(payload.roll_ids)})
    return res


# ─── FASE R3 — Device Ingest API (middleware Kotlin / Chainway) ──────────────
class IngestEvent(BaseModel):
    epc: str
    event_id: Optional[str] = None      # RF-16 — idempotensi per device
    captured_at: Optional[str] = None
    antenna: Optional[int] = None
    rssi: Optional[float] = None


class IngestPayload(BaseModel):
    epcs: list[str] = []
    events: list[IngestEvent] = []
    batch_id: Optional[str] = None
    session_id: Optional[str] = None   # RF-07 — handheld menyetor sweep ke sesi (bukti device)


class AckPayload(BaseModel):
    attempt_id: Optional[str] = None


@router.post("/rfid/devices/{device_id}/api-key")
async def post_device_api_key(device_id: str, request: Request,
                              regenerate: bool = False) -> Dict[str, Any]:
    actor = await require_permission(request, "rfid_device", "configure")
    from services import rfid_ingest_service as ing
    res = await ing.ensure_api_key(device_id, regenerate)
    await audit(actor["name"], "rfid_device_key_issued", "rfid_device", device_id,
                {"regenerate": regenerate})
    return res


@router.post("/rfid/ingest")
async def post_ingest(payload: IngestPayload, request: Request) -> Dict[str, Any]:
    """Device fisik (gate/handheld) kirim batch EPC. Auth: header X-Device-Key."""
    from services import rfid_ingest_service as ing
    device = await ing.authenticate(request.headers.get("X-Device-Key"))
    if device.get("type") == "handheld":
        # FIX-3b (RFID-5) — key handheld C72 hanya sah lewat `/api/handheld` (key + SESI OPERATOR, PREP-G); dulu key
        # yang bocor bisa mengisi sesi verifikasi/cek muat (lintas PT) tanpa pengguna.
        raise HTTPException(status_code=409, detail={
            "code": "HANDHELD_SESSION_REQUIRED",
            "message": "Handheld wajib memakai jalur /api/handheld dengan sesi operator — /rfid/ingest hanya untuk "
                       "gate/fixed reader lama."})
    if payload.session_id:
        return await ing.ingest_into_session(device, payload.session_id,
                                             payload.epcs + [e.epc for e in payload.events])
    return await ing.ingest(device, payload.epcs, [e.model_dump() for e in payload.events], payload.batch_id)


@router.post("/rfid/heartbeat")
async def post_heartbeat(request: Request) -> Dict[str, Any]:
    from services import rfid_ingest_service as ing
    device = await ing.authenticate(request.headers.get("X-Device-Key"))
    return await ing.heartbeat(device)


@router.get("/rfid/device-jobs/pending")
async def get_device_jobs(request: Request, limit: int = Query(5, ge=1, le=5)) -> Dict[str, Any]:
    """Printer RFID (middleware) menarik antrean ZPL. Auth: X-Device-Key. PREP-F — header opsional
    `X-Connector-Instance` (lease stabil per instance connector)."""
    from services import rfid_ingest_service as ing
    device = await ing.authenticate(request.headers.get("X-Device-Key"))
    return await ing.pending_jobs_for_device(device, limit, request.headers.get("X-Connector-Instance"))


@router.post("/rfid/device-jobs/{job_id}/ack")
async def post_device_job_ack(job_id: str, request: Request, payload: Optional[AckPayload] = None) -> Dict[str, Any]:
    from services import rfid_ingest_service as ing
    device = await ing.authenticate(request.headers.get("X-Device-Key"))
    return await ing.ack_job_printed(device, job_id, (payload.attempt_id if payload else None)
                                     or request.query_params.get("attempt_id"))


# ─── FASE R6 — Insiden (alarm gate merah), shrinkage, kesehatan device ───────
class IncidentNotePayload(BaseModel):
    note: str = ""


@router.get("/rfid/incidents")
async def get_incidents(request: Request, status: Optional[str] = None,
                        warehouse_id: Optional[str] = None, limit: int = 100, skip: int = 0) -> Dict[str, Any]:
    """FIX-5 (B3b LST-01/03) — `skip`/`limit` (1–500) + `total`/`truncated` (dulu `limit` tanpa batas, 100 diam)."""
    await require_permission(request, "wms", "view")
    from services import rfid_incident_service as inc
    from pagination import clamp_limit, window_meta
    lim, sk = clamp_limit(limit, 100, 500), clamp_limit(skip, 0, 10 ** 6, minimum=0)
    wh = await _wh_filter(await entity_ctx(request), warehouse_id)   # FIX-1
    rows = await inc.list_incidents(status, wh, lim, skip=sk)
    return {"count": len(rows), "incidents": rows, **window_meta(await inc.count_incidents(status, wh), len(rows), sk, lim)}


@router.post("/rfid/incidents/{incident_id}/acknowledge")
async def post_incident_ack(incident_id: str, payload: IncidentNotePayload,
                            request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "wms", "update")
    from services import rfid_incident_service as inc
    await _assert_doc_wh(await entity_ctx(request), "rfid_incidents", incident_id, "mengakui insiden gudang ini")   # FIX-1
    row = await inc.acknowledge(incident_id, actor["name"], payload.note)
    await audit(actor["name"], "rfid_incident_ack", "rfid_incident", incident_id, {})
    return row


@router.post("/rfid/incidents/{incident_id}/resolve")
async def post_incident_resolve(incident_id: str, payload: IncidentNotePayload,
                                request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "wms", "update")
    from services import rfid_incident_service as inc
    await _assert_doc_wh(await entity_ctx(request), "rfid_incidents", incident_id, "menyelesaikan insiden gudang ini")   # FIX-1
    row = await inc.resolve(incident_id, actor["name"], payload.note)
    await audit(actor["name"], "rfid_incident_resolved", "rfid_incident", incident_id, {})
    return row


@router.get("/rfid/shrinkage-report")
async def get_shrinkage(request: Request, days: int = Query(30, ge=1, le=366), warehouse_id: Optional[str] = None) -> Dict[str, Any]:
    await require_permission(request, "wms", "view")
    from services import rfid_incident_service as inc
    return await inc.shrinkage_report(days, await _wh_filter(await entity_ctx(request), warehouse_id))


@router.get("/rfid/device-health")
async def get_device_health(request: Request, warehouse_id: Optional[str] = None) -> Dict[str, Any]:
    await require_permission(request, "wms", "view")
    from services import rfid_incident_service as inc
    return await inc.device_health(await _wh_filter(await entity_ctx(request), warehouse_id))


# ─── CYCLE COUNT RFID — stock opname kilat via sweep handheld ────────────────
class CycleCountStartPayload(BaseModel):
    warehouse_id: str


@router.post("/rfid/cycle-count/start")
async def post_cc_start(payload: CycleCountStartPayload, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "wms", "scan")
    ctx = await entity_ctx(request)
    from services import cycle_count_service as cc
    from services import warehouse_scope_service as whscope
    # E4.1 — opname RFID di gudang khusus badan usaha lain = menghitung barang orang.
    await whscope.assert_usable(payload.warehouse_id, ctx.pt_izin_gudang,
                                action="melakukan stock opname RFID di sini")
    from services import location_scope   # FIX-1 (STM-IN-02) — opname RFID hanya di gudang lokasi tugas
    await location_scope.assert_warehouse(actor, payload.warehouse_id, "melakukan stock opname RFID di gudang ini")
    # PP-18 (PG-324) — satu gudang dihitung sekali, lingkupnya sama dengan alat pindai (`handheld_tasks.cycle_entities`): semua PT penugasan yang memakai
    # gudang itu, bukan PT yang sedang dipilih di layar
    wh = await db.warehouses.find_one({"id": payload.warehouse_id}, {"_id": 0}) or {}
    return await cc.start(payload.warehouse_id, sorted(e for e in resolve_scope_ids(ctx, "all") if whscope.is_usable(wh, e)), actor["name"])


@router.post("/rfid/cycle-count/{session_id}/complete")
async def post_cc_complete(session_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "wms", "scan")
    from services import cycle_count_service as cc
    _ctx = await entity_ctx(request)
    await _assert_doc_wh(_ctx, "rfid_verify_sessions", session_id, "menyelesaikan opname RFID gudang ini")   # FIX-1
    res = await cc.complete(session_id, actor["name"], resolve_scope_ids(_ctx, "all"))
    await audit(actor["name"], "rfid_cycle_count_completed", "rfid_cycle_count", res["id"],
                {"cc_number": res["cc_number"], "accuracy": res["accuracy_pct"]})
    return res


@router.get("/rfid/cycle-counts")
async def get_cc_list(request: Request, warehouse_id: Optional[str] = None, limit: int = 30,
                      skip: int = 0) -> Dict[str, Any]:
    """FIX-7 (B3b LST-01) — `skip`/`limit` (bawaan 30 = batas lama, maks 200) + `total/truncated` sungguhan."""
    await require_permission(request, "wms", "view")
    from services import cycle_count_service as cc
    ctx = await entity_ctx(request)
    from pagination import clamp_limit, window_meta
    lim, sk = clamp_limit(limit, 30, 200), clamp_limit(skip, 0, 10 ** 7, minimum=0)
    wh, scope = await _wh_filter(ctx, warehouse_id), resolve_scope_ids(ctx, "all")
    rows = await cc.list_counts(wh, scope, limit=lim, skip=sk)
    return {"count": len(rows), "counts": rows, **window_meta(await cc.count_counts(wh, scope), len(rows), sk, lim)}


@router.get("/rfid/cycle-counts/{cc_id}")
async def get_cc_detail(cc_id: str, request: Request) -> Dict[str, Any]:
    await require_permission(request, "wms", "view")
    from services import cycle_count_service as cc
    _ctx = await entity_ctx(request)
    await _assert_doc_wh(_ctx, "rfid_cycle_counts", cc_id, "membuka hasil opname RFID gudang ini")   # FIX-1
    return await cc.get_count(cc_id, resolve_scope_ids(_ctx, "all"))


# ─── PREP-F — printer label CP30EN (protokol connector + antrean/tinjauan/ganti tag) ─────────
from routers import rfid_printers as _rfid_printers  # noqa: E402
router.include_router(_rfid_printers.router)
