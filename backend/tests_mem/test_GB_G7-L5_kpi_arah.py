"""G7-L5 — KPI Karyawan: ukuran yang makin kecil makin baik (selisih opname, keluhan) dinilai benar.

Tanpa pilihan arah, skor lama tidak berubah; arah "down" = target ÷ aktual, tetap dibatasi 0–150.
"""
import pytest

from services.hr_kpi_service import compute_score


@pytest.mark.parametrize("arah", [None, "", "up"])
def test_arah_lama_tidak_berubah(arah):
    assert compute_score(1, 0.4, None, arah) == 40.0
    assert compute_score(100, 200, None, arah) == 150.0


def test_makin_kecil_makin_baik():
    assert compute_score(1, 0.4, None, "down") == 150.0        # jauh di bawah batas = skor tertinggi
    assert compute_score(2, 2.5, None, "down") == 80.0         # sedikit melewati batas
    assert compute_score(1, 0, None, "down") == 150.0          # tidak ada selisih sama sekali
    assert compute_score(0, 3, None, "down") == 0.0            # tanpa target tetap tidak dinilai


def test_skor_diisi_sendiri_tetap_dipakai():
    assert compute_score(1, 0.4, 77, "down") == 77.0
