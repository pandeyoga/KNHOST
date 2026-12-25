"""P1-D S-5 — pesan server menulis angka seperti layar: koma untuk pecahan, titik untuk ribuan."""
import re
from pathlib import Path

import pytest

from services import makloon_calc_service as mc

AKAR = Path(__file__).resolve().parents[1] / "services"
# Berkas yang pesannya dibaca orang di layar (Pantau Persetujuan, Klaim Selisih, Terima barang, Pesanan Sample, …).
PESAN = ("amendment_service", "makloon_calc_service", "makloon_claim_service", "uom_rules_service", "sample_sale_service",
         "contra_bon_service", "credit_gate", "dispatch_payment_gate", "goods_receipt_close_service", "receiving_uom_service")
#: Pembentuk angka di berkas itu sendiri (sudah menukar titik ke koma), dan jejak faktor yang tersimpan di dokumen.
LAIN = {"sample_sale_service": 1, "receiving_uom_service": 1, "uom_rules_service": 3}


def test_selisih_makloon_bertulis_koma():
    pesan = mc.evaluate_variance(expected_qty=1400.5, actual_qty=630.225, tolerance_pct=2.5, unit="kg", unit_value=1000)["message"]
    assert "kurang 55% dari estimasi" in pesan, pesan
    assert "630,23 vs 1.400,5 kg" in pesan and "toleransi 2,5%" in pesan, pesan
    assert not re.search(r"\d\.\d{1,2}(?!\d)", pesan), pesan


@pytest.mark.parametrize("nama", PESAN)
def test_tidak_ada_angka_mentah_di_pesan(nama):
    isi = (AKAR / f"{nama}.py").read_text(encoding="utf-8")
    mentah = re.findall(r"\{[^{}]*:(?:g|\.[1-9]f)\}", isi)
    assert len(mentah) <= LAIN.get(nama, 0), mentah
