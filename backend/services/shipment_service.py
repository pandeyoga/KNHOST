"""Shipment service (Sub-fase 1.8) — partial/multi shipment, SSOT-safe.

dispatch_task: kirim sebagian/seluruh qty sebuah task outbound.
- Pindahkan roll order committed→in_transit_sales via roll_service.ship_order_rolls (BUKAN $inc).
- Update task.shipped_qty + status (partially_shipped/dispatched).
- Catat 1 record `shipments` (No. Surat Jalan SJ-####) per event dispatch.
- recompute_so_status(order) → status SO terderivasi otomatis.

Qty selalu BASE UNIT (UOM-safe untuk Sub-fase 1.13).
"""
import logging
from typing import Any, Dict, Optional, Tuple, List
from fastapi import HTTPException
from db import db
from services import pintu_status
from services.doc_events import catat_di_pesanan, catat_dibuat
from services import dual_qty_service as _dual  # FASE U — dua satuan (roll + ukuran)
from core_utils import new_id, now_iso, safe_doc, next_doc_number
from services.pesanan_tuntas import kunci_pesanan   # G6-B — satu kunci untuk semua yang mengubah satu pesanan
from services.roll_service import ship_order_rolls
from services.fulfillment_status import recompute_so_status
logger = logging.getLogger(__name__)


EPS = 0.01
NON_DISPATCHABLE = {"dispatched", "cancelled", "escalated"}
#: G6-B — dua gudang bisa mengirim satu pesanan pada saat yang sama, atau fakturnya sedang terbit: yang kedua menunggu
#: giliran, bukan ditolak ke petugasnya (detik)
TUNGGU_KIRIM = 45.0


async def _next_shipment_no(entity_id: Optional[str] = None) -> str:
    return await next_doc_number("shipments", "shipment_no", "SJ-", entity_id=entity_id)


def picked_roll_ids(task: Dict[str, Any]) -> List[str]:
    """AX-01 — roll hasil scan pick (server-resolved) yang belum ikut surat jalan task ini."""
    shipped = {r for e in task.get("scan_log", []) if e.get("scan_type") == "dispatch" for r in e.get("rolls", [])}
    out: List[str] = []
    for e in task.get("scan_log", []):
        rid = e.get("roll_id") if e.get("scan_type") == "pick" else None
        if rid and rid not in shipped and rid not in out:
            out.append(rid)
    return out


