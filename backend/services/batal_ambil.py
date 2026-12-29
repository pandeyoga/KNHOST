"""PP-03 (PG-373, PG-983) — membatalkan satu pindaian ambil: rollnya kembali "belum diambil", tetap milik pesanan yang sama.

Hanya untuk roll yang belum berangkat. Roll yang rusak TIDAK lewat sini: ia ditahan lalu diganti (`roll_ditolak_pesanan.ganti`).
Pindaiannya tidak dihapus, hanya ditandai batal beserta siapa dan sebabnya, dan rollnya keluar dari daftar truk. Satu tulisan bersyarat di
bawah kunci pesanan, jadi mengulang atau dua orang bersamaan tidak mengurangi jumlahnya dua kali.
"""
from __future__ import annotations

from typing import Any, Dict

from fastapi import HTTPException

from core_utils import now_iso, safe_doc
from db import db
from services import outbound_task_state as ots
from services import pintu_status
from services.pesanan_tuntas import kunci_pesanan


async def batalkan(task_id: str, roll_id: str, alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    from input_rules import require_reason
    from services import so_cancel_service
    from services.atomic_claim import LOCK
    from services.fulfillment_status import recompute_so_status
    from services.shipment_service import picked_roll_ids
    alasan = require_reason(alasan, label="Alasan membatalkan pindaian")
    awal = await db.wms_tasks.find_one({"id": task_id}, {"_id": 0, "order_id": 1}) or {}
    async with kunci_pesanan(awal.get("order_id") or "", "membatalkan pindaian"):
        t = await db.wms_tasks.find_one({"id": task_id}, {"_id": 0}) or {}
        if t.get("status") not in ots.ACTIVE_PICK or t.get("task_subtype") == "sample_cut":
            raise HTTPException(status_code=409, detail=f"Pindaian tidak bisa dibatalkan: tugas ini {ots.status_label(t.get('status') or '')}.")
        await so_cancel_service.assert_not_pending(t.get("order_id"))
        roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0, "id": 1, "roll_no": 1, "status": 1}) or {}
        no = roll.get("roll_no") or roll_id
        # Data lama: roll yang sama pernah terpindai di dua tugas, lalu berangkat lewat tugas lain. Pindaian di tugas ini boleh dibatalkan.
        if roll.get("status") == "in_transit_transfer":
            raise HTTPException(status_code=409, detail=f"Roll {no} sedang dibawa ke Transit. Batalkan bawaannya dulu, lalu terima lagi di gudang ini.")
        if roll_id not in picked_roll_ids(t):
            raise HTTPException(status_code=409, detail=f"Roll {no} tidak tercatat diambil di tugas ini, atau sudah berangkat dengan surat jalannya.")
        await _belum_terbit(t, roll_id, no)
        entri = next(e for e in t["scan_log"] if e.get("scan_type") == "pick" and e.get("roll_id") == roll_id)
        diambil = round(max(float(t.get("picked_qty") or 0) - float(entri.get("actual_qty") or 0), 0.0), 4)
        status = ots.derived_status(t.get("quantity"), diambil, t.get("shipped_qty") or 0)
        baru = await pintu_status.ambil(
            "wms_tasks", {"id": task_id, "status": t["status"], "picked_qty": t.get("picked_qty"), LOCK: {"$exists": False},
                          "scan_log": {"$elemMatch": {"id": entri["id"], "scan_type": "pick"}}},
            {"$set": {"scan_log.$.scan_type": "pick_batal", "scan_log.$.batal_pada": now_iso(), "scan_log.$.batal_oleh": actor.get("name", ""),
                      "scan_log.$.batal_sebab": alasan, "picked_qty": diambil, "status": status, "updated_at": now_iso()},
             "$push": {"status_history": ots.history_entry(status, actor.get("name", ""), "batal_pindai", f"{no}: {alasan}", dari=t["status"])}},
            aktor=actor, catatan=f"{no}: {alasan}")
        if not baru:
            raise HTTPException(status_code=409, detail="Tugas ini baru saja berubah. Muat ulang lalu coba lagi.")
        await _keluar_dari_truk(t.get("order_id") or "", roll_id)
        if t.get("order_id"):
            await recompute_so_status(t["order_id"])
    return {"task": safe_doc(baru), "roll_id": roll_id, "roll_no": no, "alasan": alasan}


async def _belum_terbit(t: Dict[str, Any], roll_id: str, no: str) -> None:
    """Surat jalannya sedang terbit atau sudah terbit untuk tugas ini: batalkan surat jalannya dulu."""
    if await db.shipments.find_one({"task_id": t["id"], "rolls.roll_id": roll_id, "status": {"$nin": ["cancelled", "void"]}}, {"_id": 1}):
        raise HTTPException(status_code=409, detail=f"Roll {no} sudah masuk surat jalan. Batalkan dulu surat jalannya.")


async def _keluar_dari_truk(order_id: str, roll_id: str) -> None:
    async for p in db.perjalanan_kirim.find({"status": "disusun", "muatan.order_id": order_id, "muatan.roll": {"$exists": True}}, {"_id": 0, "id": 1, "muatan": 1}):
        for m in p["muatan"]:
            for gudang, isi in (m.get("roll") or {}).items() if m["order_id"] == order_id else ():
                if any(x["roll_id"] == roll_id for x in isi):
                    from services import daftar_muat
                    await daftar_muat.keluarkan_roll(p["id"], order_id, m["rencana_id"], gudang, roll_id)
