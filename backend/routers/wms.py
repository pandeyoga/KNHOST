"""WMS router: tasks, scanning, stage advance."""
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException, Request, Response
from pymongo import ReturnDocument
from db import db
from services import pintu_status
from dependencies import has_permission, require_permission, audit
from core_utils import now_iso, safe_doc
from entity_scope import entity_ctx, resolve_work_scope, assert_entity_access
from services.shipment_service import dispatch_task

router = APIRouter(prefix="/api")

FLOW_STAGES = {
    "inbound": ["created", "in_transit", "receiving", "qc_check", "put_away", "done"],
    "outbound": ["created", "picking", "packing", "staging", "dispatched"],
    "transfer": ["created", "picking", "in_transit", "receiving", "done"],
    "picking": ["created", "picking", "done"],
}

# KN-078-WMS-RESURRECTION (INV-STATE-01): status terminal WMS — advance/scan HARUS ditolak.
# Mencakup 'completed' (dipakai flow inbound) selain terminal FLOW_STAGES (done/dispatched) + cancelled.
TERMINAL_STATUSES = {"done", "dispatched", "completed", "cancelled"}


@router.get("/wms/tasks")
async def list_tasks(request: Request, response: Response, line: str = "", entity_id: str = "", jenis: str = "",
                     kapan: str = "", dari: str = "", sampai: str = "", kota: str = "", pengantar: str = "",
                     pemasok: str = "", cari: str = "", urut: str = "") -> List[Dict[str, Any]]:
    """FIX-5 (B3b LST-01) — tugas AKTIF s.d. 2.000 + riwayat selesai 200 terbaru (aturan lama KN-E50) — kini
    jumlah sungguhan di header `X-Total-Count` (aktif + selesai) dan `X-Truncated` bila TUGAS AKTIF terpotong.

    G3-A — `jenis` (inbound | outbound | sample_cut | keluar, dipakai HP gudang) = hanya tugas AKTIF jenis itu, membawa tanggal
    kirim/datang, kota, dan pengantarnya, dengan saringan pekerjaan yang sama seperti layar komputer."""
    actor = await require_permission(request, "wms", "view")
    ctx = await entity_ctx(request)
    # FIX-1 (K-B1-01/02, B2a FLW-IN-07, B3a SCP-3) — pekerjaan fisik per GEDUNG dalam lokasi kerja, lintas PT yang
    # ditugaskan (dulu dipagari PT aktif: petugas Rancamalang melihat 2 dari 6 tugas gedungnya). `entity_id` = saringan
    # PT eksplisit. Tiap baris membawa label PT pemilik & jenis tugas (`work_entity_name`, `task_kind_label`).
    query = await resolve_work_scope("wms_tasks", {}, ctx, entity_id or None)
    # FASE L — tugas gudang ikut berpagar lini (penerimaan kain printing bukan
    # pekerjaan staf woven). Tugas lama tanpa lini tetap terlihat.
    from services import line_scope as _lines
    query = _lines.narrow(query, actor, line)
    if jenis:
        from services import saringan_gudang as sg
        if jenis not in sg.JENIS:
            raise HTTPException(status_code=422, detail="Jenis tugas tidak dikenal.")
        query = {"$and": [query, sg.JENIS[jenis]]}
    # KN-E50 — semua tugas AKTIF selalu ikut (tugas lama tak hilang dari HP); riwayat selesai dibatasi.
    done = ["completed", "cancelled", "dispatched"]
    aktif = {"$and": [query, {"status": {"$nin": done}}]}
    if jenis:
        masuk = jenis == "inbound"
        ids = await (sg.saring_datang(aktif, sg.SaringDatang(kapan=kapan, dari=dari, sampai=sampai, pemasok=pemasok,
                                                             cari=cari, urut=urut)) if masuk else
                     sg.saring_kirim(aktif, sg.SaringKirim(kapan=kapan, dari=dari, sampai=sampai, kota=kota,
                                                           pengantar=pengantar, cari=cari, urut=urut)))
        if ids is None:
            ids = await db.wms_tasks.find(aktif, {"_id": 0, "id": 1}).sort("created_at", -1).to_list(None)
            ids = [x["id"] for x in ids]
        rows = await sg.halaman(ids, 0, 2000)
        rows = await (sg.lengkapi_datang(rows) if masuk else sg.lengkapi_kirim(rows))
        response.headers.update({"X-Total-Count": str(len(ids)), "X-Truncated": "1" if len(ids) > len(rows) else "0"})
        return await _perkaya(rows)
    active = await db.wms_tasks.find(aktif, {"_id": 0}) \
        .sort("created_at", -1).to_list(2000)
    closed = await db.wms_tasks.find({"$and": [query, {"status": {"$in": done}}]}, {"_id": 0}) \
        .sort("created_at", -1).to_list(200)
    tasks = sorted(active + closed, key=lambda t: str(t.get("created_at") or ""), reverse=True)
    n_active = await db.wms_tasks.count_documents({"$and": [query, {"status": {"$nin": done}}]})         if len(active) >= 2000 else len(active)
    n_closed = await db.wms_tasks.count_documents({"$and": [query, {"status": {"$in": done}}]})         if len(closed) >= 200 else len(closed)
    response.headers.update({"X-Total-Count": str(n_active + n_closed),
                             "X-Truncated": "1" if n_active > len(active) else "0",
                             "X-Closed-Total": str(n_closed)})
    return await _perkaya(tasks)