async def dispatch_task(
    task: Dict[str, Any], ship_qty: Optional[float], actor_name: str,
    shipment_no: Optional[str] = None, batch_id: str = "", muat: Optional[Dict[str, Any]] = None, cek_muat: bool = False,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Dispatch (kirim) task outbound, mendukung pengiriman parsial. Return (task, shipment).

    `muat` (G4-A, `services/terbit_sj.py`) — bagian satu armada: `{shipment_id, roll_ids, perjalanan_id}`; hanya roll itu yang
    berangkat dengan surat jalan ini.

    `cek_muat` (P1-B, wajib bagi pemanggil dari layar) — roll, cek muat, dan izinnya dinilai lagi di dalam kunci: roll yang diambil
    sesudah pemeriksaan pertama tidak ikut terbawa tanpa dicek.

    G6-B — berjalan sambil memegang kunci pesanan sampai jurnal dan tagihannya selesai, supaya koreksi yang disetujui
    bersamaan menilai pesanan sebelum atau sesudah pengiriman ini, tidak di tengahnya."""
    async with kunci_pesanan(task.get("order_id") or "", "kirim barang", tunggu=TUNGGU_KIRIM):
        task = safe_doc(await db.wms_tasks.find_one({"id": task.get("id")}, {"_id": 0})) or task
        if cek_muat:
            from services import syarat_kirim   # C5 — dinilai lagi di dalam kunci, seperti cek muatnya
            await syarat_kirim.pastikan_kirim(task.get("order_id"))
            from services.loading_check_service import pastikan_muat
            await pastikan_muat(task.get("order_id") or "", task.get("warehouse_id"), task.get("rencana_id") or "", task["id"])
        return await _kirim(task, ship_qty, actor_name, shipment_no, batch_id, muat)


async def _kirim(task: Dict[str, Any], ship_qty: Optional[float], actor_name: str, shipment_no: Optional[str],
                 batch_id: str, muat: Optional[Dict[str, Any]] = None) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Isi `dispatch_task`, dijalankan sambil memegang kunci pesanan tugas ini."""
    return await _jalankan_kirim(await klaim_kirim(task, ship_qty, actor_name, shipment_no, batch_id, muat))


async def klaim_kirim(task: Dict[str, Any], ship_qty: Optional[float], actor_name: str, shipment_no: Optional[str] = None,
                      batch_id: str = "", muat: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Syarat kirim satu tugas, lalu kuncinya beserta niat lengkapnya → tugas yang sudah terkunci. Belum ada roll yang bergerak.
    `terbit_sj` mengunci semua tugas satu truk lewat sini sebelum roll pertamanya keluar (PP-03)."""
    if task.get("flow_type") != "outbound":
        raise HTTPException(status_code=400, detail="Task ini bukan outbound task")
    if task.get("status") in NON_DISPATCHABLE:
        raise HTTPException(status_code=400, detail=f"Task tidak bisa dispatch (status: {task.get('status')})")
    # PK-37 (K-03) — PERIKSA periode buku hari ini (jurnal pendapatan & HPP PT pesanan) sebelum roll dipindah.
    from services.book_date import periksa_periode_dokumen_409
    _so = await db.sales_orders.find_one({"id": task.get("order_id")}, {"_id": 0, "entity_id": 1}) or {}
    await periksa_periode_dokumen_409(_so.get("entity_id") or task.get("entity_id") or "", None, jenis="surat jalan")

    quantity = round(float(task.get("quantity", 0) or 0), 2)
    already = round(float(task.get("shipped_qty", 0) or 0), 2)
    picked = round(float(task.get("picked_qty", 0) or 0), 2)
    remaining = round(quantity - already, 2)
    pickable = round(picked - already, 2)             # yang sudah di-pick tapi belum dikirim
    max_ship = round(min(remaining, pickable), 2)
    if max_ship <= EPS:
        raise HTTPException(
            status_code=400,
            detail="Belum ada qty ter-pick yang siap dikirim (pick dulu sebelum dispatch).")

    if ship_qty is not None and float(ship_qty) <= 0:      # PG-1018 — nol atau minus bukan "kirim semua"
        raise HTTPException(status_code=400, detail="Jumlah kirim harus lebih dari nol.")
    qty = max_ship if ship_qty is None else round(float(ship_qty), 2)
    if qty > max_ship + EPS:
        raise HTTPException(
            status_code=400,
            detail=f"Qty kirim ({qty}) melebihi yang siap dikirim ({max_ship}).")

    from services import registration_freeze as _rfz   # PREP-B K-OPN-03 — area beku pendaftaran awal
    await _rfz.assert_task_movable(task, "pengiriman outbound")
    from services.roll_ditolak_pesanan import periksa_kirim   # G3-C — sebelum niatnya ditulis; penentunya `ship_order_rolls`
    await periksa_kirim(task.get("order_id") or "", task.get("warehouse_id"), (muat or {}).get("roll_ids") or picked_roll_ids(task))
    from services import versi_warna   # VP-3 — termasuk barang yang diambil tanpa pindai
    await versi_warna.pastikan_kirim(task.get("order_id") or "", [task.get("product_id")])
    from services.terbit_sj import kiriman_tugas
    kiriman = await kiriman_tugas(task)   # alamat, cara, dan id kiriman menurut rencana kirimnya (G4-A)
    # Sesi 12 — klaim saga SESUDAH semua validasi, SEBELUM roll dipindah/surat jalan ditulis.
    # G7-T (UANG-06) — id surat jalan, jumlah, dan alamat ditulis sebagai niat bersama klaimnya, sebelum roll pertama
    # berpindah: proses yang mati di titik mana pun diteruskan `lanjutkan_kirim` ke surat jalan yang SAMA.
    from services import atomic_claim as _saga
    fresh = await _saga.claim(
        "wms_tasks", task["id"], "dispatch", actor=actor_name, precondition={"status": {"$nin": list(NON_DISPATCHABLE)}},
        niat={"shipment_id": (muat or {}).get("shipment_id") or new_id("shp"), "qty": qty, **kiriman, "batch_id": batch_id,
              "roll_ids": list((muat or {}).get("roll_ids") or []), "perjalanan_id": (muat or {}).get("perjalanan_id") or "",
              "daftar_truk": bool((muat or {}).get("daftar_truk")),
              "shipment_no": shipment_no or "", "actor": actor_name, "waktu": now_iso()})
    # G7-T (SKM-01) — pesanan yang sedang/sudah dibatalkan tidak dikirim (pembatalan memeriksa kebalikannya).
    batal = await db.sales_orders.find_one({"id": task.get("order_id") or "__none__", "$or": [
        {"status": "cancelled"}, {"saga_lock.action": "order_cancel"}]}, {"_id": 0, "id": 1})
    if batal:
        await _saga.release("wms_tasks", task["id"], fresh[_saga.LOCK]["token"])
        raise HTTPException(status_code=409, detail="Pesanan ini sedang atau sudah dibatalkan. Barangnya jangan dikirim.")
    # AX-03 — progres dibaca ulang dari dokumen hasil klaim (bukan snapshot sebelum kunci).
    quantity = round(float(fresh.get("quantity", 0) or 0), 2)
    already = round(float(fresh.get("shipped_qty", 0) or 0), 2)
    fresh_max = round(min(quantity - already, float(fresh.get("picked_qty", 0) or 0) - already), 2)
    if qty > fresh_max + EPS:
        await _saga.release("wms_tasks", task["id"])
        raise HTTPException(status_code=409, detail=(
            f"Progres tugas berubah (siap kirim kini {max(fresh_max, 0)}) — muat ulang lalu kirim lagi."))
    return fresh


async def jalankan_klaim(fresh: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Kirim tugas yang sudah dikunci `klaim_kirim` (atau yang kuncinya diambil alih) dengan niat di kuncinya."""
    return await _jalankan_kirim(fresh)


async def lanjutkan_kirim(doc: Dict[str, Any], actor: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """G7-T (UANG-06) — teruskan kirim yang prosesnya mati (kunci `dispatch` terhenti)."""
    from services import niat
    async with kunci_pesanan(doc.get("order_id") or "", "kirim barang"):   # G6-B — kunci pesanan dulu, baru klaimnya
        kini = await db.wms_tasks.find_one({"id": doc["id"]}, {"_id": 0}) or {}
        if "saga_lock" not in kini:      # PP-03 — bagian dari surat jalan satu truk, yang baru dituntaskan utuh saat kunci pesanannya diambil
            return safe_doc(kini), safe_doc(await db.shipments.find_one({"id": doc["saga_lock"]["niat"].get("shipment_id")}, {"_id": 0}) or {})
        return await _jalankan_kirim(await niat.ambil_kunci("wms_tasks", doc, "dispatch"))


async def _jalankan_kirim(fresh: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Langkah kirim di bawah klaim `dispatch`; tiap langkah aman diulang dengan id surat jalan di niatnya."""
    from services import atomic_claim as _saga
    from services.terbit_sj import digantikan_oleh
    task, niat, token = fresh, fresh[_saga.LOCK]["niat"], fresh[_saga.LOCK]["token"]
    qty, actor_name, shipment_id = niat["qty"], niat["actor"], niat["shipment_id"]
    langkah = fresh[_saga.LOCK].get("langkah") or {}
    quantity = round(float(fresh.get("quantity", 0) or 0), 2)
    already = round(float(fresh.get("shipped_qty", 0) or 0), 2)
    try:
        # AX-01 — roll yang DIPINDAI saat pick adalah roll yang dikirim (bukan dipilih ulang).
        res = await ship_order_rolls(task["order_id"], task["product_id"], task["warehouse_id"], qty,
                                     roll_ids=niat.get("roll_ids") or picked_roll_ids(fresh), shipment_id=shipment_id)
    except Exception as exc:
        if await db.inventory_rolls.find_one({"ship_ref": shipment_id, "status": "in_transit_sales"}, {"_id": 0, "id": 1}):
            await _saga.mark_failed("wms_tasks", task["id"], f"kirim berhenti sesudah sebagian roll berangkat: {exc}", token)
        else:
            await _saga.release("wms_tasks", task["id"], token)
        raise
    shipped_now = round(res["shipped"], 2)
    new_shipped = round(already + shipped_now, 2)
    new_status = "dispatched" if new_shipped + EPS >= quantity else "partially_shipped"

    # AX-02 — surat jalan DITULIS sebelum tugas dinyatakan dispatched & kunci dilepas. Gagal di
    # tengah → kunci saga dibiarkan + ditandai gagal (terlihat di Kunci Saga), bukan task palsu.
    try:
        nomor = niat["shipment_no"] or langkah.get("shipment_no")
        if not nomor:
            nomor = await _next_shipment_no(task.get("entity_id"))
            await _saga.catat("wms_tasks", fresh, shipment_no=nomor)
        shipment = {
            "id": shipment_id, "shipment_no": nomor,
            # Trial 22 Okt (A2) — satu keberangkatan (pesanan × gudang) = SATU nomor SJ walau beberapa baris/produk.
            "batch_id": niat["batch_id"],
            "entity_id": task.get("entity_id"),
            "order_id": task["order_id"], "order_number": task.get("order_number", ""),
            "task_id": task["id"], "allocation_id": task.get("allocation_id"),
            "warehouse_id": task["warehouse_id"], "warehouse_name": task.get("warehouse_name", ""),
            "warehouse_city": task.get("warehouse_city", ""),
            "rencana_id": niat.get("rencana_id") or "", "perjalanan_id": niat.get("perjalanan_id") or "",   # G4-A
            **({"daftar_truk": True} if niat.get("daftar_truk") else {}),   # PP-03 — rollnya dari daftar truk itu, satu surat jalan per truk
            "fulfillment_method": niat.get("fulfillment_method") or "kirim", "rencana_tanggal": niat.get("rencana_tanggal") or "",
            **await digantikan_oleh(task["id"], res["rolls"]),
            "ship_to": niat["ship_to"],   # alamat tujuan saat berangkat — cetakan tidak ikut berubah bila alamat diganti nanti
            "product_id": task["product_id"], "product_name": task.get("product_name", ""),
            "sku": task.get("sku", ""), "qty": shipped_now, "unit": task.get("unit", "meter"),
            # FASE U — dua satuan pada surat jalan: jumlah roll DIHITUNG dari roll yang
            # benar-benar keluar gudang (`res["rolls"]`), ukurannya tetap `qty` + `unit`.
            "qty_rolls": (len(res["rolls"]) if res.get("rolls") else None),
            "rolls": res["rolls"], "is_partial": new_status == "partially_shipped",
            "status": "dispatched", "created_by": actor_name, "created_at": niat["waktu"],
            "gl_status": "pending",   # PK-18 — surat jalan terbit, jurnal pendapatan & HPP belum dicoba
            "billing_status": "pending",   # G7-T — baris tagihannya belum dibuat (`after_shipment_journal`)
        }
        await _saga.catat_operasi("wms_tasks", fresh, {
            "shipment_id": shipment["id"], "shipment_no": shipment["shipment_no"],
            "rolls": [r["roll_id"] for r in res["rolls"]], "qty": shipped_now})
        await db.shipments.update_one({"id": shipment_id}, {"$setOnInsert": dict(shipment)}, upsert=True)
        shipment = await db.shipments.find_one({"id": shipment_id}, {"_id": 0})
        await catat_dibuat("shipments", shipment, actor_name)
        if not niat["shipment_no"]:   # nomor sendiri untuk satu barang; yang bernomor bersama dicatat `terbit_sj` sekali
            await catat_terbit([shipment])
        updated = await pintu_status.ambil("wms_tasks",
            {"id": task["id"], f"{_saga.LOCK}.token": token},
            {**_saga.finish_set({"shipped_qty": new_shipped, "status": new_status, "updated_at": now_iso(),
                                 "last_shipment_id": shipment["id"]}),
             "$push": {"scan_log": {"id": new_id("scan"), "scan_type": "dispatch",
                                    "actual_qty": shipped_now, "actor": actor_name, "timestamp": now_iso(),
                                    "shipment_id": shipment["id"],
                                    "rolls": [r["roll_id"] for r in res["rolls"]]}}},
            aktor=actor_name,
        )
    except Exception as exc:
        await _saga.mark_failed("wms_tasks", task["id"], f"dispatch setelah roll dipindah: {exc}", token)
        raise
    if not updated:
        raise HTTPException(status_code=409, detail="Pengiriman ini sudah diteruskan proses lain. Muat ulang.")
    await sesudah_kirim(shipment, actor_name)
    return safe_doc(updated), safe_doc(shipment)


async def catat_terbit(baris: List[Dict[str, Any]]) -> None:
    """Satu nomor surat jalan = satu kejadian di riwayat pesanannya, dengan barang yang dibawanya."""
    from services.rencana_kirim import ringkas_alamat
    from services.special_order_status import angka
    s, jumlah = baris[0], {}
    for b in baris:
        k = (b.get("product_name") or b.get("sku") or "Barang", b.get("unit") or "")
        jumlah[k] = round(jumlah.get(k, 0.0) + float(b.get("qty") or 0), 2)
    isi = [f"{nama} {angka(n)} {satuan}".strip() for (nama, satuan), n in jumlah.items()]
    lebih = f", dan {len(isi) - 5} barang lain" if len(isi) > 5 else ""
    ke = "Diambil sendiri" if s.get("fulfillment_method") == "ambil" else f"Dikirim ke {ringkas_alamat(s.get('ship_to')) or 'pelanggan'}"
    await catat_di_pesanan(s["order_id"], "sj_terbit", s["shipment_no"], (
        f"{s['shipment_no']}: {', '.join(isi[:5])}{lebih}. {ke}."), aktor=s.get("created_by"), waktu=s.get("created_at"))


async def catat_kirim_balik(s: Dict[str, Any], isi: str) -> None:
    """Surat jalan yang lahir dari retur (roll atau potongan baik dikirim balik) di riwayat pesanan asalnya."""
    from services.rencana_kirim import ringkas_alamat
    from services.special_order_status import angka
    satuan = next((r["unit"] for r in s["rolls"] if r.get("unit")), "")
    await catat_di_pesanan(s["ref_order_id"], "sj_terbit", s["shipment_no"], (
        f"{s['shipment_no']}: {isi} dari retur {s['return_number']}, {len(s['rolls'])} roll, {angka(s['quantity'])} {satuan}".rstrip()
        + f". Dikirim balik ke {ringkas_alamat(s.get('ship_to')) or 'pelanggan'}."), aktor=s["created_by"], waktu=s["created_at"])


async def sesudah_kirim(shipment: Dict[str, Any], actor_name: str) -> None:
    """Langkah sesudah surat jalan terbit dan kunci tugas dilepas: tautan, status pesanan, jurnal, draf faktur, tagihan.
    Aman diulang. Surat jalan tetap `gl_status: pending` sampai jurnalnya, jadi yang terhenti di sini tampil di Posting
    Gagal dan diteruskan dari awal fungsi ini (G7-T). G6-B — jurnal dan tagihannya dihitung dari nilai pesanan, jadi yang
    diteruskan belakangan juga memegang kunci pesanan."""
    async with kunci_pesanan(shipment.get("order_id") or "", "kirim barang"):
        await _sesudah_kirim(shipment, actor_name)


async def _sesudah_kirim(shipment: Dict[str, Any], actor_name: str) -> None:
    task = {"id": shipment["task_id"], "order_id": shipment["order_id"]}
    # FASE G-4 — jejak dua arah: surat jalan ↔ pesanan (dan tugas pengambilannya).
    from services import doc_refs_service as _refs
    await _refs.safe_link(("shipment", shipment["id"]), ("sales_order", task["order_id"]),
                          "parent", note="pengiriman atas pesanan")
    await _refs.safe_link(("shipment", shipment["id"]), ("picking_task", task["id"]),
                          "fulfills", note="dari tugas pengambilan")
    await recompute_so_status(task["order_id"])
    from services import permintaan_perubahan_service as pps   # G6-B — barangnya sudah keluar
    await pps.tutup_yang_mustahil(task["order_id"])
    from services.customer_activity import segarkan_pesanan   # PLG-T6 — `last_shipped_at` (jalur jadwal manual/void)
    await segarkan_pesanan(task["order_id"])
    # Fase 4 OD — Surat Jalan terbit untuk SO hasil pesanan khusus → OD Dikirim.
    try:
        from services import special_order_phase2 as _p2
        await _p2.on_shipment_dispatched(task["order_id"])
    except Exception as exc:  # noqa: BLE001
        logger.warning("[dispatch_task] efek samping gagal diabaikan: %s", exc)  # KN-C10
    # F-01 (audit 2026-09-02) — pendapatan & HPP diakui SAAT barang keluar, bukan menunggu backfill saat restart.
    # Kegagalan GL tidak membatalkan surat jalan yang sudah terbit (AX-02: terlihat di surat jalan). PK-18 (GL-12) —
    # lewat pintu tahan-gagal: `posted` hanya bila jurnal pendapatan surat jalan (`shipment_revenue`) memang ada;
    # fungsi posting yang tidak menjurnal (nominal nol / jalur per pesanan lama) → `not_required`.
    from services import gl_service as _gl
    jr = await _gl.post_durable("shipments", shipment["id"], lambda: _gl.post_order_revenue_and_cogs(task["order_id"]),
                                source_type="shipment_revenue", source_id=shipment["id"])
    shipment.update({"gl_status": jr["gl_status"], "gl_error": jr["gl_error"],
                     "journal_entry_id": jr["journal_entry_id"]})
    # TX-T2 (K-32) — sesudah jurnal surat jalan: draf faktur per surat jalan bila pemicu PT = `surat_jalan` (bawaan
    # `pesanan` → tidak ada apa-apa). Gagal tidak membatalkan surat jalan; dipulihkan `job_tax_draft_backfill`.
    try:
        from services.tax_invoice_service import draft_for_shipment
        await draft_for_shipment(task["order_id"], shipment["shipment_no"], actor=actor_name)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[dispatch_task] draf faktur surat jalan %s gagal (dipulihkan job harian): %s",
                       shipment.get("shipment_no"), exc)
    # CR-T2 (K-16) — baris tagihan nomor surat jalan ini lahir dari jurnalnya; gagal → `billing_status: failed` (panel
    # Posting Gagal), surat jalan tetap sah.
    from services import billing_schedule_service as _bss
    shipment["billing_status"] = await _bss.after_shipment_journal(shipment)


async def dispatch_order_batch(order_id: str, warehouse_id: str, actor_name: str, rencana_id: str = "", *, perjalanan_id: str = "",
                               roll_ids: Optional[List[str]] = None, cek_muat: bool = False, truk: Optional[Dict[str, Any]] = None,
                               actor: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Satu muatan = satu nomor Surat Jalan (`terbit_sj`). Dari layar (`cek_muat=True`) truk dan daftar rollnya wajib disebut. `truk` = truk
    dan sopir yang dipilih di tombol Kirim untuk kiriman yang belum masuk perjalanan."""
    from services.terbit_sj import terbitkan
    return await terbitkan(order_id, warehouse_id, actor or {"name": actor_name}, rencana_id=rencana_id, perjalanan_id=perjalanan_id, roll_ids=roll_ids, cek_muat=cek_muat, susun=truk)
