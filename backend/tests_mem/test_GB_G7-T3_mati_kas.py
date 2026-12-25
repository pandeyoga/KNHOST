"""G7-T3 — setoran, Pindah Dana, opname kas, kas keluar, kas kecil, dan reimbursement: proses mati di tiap tulisan, dilanjutkan sendiri, hasil tetap satu.
Skenario bersama dengan uji MongoDB asli: `scripts/uji_mati/keuangan.py`; cara kerja: `test_GB_G7T_titik_mati._tiap_titik`."""
from __future__ import annotations

import pytest

from pembantu_g7t3 import dunia_uang, mati_tiap_titik  # noqa: F401
from test_GB_G7T_titik_mati import mesin  # noqa: F401

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize("nama", ["setoran_terima", "pindah_dana_setujui", "pindah_dana_terima", "pindah_dana_batal", "opname_setujui",
                                  "opname_batal", "kas_keluar_setujui", "pengeluaran_catat", "klaim_setujui", "klaim_bayar", "klaim_anulir"])
async def test_mati_di_tiap_tulisan(nama, klien, kepala_admin, db, dunia_uang, mesin, monkeypatch):  # noqa: F811
    await mati_tiap_titik(nama, klien, kepala_admin, db, dunia_uang, mesin, monkeypatch)
