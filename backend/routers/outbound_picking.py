"""Outbound Picking router: scan-based picking with multi-warehouse support & escalation."""
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from db import db
from services import pintu_status
from dependencies import require_permission, audit
from entity_scope import assert_entity_access, entity_ctx, pastikan_akses, proyeksi_pagar, pt_disaring, resolve_work_scope
from core_utils import new_id, now_iso, safe_doc
from services.fulfillment_status import recompute_so_status
from services.doc_events import atas_nama
from services import outbound_task_state as _ots   # FIX-3b — tabel transisi tugas ambil (daftar-izin + CAS)
from services.pesanan_tuntas import kunci_pesanan   # G6-B — satu kunci untuk semua yang mengubah satu pesanan
from input_rules import require_reason, require_qty

router = APIRouter(prefix="/api")


async def _auto_release_due_scheduled() -> int:
    """Order Pengambilan — rilis otomatis task picking terjadwal yang tanggal ambilnya
    sudah tiba (hold_until <= hari ini) → 'created' (masuk antrean aktif gudang)."""
    from services.analytics_time import now_wib
    today = now_wib().date().isoformat()   # Trial 22 Okt (E1) — tanggal ambil = tanggal WIB
    with atas_nama("Sistem"):   # yang membuka daftar bukan pemicunya: tanggalnya yang tiba
        res = await pintu_status.tulis_banyak("wms_tasks",
            {"flow_type": "outbound", "status": "scheduled", "hold_until": {"$lte": today, "$ne": ""}},
            {"$set": {"status": "created", "updated_at": now_iso()}}, catatan="Tanggal ambilnya tiba")
    return res.modified_count


OUTBOUND_LIST_DEFAULT, OUTBOUND_LIST_MAX = 200, 500


@router.get("/outbound/tasks")
async def list_outbound_tasks(request: Request, status: str = None, warehouse_id: str = None,
                              entity_id: str = None, task_subtype: str = None, exclude_status: str = "",
                              limit: int = OUTBOUND_LIST_DEFAULT, skip: int = 0, kapan: str = "", dari: str = "",
                              sampai: str = "", kota: str = "", pengantar: str = "", cari: str = "",
                              urut: str = "", terbuka: bool = False) -> Any:
    """List all outbound picking tasks, optionally filtered.

    W-1 (Gelombang 2) — ter-scope entitas aktif (X-Entity-Id / ?entity_id), konsisten
    dengan inbound. entity_id='all' utk role lintas-entitas.

    FIX-7 (B3b LST-01) — dulu `to_list(200)` diam-diam (tugas ke-201 dst. tak terjangkau, termasuk tugas potong
    sample yang disaring layar Cutting dari 200 tugas yang sama). Kini `skip`/`limit` (bawaan 200, maks 500) + jumlah
    sungguhan di header `X-Total-Count`/`X-Truncated`; `task_subtype` (mis. `sample_cut`) & `exclude_status`
    (dipisah koma) disaring di SERVER. Bentuk respons tetap array (kompatibel)."""
    await require_permission(request, "wms", "view")
    await _auto_release_due_scheduled()

    from services import saringan_gudang as sg
    query: Dict[str, Any] = {"flow_type": "outbound", "source_type": "sales_order"}
    excl = [s for s in (exclude_status or "").split(",") if s.strip()]
    if terbuka:   # G3-A — "barang mau dikirim": yang barangnya masih di gudang
        excl += [s for s in sg.SELESAI_KELUAR if s not in excl]
    if status:
        query["status"] = status if status not in excl else {"$in": []}
    else:
        query["status"] = {"$nin": ["scheduled", *excl]}  # hold pengambilan dikecualikan dari antrean aktif
    if warehouse_id:
        query["warehouse_id"] = warehouse_id
    if task_subtype:
        query["task_subtype"] = task_subtype
    ctx = await entity_ctx(request)
    # FIX-1 (K-B1-02) — antrean keluar per GEDUNG dalam lokasi kerja, lintas PT yang ditugaskan (PT = label +
    # saringan `entity_id`); dulu dipagari PT aktif. Aksi tetap diperiksa per tugas (`assert_entity_access`).
    query = await resolve_work_scope("wms_tasks", query, ctx, entity_id)

    from pagination import clamp_limit, window_meta, window_headers
    lim = clamp_limit(limit, OUTBOUND_LIST_DEFAULT, OUTBOUND_LIST_MAX)
    sk = clamp_limit(skip, 0, 10 ** 7, minimum=0)
    # G3-A (G2 pemilik) — saringan tanggal kirim, kota tujuan, kurir/armada, ambil sendiri, dan kata cari dikerjakan
    # server (sama di komputer dan HP); setiap tugas membawa tanggal kirimnya.
    ids = await sg.saring_kirim(query, sg.SaringKirim(kapan=kapan, dari=dari, sampai=sampai, kota=kota,
                                                      pengantar=pengantar, cari=cari, urut=urut))
    if ids is not None:
        total, tasks = len(ids), await sg.halaman(ids, sk, lim)
    else:
        total = await db.wms_tasks.count_documents(query)
        tasks = await (db.wms_tasks.find(query, {"_id": 0}).sort([("created_at", -1), ("id", -1)])
                       .skip(sk).limit(lim).to_list(lim))
    await sg.lengkapi_kirim(tasks)
    
    # Enrich with SO info
    so_ids = list(set(t.get("order_id") for t in tasks if t.get("order_id")))
    # Cek UI UAT v3 — dulu to_list(100) memotong pesanan bila tugas > 100 SO → nama pelanggan kosong di panel.
    orders = {o["id"]: o for o in await db.sales_orders.find(
        {"id": {"$in": so_ids}}, {"_id": 0, "id": 1, "customer_name": 1, "total_amount": 1, "backorders": 1}).to_list(len(so_ids) or 1)}
    from services.fulfillment_status import open_backorder_qty
    
    # F-10 — status termin CBD/DP per SO: alasan tahan tampil di daftar & panel kirim (bukan baru ketahuan saat klik).
    from services import dispatch_payment_gate as _gate
    holds = await _gate.holds_for_orders(so_ids)
    from services import so_cancel_service   # BTP-3 — tanda tahan; SATU kueri untuk seluruh halaman
    from services import syarat_kirim        # C5 — sebab dan jalannya, tanpa angka uang
    held = await so_cancel_service.held_orders(so_ids)
    tahan = await syarat_kirim.tanda_kirim(so_ids, holds)
    for task in tasks:
        if task.get("order_id"):
            order = orders.get(task["order_id"], {})
            task["customer_name"] = order.get("customer_name", "")
            task["order_total"] = order.get("total_amount", 0)
            # Trial 22 Okt (E4) — sisa backorder SO untuk produk tugas ini: tugas 800/800 terkirim ≠ pesanan selesai.
            task["so_backorder_qty"] = open_backorder_qty(order, task.get("product_id", ""))
            hold = holds.get(task["order_id"])
            task["payment_hold"] = hold if hold and hold["applies"] else None
            task["tahan_kirim"] = tahan.get(task["order_id"]) if task.get("status") not in sg.SELESAI_KELUAR else None
            task["held_reason"] = so_cancel_service.HELD_LABEL if task["order_id"] in held else (task["tahan_kirim"] or {}).get("label")
    from services.work_labels import label_rows
    await label_rows(tasks)
    from fastapi.encoders import jsonable_encoder
    from starlette.responses import JSONResponse
    return JSONResponse(jsonable_encoder(tasks), headers=window_headers(window_meta(total, len(tasks), sk, lim)))


