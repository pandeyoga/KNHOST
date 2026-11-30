"""G3-E2 T1 — mesin hitung penyusutan lima metode (`services/depreciation_methods.py`), tanpa database.

Rumus (rencana `docs/superpowers/plans/2026-11-29-g3-e2-penyusutan.md` § Rumus): satu ruas = basis B, residu S, umur L
bulan, D = B − S. Semua angka harapan dihitung tangan di docstring tiap uji; modul diimpor DI DALAM tes supaya tiap tes
merah sendiri di kode lama (modul belum ada).
"""
import pytest

JT = 1_000_000


def _aset(**kw):
    a = {"acquisition_cost": 12 * JT, "salvage_value": 0.0, "useful_life_months": 48, "acquisition_date": "2026-01-15",
         "depreciated_months": 0, "accumulated_depreciation": 0.0}
    a.update(kw)
    return a


def _jadwal(a):
    from services import depreciation_methods as dm
    return [r["amount"] for r in dm.project(a, [])]


# ── garis lurus: identik per sen dengan rumus lama (`_monthly_amount` + `_period_amount`) ───────────────────────────────
@pytest.mark.parametrize("cost,salvage,life", [(1 * JT, 0, 48), (12 * JT, 0, 48), (100, 0, 3), (200, 0, 3),
                                               (10 * JT, 1 * JT, 60), (7_777_777.77, 123.45, 37), (0.05, 0, 3)])
def test_G3E2_T1_garis_lurus_identik_rumus_lama(cost, salvage, life):
    """Rumus lama: bulanan = round((B − S)/L, 2); bulan ke-L (indeks L−1) = seluruh sisa; selain itu bulanan, atau sisa
    bila sisa ≤ bulanan + 0,01. Mesin baru harus memberi deret yang sama persis."""
    from services import fixed_asset_service as fas
    lama, acc = [], 0.0
    monthly = fas._monthly_amount(cost, salvage, life)
    dep = max(round(cost - salvage, 2), 0.0)
    for i in range(life):
        amt = fas._period_amount(round(dep - acc, 2), monthly, i, life)
        lama.append(amt)
        acc = round(acc + amt, 2)
    assert _jadwal(_aset(acquisition_cost=cost, salvage_value=salvage, useful_life_months=life)) == lama


def test_G3E2_T1_garis_lurus_1jt_48_bulan():
    """1.000.000 / 48 = 20.833,333 → 20.833,33 × 47 = 979.166,51; bulan 48 = 1.000.000 − 979.166,51 = 20.833,49."""
    j = _jadwal(_aset(acquisition_cost=1 * JT))
    assert j[:47] == [20833.33] * 47 and j[47] == 20833.49 and round(sum(j), 2) == 1 * JT


def test_G3E2_T1_saldo_menurun_ganda_12jt_48_bulan():
    """SMG 12.000.000, residu 0, 48 bulan → tarif = 2 × 12 / 48 = 50 %/tahun.
    Tahun 1: nilai buku 12.000.000 × 50 % / 12 = 500.000 (garis lurus 12.000.000/48 = 250.000 lebih kecil).
    Tahun 2: 6.000.000 × 50 % / 12 = 250.000 (GL 6.000.000/36 = 166.666,67).
    Tahun 3: 3.000.000 × 50 % / 12 = 125.000; GL 3.000.000/24 = 125.000 ≥ → pindah garis lurus 125.000.
    Tahun 4: tetap garis lurus 125.000; bulan 48 = sisa 125.000. Σ = 6 + 3 + 1,5 + 1,5 jt = 12.000.000."""
    j = _jadwal(_aset(method="double_declining"))
    assert j[:12] == [500000.0] * 12 and j[12:24] == [250000.0] * 12
    assert j[24:48] == [125000.0] * 24 and round(sum(j), 2) == 12 * JT


