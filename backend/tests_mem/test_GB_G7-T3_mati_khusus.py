"""G7-T3 — hasil perbaikan diterima, pesanan khusus menjadi pesanan penjualan, barangnya dibuatkan kode, dan rekening diubah: proses
mati di tiap tulisan, roll, mutasi, jurnal, dan dokumennya tetap satu.
Skenario bersama dengan uji MongoDB asli: `scripts/uji_mati/pembelian.py`; cara kerja: `test_GB_G7T_titik_mati._tiap_titik`."""
from __future__ import annotations

import pytest

from pembantu_g1h import tanpa_rujukan_roll
from pembantu_g7t3 import beli, dunia_uang, jalan, mati_tiap_titik, serempak  # noqa: F401
from test_GB_G7T_titik_mati import mesin  # noqa: F401

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def _tiruan(monkeypatch):
    tanpa_rujukan_roll(monkeypatch)


@pytest.mark.parametrize("nama", ["perbaikan_terima", "celup_ulang_terima", "od_buat_sku", "od_jadi_so", "od_kunci_harga", "rekening_ubah", "rekening_buat"])
async def test_mati_di_tiap_tulisan(nama, klien, kepala_admin, db, dunia_uang, mesin, monkeypatch):  # noqa: F811
    await mati_tiap_titik(nama, klien, kepala_admin, db, dunia_uang, mesin, monkeypatch)