@router.get("/outbound/tertahan")
async def outbound_tertahan(request: Request, warehouse_id: str = "", entity_id: str = None) -> Dict[str, Any]:
    """C5 — barang yang sudah dipesan di gudang ini tetapi tugas ambilnya menunggu syarat bayar: sebab dan jalannya, tanpa angka uang."""
    await require_permission(request, "wms", "view")
    from services import syarat_kirim
    from services.location_scope import view_for
    ctx = await entity_ctx(request)
    ids = (await view_for(ctx))["ids"]
    if warehouse_id:
        ids = [warehouse_id] if ids is None or warehouse_id in ids else []
    if ctx.lintas_pt_gudang and ids is not None:   # G3-A — petugas gudang: barang PT mana pun yang ada di gudangnya
        pt = pt_disaring(ctx, entity_id)
        saring = {"entity_id": pt} if pt and pt != "all" else {}
    else:
        saring = await resolve_work_scope("sales_orders", {}, ctx, entity_id)
    rows = await syarat_kirim.belum_turun({**saring, **({"allocations.warehouse_id": {"$in": ids}} if ids is not None else {})}, ids)
    from services.work_labels import label_rows
    await label_rows(rows)
    return {"rows": rows, "total": len(rows)}


@router.get("/outbound/filter-options")
async def outbound_filter_options(request: Request, entity_id: str = None, warehouse_id: str = "") -> Dict[str, Any]:
    """G3-A — isi saringan "barang mau dikirim" (tanggal, kota tujuan, cara kirim, kurir/armada) + jumlahnya, untuk gudang
    tempat kerja pembaca."""
    await require_permission(request, "wms", "view")
    from services import saringan_gudang as sg
    query: Dict[str, Any] = {"flow_type": "outbound", "source_type": "sales_order", "status": {"$ne": "scheduled"}}
    if warehouse_id:
        query["warehouse_id"] = warehouse_id
    return await sg.pilihan_kirim(await resolve_work_scope("wms_tasks", query, await entity_ctx(request), entity_id))


async def _roll_tugas_lain(task: Dict[str, Any], picked: set) -> set:
    """G3-C — roll pesanan yang sama yang diambil lewat tugas lain (barang Pending yang terisi, ganti roll yang ditolak): yang sudah
    dipindai di sana, dan yang menjadi bagian tugas yang belum selesai diambil. Dulu setiap tugas menyebut semua roll pesanannya."""
    tugas = await db.wms_tasks.find({"order_id": task.get("order_id"), "flow_type": "outbound", "product_id": task.get("product_id"),
                                     "warehouse_id": task.get("warehouse_id"), "status": {"$ne": "cancelled"}, "id": {"$ne": task["id"]}},
                                    {"_id": 0, "allocation_id": 1, "quantity": 1, "picked_qty": 1, "scan_log": 1}).to_list(200)
    if not tugas:
        return set()
    so = await db.sales_orders.find_one({"id": task.get("order_id")}, {"_id": 0, "allocations.id": 1, "allocations.rolls.roll_id": 1}) or {}
    bagian = {a.get("id"): {r.get("roll_id") for r in a.get("rolls") or []} for a in so.get("allocations") or []}
    dipindai = {e["roll_id"] for t in tugas for e in t.get("scan_log") or [] if e.get("scan_type") == "pick" and e.get("roll_id")}
    dijatah = {r for t in tugas if float(t.get("quantity") or 0) - float(t.get("picked_qty") or 0) > 0.01
               for r in bagian.get(t.get("allocation_id")) or ()}
    return (dipindai | (dijatah - set(bagian.get(task.get("allocation_id")) or ()))) - picked


@router.get("/outbound/tasks/{task_id}/pick-list")
async def task_pick_list(task_id: str, request: Request) -> Dict[str, Any]:
    """Cek UI UAT v3 (2026-10-21) — roll yang HARUS diambil untuk tugas ini (dulu layar Barang Keluar hanya punya kolom
    scan, sehingga staf harus mencetak Surat Pengambilan Barang di layar lain untuk tahu roll mana): roll teralokasi SO
    ini di gudang & produk tugas (nomor, LOT, lokasi, panjang, sudah diambil/belum) + reservasi potong yang belum
    dipotong."""
    await require_permission(request, "wms", "view")
    task = safe_doc(await db.wms_tasks.find_one({"id": task_id}, {"_id": 0}))
    if not task:
        raise HTTPException(status_code=404, detail="Outbound task tidak ditemukan")
    assert_entity_access(task, "wms_tasks", await entity_ctx(request))
    picked = {e.get("roll_id") for e in task.get("scan_log") or [] if e.get("scan_type") in ("pick", "cut") and e.get("roll_id")}
    rolls = await db.inventory_rolls.find(
        {"reserved_ref.id": task.get("order_id"), "product_id": task.get("product_id"),
         "warehouse_id": task.get("warehouse_id"), "status": {"$nin": ["delivered", "in_transit_sales", "cancelled"]}},
        {"_id": 0, "id": 1, "roll_no": 1, "lot": 1, "bin_id": 1, "bin_code": 1, "location_code": 1, "length_remaining": 1,
         "unit": 1, "status": 1}).sort("roll_no", 1).to_list(None)
    lain = await _roll_tugas_lain(task, picked)
    rolls = [r for r in rolls if r["id"] not in lain]
    from services.roll_ditolak_pesanan import tanda_banyak   # G3-C — roll pesanan ini yang ditolak MD Quality/QC
    ditolak = await tanda_banyak(r["id"] for r in rolls)
    from services import qc_pesanan   # GQ-1 — roll mana yang menunggu, lulus, atau tidak lolos QC permintaan sales
    qc = await qc_pesanan.untuk_layar(await db.sales_orders.find_one({"id": task.get("order_id")}, {"_id": 0}) or {}) or {}
    per_qc = qc.pop("per", {})
    qc.pop("rolls", None)
    from services.roll_service import pending_cuts
    cuts = [c for c in await pending_cuts(task.get("order_id"))
            if c["product_id"] == task.get("product_id") and c["warehouse_id"] == task.get("warehouse_id")]
    if any(r.get("bin_id") and not (r.get("bin_code") or r.get("location_code")) for r in rolls):   # roll lama hanya menyimpan id raknya
        from services.location_service import flatten_bins
        rak = {b["bin_id"]: b["path"] for b in flatten_bins(await db.warehouses.find_one({"id": task.get("warehouse_id")}, {"_id": 0}) or {})}
        rolls = [{**r, "bin_code": r.get("bin_code") or r.get("location_code") or rak.get(r.get("bin_id"), "")} for r in rolls]
    from services import saringan_gudang as sg   # untuk siapa dan ke mana: rakitan yang sama dengan daftar barang keluar
    (kirim,) = await sg.lengkapi_kirim([{k: task.get(k) for k in ("id", "order_id", "order_number", "rencana_id", "status", "product_id", "product_name", "sku", "quantity",
                                                                  "picked_qty", "unit", "warehouse_name", "entity_id")}])
    return {"task_id": task_id, "tugas": kirim, "order_id": task.get("order_id"), "unit": task.get("unit") or "",
            "rolls": [{**r, "picked": r["id"] in picked, "ditolak": ditolak.get(r["id"]), "qc": per_qc.get(r["id"], "")} for r in rolls], "qc": qc or None,
            "pending_cuts": [{"roll_no": c["roll_no"], "lot": c.get("lot", ""), "qty": c["qty"]} for c in cuts]}


