"""G2-C (SKM-16) — kerja gudang yang lahir dari pesanan dan harus ikut ditutup ketika pesanannya mati.

Satu daftar untuk semua yang mematikan pesanan (batal, kedaluwarsa, tutup sisa) dan untuk pemeriksa data
(`scripts/verify_data_integrity.py`, INV-TURUN-01). Tugas ambil dan roll tetap milik `outbound_task_state` dan
`roll_service`; di sini SPK QC pesanan dan sesi cek muat, yang dulu tertinggal di antrean gudang, dan pengiriman yang belum berangkat.
"""
from __future__ import annotations

import logging
from typing import Any, Dict

from core_utils import now_iso
from db import db
from services import pintu_status

logger = logging.getLogger(__name__)

#: Status pesanan yang tidak lagi punya kerja gudang.
MATI = ("cancelled", "expired")
#: (koleksi, saringan yang masih terbuka, kolom id pesanan, sebutan di laporan pemeriksa data).
TERBUKA = (
    ("inspections", {"kind": "sales_order", "status": {"$in": ["draft", "assigned", "in_progress"]}}, "ref_doc_id", "SPK QC pesanan"),
    ("rfid_verify_sessions", {"kind": "loading_check", "status": "open"}, "order_id", "Sesi cek muat"),
)


async def _tutup_spk(order_id: str, saring: Dict[str, Any], aktor: Dict[str, Any], alasan: str) -> int:
    from services import inspection_service as ins
    n = 0
    async for doc in db.inspections.find({**saring, "ref_doc_id": order_id}, {"_id": 0}):
        await ins._save(doc, "closed", "Ditutup, pesanannya tidak jadi", aktor, alasan,
                        status=ins.STATUS_CLOSED, closed_reason=alasan, closed_at=now_iso())
        n += 1
    return n


async def _tutup_cek_muat(order_id: str, saring: Dict[str, Any], aktor: Dict[str, Any], alasan: str) -> int:
    """Sesi yang sedang diselesaikan petugas (kunci `loading_check_complete`) dibiarkan: ia menutup dirinya sendiri."""
    r = await pintu_status.tulis_banyak(
        "rfid_verify_sessions", {**saring, "order_id": order_id, "saga_lock": {"$exists": False}},
        {"$set": {"status": "cancelled", "closed_reason": alasan, "cancelled_by": aktor.get("name", ""), "cancelled_at": now_iso()}},
        aktor=aktor, catatan=alasan)
    return int(r.modified_count)


async def tutup(order_id: str, aktor: Dict[str, Any], alasan: str) -> Dict[str, int]:
    """Tutup semua turunan yang masih terbuka; aman diulang. Pesanannya sudah mati, jadi kegagalan di sini dicatat dan
    tidak menggagalkan pembatalan (pemeriksa data menunjuk yang tertinggal)."""
    out = {"inspections": 0, "rfid_verify_sessions": 0}
    for (kol, saring, _, _), kerja in zip(TERBUKA, (_tutup_spk, _tutup_cek_muat)):
        try:
            out[kol] = await kerja(order_id, saring, aktor, alasan)
        except Exception as exc:  # noqa: BLE001 — lihat docstring
            logger.error("Turunan %s dari pesanan %s belum tertutup: %s", kol, order_id, exc)
    try:      # ALUR-KIRIM — pengiriman yang belum berangkat: kirimannya keluar dan nomor suratnya batal
        from services import perjalanan_service
        out["perjalanan_kirim"] = await perjalanan_service.keluarkan_pesanan(order_id, aktor, alasan)
    except Exception as exc:  # noqa: BLE001 — lihat docstring
        logger.error("Pengiriman pesanan %s belum dikeluarkan: %s", order_id, exc)
    return out