async def _perkaya(tasks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Nama barang dan gudang, tanda tahan batal, label PT dan jenis tugas."""
    pids = list({t.get("product_id") for t in tasks if t.get("product_id")})
    wids = list({t.get("warehouse_id") for t in tasks if t.get("warehouse_id")})
    products = {p["id"]: p for p in await db.products.find({"id": {"$in": pids}}, {"_id": 0, "id": 1, "name": 1, "sku": 1})
                .to_list(len(pids) + 1)}
    warehouses = {w["id"]: w for w in await db.warehouses.find({"id": {"$in": wids}}, {"_id": 0, "id": 1, "name": 1, "city": 1})
                  .to_list(len(wids) + 1)}
    # BTP-3 — tanda tahan batal/tutup sisa: SATU kueri untuk seluruh daftar (layar HP & Operasi Gudang menampilkannya
    # sebelum pengguna menekan tombol dan kena 409).
    from services import so_cancel_service, syarat_kirim
    held = await so_cancel_service.held_orders(list({t["order_id"] for t in tasks if t.get("order_id")}))
    from services import permintaan_perubahan_service as pps   # PP-27
    diubah = await pps.tugas_ditahan(tasks)
    from services.saringan_gudang import SELESAI_KELUAR
    tahan = await syarat_kirim.tanda_kirim(t["order_id"] for t in tasks if t.get("order_id") and t.get("flow_type") == "outbound"   # C5
                                           and t.get("status") not in SELESAI_KELUAR)
    for task in tasks:
        task["tahan_kirim"] = tahan.get(task.get("order_id")) if task.get("flow_type") == "outbound" and task.get("status") not in SELESAI_KELUAR else None
        task["held_reason"] = so_cancel_service.HELD_LABEL if task.get("order_id") in held else pps.LABEL_DITAHAN if task["id"] in diubah else (task["tahan_kirim"] or {}).get("label")
        task["tahan_ubah"] = diubah.get(task["id"])
        prod = products.get(task.get("product_id"), {})
        wh = warehouses.get(task.get("warehouse_id"), {})
        task["product_name"] = prod.get("name", "")
        task["sku"] = prod.get("sku", "")
        task["warehouse_name"] = wh.get("name", "")
        task["warehouse_city"] = wh.get("city", "")
    from services import versi_warna
    from services.work_labels import label_rows
    await versi_warna.tandai_tugas(tasks)   # VP-3 — sesudah namanya dibaca ulang dari master
    await label_rows(tasks)
    return tasks


@router.post("/wms/tasks/outbound-from-order/{order_id}")
async def create_outbound_from_order(order_id: str, request: Request) -> List[Dict[str, Any]]:
    actor = await require_permission(request, "wms", "create")
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    if not order:
        raise HTTPException(status_code=404, detail="Order tidak ditemukan")
    from entity_scope import guard_doc   # FIX-1 (G-SCOPE-01) — SO PT lain; G3-A — orang gudang lewat kaitan fisiknya
    await guard_doc(request, "sales_orders", order, strict=False)
    from services import fulfillment_status
    # P2-B — pesanan lama yang terlanjur "Dikirim" padahal ada barang yang tidak pernah diminta diambil ikut bisa dilengkapi
    if order["status"] not in ["confirmed", "partially_picked", "picked", "partially_shipped"] and not (
            order["status"] == "shipped" and await fulfillment_status.kurang_tugas(order)):
        raise HTTPException(status_code=409, detail="Tugas ambil hanya bisa dibuat untuk pesanan yang sudah dilepas ke gudang dan belum terkirim semua.")
    # Sub-fase 1.8 — idempotent via service (cegah duplikasi dgn auto-create saat confirm); kuncinya di sana
    created_tasks = await fulfillment_status.lahirkan_tugas(order_id, actor)
    await audit(actor["name"], "outbound_tasks_created", "wms_task", order_id,
                {"order_number": order["number"], "tasks_count": len(created_tasks)})
    return created_tasks


def _pt_lokasi(ctx: Any) -> List[str]:
    """T-41 — gudang adalah tempat, bukan milik satu PT: yang ditawarkan di bilah atas = gudang yang melayani salah satu PT penugasan
    akunnya, apa pun PT yang sedang dipilih (menggantikan M33). Gudang khusus PT di luar penugasannya tetap tidak ditawarkan; orang
    gudang melihat semuanya."""
    return [] if ctx.lintas_pt_gudang and not ctx.menu_gudang else list(ctx.allowed_entity_ids)


@router.get("/wms/my-location-scope")
async def my_location_scope(request: Request) -> Dict[str, Any]:
    """IMP-20 — indikator cakupan lokasi aktif untuk pengguna yang sedang masuk."""
    actor = await require_permission(request, "wms", "view")
    from services import location_scope
    ctx = await entity_ctx(request)
    return await location_scope.summary(actor, request.headers.get(location_scope.VIEW_HEADER) or "", _pt_lokasi(ctx),
                                        per_gedung=ctx.lintas_pt_gudang)


@router.get("/location-scope")
async def location_scope_summary(request: Request) -> Dict[str, Any]:
    """FIX-1 (K-B1-01) — bilah cakupan "Lokasi: … ▾" untuk SEMUA akun login (sales/QC/MD juga melihat stok & tugas):
    lokasi kerja, cakupan tampilan aktif (header `X-Location-Scope`), pilihan yang boleh, anjuran bila belum diatur."""
    from dependencies import current_user
    from services import location_scope
    actor = await current_user(request)
    ctx = await entity_ctx(request)
    return await location_scope.summary(actor, request.headers.get(location_scope.VIEW_HEADER) or "", _pt_lokasi(ctx),
                                        per_gedung=ctx.lintas_pt_gudang)


@router.post("/wms/tasks/{task_id}/takeover")
async def takeover_task(task_id: str, payload: Dict[str, Any], request: Request) -> Dict[str, Any]:
    """IMP-20/DEC-09 — supervisor mengambil alih tugas lokasi lain; alasan wajib & tercatat."""
    actor = await require_permission(request, "wms", "update")
    if not await has_permission(actor, "wms", "approve"):   # PR-T2 — dulu nama peran supervisor gudang/manajer/admin
        raise HTTPException(status_code=403, detail=(
            "Anda belum punya akses untuk mengambil alih tugas. Minta Admin menambahkan akses 'Operasi Gudang (WMS)'."))
    reason = str((payload or {}).get("reason") or "").strip()
    if len(reason) < 5:
        raise HTTPException(status_code=400, detail="Alasan mengambil alih wajib diisi (minimal 5 karakter).")
    task = safe_doc(await db.wms_tasks.find_one({"id": task_id}, {"_id": 0}))
    if not task:
        raise HTTPException(status_code=404, detail="Task tidak ditemukan")
    assert_entity_access(task, "wms_tasks", await entity_ctx(request))
    if task["status"] in TERMINAL_STATUSES:
        raise HTTPException(status_code=409, detail="Task sudah selesai — tidak bisa diambil alih.")
    entry = {"by": actor["name"], "by_id": actor["id"], "reason": reason, "at": now_iso(),
             "from": task.get("assigned_to_name") or "", "warehouse_id": task.get("warehouse_id")}
    updated = await db.wms_tasks.find_one_and_update(
        {"id": task_id}, {"$set": {"assigned_to": actor["id"], "assigned_to_name": actor["name"], "updated_at": now_iso()},
                         "$push": {"takeover_log": entry}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    await audit(actor["name"], "wms_task_takeover", "wms_task", task_id, entry, reason=reason)
    return safe_doc(updated)


@router.post("/wms/tasks/{task_id}/advance")
async def advance_task(task_id: str, request: Request, expected_status: Optional[str] = None) -> Dict[str, Any]:
    """Maju satu tahap. `expected_status` (opsional, dikirim UI) = status yang DILIHAT pengguna;
    bila sudah berubah (klik ganda / orang lain lebih dulu) → 409, bukan melompat dua tahap."""
    actor = await require_permission(request, "wms", "update")
    task = safe_doc(await db.wms_tasks.find_one({"id": task_id}, {"_id": 0}))
    if task and expected_status and task.get("status") != expected_status:
        raise HTTPException(status_code=409, detail={"code": "STATE_CHANGED",
                            "message": f"Tugas sudah berstatus '{task.get('status')}' (Anda melihat '{expected_status}'). Muat ulang layar."})
    if not task:
        raise HTTPException(status_code=404, detail="Task tidak ditemukan")
    assert_entity_access(task, "wms_tasks", await entity_ctx(request))  # S#074 IDOR
    # GRN Fase 0.1 — tugas penerimaan hanya boleh maju lewat aksi penerimaan (scan/QC/complete);
    # `advance` dulu bisa membawa put_away → completed TANPA posting stok/HPP/GL.
    if task.get("flow_type") == "inbound":
        raise HTTPException(status_code=409, detail={"code": "USE_RECEIVING_FLOW", "message": (
            "Tugas penerimaan tidak bisa dimajukan manual. Gunakan alur penerimaan "
            "(Terima → Selesai) agar stok, HPP, dan jurnal tercatat.")})
    stages = task.get("stages", FLOW_STAGES.get(task["flow_type"], ["created", "done"]))
    status = task["status"]
    # KN-078-WMS-RESURRECTION (P2, INV-STATE-01): anti-resurrection.
    # (1) Task terminal TIDAK boleh di-advance (cegah double-proses/double-receipt).
    if status in TERMINAL_STATUSES:
        raise HTTPException(status_code=409, detail=f"Task sudah terminal ('{status}') — tidak bisa di-advance.")
    # (2) Status di luar alur (vocab mismatch) → JANGAN reset current_idx ke 0 (itu akar bug).
    #     Tolak eksplisit; gunakan aksi alur yang sesuai (scan-receive/qc-decision/complete).
    if status not in stages:
        raise HTTPException(
            status_code=409,
            detail=f"Status '{status}' di luar alur {task['flow_type']}; gunakan aksi alur yang sesuai (scan/QC/complete).")
    current_idx = stages.index(status)
    if current_idx >= len(stages) - 1:
        raise HTTPException(status_code=409, detail="Task sudah di stage akhir")
    next_stage = stages[current_idx + 1]
    if task["flow_type"] == "outbound":   # BTP-3 (A2-4) — tahan selama permintaan batal/tutup sisa menunggu
        from services import so_cancel_service
        await so_cancel_service.assert_not_pending(task.get("order_id"))
        from services import permintaan_perubahan_service as pps   # PP-27
        await pps.tolak_bila_ditahan(task)
        if next_stage == "staging":   # GQ-1 — area muat hanya untuk barang yang sudah lulus QC permintaan sales
            from services import qc_pesanan
            await qc_pesanan.pastikan_muat(task.get("order_id") or "", task.get("warehouse_id"), task.get("rencana_id") or "", task_id)
    update_data = {"status": next_stage, "updated_at": now_iso()}
    # Sub-fase 1.8 — outbound mencapai 'dispatched': delegasi ke shipment_service
    # (SSOT-safe: roll committed→in_transit_sales + catat shipment, BUKAN $inc balance).
    if next_stage == "dispatched" and task["flow_type"] == "outbound":
        from services import loading_check_service as _lc   # pagar sama dengan jalur dispatch utama (QC & loading)
        from services import terbit_sj   # G4-A — kiriman yang sudah masuk perjalanan terbit sekaligus, bukan per barang
        await terbit_sj.tolak_per_tugas(task)
        await _lc.dispatch_guard(task.get("order_id"), task.get("warehouse_id"), task.get("rencana_id") or "", task_id)
        updated_task, shipment = await dispatch_task(task, None, actor["name"], cek_muat=True)
        await audit(actor["name"], "wms_task_advanced", "wms_task", task_id,
                    {"status": updated_task["status"], "shipment_no": shipment["shipment_no"]})
        return updated_task
    # Sesi 13 — CAS: status harus masih sama seperti saat dibaca; klik ganda → 409.
    from services.kunci_pesanan import kunci_pesanan   # G6-B — menunggu koreksi pesanan yang sedang ditulis
    async with kunci_pesanan((task.get("order_id") or "") if task["flow_type"] == "outbound" else "", "tugas gudang"):
        if task["flow_type"] == "outbound":   # VP-3 — versi yang tokonya tidak (jadi) setuju tidak ikut disiapkan
            from services import versi_warna
            await versi_warna.pastikan_kirim(task.get("order_id") or "", [task.get("product_id")], ambil=True)
        updated = await pintu_status.ambil("wms_tasks",
            {"id": task_id, "status": status}, {"$set": update_data}, aktor=actor
        )
    if not updated:
        raise HTTPException(status_code=409, detail={"code": "STATE_CHANGED",
                            "message": f"Tugas sudah berubah dari '{status}' (aksi lain masuk lebih dulu). Muat ulang layar."})
    if task["flow_type"] == "outbound" and task.get("order_id"):   # G6-B — barangnya mulai disiapkan
        from services import permintaan_perubahan_service as pps
        await pps.tutup_yang_mustahil(task["order_id"])
    await audit(actor["name"], "wms_task_advanced", "wms_task", task_id, {"status": next_stage})
    return safe_doc(updated)