@router.post("/outbound/tasks/{task_id}/release")
async def release_scheduled_task(task_id: str, request: Request) -> Dict[str, Any]:
    """Order Pengambilan — rilis manual task picking terjadwal (hold) → 'created'."""
    actor = await require_permission(request, "wms", "update")
    task = safe_doc(await db.wms_tasks.find_one({"id": task_id}, {"_id": 0}))
    if not task:
        raise HTTPException(status_code=404, detail="Outbound task tidak ditemukan")
    assert_entity_access(task, "wms_tasks", await entity_ctx(request))
    if task.get("status") != "scheduled":
        raise HTTPException(status_code=400, detail="Task tidak dalam status terjadwal (hold).")
    # FIX-3b (STM-OUT-6) — CAS daftar-izin: rilis ganda / rilis tugas yang baru dibatalkan kalah → 409.
    updated = await _ots.transition(task_id, "release", "created", actor_name=actor["name"],
                                    set_fields={"released_by": actor["name"], "released_at": now_iso()},
                                    prev_status="scheduled")
    if not updated:
        raise HTTPException(status_code=409, detail="Tugas sudah berubah status — muat ulang layar.")
    await audit(actor["name"], "outbound_task_released", "wms_task", task_id,
                {"order_number": task.get("order_number", "")})
    return safe_doc(updated)


async def _resolve_pick_roll(task: Dict[str, Any], code: str, bin_id: str, lot: str, qty: Optional[float]):
    """WM-06 — kode scan (id roll / no. roll / EPC) di-resolve server & harus roll milik order ini:
    produk, gudang, pemilik, status ter-alokasi, bin (bila dipindai) cocok.
    FIX-3b (K-B1-05/K-B3b-01, STM-OUT-5) — ambil = ROLL UTUH: qty kosong = panjang roll; qty < panjang roll ditolak
    (memotong roll wajib lewat reservasi potong, bukan pecah diam-diam saat kirim). Kode kosong ditangani pemanggil
    (jalur darurat berizin)."""
    code = (code or "").strip()
    if not code:
        return "", bin_id, lot, None
    roll = await db.inventory_rolls.find_one({"$or": [{"id": code}, {"roll_no": code}]}, {"_id": 0})
    if not roll:
        from services.epc import try_canonical
        tag = await db.rfid_tags.find_one({"epc": try_canonical(code) or code, "status": "active"}, {"_id": 0, "id": 1})
        roll = await db.inventory_rolls.find_one({"rfid_tag_id": tag["id"]}, {"_id": 0}) if tag else None
    if not roll:
        raise HTTPException(status_code=400, detail=f"Roll '{code}' tidak dikenal.")
    from services.roll_service import SHIPPABLE_STATUSES
    problems = []
    if roll.get("product_id") != task.get("product_id"):
        problems.append("produk berbeda")
    if roll.get("warehouse_id") != task.get("warehouse_id"):
        problems.append("gudang berbeda")
    if task.get("entity_id") and roll.get("owner_entity_id") and roll["owner_entity_id"] != task["entity_id"]:
        problems.append("pemilik berbeda")
    if (roll.get("reserved_ref") or {}).get("id") != task.get("order_id") or roll.get("status") not in SHIPPABLE_STATUSES:
        from services import makloon_roll_lock as _mlk   # FIX-9 — sebut MKO/PR bila roll dikunci cadangan makloon
        held = _mlk.hold_text(roll, [task["entity_id"]] if task.get("entity_id") else None)             if _mlk.roll_locked_qty(roll) > 0 else ""
        problems.append("tidak ter-alokasi untuk order ini" + (f" ({held})" if held else ""))
    if bin_id and roll.get("bin_id") and roll["bin_id"] != bin_id:
        problems.append("bin berbeda")
    rlen = round(float(roll.get("length_remaining") or 0), 4)
    if qty is not None and qty > rlen + 0.01:
        problems.append(f"qty {qty} > panjang roll {roll.get('length_remaining')}")
    if problems:
        raise HTTPException(status_code=400, detail=f"Roll {roll.get('roll_no') or code} ditolak: {', '.join(problems)}.")
    if qty is not None and qty + 0.01 < rlen:
        raise HTTPException(status_code=400, detail=(
            f"Roll {roll.get('roll_no') or code} panjangnya {rlen:g} — ambil roll UTUH. Mengambil sebagian roll sama "
            "dengan memotong: pakai reservasi potong (Antrean Potong) lalu ambil roll anaknya."))
    from services.roll_ditolak_pesanan import tanda   # G3-C
    t = tanda(roll, task.get("order_id") or "")
    if t and not t["izin"]:
        raise HTTPException(status_code=409, detail=(
            f"Roll {roll.get('roll_no') or code}: {t['label']}. Jangan diambil. Tekan Ganti roll, atau minta orang yang berizin "
            "mengizinkannya dikirim."))
    already = {e.get("roll_id") for e in task.get("scan_log") or [] if e.get("scan_type") == "pick"}
    if roll["id"] in already:
        raise HTTPException(status_code=409, detail=f"Roll {roll.get('roll_no') or code} sudah dipindai di tugas ini.")
    # PP-03 (PG-373) — pesanan yang sama bisa punya beberapa tugas untuk barang yang sama (dua kiriman, barang susulan)
    lain = await db.wms_tasks.find_one({"order_id": task.get("order_id"), "flow_type": "outbound", "id": {"$ne": task["id"]}, "status": {"$ne": "cancelled"},
                                        "scan_log": {"$elemMatch": {"scan_type": "pick", "roll_id": roll["id"]}}}, {"_id": 0, "rencana_id": 1})
    if lain:
        raise HTTPException(status_code=409, detail=(
            f"Roll {roll.get('roll_no') or code} sudah diambil untuk {await _sebut_kiriman(task.get('order_id'), lain)} pesanan ini. Ambil roll lain yang ada di daftar."))
    return roll["id"], bin_id or roll.get("bin_id", ""), lot or roll.get("lot", ""), roll


