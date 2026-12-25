"""G7-T3 — SPK makloon dibatalkan, bahannya kembali, dan bahannya susut di mitra: proses mati di tiap tulisan, roll, mutasi, nilai, dan tagihannya tetap satu.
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


@pytest.mark.parametrize("nama", ["spk_batal", "bahan_kembali", "bahan_kembali_semua", "susut_ringan", "susut_diajukan", "susut_potong_bon", "susut_tagih_ganti"])
async def test_mati_di_tiap_tulisan(nama, klien, kepala_admin, db, dunia_uang, mesin, monkeypatch):  # noqa: F811
    await mati_tiap_titik(nama, klien, kepala_admin, db, dunia_uang, mesin, monkeypatch)
