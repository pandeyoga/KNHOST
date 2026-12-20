"""ADAPTASI P0 (spec `docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md` §6.2, §7) — kontrak MODE
ADAPTASI persediaan per PT.

Mode adaptasi = PT memakai modul persediaan tanpa transaksi beli/jual di sistem: Barang Masuk/Keluar Manual (BMM/BKM)
dan koreksi roll saat mode aktif tidak berjurnal dan mutasinya bertanda `adaptasi: True` (keputusan pemilik A-1).
  * `mode_aktif(entity_id)` — nilai pengaturan `inventory.mode_adaptasi` PT itu. Pengaturan gagal dibaca → `False`
    (pintu tulis BMM/BKM tetap tertutup, tidak pernah diam-diam terbuka).
  * `wajib_aktif(entity_id)` — penjaga endpoint tulis BMM/BKM: mode mati → 403 `MODE_ADAPTASI_MATI`.
  * `tujuan_keluar(entity_id)` — daftar tujuan Barang Keluar Manual `{kode, label, status_akhir, keterangan_wajib}`
    dari pengaturan `inventory.tujuan_keluar_manual` (gagal dibaca → bawaan registri).
"""
import logging
from typing import Any, Dict, List

from fastapi import HTTPException

import config_registry

logger = logging.getLogger(__name__)

KUNCI_MODE = "inventory.mode_adaptasi"
KUNCI_TUJUAN = "inventory.tujuan_keluar_manual"
GALAT_MATI = {"code": "MODE_ADAPTASI_MATI", "message": "Mode adaptasi tidak aktif untuk PT ini"}


async def mode_aktif(entity_id: str) -> bool:
    """Mode adaptasi PT `entity_id` menyala? PT kosong / pengaturan tak terbaca → `False`."""
    if not entity_id:
        return False
    try:
        from services.config_resolver import value_of
        return bool(await value_of(KUNCI_MODE, {"entity_id": entity_id}))
    except Exception as exc:  # noqa: BLE001 — penyimpanan pengaturan rusak/tak terbaca: pintu tetap tertutup
        logger.warning("[adaptasi] %s tidak terbaca untuk %s: %s — dianggap mati", KUNCI_MODE, entity_id, exc)
        return False


async def wajib_aktif(entity_id: str) -> None:
    """Tolak (403 `MODE_ADAPTASI_MATI`) bila mode adaptasi PT ini mati."""
    if not await mode_aktif(entity_id):
        raise HTTPException(status_code=403, detail=dict(GALAT_MATI))


async def tujuan_keluar(entity_id: str) -> List[Dict[str, Any]]:
    """Daftar tujuan Barang Keluar Manual untuk PT ini (urutan pengaturan)."""
    try:
        from services.config_resolver import value_of
        rows = await value_of(KUNCI_TUJUAN, {"entity_id": entity_id or ""})
    except Exception as exc:  # noqa: BLE001
        logger.warning("[adaptasi] %s tidak terbaca untuk %s: %s — memakai bawaan", KUNCI_TUJUAN, entity_id, exc)
        rows = None
    if not isinstance(rows, list):
        rows = config_registry.require(KUNCI_TUJUAN)["default"]
    return [dict(r) for r in rows if isinstance(r, dict)]