async def _sebut_kiriman(order_id: Optional[str], tugas: Dict[str, Any]) -> str:
    from services import rencana_kirim as rk
    so = await db.sales_orders.find_one({"id": order_id or "__none__"}, {"_id": 0}) or {}
    semua = rk.baca(so) if so else []
    ke = next((i for i, r in enumerate(semua, 1) if r["id"] == rk.id_kiriman(so, tugas)), 0) if len(semua) > 1 else 0
    return f"kiriman {ke}" if ke else "tugas lain"


class BatalPindaiIn(BaseModel):
    roll_id: str
    alasan: str = Field("", max_length=300)


@router.post("/outbound/tasks/{task_id}/scan-pick/batal")
async def batal_pindai(task_id: str, payload: BatalPindaiIn, request: Request) -> Dict[str, Any]:
    """PP-03 (PG-373, PG-983) — roll yang salah dipindai kembali menjadi "belum diambil". Rollnya tetap milik pesanan ini."""
    actor = await require_permission(request, "wms", "update")
    task = safe_doc(await db.wms_tasks.find_one({"id": task_id}, {"_id": 0}))
    if not task:
        raise HTTPException(status_code=404, detail="Outbound task tidak ditemukan")
    assert_entity_access(task, "wms_tasks", await entity_ctx(request))
    from services import batal_ambil
    hasil = await batal_ambil.batalkan(task_id, payload.roll_id, payload.alasan, actor)
    await audit(actor["name"], "outbound_scan_pick_cancelled", "wms_task", task_id, {"roll_no": hasil["roll_no"], "picked_qty": hasil["task"].get("picked_qty")},
                reason=hasil["alasan"])
    return hasil


@router.post("/outbound/tasks/{task_id}/scan-pick")
async def scan_pick_item(
    task_id: str,
    request: Request,
    actual_qty: Optional[float] = None,
    batch: str = "",
    lot: str = "",
    roll_id: str = "",
    bin_id: str = "",
    reason: str = "",
) -> Dict[str, Any]:
    """
    Scan and pick item for outbound task.

    FIX-3b (K-B1-05/K-B3b-01) — ambil WAJIB pindai roll (HP & desktop): `roll_id` = kode pindai (no. roll / EPC / id),
    `actual_qty` kosong = panjang roll. Tanpa kode roll = JALUR DARURAT: hanya pemegang izin `wms.approve` dengan
    alasan K-14 (`reason`), tercatat di `scan_log.manual_entry` + audit.
    """
    actor = await require_permission(request, "wms", "update")

    task = safe_doc(await db.wms_tasks.find_one({"id": task_id}, {"_id": 0}))
    if not task:
        raise HTTPException(status_code=404, detail="Outbound task tidak ditemukan")
    assert_entity_access(task, "wms_tasks", await entity_ctx(request))

    if task.get("flow_type") != "outbound":
        raise HTTPException(status_code=400, detail="Task ini bukan outbound task")
    if task.get("task_subtype") == "sample_cut":
        raise HTTPException(status_code=400, detail="Tugas potong sample diselesaikan lewat Potong Sample, bukan Ambil.")
    # G6-B — tugas, roll, dan jumlahnya dibaca SESUDAH kunci pesanan dipegang: koreksi pesanan yang sedang disetujui tidak
    # bisa melepas roll yang baru saja dipindai atau mengubah jumlah tugas di tengah pindaian.
    async with kunci_pesanan(task.get("order_id") or "", "pindai barang"):
        task = safe_doc(await db.wms_tasks.find_one({"id": task_id}, {"_id": 0})) or task
        return await _ambil(task, actor, actual_qty=actual_qty, batch=batch, lot=lot, roll_id=roll_id, bin_id=bin_id,
                            reason=reason)


