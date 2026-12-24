"""Inbound Receiving router (extra): QC inspection queue/decision + Goods-Received document.

Dipisah dari `routers/inbound_receiving.py` agar file router di bawah batas guardrail.
Semua endpoint memakai prefix /api yang sama; tidak ada konflik path dengan router utama.
"""
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException, Request
from db import db
from dependencies import require_any_permission, require_permission, audit
from entity_scope import assert_entity_access, entity_ctx, pastikan_akses
from core_utils import safe_doc
from schemas import QCDecision, ReceiveUomPreviewIn, ReceivingUomSettingsIn
from input_rules import KNIn, ReasonStr

router = APIRouter(prefix="/api")


# ═══════════════════════════════════════════════════════════════════════════
# FASE F-1 — PENERIMAAN BERBASIS SATUAN SUPPLIER (F1-04 · F1-05 · F1-08)
# ═══════════════════════════════════════════════════════════════════════════
async def _load_task_for_uom(task_id: str, request: Request) -> Dict[str, Any]:
    """Ambil inbound task + cegah akses lintas-entitas (INV-ENTITY-01)."""
    await require_permission(request, "wms", "view")
    task = safe_doc(await db.wms_tasks.find_one({"id": task_id}, {"_id": 0}))
    if not task:
        raise HTTPException(status_code=404, detail="Inbound task tidak ditemukan")
    assert_entity_access(task, "wms_tasks", await entity_ctx(request))
    if task.get("flow_type") != "inbound":
        raise HTTPException(status_code=400, detail="Task ini bukan inbound task")
    return task


async def _receive_tolerance_pct(task: Dict[str, Any]) -> float:
    from services.config_service import get_effective_settings
    po = await db.purchase_orders.find_one({"id": task.get("po_id")}, {"_id": 0, "entity_id": 1})
    settings = await get_effective_settings((po or {}).get("entity_id"))
    return float((settings.get("purchasing", {}) or {}).get("receive_tolerance_percent", 2.0) or 0)


@router.get("/inbound/tasks/{task_id}/uom-options")
async def inbound_uom_options(task_id: str, request: Request) -> Dict[str, Any]:
    """F1-04 — satuan yang sah untuk penerimaan task ini + faktor + hint + sisa 2 satuan.

    Dipakai layar Inbound agar operator bisa memilih **satuan supplier** (mis. `cone`)
    dan mengetik qty apa adanya dari surat jalan.
    """
    from services import receiving_uom_service as rus
    task = await _load_task_for_uom(task_id, request)
    out = await rus.uom_options(task)
    out["receive_tolerance_percent"] = await _receive_tolerance_pct(task)
    from services.config_resolver import value_of as _cfg_value
    out["supplier_dn_mode"] = await _cfg_value("receiving.supplier_dn_mode", {"entity_id": task.get("entity_id")}) or "warn"
    out["supplier_dn_known"] = sorted({*(task.get("supplier_dn_numbers") or []),
                                       *([task["supplier_dn_number"]] if task.get("supplier_dn_number") else [])})
    return out


@router.post("/inbound/tasks/{task_id}/preview-uom")
async def inbound_preview_uom(task_id: str, payload: ReceiveUomPreviewIn,
                              request: Request) -> Dict[str, Any]:
    """F1-05 — pratinjau konversi + cek sisa/toleransi **tanpa menulis** apa pun."""
    from services import receiving_uom_service as rus
    task = await _load_task_for_uom(task_id, request)
    try:
        return await rus.preview(task, payload.doc_uom, payload.doc_qty,
                                 tolerance_pct=await _receive_tolerance_pct(task))
    except rus.ReceivingUomError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/receiving/uom-settings")
async def get_receiving_uom_settings(request: Request) -> Dict[str, Any]:
    """F1-08 — kebijakan input satuan supplier (configurable tanpa deploy)."""
    from services import receiving_uom_service as rus
    await require_permission(request, "wms", "view")
    ctx = await entity_ctx(request)
    return {**await rus.get_settings(ctx.active_entity_id), "modes": list(rus.INPUT_MODES)}


@router.put("/receiving/uom-settings")
async def update_receiving_uom_settings(payload: ReceivingUomSettingsIn,
                                       request: Request) -> Dict[str, Any]:
    from services import receiving_uom_service as rus
    actor = await require_permission(request, "settings", "manage")
    try:
        out = await rus.update_settings(payload.model_dump(exclude_none=True), actor["name"])
    except rus.ReceivingUomError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await audit(actor, "update", "system_settings", "receiving",
                "Kebijakan satuan supplier saat penerimaan diubah")
    return {**out, "modes": list(rus.INPUT_MODES)}


