"""P1-D (INV-UI-16) — berkas Barang Masuk Manual membaca sel TEKS dengan arti angka yang sama seperti layar dan CSV."""
import pytest

from services import bmm_import_service as svc


@pytest.mark.parametrize("sel, nilai", [
    (52.5, 52.5), (39, 39), ("52,5", 52.5), ("52.5", 52.5), ("56", 56), ("35.000", 35000), ("1.400,5", 1400.5), ("Rp 35.000", 35000),
    ("45,125", None), ("1,400.5", None), ("abc", None), ("", None), (None, None), (True, None), (float("nan"), None)])
def test_arti_sel(sel, nilai):
    assert svc.angka(sel) == nilai


@pytest.mark.parametrize("sel, panjang", [(45.125, 45.125), ("45.5", 45.5), ("45,5", 45.5), ("45.125", None), ("1.400", None), ("-5", None)])
def test_panjang_roll_bertitik_tiga_angka_ditanyakan(sel, panjang):
    """Roll 45 ribu yard hampir pasti salah ketik: selnya dilaporkan, tidak ditebak (sama dengan `parseLengths` di layar)."""
    assert svc.panjang_roll(sel) == panjang