async def _ambil(task: Dict[str, Any], actor: Dict[str, Any], *, actual_qty: Optional[float], batch: str, lot: str,
                 roll_id: str, bin_id: str, reason: str) -> Dict[str, Any]:
    """Isi `scan_pick_item`, dijalankan sambil memegang kunci pesanan tugas ini."""
    task_id = task["id"]
    _ots.assert_can(task, "scan_pick")   # FIX-3b (STM-OUT-2) — `escalated`/`scheduled`/terminal ditolak
    from services import so_cancel_service   # BTP-3 (A2-4) — tahan selama permintaan batal/tutup sisa menunggu
    await so_cancel_service.assert_not_pending(task.get("order_id"))
    from services import versi_warna   # VP-3 — versi yang tokonya tidak (jadi) setuju tidak ikut disiapkan
    await versi_warna.pastikan_kirim(task.get("order_id") or "", [task.get("product_id")], ambil=True)

    if actual_qty is not None:
        actual_qty = require_qty(actual_qty, label="Qty pick")
    manual_entry = None
    if not (roll_id or "").strip():
        from dependencies import has_permission
        if not await has_permission(actor, "wms", "approve"):
            raise HTTPException(status_code=400, detail=(
                "Ambil wajib memindai roll (label/QR/RFID). Ketik qty tanpa pindai hanya jalur darurat supervisor "
                "(izin wms.approve) dengan alasan."))
        why = require_reason(reason, label="Alasan ambil tanpa pindai roll")
        if actual_qty is None:
            raise HTTPException(status_code=400, detail="Jalur darurat: isi qty yang diambil.")
        manual_entry = {"reason": why, "by": actor["name"], "at": now_iso()}
    roll_id, bin_id, lot, roll_doc = await _resolve_pick_roll(task, roll_id, bin_id, lot, actual_qty)
    if roll_doc is not None and actual_qty is None:
        actual_qty = round(float(roll_doc.get("length_remaining") or 0), 4)
    from services import registration_freeze as _rfz   # PREP-B K-OPN-03 — area beku pendaftaran awal
    await _rfz.assert_task_movable(task, "pengambilan (picking) outbound", roll_id=roll_id, bin_id=bin_id)

    # Update picked qty
    # Cek UI UAT v3 (S10) — 19,42 + 20,37 + 0,21 = 40.00000000000001 dulu ditolak "melebihi 40.0":
    # jumlahkan dalam presisi qty (4 desimal) sebelum dibandingkan.
    new_picked_qty = round(float(task.get("picked_qty") or 0.0) + actual_qty, 4)
    expected_qty = float(task.get("quantity") or 0.0)
    
    # Check if qty exceeds expected
    if new_picked_qty > round(expected_qty, 4) + 1e-6:
        raise HTTPException(
            status_code=400,
            detail=f"Qty picked ({new_picked_qty}) melebihi expected ({expected_qty})"
        )
    
    # Log scan entry
    scan_entry = {
        "id": new_id("scan"),
        "scan_type": "pick",
        "actual_qty": actual_qty,
        "batch": batch,
        "lot": lot,
        "roll_id": roll_id,
        "bin_id": bin_id,
        "actor": actor["name"],
        "timestamp": now_iso(),
        **({"manual_entry": manual_entry} if manual_entry else {}),
    }

    update_data = {
        "picked_qty": new_picked_qty,
        "batch": batch or task.get("batch", ""),
        "lot": lot or task.get("lot", ""),
        "roll_id": roll_id or task.get("roll_id", ""),
        "bin_id": bin_id or task.get("bin_id", ""),
    }
    new_status = task["status"]
    if task["status"] == "created" and new_picked_qty > 0:
        new_status = "picking"
    # If fully picked, advance to packing (tugas terkirim sebagian tetap `partially_shipped`)
    if new_picked_qty >= round(expected_qty, 4) - 1e-6 and task["status"] != "partially_shipped":
        new_status = "packing"
    if new_status not in ("picking", "packing", "partially_shipped"):
        new_status = "picking"

    # Sesi 12 / FIX-3b — CAS daftar-izin + picked_qty tak berubah sejak dibaca → klik ganda/balapan kalah = 409.
    pq = {"$or": [{"picked_qty": task.get("picked_qty", 0.0)}, {"picked_qty": {"$exists": False}}]} \
        if not task.get("picked_qty") else {"picked_qty": task.get("picked_qty")}
    updated_task = await _ots.transition(task_id, "scan_pick", new_status, actor_name=actor["name"],
                                         set_fields=update_data, extra_filter=pq, push={"scan_log": scan_entry},
                                         prev_status=task["status"])
    if not updated_task:
        raise HTTPException(status_code=409, detail={"code": "STATE_CHANGED",
                            "message": "Tugas sudah berubah (pick lain masuk lebih dulu). Muat ulang layar."})

    await audit(actor["name"], "outbound_scan_pick", "wms_task", task_id, {
        "actual_qty": actual_qty,
        "picked_qty": new_picked_qty,
        "expected_qty": expected_qty,
        "roll_id": roll_id,
        **({"manual_entry": True} if manual_entry else {}),
    }, **({"reason": manual_entry["reason"]} if manual_entry else {}))

    # Sub-fase 1.8 — status SO terderivasi otomatis dari progres pick
    if task.get("order_id"):
        await recompute_so_status(task["order_id"])

    return safe_doc(updated_task)


@router.post("/outbound/tasks/{task_id}/escalate")
async def escalate_outbound_task(
    task_id: str,
    request: Request,
    reason: str = "Stock fisik tidak sesuai dengan sistem"
) -> Dict[str, Any]:
    """
    Escalate outbound task to manager due to stock mismatch or other issues.
    
    Manager can then reorganize/adjust allocation.
    """
    actor = await require_permission(request, "wms", "update")
    
    task = safe_doc(await db.wms_tasks.find_one({"id": task_id}, {"_id": 0}))
    if not task:
        raise HTTPException(status_code=404, detail="Outbound task tidak ditemukan")
    assert_entity_access(task, "wms_tasks", await entity_ctx(request))
    # KN-C02 / FIX-3b — status dinilai dulu (409), baru alasan K-14 (≥ 5 huruf).
    _ots.assert_can(task, "escalate", status_code=409)
    reason = require_reason(reason, label="Alasan eskalasi")

    escalation = {
        "escalated_by": actor["name"],
        "escalated_at": now_iso(),
        "reason": reason,
        "status": "pending_review",
        "prev_status": task.get("status"),   # FIX-3b — dipulihkan bila diputus tanpa ubah qty
        "resolved_by": None,
        "resolved_at": None,
        "resolution_notes": ""
    }

    # KN-C02 — eskalasi berprasyarat status (daftar-izin, CAS): tugas dispatched/cancelled/completed tidak boleh
    # dihidupkan kembali lewat escalate→resolve.
    updated_task = await _ots.transition(task_id, "escalate", "escalated", actor_name=actor["name"],
                                         set_fields={"escalation": escalation}, note=reason,
                                         prev_status=task.get("status"))
    if not updated_task:
        raise HTTPException(status_code=409, detail=(
            f"Tugas berstatus '{task.get('status')}' tidak bisa dieskalasi (sudah dikirim/dibatalkan/sedang dieskalasi)."))
    
    await audit(actor["name"], "outbound_escalated", "wms_task", task_id, {
        "reason": reason,
        "picked_qty": task.get("picked_qty", 0),
        "expected_qty": task.get("quantity", 0)
    })
    try:   # FIX-3b (B2b ANOM-27) — eskalasi = keputusan supervisor: pemegang keputusan diberi tahu (dulu 0 notifikasi)
        from services import notification_service as _ns
        for role in ("manager", "warehouse_admin"):
            await _ns.create_notification(
                notif_type="outbound_escalation", ref=f"outbound_escalation:{task_id}:{role}",
                title=f"Eskalasi tugas ambil {task.get('order_number', '')}",
                body=f"{task.get('product_name', '')} · {task.get('warehouse_name', '')} — {reason}"[:400],
                severity="warning", link="outbound", entity_id=task.get("entity_id") or None, recipient_role=role,
                warehouse_id=task.get("warehouse_id") or "")
    except Exception:  # noqa: BLE001 — notifikasi tidak boleh menggagalkan eskalasi
        pass
    
    return safe_doc(updated_task)


@router.post("/outbound/tasks/{task_id}/resolve-escalation")
async def resolve_outbound_escalation(
    task_id: str,
    request: Request,
    adjusted_qty: float = None,
    resolution_notes: str = "",
    close_remainder: bool = False,
) -> Dict[str, Any]:
    """
    Resolve escalated outbound task (manager only).

    FIX-3b — (STM-OUT-2) hanya tugas berstatus `escalated` (CAS); status sesudahnya TURUNAN progres (tugas terkirim
    penuh tidak kembali `packing`); tanpa qty = status sebelum eskalasi. (STM-OUT-1, K-B2b-01) tugas yang sudah terkirim
    sebagian hanya boleh "tutup sisa" (`close_remainder=true` atau `adjusted_qty` = qty yang sudah diambil); roll yang
    sudah di Surat Jalan / sudah diambil TIDAK pernah dilepas — yang dilepas hanya roll cadangan yang belum disentuh.
    """
    actor = await require_permission(request, "wms", "approve")  # Manager permission

    task = safe_doc(await db.wms_tasks.find_one({"id": task_id}, {"_id": 0}))
    if not task:
        raise HTTPException(status_code=404, detail="Outbound task tidak ditemukan")
    assert_entity_access(task, "wms_tasks", await entity_ctx(request))

    from services import approval_policy_service, kendala_ambil   # G6-B — satu niat yang bisa diteruskan bila servernya mati di tengah
    await approval_policy_service.guard_door("wms_escalation", actor, doc=task)   # P1-E — Aturan Persetujuan
    return await kendala_ambil.putuskan(task, actor, adjusted_qty, resolution_notes, close_remainder)