def test_G3E2_T1_saldo_menurun_ganda_berhenti_di_residu():
    """SMG 10.000.000, residu 1.000.000, 60 bulan → tarif 24/60 = 40 %.
    Th1 10.000.000 × 0,4/12 = 333.333,33 (×12 = 3.999.999,96 → NB 6.000.000,04).
    Th2 6.000.000,04 × 0,4/12 = 200.000,00 (GL 5.000.000,04/48 = 104.166,67) → NB 3.600.000,04.
    Th3 120.000,00 → NB 2.160.000,04. Th4 72.000,00 → NB 1.296.000,04.
    Th5 1.296.000,04 × 0,4/12 = 43.200,00 (GL 296.000,04/12 = 24.666,67): bulan 49–54 = 43.200 (Σ 259.200),
    bulan 55 = sisa 296.000,04 − 259.200 = 36.800,04 → nilai buku = residu; bulan 56–60 = 0. Σ = 9.000.000."""
    j = _jadwal(_aset(acquisition_cost=10 * JT, salvage_value=1 * JT, useful_life_months=60,
                      method="double_declining"))
    assert j[0] == 333333.33 and j[12] == 200000.0 and j[24] == 120000.0 and j[36] == 72000.0
    assert j[48:54] == [43200.0] * 6 and j[54] == 36800.04 and j[55:] == [0.0] * 5
    assert round(sum(j), 2) == 9 * JT


def test_G3E2_T1_saldo_menurun_tarif_tetap_25_persen():
    """SM 25 %/tahun, 10.000.000, residu 0, 96 bulan.
    Th1 10.000.000 × 25 %/12 = 208.333,33 (GL 104.166,67) → NB 7.500.000,04.
    Th2 7.500.000,04 × 25 %/12 = 156.250,00 → NB 5.625.000,04. Th3 117.187,50 → NB 4.218.750,04.
    Th4 87.890,63 (×12 = 1.054.687,56) → NB 3.164.062,48.
    Th5 SM = 3.164.062,48 × 25 %/12 = 65.917,968 = GL 3.164.062,48/48 → pindah garis lurus 65.917,97 sampai akhir;
    bulan 96 = 3.164.062,48 − 47 × 65.917,97 = 65.917,89. Σ = 10.000.000."""
    j = _jadwal(_aset(acquisition_cost=10 * JT, useful_life_months=96, method="declining_balance",
                      declining_rate_pct=25))
    assert j[:12] == [208333.33] * 12 and j[12:24] == [156250.0] * 12 and j[24:36] == [117187.5] * 12
    assert j[36:48] == [87890.63] * 12 and j[48:95] == [65917.97] * 47 and j[95] == 65917.89
    assert round(sum(j), 2) == 10 * JT


def test_G3E2_T1_jumlah_angka_tahun():
    """JAT 10.000.000, residu 1.000.000, 48 bulan: D = 9.000.000, angka tahun 4+3+2+1 = 10.
    Th1 9 jt × 4/10 = 3.600.000 → 300.000/bulan; Th2 2.700.000 → 225.000; Th3 1.800.000 → 150.000;
    Th4 900.000 → 75.000. Σ = 9.000.000."""
    j = _jadwal(_aset(acquisition_cost=10 * JT, salvage_value=1 * JT, method="sum_of_years"))
    assert j[:12] == [300000.0] * 12 and j[12:24] == [225000.0] * 12
    assert j[24:36] == [150000.0] * 12 and j[36:] == [75000.0] * 12 and round(sum(j), 2) == 9 * JT


def test_G3E2_T1_jumlah_angka_tahun_umur_bukan_kelipatan_12():
    """JAT 12.000.000, 18 bulan: bobot th1 = 18/12 = 1,5 (12 bulan), th2 = 6/12 = 0,5 (6 bulan).
    Σ = 1,5 × 12/12 + 0,5 × 6/12 = 1,75. Th1 = 12 jt × 1,5/1,75 = 10.285.714,29 → 857.142,86/bulan;
    Th2 = 12 jt × 0,25/1,75 = 1.714.285,71 → 285.714,29/bulan; bulan 18 = sisa. Σ = 12.000.000."""
    j = _jadwal(_aset(useful_life_months=18, method="sum_of_years"))
    assert j[:12] == [857142.86] * 12 and j[12:17] == [285714.29] * 5
    assert round(sum(j), 2) == 12 * JT


