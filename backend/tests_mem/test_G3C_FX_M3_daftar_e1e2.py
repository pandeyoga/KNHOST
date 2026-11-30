"""G3 tinjauan akhir M-3 — uang baru G3-E (E1 "Catat dari mutasi", E2 aset tetap & penyusutan) terdaftar di registri
nominal pada kelompok yang benar (program induk: "setiap isian uang baru wajib terdaftar"). Kelompoknya masih `rencana`,
jadi hari ini tidak ada yang disamarkan; G9-A tinggal menyalakan izin tanpa menebak jalur.
"""
from __future__ import annotations

import nominal_registry as nr
from services import nominal


def test_G3C_FX_M3_U1_jalur_e1_e2_terdaftar_berkelompok():
    for path, jenis, kel in (
            ("/api/bank-reconciliation/lines/bl_1/catat-pilihan", "catat_mutasi", "kas_bank"),
            ("/api/bank-reconciliation/lines/bl_1/catat", "catat_mutasi", "kas_bank"),
            ("/api/bank-reconciliation/lines/bl_1/catat/setujui", "catat_mutasi", "kas_bank"),
            ("/api/fixed-assets", "aset_tetap", "laporan_keuangan"),
            ("/api/fixed-assets/schedule-preview", "aset_tetap", "laporan_keuangan"),
            ("/api/fixed-assets/run-depreciation", "aset_tetap", "laporan_keuangan"),
            ("/api/fixed-assets/fa_1", "aset_tetap", "laporan_keuangan")):
        assert nominal.jalur_untuk(path) == jenis, path
        assert nr.JENIS[jenis]["kelompok"] == (kel,)
        assert nr.KELOMPOK[kel]["status"] == "rencana"   # belum disamarkan: izinnya lahir bersama penegakan (G9-A)
    # rekonsiliasi lain (bukan isian baru E1) tidak ikut terdaftar di sini
    assert nominal.jalur_untuk("/api/bank-reconciliation/lines") is None


def test_G3C_FX_M3_U2_kelompok_rencana_tidak_menyamarkan_hari_ini():
    hidden = nominal.tersembunyi({"order": ["view"]})   # peran tanpa satu pun izin nominal
    assert nominal.kena_jalur("aset_tetap", hidden) == frozenset()
    assert nominal.kena_jalur("catat_mutasi", hidden) == frozenset()


def test_G3C_FX_M3_U3_kunci_nilai_aset_terdaftar():
    for k in ("acquisition_cost", "book_value", "accumulated_depreciation", "monthly_depreciation", "salvage_value"):
        assert k in nr.KUNCI_ASET_TETAP