@router.post("/outbound/tasks/{task_id}/reopen-escalation")
async def reopen_outbound_escalation(task_id: str, request: Request) -> Dict[str, Any]:
    """Eskalasi MENGGANTUNG (`escalation.status == resolving`, proses mati di tengah) →
    kembalikan ke `escalated` agar manajer bisa menyelesaikannya lagi. Manager only."""
    actor = await require_permission(request, "wms", "approve")
    task = safe_doc(await db.wms_tasks.find_one({"id": task_id}, {"_id": 0}))
    if not task:
        raise HTTPException(status_code=404, detail="Outbound task tidak ditemukan")
    assert_entity_access(task, "wms_tasks", await entity_ctx(request))
    from services import kendala_ambil   # G6-B — putusan yang sudah berlaku dituntaskan, bukan dibuka lagi
    updated = await kendala_ambil.buka_lagi(task, actor)
    await audit(actor["name"], "outbound_escalation_reopened", "wms_task", task_id,
                {"previous_resolving_at": (task.get("escalation") or {}).get("resolving_at")})
    return safe_doc(updated)



class TrukKirimIn(BaseModel):
    """Pengangkut yang dipilih di tombol Kirim: truk dan sopir, ekspedisi, atau diambil pelanggan. Tanpa id = truk sewaan atau sopir tanpa
    akun, diketik (A07). `ikut` = perjalanan truk itu hari ini yang tampil di layar; `baru` = penekannya minta perjalanan sendiri."""
    mode: str = Field("own_fleet", pattern="^(own_fleet|expedition|diambil)$")
    ikut: str = Field("", max_length=100)
    baru: bool = False
    vehicle_id: str = Field("", max_length=100)
    vehicle_plate: str = Field("", max_length=20)
    driver_user_id: str = Field("", max_length=100)
    driver_name: str = Field("", max_length=80)
    ekspedisi_id: str = Field("", max_length=100)
    service_level: str = Field("", max_length=100)
    tracking_no: str = Field("", max_length=60)


class MuatanBerangkatIn(BaseModel):
    """Roll yang tampil di layar penekan tombol. Surat jalannya memuat roll itu persis; bila daftarnya sudah berubah, ditolak. `truk` hanya
    dipakai bila kirimannya belum masuk perjalanan: perjalanannya disusun di tekanan yang sama."""
    roll_ids: Optional[List[str]] = Field(None, max_length=5000)
    truk: Optional[TrukKirimIn] = None


@router.post("/outbound/so/{order_id}/dispatch-batch")
async def dispatch_order_batch(order_id: str, request: Request, warehouse_id: str, rencana_id: str = "", perjalanan_id: str = "",
                               payload: Optional[MuatanBerangkatIn] = None) -> Dict[str, Any]:
    """Kirim satu muatan = isi SATU truk (`perjalanan_id`) dengan satu nomor Surat Jalan, atau barang yang diambil sendiri. Gerbangnya
    (bayar, QC, serah potong, cek muat) dinilai `terbit_sj` di dalam kunci pesanan, atas `roll_ids` yang dilihat penekannya."""
    actor = await require_permission(request, "wms", "update")
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, proyeksi_pagar("sales_orders", "number")))
    if not order:
        raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan")
    ctx = await entity_ctx(request)
    await pastikan_akses(order, "sales_orders", ctx)
    warehouse_id = await _gudang_muat(ctx, warehouse_id, order_id=order_id, aksi="mengirim barang dari gudang ini") or ""
    truk = payload.truk.model_dump() if payload and payload.truk and not perjalanan_id else None
    if truk:
        await require_permission(request, "logistics", "manage")      # menyusun perjalanan tetap wewenang logistik, juga lewat tombol Kirim
    from services.shipment_service import dispatch_order_batch as _batch
    out = await _batch(order_id, warehouse_id, actor["name"], rencana_id, perjalanan_id=perjalanan_id, roll_ids=payload.roll_ids if payload else None, cek_muat=True, truk=truk, actor=actor)
    perjalanan_id = perjalanan_id or next((s["perjalanan_id"] for s in out["surat_jalan"] if s["perjalanan_id"]), "")
    if truk and perjalanan_id:
        await audit(actor["name"], "trip_joined" if out["surat_jalan"][0].get("ikut") else "trip_created", "perjalanan_kirim", perjalanan_id, {"order_id": order_id, "shipment_no": out["shipment_no"], "armada": truk.get("vehicle_plate") or truk["mode"]})
    await audit(actor["name"], "outbound_dispatched_batch", "sales_order", order_id,
                {"shipment_no": out["shipment_no"], "lines": out["lines"], "qty": out["qty"], "perjalanan_id": perjalanan_id})
    return out


# ─── FASE R4 — Final Loading Check (handheld vs manifest SO sebelum naik mobil) ──
from entity_scope import resolve_scope_ids as _resolve_scope_ids
from services import loading_check_service as _lc
from services import rfid_print_service as _rps


async def _gudang_muat(ctx: Any, warehouse_id: Optional[str] = None, session_id: str = "", *, order_id: str = "",
                       aksi: str = "memeriksa muatan di gudang ini") -> Optional[str]:
    """G3-A — cek muat pesanan PT mana pun, sepanjang gudang muatnya gudang tempat kerja petugas. Mengembalikan gudang
    muatnya. Gudang tidak disebut (atau sesi lama tanpa gudang) → dicari dari tempat barang pesanannya: satu gudang
    kerjanya = itu; beberapa = diminta memilih; tidak ada = ditolak. Akun tanpa batas gudang: apa adanya."""
    from services.lingkup_gudang import lingkup_gudang, wajib_di_gudang
    sesi: Dict[str, Any] = {}
    if session_id:
        sesi = await db.rfid_verify_sessions.find_one({"id": session_id}, {"_id": 0, "warehouse_id": 1, "order_id": 1}) or {}
        warehouse_id, order_id = sesi.get("warehouse_id"), sesi.get("order_id") or ""
    ids = await lingkup_gudang(ctx)
    if warehouse_id or ids is None or not order_id:
        await wajib_di_gudang(ctx, warehouse_id, aksi)
        return warehouse_id or None
    from routers.wms import TERMINAL_STATUSES
    tempat = await _lc.gudang_pesanan(order_id) \
        | set(await db.wms_tasks.distinct("warehouse_id", {"order_id": order_id, "flow_type": "outbound",
                                                           "status": {"$nin": sorted(TERMINAL_STATUSES)}}))
    tempat.discard(None)
    kerja = sorted(tempat & set(ids))
    if not kerja or (sesi and tempat - set(ids)):   # sesi lama tanpa gudang memutus seluruh pesanan
        raise HTTPException(status_code=403, detail="Barang pesanan ini tidak ada di gudang tempat Anda bekerja." if not kerja
                            else "Cek muat ini mencakup barang di gudang lain. Minta kepala gudang menyelesaikannya.")
    if len(kerja) > 1 and not sesi:
        raise HTTPException(status_code=400, detail="Barang pesanan ini ada di beberapa gudang Anda. Pilih gudang muatnya dulu.")
    return kerja[0] if not sesi else None


