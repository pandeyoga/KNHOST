"""G7-T3 — hutang, faktur masukan, biaya masuk, dan PO untuk pesanan khusus: proses mati di tiap tulisan, dilanjutkan sendiri, hasil tetap satu.
Skenario bersama dengan uji MongoDB asli: `scripts/uji_mati/keuangan.py`; cara kerja: `test_GB_G7T_titik_mati._tiap_titik`."""
from __future__ import annotations

import pytest

from pembantu_g7t3 import dunia_uang, mati_tiap_titik  # noqa: F401
from test_GB_G7T_titik_mati import mesin  # noqa: F401

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize("nama", ["bayar_hutang", "batal_bayar_hutang", "batal_tagihan_biaya", "bayar_kontrabon", "batal_bayar_kontrabon",
                                  "faktur_catat", "faktur_batal", "biaya_masuk_setujui", "biaya_masuk_bayar", "po_khusus", "potongan_batal", "potong_faktur"])
async def test_mati_di_tiap_tulisan(nama, klien, kepala_admin, db, dunia_uang, mesin, monkeypatch):  # noqa: F811
    await mati_tiap_titik(nama, klien, kepala_admin, db, dunia_uang, mesin, monkeypatch)
