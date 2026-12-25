"""G7-T3 — PO ditolak (tiga hasil), dilanjutkan, ditutup-kurang, dibatalkan: proses mati di tiap tulisan, PR, pesanan khusus, dan gudangnya tetap ikut.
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


@pytest.mark.parametrize("nama", ["po_ubah_ditolak", "po_ditolak_ditutup", "po_ditolak", "po_lanjut_ditolak", "po_tutup_kurang", "po_batal"])
async def test_mati_di_tiap_tulisan(nama, klien, kepala_admin, db, dunia_uang, mesin, monkeypatch):  # noqa: F811
    await mati_tiap_titik(nama, klien, kepala_admin, db, dunia_uang, mesin, monkeypatch)