async def _roll_pesanan(order_id: str, roll_id: str, request: Request, aksi: str) -> None:
    """Pagar dua tindakan di bawah: pesanannya boleh dibuka pembaca, rollnya di gudang tempat kerjanya."""
    ctx = await entity_ctx(request)
    so = await db.sales_orders.find_one({"id": order_id}, proyeksi_pagar("sales_orders", "number"))
    roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0, "warehouse_id": 1})
    if not so or not roll:
        raise HTTPException(status_code=404, detail="Pesanan atau rollnya tidak ditemukan.")
    await pastikan_akses(so, "sales_orders", ctx)
    await _gudang_muat(ctx, roll.get("warehouse_id"), order_id=order_id, aksi=aksi)


class GantiRollIn(BaseModel):
    """`rusak` = apa yang gudang lihat pada rollnya. Diisi bila rollnya belum ditahan siapa pun."""
    rusak: str = Field("", max_length=300)


@router.post("/outbound/so/{order_id}/roll/{roll_id}/ganti")
async def ganti_roll_ditolak(order_id: str, roll_id: str, request: Request, payload: Optional[GantiRollIn] = None) -> Dict[str, Any]:
    """G3-C — roll yang sudah disiapkan lalu ditolak MD Quality/QC keluar dari pesanan; bagiannya diisi roll lain atau Pending. PP-03
    (PG-983) — roll yang ternyata rusak ditahan gudang dulu dengan alasannya, lalu diganti dengan cara yang sama."""
    actor = await require_permission(request, "wms", "update")
    await _roll_pesanan(order_id, roll_id, request, "mengganti roll di gudang ini")
    from services import roll_ditolak_pesanan as _rdt
    hasil = await _rdt.ganti(order_id, roll_id, actor, rusak=payload.rusak if payload else "")
    await audit(actor["name"], "roll_ditolak_diganti", "sales_order", order_id,
                {k: hasil.get(k) for k in ("roll_no", "qty", "unit", "tanda", "ganti", "pending")})
    return hasil


@router.post("/outbound/so/{order_id}/roll/{roll_id}/izin-kirim")
async def izinkan_roll_ditolak(order_id: str, roll_id: str, payload: Dict[str, Any], request: Request) -> Dict[str, Any]:
    """G3-C — roll bertahanan boleh dikirim dengan alasan. Izinnya sama dengan melepas tahanan MD Quality (`boleh_lepas_mutu`)."""
    from dependencies import current_user
    from services import roll_ditolak_pesanan as _rdt
    actor = await current_user(request)
    await _roll_pesanan(order_id, roll_id, request, "mengizinkan roll di gudang ini dikirim")
    return await _rdt.izinkan(order_id, roll_id, str((payload or {}).get("reason") or ""), actor)


@router.post("/outbound/so/{order_id}/loading-check/start")
async def start_loading_check(order_id: str, request: Request, warehouse_id: Optional[str] = None, rencana_id: str = "",
                              perjalanan_id: str = "") -> Dict[str, Any]:
    actor = await require_permission(request, "wms", "update")
    ctx = await entity_ctx(request)
    so = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    if not so:
        raise HTTPException(status_code=404, detail="SO tidak ditemukan")
    await pastikan_akses(so, "sales_orders", ctx)
    warehouse_id = await _gudang_muat(ctx, warehouse_id, order_id=order_id)
    sess = await _lc.start(order_id, _resolve_scope_ids(ctx, None), actor["name"], warehouse_id, rencana_id, perjalanan_id)
    await audit(actor["name"], "loading_check_started", "sales_order", order_id,
                {"session_id": sess["id"], "expected": len(sess.get("expected", [])),
                 "warehouse_id": warehouse_id, "rencana_id": sess.get("rencana_id") or "", "perjalanan_id": sess.get("perjalanan_id") or ""})
    return sess


class DaftarMuatIn(BaseModel):
    """Roll yang naik atau turun dari satu truk. `tambah` dan `lepas` berisi kode pindai: nomor roll, tag RFID, atau id."""
    warehouse_id: str
    rencana_id: str = ""
    perjalanan_id: str = ""
    tambah: List[str] = Field(default_factory=list, max_length=5000)
    lepas: List[str] = Field(default_factory=list, max_length=5000)
    kosongkan: bool = False      # mulai memindai dari nol
    semua: bool = False          # semua roll yang sudah diambil dan belum di truk lain
    cara: str = Field("pilih", pattern="^(pilih|pindai)$")


@router.post("/outbound/so/{order_id}/loading-check/rolls")
async def ubah_daftar_muat(order_id: str, payload: DaftarMuatIn, request: Request) -> Dict[str, Any]:
    """PP-03 — roll mana naik truk mana. Satu daftar per truk untuk komputer, HP, dan alat; dua petugas boleh mengisinya bersamaan."""
    actor = await require_permission(request, "wms", "update")
    so = await db.sales_orders.find_one({"id": order_id}, proyeksi_pagar("sales_orders", "number"))
    if not so:
        raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan")
    ctx = await entity_ctx(request)
    await pastikan_akses(so, "sales_orders", ctx)
    wid = await _gudang_muat(ctx, payload.warehouse_id, order_id=order_id, aksi="memuat barang dari gudang ini") or ""
    from services import daftar_muat
    hasil = await daftar_muat.ubah(order_id, wid, payload.rencana_id, payload.perjalanan_id, actor, tambah=payload.tambah, lepas=payload.lepas,
                                   kosongkan=payload.kosongkan, semua=payload.semua, cara=payload.cara)
    await _lc.segarkan_sesi(order_id, wid, payload.rencana_id, hasil["perjalanan_id"])
    if hasil["ditambah"] or hasil["dilepas"]:
        await audit(actor["name"], "loading_list_changed", "sales_order", order_id, {
            "perjalanan_id": hasil["perjalanan_id"], "warehouse_id": wid, "ditambah": hasil["ditambah"][:50], "dilepas": hasil["dilepas"][:50],
            "jumlah": len(hasil["ditambah"]) - len(hasil["dilepas"])})
    return {**hasil, "muatan": await _lc.status_for_order(order_id, wid, payload.rencana_id, hasil["perjalanan_id"])}


