"""ADAPTASI P0 (spec `docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md` §6.2, §7) — kontrak MODE
ADAPTASI persediaan per PT.

Mode adaptasi = PT memakai modul persediaan tanpa transaksi beli/jual di sistem: Barang Masuk/Keluar Manual (BMM/BKM)
dan koreksi roll saat mode aktif tidak berjurnal dan mutasinya bertanda `adaptasi: True` (keputusan pemilik A-1).
  * `mode_aktif(entity_id)` — nilai pengaturan `inventory.mode_adaptasi` PT itu. Pengaturan gagal dibaca → `False`
    (pintu tulis BMM/BKM tetap tertutup, tidak pernah diam-diam terbuka).
  * `wajib_aktif(entity_id)` — penjaga endpoint tulis BMM/BKM: mode mati → 403 `MODE_ADAPTASI_MATI`.
  * `tujuan_keluar(entity_id)` — daftar tujuan Barang Keluar Manual `{kode, label, status_akhir, keterangan_wajib}`
    dari pengaturan `inventory.tujuan_keluar_manual` (gagal dibaca → 503, bukan bawaan registri).
"""
import logging
from typing import Any, Dict, List

from fastapi import HTTPException

logger = logging.getLogger(__name__)

KUNCI_MODE = "inventory.mode_adaptasi"
KUNCI_TUJUAN = "inventory.tujuan_keluar_manual"
GALAT_MATI = {"code": "MODE_ADAPTASI_MATI", "message": "Mode adaptasi tidak aktif untuk PT ini"}
#: B-5 — pengganti peringatan selisih persediaan (pemantau harian & butir tutup buku `stok_cocok`) untuk PT bermode adaptasi.
INFO_BELUM_DIBUKUKAN = ("Mode adaptasi — persediaan belum dibukukan: stok dicatat tanpa jurnal, nilainya masuk sekali lewat "
                        "true-up saldo awal saat keuangan mulai dipakai.")
GALAT_MODE_TAK_TERBACA = {"code": "MODE_ADAPTASI_TAK_TERBACA",
                          "message": "Pengaturan mode adaptasi PT ini tidak bisa dibaca — coba lagi sebentar lagi."}
GALAT_TUJUAN = {"code": "TUJUAN_KELUAR_TAK_TERBACA",
                "message": "Daftar tujuan Barang Keluar Manual tidak bisa dibaca dari pengaturan — coba lagi."}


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


async def mode_aktif_ketat(entity_id: str) -> bool:
    """Seperti `mode_aktif`, tetapi pengaturan yang TIDAK terbaca → 503 `MODE_ADAPTASI_TAK_TERBACA` (bukan `False`).
    Dipakai jalur yang menjurnal bila mode mati (koreksi roll): gagal baca tidak boleh diam-diam memposting jurnal di PT
    bermode adaptasi. PT kosong → `False`."""
    if not entity_id:
        return False
    try:
        from services.config_resolver import value_of
        return bool(await value_of(KUNCI_MODE, {"entity_id": entity_id}))
    except Exception as exc:  # noqa: BLE001 — penyimpanan pengaturan rusak/tak terbaca
        logger.warning("[adaptasi] %s tidak terbaca untuk %s: %s — koreksi ditolak", KUNCI_MODE, entity_id, exc)
        raise HTTPException(status_code=503, detail=dict(GALAT_MODE_TAK_TERBACA)) from exc


async def penyesuaian_tanpa_jurnal(entity_id: str) -> bool:
    """G1-I — SATU keputusan untuk semua penyesuaian nilai persediaan (jurnal yang kedua sisinya hanya persediaan dan
    beban/pendapatan penyesuaian): opname, pendaftaran awal, koreksi roll, turun nilai & penghapusan BS, susut potong,
    potong MDQ, scrap / turun mutu / nasib barang retur, bahan sample. PT mode adaptasi → `True`: stok dan mutasinya
    tetap tercatat (mutasi bertanda `adaptasi`), buku besar tidak disentuh, supaya saldo awal masih bisa dicatat (K-06).
    Pemanggil membacanya SEBELUM mengubah stok (tak terbaca → 503); pemosting di `gl_service` membacanya lagi sebagai
    penjaga terakhir. Biaya dari pihak luar (celup ulang, perbaikan, makloon, landed cost) BUKAN penyesuaian: tetap
    berjurnal karena ada tagihannya."""
    return await mode_aktif_ketat(entity_id)


async def wajib_aktif(entity_id: str) -> None:
    """Tolak (403 `MODE_ADAPTASI_MATI`) bila mode adaptasi PT ini mati."""
    if not await mode_aktif(entity_id):
        raise HTTPException(status_code=403, detail=dict(GALAT_MATI))


async def tujuan_keluar(entity_id: str) -> List[Dict[str, Any]]:
    """Daftar tujuan Barang Keluar Manual untuk PT ini (urutan pengaturan). Pengaturan tak terbaca / rusak → 503
    `TUJUAN_KELUAR_TAK_TERBACA` (gagal tertutup: tujuan yang sudah dihapus pemilik tidak pernah ditawarkan lagi lewat
    bawaan registri)."""
    try:
        from services.config_resolver import value_of
        rows = await value_of(KUNCI_TUJUAN, {"entity_id": entity_id or ""})
    except Exception as exc:  # noqa: BLE001 — penyimpanan pengaturan rusak/tak terbaca
        logger.warning("[adaptasi] %s tidak terbaca untuk %s: %s", KUNCI_TUJUAN, entity_id, exc)
        raise HTTPException(status_code=503, detail=dict(GALAT_TUJUAN)) from exc
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        logger.warning("[adaptasi] %s untuk %s bukan daftar baris: %r", KUNCI_TUJUAN, entity_id, rows)
        raise HTTPException(status_code=503, detail=dict(GALAT_TUJUAN))
    return [dict(r) for r in rows]
