"""G6-B — keputusan pemilik 6: perubahan yang mengubah nilai pesanan menunggu persetujuan.

Uji lama yang memeriksa MESIN perubahan (stok, alokasi, jadwal tagihan, gerbang kredit, pajak), bukan persetujuannya,
memakai aturan "langsung berlaku" yang sah di Pusat Pengaturan: penjaga nilai dimatikan dan kedua batas tidak dipakai (0).
Alur persetujuannya diuji di `test_GB_G6-B_permintaan.py`.
"""
from __future__ import annotations

from contextlib import asynccontextmanager

LANGSUNG = {"amendment.perubahan_nilai_wajib_setuju": False, "amendment.approval_threshold_amount": 0,
            "amendment.approval_threshold_pct": 0}


@asynccontextmanager
async def nilai_langsung():
    from services import config_resolver as cr

    async def _tulis(isi, alasan: str) -> None:
        for kunci, nilai in isi.items():
            await cr.set_value(kunci, nilai, scope_type="global", scope_id="", actor="uji", reason=alasan)
    semula = {k: await cr.value_of(k, {}) for k in LANGSUNG}
    await _tulis(LANGSUNG, "uji mesin perubahan pesanan")
    try:
        yield
    finally:
        await _tulis(semula, "pulihkan")