@router.get("/inbound/qc/queue")
async def qc_inspection_queue(request: Request) -> List[Dict[str, Any]]:
    """Depth #3a — antrian inspeksi QC: task inbound berstatus `qc_pending`
    (barang di karantina menunggu keputusan terima/tolak)."""
    # Keputusan owner 2026-10-21 — peran QC melihat antreannya lewat izin domain qc.view.
    await require_any_permission(request, [("wms", "view"), ("qc", "view")])
    from services.qc_service import quarantine_qty_for_task, quarantine_breakdown
    ctx = await entity_ctx(request)
    # FIX-1 (K-B1-01) — antrean QC ikut lokasi kerja (saringan tampilan); PT tetap PT aktif (keputusan QC per PT).
    from entity_scope import resolve_work_scope
    tasks = await db.wms_tasks.find(
        await resolve_work_scope("wms_tasks", {"flow_type": "inbound", "status": "qc_pending"}, ctx, cross_pt=False),
        {"_id": 0},
    ).sort("updated_at", -1).to_list(200)
    po_ids = list({t.get("po_id") for t in tasks if t.get("po_id")})
    pos = {p["id"]: p for p in await db.purchase_orders.find(
        {"id": {"$in": po_ids}}, {"_id": 0}).to_list(100)}
    prod_ids = list({t.get("product_id") for t in tasks if t.get("product_id")})
    prods = {p["id"]: p for p in await db.products.find(
        {"id": {"$in": prod_ids}}, {"_id": 0}).to_list(500)}
    whs = {w["id"]: w for w in await db.warehouses.find({}, {"_id": 0}).to_list(100)}
    from services import inspection_service as _ins
    spk = {d["task_id"]: d for d in await db[_ins.COLL].find(
        {"task_id": {"$in": [t["id"] for t in tasks]}, "status": {"$in": list(_ins.OPEN_STATUSES)}},
        {"_id": 0, "id": 1, "number": 1, "status": 1, "task_id": 1, "assigned_name": 1, "summary": 1}).to_list(500)}
    qc4 = await _ins.spk_qc_kedatangan([t["id"] for t in tasks], {d["id"]: tid for tid, d in spk.items()})   # G3-C — tahap 4 poin

    def tahap(d: Optional[Dict[str, Any]], kunci: str) -> Optional[Dict[str, Any]]:
        s = (d or {}).get("summary") or {}
        return {**{k: d.get(k) or "" for k in ("id", "number", "status", "assigned_name", "decision_label")},
                "checked": s.get(kunci) or 0, "total": s.get("lines") or 0} if d else None
    out = []
    for t in tasks:
        po = pos.get(t.get("po_id"), {})
        prod = prods.get(t.get("product_id"), {})
        # Tugas QC hasil makloon (tanpa PO): nomor MKO & nama mitra dari tugasnya sendiri.
        t["supplier_name"] = po.get("supplier_name", "") or t.get("supplier_name", "")
        t["po_number"] = t.get("po_number") or po.get("po_number", "") or t.get("mko_number", "")
        t["product_name"] = t.get("product_name") or prod.get("name", "")
        t["sku"] = prod.get("sku", "")
        t["warehouse_name"] = whs.get(t.get("warehouse_id"), {}).get("name", "")
        t["quarantine_qty"] = await quarantine_qty_for_task(t["id"])
        # FE-10 — satuan sumber eksplisit (yard/kg) + rincian per satuan; layar tidak lagi menebak "m".
        qb = await quarantine_breakdown(t["id"], t.get("unit") or "")
        t["quarantine_unit"], t["quarantine_by_unit"], t["quarantine_unit_mixed"] = qb["unit"], qb["by_unit"], qb["mixed"]
        t["inspection"] = tahap(spk.get(t["id"]), "md_checked")   # F-14 — SPK terbuka = tempat keputusan
        t["qc_spk"] = tahap(qc4.get(t["id"]), "qc_checked")
        out.append(safe_doc(t))
    return out