@router.post("/outbound/loading-check/{session_id}/scan")
async def scan_loading_check(session_id: str, payload: Dict[str, Any], request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "wms", "update")
    ctx = await entity_ctx(request)
    source = str(payload.get("source") or "manual")
    if source == "device":
        # FIX-3b (K-B3b-02) — sumber "perangkat" hanya dari jalur ber-key perangkat (handheld /api/handheld, reader);
        # layar pengguna mengirim EPC ketik/tempel = "manual" (dicatat, bukan bukti sah).
        raise HTTPException(status_code=400, detail=(
            "Sumber 'perangkat' hanya dari handheld/reader. EPC yang ditempel di layar dicatat sebagai manual."))
    await _gudang_muat(ctx, session_id=session_id)
    return await _rps.scan_session(session_id, list(payload.get("epcs") or []), _resolve_scope_ids(ctx, None),
                                   ["loading_check"], source, actor["name"])


@router.post("/outbound/loading-check/{session_id}/cancel")
async def cancel_loading_check(session_id: str, payload: Dict[str, Any], request: Request) -> Dict[str, Any]:
    """FIX-3b (FLW-OUT-6) — batalkan sesi cek muat terbuka (alasan K-14)."""
    actor = await require_permission(request, "wms", "update")
    ctx = await entity_ctx(request)
    await _gudang_muat(ctx, session_id=session_id)
    sess = await _lc.cancel(session_id, _resolve_scope_ids(ctx, None), str((payload or {}).get("reason") or ""),
                            actor["name"])
    await audit(actor["name"], "loading_check_cancelled", "sales_order", sess.get("order_id", ""),
                {"session_id": session_id}, reason=sess.get("cancel_reason", ""))
    return sess


@router.post("/outbound/loading-check/{session_id}/scan-label")
async def scan_label_loading_check(session_id: str, payload: Dict[str, Any], request: Request) -> Dict[str, Any]:
    """RF-05 + W2-REQ-08 — pengecualian roll tanpa RFID (izin wms.untagged_override + alasan, diaudit)."""
    actor = await require_permission(request, "wms", "update")
    from dependencies import has_permission
    if not await has_permission(actor, "wms", "untagged_override"):
        from dependencies import denied   # PR-T6 (Z6)
        raise denied([("wms", "untagged_override")], note="Roll tanpa tag wajib dicetak/diverifikasi RFID.")
    ctx = await entity_ctx(request)
    await _gudang_muat(ctx, session_id=session_id)
    reason = str(payload.get("reason") or "")
    sess = await _lc.scan_label(session_id, str(payload.get("code") or ""), _resolve_scope_ids(ctx, None),
                                reason, actor["name"])
    await audit(actor["name"], "loading_check_untagged_exception", "sales_order", sess.get("order_id", ""),
                {"session_id": session_id, "code": str(payload.get("code") or "")}, reason=reason.strip())
    return sess


@router.post("/outbound/so/{order_id}/loading-check/override")
async def override_loading_check(order_id: str, payload: Dict[str, Any], request: Request) -> Dict[str, Any]:
    """RF-04 — pengecualian berizin (wms.approve) + alasan; tercatat audit & terikat manifest."""
    actor = await require_permission(request, "wms", "approve")
    so = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    if not so:
        raise HTTPException(status_code=404, detail="SO tidak ditemukan")
    ctx = await entity_ctx(request)
    await pastikan_akses(so, "sales_orders", ctx)
    warehouse_id = await _gudang_muat(ctx, payload.get("warehouse_id") or None, order_id=order_id)
    dilihat = payload.get("roll_ids")
    lc = await _lc.override(order_id, str(payload.get("reason") or ""), actor["name"], warehouse_id, str(payload.get("rencana_id") or ""),
                            [str(x) for x in dilihat] if isinstance(dilihat, list) else None, str(payload.get("perjalanan_id") or ""))
    await audit(actor["name"], "loading_check_override", "sales_order", order_id,
                {"reason": lc["reason"], "rolls": len(lc["manifest"]), "kiriman": lc["rencana_ids"], "perjalanan_id": lc["perjalanan_id"]}, reason=lc["reason"])
    return lc


@router.post("/outbound/so/{order_id}/loading-check/simulate-tags")
async def simulate_tags_for_order(order_id: str, payload: Dict[str, Any], request: Request) -> Dict[str, Any]:
    """UAT v3 — mode simulasi RFID (`wms.rfid_simulation`): tag aktif untuk roll SO yang belum bertag (tanpa printer)."""
    actor = await require_permission(request, "wms", "update")
    so = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    if not so:
        raise HTTPException(status_code=404, detail="SO tidak ditemukan")
    ctx = await entity_ctx(request)
    await pastikan_akses(so, "sales_orders", ctx)
    warehouse_id = await _gudang_muat(ctx, (payload or {}).get("warehouse_id") or None, order_id=order_id)
    out = await _lc.simulate_tags(order_id, warehouse_id, _resolve_scope_ids(ctx), actor["name"])
    if out["count"]:
        await audit(actor["name"], "rfid_simulated_tags", "sales_order", order_id,
                    {"rolls": [m["roll_no"] for m in out["created"]], "warehouse_id": out["warehouse_id"]},
                    reason="Mode simulasi RFID (UAT)")
    return out


@router.post("/outbound/loading-check/{session_id}/complete")
async def complete_loading_check(session_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "wms", "update")
    ctx = await entity_ctx(request)
    await _gudang_muat(ctx, session_id=session_id)
    sess = await _lc.complete(session_id, _resolve_scope_ids(ctx, None))
    await audit(actor["name"], "loading_check_completed", "sales_order", sess.get("order_id", ""),
                {"result": sess.get("result"), "missing": len(sess.get("missing", [])),
                 "extra": len(sess.get("extra", []))})
    return sess


@router.get("/outbound/so/{order_id}/loading-check")
async def get_loading_check(order_id: str, request: Request, warehouse_id: Optional[str] = None, rencana_id: str = "", perjalanan_id: str = "") -> Dict[str, Any]:
    await require_permission(request, "wms", "view")
    # FIX-1 (G-SCOPE-01) — status cek muat SO PT lain tidak dibuka lewat id pesanan.
    so = await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "id": 1, "entity_id": 1})
    if not so:
        raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan")
    ctx = await entity_ctx(request)
    await pastikan_akses(so, "sales_orders", ctx)
    return await _lc.status_for_order(order_id, warehouse_id, rencana_id, perjalanan_id, pts=ctx.allowed_entity_ids)
