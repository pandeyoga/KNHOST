"""P1-A (RP1) — hasil perbaikan mitra diterima, fakturnya dicocokkan, dan tagihan dokumen lama dibuat: proses mati di tiap tulisan, tagihan,
jurnal, dan nilai rollnya tetap satu. Skenario bersama dengan uji MongoDB asli: `scripts/uji_mati/pembelian.py`."""
from __future__ import annotations

import pytest

from pembantu_g1h import tanpa_rujukan_roll
from pembantu_g7t3 import dunia_uang, mati_tiap_titik  # noqa: F401
from test_GB_G7T_titik_mati import mesin  # noqa: F401

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def _tiruan(monkeypatch):
    tanpa_rujukan_roll(monkeypatch)


@pytest.mark.parametrize("nama", ["perbaikan_mitra_terima", "perbaikan_faktur", "perbaikan_tagihan_lama"])
async def test_mati_di_tiap_tulisan(nama, klien, kepala_admin, db, dunia_uang, mesin, monkeypatch):  # noqa: F811
    await mati_tiap_titik(nama, klien, kepala_admin, db, dunia_uang, mesin, monkeypatch)