@router.post("/inbound/tasks/{task_id}/qc-decision")
async def qc_decision(task_id: str, payload: QCDecision, request: Request) -> Dict[str, Any]:
    """Depth #3a — keputusan inspeksi QC: terima (→available) &/atau tolak
    (→damaged / retur ke supplier dengan Nota Debit otomatis)."""
    # Keputusan owner 2026-10-21 — memutus karantina = qc.release (sama dengan putusan dokumen inspeksi).
    actor = await require_any_permission(request, [("wms", "update"), ("qc", "release")])
    task = safe_doc(await db.wms_tasks.find_one({"id": task_id}, {"_id": 0}))
    if not task:
        raise HTTPException(status_code=404, detail="Inbound task tidak ditemukan")
    # INV-ENTITY-01 (KN-076-IDOR-WRITE-INBOUND P1): cegah mutasi task lintas-entitas.
    assert_entity_access(task, "wms_tasks", await entity_ctx(request))
    if task.get("status") != "qc_pending":
        raise HTTPException(
            status_code=400,
            detail=f"Task harus berstatus qc_pending untuk inspeksi (current: {task.get('status')})")
    # F-14 (keputusan owner Q-03a) — SATU keputusan: selama SPK penerimaannya terbuka, karantina diputus lewat SPK.
    from services import inspection_service as _ins
    open_spk = await db[_ins.COLL].find_one({"task_id": task_id, "status": {"$in": list(_ins.OPEN_STATUSES)}},
                                            {"_id": 0, "number": 1})
    if open_spk:
        raise HTTPException(status_code=409, detail=(
            f"Keputusan karantina mengikuti SPK {open_spk.get('number', '')} — tutup SPK itu dengan keputusan "
            "(Gudang → SPK Inspeksi); roll diterima/ditolak otomatis."))
    from services.qc_service import process_qc_decision
    if float(payload.reject_qty or 0) > 0.01:
        # FIX-3a (B3b FRM-09 #3) — menolak barang (rusak / retur supplier) wajib ber-alasan ≥ 5 huruf (K-14).
        from input_rules import require_reason
        payload.reason = require_reason(payload.reason, label="Alasan menolak barang")
    try:
        result = await process_qc_decision(
            task, payload.accept_qty, payload.reject_qty,
            payload.reject_disposition, payload.reason, actor,
            accept_grade=payload.accept_grade, defects=payload.defects,
            return_remedy=payload.return_remedy, return_remedy_reason=payload.return_remedy_reason)
    except HTTPException:
        raise   # 409 SAGA_IN_PROGRESS / STATE_CHANGED dari klaim atomik
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(actor["name"], "qc_decision", "wms_task", task_id, result)
    return result


class InspectionRequestIn(KNIn):
    requested: bool = True
    reason: ReasonStr


@router.post("/inbound/tasks/{task_id}/inspection-request")
async def inbound_inspection_request(task_id: str, payload: InspectionRequestIn, request: Request) -> Dict[str, Any]:
    """FIX-6 (keputusan pemilik 10 Nov) — penanda "minta inspeksi" SAAT PENERIMAAN (pelengkap penanda di baris PO).
    Roll tugas ini dirutekan ke gedung berperan inspeksi (draf PA `purpose=inspection`). Boleh sebelum barang diposting
    (tugas belum QC) dan saat menunggu keputusan QC (roll karantina tugas ikut ditandai); alasan K-14, beraudit."""
    actor = await require_any_permission(request, [("wms", "update"), ("qc", "release"), ("goods_receipt", "review")])
    task = safe_doc(await db.wms_tasks.find_one({"id": task_id}, {"_id": 0}))
    if not task or task.get("flow_type") != "inbound":
        raise HTTPException(status_code=404, detail="Inbound task tidak ditemukan")
    assert_entity_access(task, "wms_tasks", await entity_ctx(request))
    from services import location_scope
    await location_scope.assert_warehouse(actor, task.get("warehouse_id", ""), "menandai penerimaan di gudang ini")
    from services import inbound_task_state as _its
    allowed = list(_its.RECEIVABLE) + ["qc_pending"]
    if task.get("status") not in allowed:
        raise HTTPException(status_code=409, detail=(
            f"Penanda minta inspeksi hanya sebelum barang lepas karantina — tugas berstatus "
            f"'{_its.status_label(task.get('status', ''))}'."))
    from core_utils import now_iso
    mark = ({"requested": True, "source": "receiving", "reason": payload.reason, "by": actor.get("name", ""),
             "at": now_iso()} if payload.requested else
            {"requested": False, "source": "receiving", "reason": payload.reason, "by": actor.get("name", ""),
             "at": now_iso(), "previous": task.get("inspection_request")})
    # CAS — status tugas masih sebelum barang lepas karantina; kalah balapan → 409.
    res = await db.wms_tasks.find_one_and_update({"id": task_id, "status": {"$in": allowed}},
                                                 {"$set": {"inspection_request": mark, "updated_at": now_iso()}},
                                                 projection={"_id": 0, "id": 1})
    if not res:
        raise HTTPException(status_code=409, detail="Tugas baru saja berubah — muat ulang.")
    rolls = await db.inventory_rolls.update_many(
        {"$or": [{"qc_task_id": task_id}, {"grn_task_id": task_id}],
         "status": {"$in": ["receiving", "quarantine", "blocked"]}},
        {"$set": {"inspection_request": mark}})
    await audit(actor["name"], "inbound_inspection_request", "wms_task", task_id,
                {"requested": payload.requested, "rolls": rolls.modified_count}, reason=payload.reason)
    return {"task_id": task_id, "inspection_request": mark, "rolls_marked": rolls.modified_count}