def test_G3E2_T1_unit_produksi():
    """Unit produksi 10.000.000, residu 1.000.000, kapasitas 90.000 jam → tarif 9.000.000/90.000 = 100/jam.
    Pemakaian 1.500 jam → 150.000; 0 jam → 0; pemakaian yang membuat kumulatif ≥ kapasitas → seluruh sisa."""
    from services import depreciation_methods as dm
    seg = {"offset": 0, "basis": 10 * JT, "salvage": 1 * JT, "life": 60, "method": "units_of_production",
           "units": 90_000}
    assert dm.period_amount(seg, 0, 9 * JT, last=False, usage=1500, used=0) == 150000.0
    assert dm.period_amount(seg, 1, 8_850_000, last=False, usage=0, used=1500) == 0.0
    assert dm.period_amount(seg, 2, 100_000, last=False, usage=5000, used=89_000) == 100000.0
    assert dm.period_amount(seg, 2, 50_000, last=True, usage=10, used=1000) == 50000.0   # bulan terakhir umur
    with pytest.raises(dm.NeedsUsage):
        dm.period_amount(seg, 3, 1 * JT, last=False, usage=None, used=0)


@pytest.mark.parametrize("aturan,tanggal,harap", [
    ("bulan_perolehan", "2026-09-20", "2026-09"), ("bulan_berikutnya", "2026-09-01", "2026-10"),
    ("batas_tanggal", "2026-09-15", "2026-09"), ("batas_tanggal", "2026-09-16", "2026-10"),
    ("bulan_berikutnya", "2026-12-31", "2027-01"),
    ("bulan_perolehan", "2026-11-30T17:30:00+00:00", "2026-12"),   # 00.30 WIB 1 Des
])
def test_G3E2_T1_bulan_pertama(aturan, tanggal, harap):
    """Bulan pertama: bulan perolehan / bulan berikutnya / batas tanggal 15 (≤ 15 bulan itu, > 15 bulan berikutnya)."""
    from services import depreciation_methods as dm
    assert dm.start_period(tanggal, aturan, 15) == harap


def test_G3E2_T1_validasi_kebijakan():
    from services import depreciation_methods as dm
    assert dm.policy_error("declining_balance", 0, 0, 48) == "Isi tarif saldo menurun (1–100% per tahun)."
    assert dm.policy_error("units_of_production", 0, 0, 48) == "Isi kapasitas total untuk metode unit produksi."
    assert dm.policy_error("garis", 0, 0, 48).startswith("Metode penyusutan tidak dikenal")
    assert dm.policy_error("straight_line", 0, 0, 48) == ""
    assert dm.policy_error("double_declining", 0, 0, 48) == ""


def test_G3E2_T1_ruas_sesudah_ubah_estimasi():
    """Garis lurus 12 jt/48 bulan, sesudah 12 bulan (akumulasi 3.000.000, NB 9.000.000) umur diubah 60 dan residu
    600.000 → ruas baru (9.000.000 − 600.000) / (60 − 12) = 175.000/bulan; 12 bulan pertama tetap 250.000.
    Σ = 3.000.000 + 48 × 175.000 = 11.400.000 = 12.000.000 − 600.000."""
    a = _aset(useful_life_months=60, salvage_value=600_000, estimate_changes=[{
        "rev": 1, "months_done": 12, "book_value": 9 * JT, "units_used": 0,
        "before": {"method": "straight_line", "useful_life_months": 48, "salvage_value": 0.0,
                   "declining_rate_pct": 0, "units_total": 0},
        "after": {"method": "straight_line", "useful_life_months": 60, "salvage_value": 600_000.0,
                  "declining_rate_pct": 0, "units_total": 0}}])
    j = _jadwal(a)
    assert len(j) == 60 and j[:12] == [250000.0] * 12 and j[12:] == [175000.0] * 48
    assert round(sum(j), 2) == 11_400_000