@router.get("/inbound/po/{po_id}/receiving-goods-document")
async def generate_receiving_goods_document(po_id: str, request: Request):
    """
    Generate Receiving Goods document (like surat jalan) for completed PO.

    Shows all received items with batch/lot/qty details.
    """
    from datetime import datetime, timezone

    await require_permission(request, "wms", "view")

    po = safe_doc(await db.purchase_orders.find_one({"id": po_id}, {"_id": 0}))
    if not po:
        raise HTTPException(status_code=404, detail="Purchase Order tidak ditemukan")
    await pastikan_akses(po, "purchase_orders", await entity_ctx(request))   # FIX-1 (G-SCOPE-01) — PO PT lain

    # Get all completed inbound tasks for this PO
    tasks = await db.wms_tasks.find({
        "po_id": po_id,
        "status": "completed"
    }, {"_id": 0}).to_list(100)

    if not tasks:
        raise HTTPException(status_code=400, detail="Belum ada inbound task yang completed untuk PO ini")

    # Build items table
    items_rows = ""
    for task in tasks:
        items_rows += f"""
        <tr>
            <td>{task.get('sku', '')}</td>
            <td>{task.get('product_name', '')}</td>
            <td>{task.get('quantity', 0.0)}</td>
            <td>{task.get('unit', '')}</td>
            <td>{task.get('batch', '-')}</td>
            <td>{task.get('lot', '-')}</td>
            <td>{task.get('bin_id', '-')}</td>
        </tr>
        """

    html = f"""
    <html>
    <head>
        <title>Surat Penerimaan Barang - {po['po_number']}</title>
        <style>
            @page {{size: A4 portrait; margin: 12mm}}
            body {{font-family: Arial, sans-serif; padding: 0; color: #111}}
            .header {{display: flex; justify-content: space-between; border-bottom: 2px solid #111; padding-bottom: 16px; margin-bottom: 20px}}
            h1 {{margin: 0; font-size: 24px}}
            h2 {{margin: 10px 0; font-size: 18px}}
            table {{width: 100%; border-collapse: collapse; margin-top: 18px}}
            td, th {{border: 1px solid #ddd; padding: 10px; text-align: left}}
            th {{background: #f5f5f5; font-weight: bold}}
            .info-section {{margin: 20px 0}}
            .signature {{display: flex; justify-content: space-between; margin-top: 60px}}
            .signature div {{text-align: center}}
            footer {{margin-top: 40px; border-top: 1px solid #ddd; padding-top: 12px; color: #555; font-size: 12px}}
        </style>
    </head>
    <body>
        <div class="header">
            <div>
                <h1>Kain Nusantara</h1>
                <p style="color: #555; margin: 5px 0">Enterprise Textile Warehouse</p>
            </div>
            <div style="text-align: right">
                <h2>SURAT PENERIMAAN BARANG</h2>
                <p style="margin: 5px 0"><strong>{po['po_number']}</strong></p>
                <p style="margin: 5px 0">{datetime.now(timezone.utc).strftime('%d %b %Y')}</p>
            </div>
        </div>

        <div class="info-section">
            <h3>Informasi PO</h3>
            <p><strong>Supplier:</strong> {po['supplier_name']}</p>
            <p><strong>Kontak:</strong> {po.get('supplier_contact', '-')}</p>
            <p><strong>Gudang Tujuan:</strong> {po.get('warehouse_name', '-')} ({po.get('warehouse_city', '')})</p>
            <p><strong>Tanggal Expected:</strong> {po.get('expected_delivery_date', '-')}</p>
        </div>

        <h3>Barang yang Diterima</h3>
        <table>
            <thead>
                <tr>
                    <th>SKU</th>
                    <th>Nama Produk</th>
                    <th>Qty Diterima</th>
                    <th>Unit</th>
                    <th>Batch</th>
                    <th>Lot</th>
                    <th>Bin Location</th>
                </tr>
            </thead>
            <tbody>
                {items_rows}
            </tbody>
        </table>

        <div class="signature">
            <div>
                <p>Diterima Oleh</p>
                <br/><br/>
                <p><strong>_________________</strong></p>
                <p>Warehouse Staff</p>
            </div>
            <div>
                <p>Disetujui Oleh</p>
                <br/><br/>
                <p><strong>_________________</strong></p>
                <p>Warehouse Manager</p>
            </div>
        </div>

        <footer>
            <p>Dokumen ini dibuat secara otomatis oleh sistem Kain Nusantara WMS.</p>
            <p>Barang diterima dalam kondisi baik dan sesuai dengan spesifikasi PO.</p>
        </footer>
    </body>
    </html>
    """

    from fastapi.responses import HTMLResponse
    return HTMLResponse(content=html)
