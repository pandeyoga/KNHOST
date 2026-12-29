"""KF-T1 — izin kelola dan lihat pengaturan benar-benar berfungsi (docs/blueprint/unit/KF-T1.md).

Peran uji: "Tanpa Acuan" (izin rinci), "Manajer Kosong", Sopir (`driver`); akun `mgr` (manager seed), `adm` (admin seed),
akun berperan `md`. PT `ent_ksc`. Satu database per modul; nilai yang diubah dicatat per uji.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

import bootstrap
import config_registry as registry
from access_modules import VIEW_RESOURCE_OVERRIDES
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio

# PR-T5 — modul gabungan "Pengaturan, Pengguna & Hak Akses" dipecah; pemilik `settings` = modul "Pusat Pengaturan".
B1 = "Anda belum punya akses untuk melihat pengaturan. Minta Admin menambahkan akses 'Pusat Pengaturan'."
KUNCI_TERBUKA = ["finance.default_payment_term_code", "inventory.min_cut_qty", "sales.allow_item_discount",
                 "sales.allow_order_discount", "tax.ppn_rate", "tax.ppn_mode", "tax.dpp_nilai_lain",
                 "allocation.roll_pick_sales", "purchasing.allow_item_discount", "purchasing.allow_order_discount",
                 "purchasing.bill_price_tolerance_percent", "purchasing.bill_qty_tolerance_percent",
                 "ui.show_coming_soon", "ui.coming_soon_collapsed", "ui.menu_produksi_sendiri"]
# KF-T6 — 57 kunci `kontrol.*` (izin `settings.manage`) didaftarkan sesudah KF-T1: ikut terhitung di U02/U04. Sakelar
# lama `amendment.dual_control` (izin `settings.manage`) menjadi `not_used` → tidak bisa diubah siapa pun (−1 di U02).
KFT6_KUNCI = 57
KFT6_TIDAK_DIPAKAI = 1
# PR-T4 — empat kunci `role_home.*` (izin `settings.manage`) kini `not_used`: halaman awal diatur per peran di Peran &
# Hak Akses › Sifat peran → tidak bisa diubah siapa pun di Pusat Pengaturan (−4 di U02).
PRT4_TIDAK_DIPAKAI = 4
# KF-T2 — 11 kunci baru (`returns.*` ber-izin `sales_return.policy`, `interco_payment.*` ber-izin `entity.update`): ikut
# terhitung di katalog (U04) tetapi tidak bisa diubah pemegang `settings.manage` saja (U02 tetap). Empat kunci ber-izin
# `settings.manage` menjadi `not_used` (`contra_bon.qty_tolerance_percent`, `bank.holding/charge/interest_account_code`) →
# −4 di U02; `lot.number_format` (izin `inventory.configure`) tidak terhitung di U02.
KFT2_KUNCI = 11
KFT2_TIDAK_DIPAKAI = 4
# KP-T4 — 17 kunci persetujuan pindah ke Aturan Persetujuan (`not_used`); 10 di antaranya berizin `settings.manage`
# (approval.extra_levels, amendment.{approver_role, admin_approval_above}, antar_entitas.{approval_role,
# high_value_approval_role, approval_threshold_rupiah}, contra_bon.{tiga kunci yang sama},
# payment.variance_writeoff_approver_role); 7 lainnya berizin domain (rnd.manage / makloon.configure).
KPT4_TIDAK_DIPAKAI = 10
# KF-T3 — `tax.efaktur_enabled` (izin `settings.manage`) menjadi `not_used`: e-Faktur mengikuti status PKP di profil PT →
# tidak bisa diubah siapa pun (−1 di U02). Tidak ada kunci baru (U04 tetap).
KFT3_TIDAK_DIPAKAI = 1
# KP-T7 — 19 kunci pengingat & penjadwal baru berizin `scheduler.configure` (bawaan hanya Admin): ikut terhitung di katalog
# (U04) tetapi tidak bisa diubah pemegang `settings.manage` saja (U02 tetap). Tab "notifikasi", "keuangan-dasar",
# "persetujuan", dan "rnd" kini juga terbuka bagi pemegang izin `scheduler` (U14, `VIEW_RESOURCE_OVERRIDES`).
KPT7_KUNCI = 19
# PK-36 — satu kunci baru `gl.jurnal_manual_akun_kontrol` berizin `accounting.manage` (kelompok "keuangan-dasar"): ikut
# terhitung di katalog (U04) tetapi tidak bisa diubah pemegang `settings.manage` saja (U02 tetap). Tab "keuangan-dasar"
# kini juga terbuka bagi pemegang izin `accounting` (U14, `VIEW_RESOURCE_OVERRIDES`).
PK36_KUNCI = 1
# KF-T7 — 26 kunci baru (nilai bisnis yang dulu ditulis mati), semuanya berizin `settings.manage` dan aktif: ikut
# terhitung di U02 (bisa diubah pemegang `settings.manage`) dan di katalog (U04). Kelompok baru `keamanan` tinggal di
# layar `settings-cfg-system` bersama `sistem` (izin kuncinya `settings` → U14 tetap).
KFT7_KUNCI = 26
# PK-37 — satu kunci baru `periode.kunci_dokumen` berizin `accounting.manage`: ikut terhitung di katalog (U04) tetapi
# tidak bisa diubah pemegang `settings.manage` saja (U02 tetap). Tab "Keuangan" Pusat Pengaturan kini juga terbuka bagi
# pemegang izin `accounting` (U14, `VIEW_RESOURCE_OVERRIDES["settings-cfg-finance"]`).
PK37_KUNCI = 1
# PK-38 — aksi kontrol dua orang baru `bayar_hutang` (K-17): dua kunci `kontrol.bayar_hutang.{min_orang,batas_nominal}`
# berizin `settings.manage` → ikut terhitung di U02 dan U04. Batas pengurang piutang sudah ada sejak KF-T6 (hanya
# bawaannya yang berubah); `payment.variance_writeoff_max_amount` tetap aktif.
PK38_KUNCI = 2
# KP-T8 — dua kunci baru `integrations.anthropic.{enabled,model}` berizin `integration.manage` (bawaan Admin): ikut
# terhitung di katalog (U04) tetapi tidak bisa diubah pemegang `settings.manage` saja (U02 tetap). Tab "AI & Tampilan"
# (`settings-cfg-system`) kini juga terbuka bagi pemegang izin `integration` (U14, `VIEW_RESOURCE_OVERRIDES`).
KPT8_KUNCI = 2
# PK-30 — satu kunci baru `antar_entitas.selisih_panjang` berizin `accounting.manage` (kelompok "pajak-pembukuan"): ikut
# terhitung di katalog (U04) tetapi tidak bisa diubah pemegang `settings.manage` saja (U02 tetap).
PK30_KUNCI = 1
# PM-T1 — aksi kontrol dua orang baru `ubah_rekening` (tanpa nominal): satu kunci `kontrol.ubah_rekening.min_orang`
# berizin `settings.manage` → ikut terhitung di U02 dan U04.
PMT1_KUNCI = 1
# CR-T1 — aksi kontrol dua orang baru `ubah_profil_kredit` (bernominal): dua kunci `kontrol.ubah_profil_kredit.*` berizin
# `settings.manage` → ikut terhitung di U02 dan U04. Kunci ketiga `ar.default_credit_limit` berizin
# `credit_profile.approve` (bukan `settings.manage`): hanya terhitung di katalog (U04).
CRT1_KUNCI_KONTROL = 2
CRT1_KUNCI = 3
# AG-T1 — satu kunci baru `ai.kartu_masa_berlaku_jam` (masa berlaku kartu tindakan asisten, berlapis PT) berizin
# `settings.manage` dan aktif → ikut terhitung di U02 (bisa diubah pemegang `settings.manage`) dan di katalog (U04).
AGT1_KUNCI = 1
# PM-T2 — dua kunci baru `payment.wajib_cara_bayar_di_pesanan`, `payment.kode_bayar_awalan` berizin `cash.configure`
# (kelola rekening & cara bayar): ikut terhitung di katalog (U04) tetapi tidak bisa diubah pemegang `settings.manage` saja
# (U02 tetap).
PMT2_KUNCI = 2
# TX-T1 — tujuh kunci pajak baru (faktor DPP nilai lain, pembulatan, kode transaksi faktur) berizin `accounting.manage`
# (kelompok "pajak-pembukuan"): ikut terhitung di katalog (U04) tetapi tidak bisa diubah pemegang `settings.manage` saja
# (U02 tetap). Tab Pajak Pusat Pengaturan sudah terbuka bagi pemegang izin `accounting` sejak PK-36/PK-37.
TXT1_KUNCI = 7
# PK-39 — kunci `budget.mode` (mode pemeriksaan anggaran, dulu `fin_budget_rules.mode`) berizin `budget.configure`:
# ikut terhitung di katalog (U04) tetapi tidak bisa diubah pemegang `settings.manage` saja (U02 tetap).
PK39_KUNCI = 1
# PK-26 — satu kunci baru `inventory.landed_cost_porsi_terjual` berizin `accounting.manage` (kelompok "pembelian"): ikut
# terhitung di katalog (U04) tetapi tidak bisa diubah pemegang `settings.manage` saja (U02 tetap). Tab "Aturan Pembelian
# & Makloon" (`settings-cfg-purchasing`) kini juga terbuka bagi pemegang izin `accounting` (U14, `VIEW_RESOURCE_OVERRIDES`).
PK26_KUNCI = 1
# AG-T2 — satu kunci baru `ai.samarkan_nama` (samarkan nama pihak ke penyedia model, berlapis PT) berizin `ai.configure`:
# ikut terhitung di katalog (U04) tetapi tidak bisa diubah pemegang `settings.manage` saja (U02 tetap).
AGT2_KUNCI = 1
# PK-24 — dua kunci `kontrol.cairkan_uang_muka.*` berizin `settings.manage` (ikut U02 dan U04) + satu kunci
# `finance.lpj_wajib_lampiran` berizin `accounting.manage` (ikut katalog U04, tidak bisa diubah `settings.manage` saja).
PK24_KUNCI_KONTROL = 2
PK24_KUNCI = 3
# PK-29 — satu kunci baru `inventory.trueup_hanya_saldo_awal` (true-up persediaan hanya untuk saldo awal, K-06) berizin
# `accounting.manage` (kelompok "pajak-pembukuan"): ikut terhitung di katalog (U04) tetapi tidak bisa diubah pemegang
# `settings.manage` saja (U02 tetap).
PK29_KUNCI = 1
# PK-22 — satu kunci baru `gl.tanggal_jurnal_periodik` (tanggal jurnal gaji, penyusutan, insentif) berizin
# `accounting.manage` (kelompok "pajak-pembukuan"): ikut terhitung di katalog (U04) tetapi tidak bisa diubah pemegang
# `settings.manage` saja (U02 tetap).
PK22_KUNCI = 1
# AG-T3 — dua kunci baru `ai.tindakan_uang_masuk` (sakelar kartu uang masuk per PT) dan `ai.tindakan_maks_per_hari`
# (batas kartu disetujui per orang per hari) berizin `ai.configure`: ikut terhitung di katalog (U04) tetapi tidak bisa
# diubah pemegang `settings.manage` saja (U02 tetap).
AGT3_KUNCI = 2
# KM-T1 — empat kunci `insentif.*` (definisi angka insentif per PT) berizin `incentive.configure` (kelompok "penjualan"):
# ikut terhitung di katalog (U04) tetapi tidak bisa diubah pemegang `settings.manage` saja (U02 tetap).
KMT1_KUNCI = 4
# PM-T3 — tiga kunci baru `payment.wajib_nomor_referensi`, `payment.hari_wajar_verifikasi_bank`,
# `finance.tahan_kirim_dasar_bayar` berizin `cash.configure` (kelola rekening & cara bayar, seperti PM-T2): ikut
# terhitung di katalog (U04) tetapi tidak bisa diubah pemegang `settings.manage` saja (U02 tetap).
PMT3_KUNCI = 3
# PY-T2 — satu kunci baru `hr.prorata_perubahan_gaji` (gaji/PT berubah di tengah bulan, K-38) berizin
# `hr.manage_payroll` (kelompok "sdm"): ikut terhitung di katalog (U04) tetapi tidak bisa diubah pemegang
# `settings.manage` saja (U02 tetap).
PYT2_KUNCI = 1
# TX-T2 — satu kunci baru `tax.pemicu_faktur` (kapan faktur pajak lahir per PT) berizin `accounting.manage` (kelompok
# "pajak-pembukuan", seperti TX-T1): ikut terhitung di katalog (U04) tetapi tidak bisa diubah pemegang `settings.manage`
# saja (U02 tetap).
TXT2_KUNCI = 1
# AG-T5 — tiga kunci baru: `ai.tindakan_uang_keluar` (izin `ai.configure`: ikut katalog U04, tidak bisa diubah pemegang
# `settings.manage` saja) dan `kontrol.asisten_uang_keluar.{min_orang,batas_nominal}` (izin `settings.manage`: ikut U02
# dan U04).
AGT5_KUNCI = 3
AGT5_KUNCI_KONTROL = 2
# PM-T4 — tiga kunci baru `pembayaran.sales_terima_tunai`, `pembayaran.titipan_batas_nominal`,
# `pembayaran.titipan_tenggat_setor_hari` berizin `cash.configure` (seperti PM-T2/PM-T3): ikut terhitung di katalog (U04)
# tetapi tidak bisa diubah pemegang `settings.manage` saja (U02 tetap).
PMT4_KUNCI = 3
# PY-T3 — sepuluh kunci baru aturan hitung gaji (`hr.prorata_masuk_keluar`, `hr.potongan_*` ×3, `hr.overtime.sumber`,
# `.ambang_menit`, `.mode`, `.work_days_per_week`, `.hitung_absensi`, `hr.pembulatan_rupiah`) berizin
# `hr.manage_payroll` (kelompok "sdm"): ikut terhitung di katalog (U04) tetapi tidak bisa diubah pemegang
# `settings.manage` saja (U02 tetap).
PYT3_KUNCI = 10
# CR-T3 — sepuluh kunci gerbang kredit (`ar.periksa_kredit_*` 4, C5 `ar.periksa_plafon_di_gudang`, `ar.eksposur_*` 3, `ar.izin_kredit_masa_berlaku_hari`,
# `finance.tahan_kirim_tunai`) berizin `credit_profile.approve` (seperti `ar.default_credit_limit` CR-T1): ikut terhitung
# di katalog (U04) tetapi tidak bisa diubah pemegang `settings.manage` saja (U02 tetap).
CRT3_KUNCI = 10
# PY-T5 — satu kunci baru `hr.slip_swalayan_sejak` (kapan slip terlihat karyawan di Profil Saya) berizin
# `hr.manage_payroll` (kelompok "sdm"): ikut terhitung di katalog (U04) tetapi tidak bisa diubah pemegang
# `settings.manage` saja (U02 tetap).
PYT5_KUNCI = 1
# KM-T3 — dua kunci kontrol dua orang baru `kontrol.lembar_insentif.{min_orang,batas_nominal}` (keluarga KF-T6, izin
# `settings.manage`): ikut U02 dan U04.
KMT3_KUNCI_KONTROL = 2
# KM-T4 — `commission.incentive_unit` ditandai tidak dipakai (mesin komisi memakai satuan dasar barang): tidak lagi bisa
# diubah pemegang `settings.manage` (U02 − 1); tetap terhitung di katalog (U04 tetap).
KMT4_TIDAK_DIPAKAI = 1
# R0 (integrasi `main` FIX-6…FIX-10, 15 Nov) — FIX-7 lima kunci masa simpan log teknis (`ops.log_retention_mode` +
# empat `ops.*_retention_days`), berizin `settings.manage`.
R0_FIX7_KUNCI = 5
# MP-T1 (K-70) — `rnd.release_requires_route` (rilis wajib rute utama), berizin `rnd.manage` (bukan `settings.manage`).
MPT1_KUNCI = 1
# MP-T5c (K-77) — `purchasing.material_purchase_stages` (tahap untuk izin Buat PO bahan), berizin `settings.manage`.
MPT5_KUNCI = 1
# MP-T5b (K-74) — `makloon.peruntukan_wajib_tahap`, berizin modul makloon (bukan `settings.manage`).
MPT5B_KUNCI = 1
# MP-T4b (K-80) — `makloon.jasa_jadi_hutang` (sakelar per PT: jasa makloon jadi hutang saat terima/saat faktur).
MPT4B_KUNCI = 1
# KA-1 — enam kunci pengali komisi `commission.price_basis`, `price_bands`, `price_source_rules`,
# `achievement_multiplier`, `achievement_basis`, `achievement_tiers` (izin bawaan `settings.manage`): ikut U02 dan U04.
KA1_KUNCI = 6
# BTP-1 — `sales.cancel_approval_when` (kapan pembatalan pesanan perlu persetujuan; izin bawaan `settings.manage`).
BTP_KUNCI = 1
LBT1_KUNCI = 1   # LB-T1 — sales.batas_bayar_hari
# G9-A — `ops.deleted_photo_retention_days` (masa simpan foto terhapus di Cloudflare), berizin `integration.manage` (U04 saja).
G9A_KUNCI = 1
LB_R18_KUNCI = 1   # Lapor Bayar R18-c — sales.tenggang_sesudah_putusan_jam
F1_KUNCI = 1   # F1 — sakelar kwitansi otomatis dari mutasi (bank.kwitansi_otomatis_mutasi)
# G2-E (MK-3) — `makloon.rantai_artikel` + `makloon.tolak_produk_tanpa_tahap`, berizin modul makloon (U04 saja).
G2E_KUNCI = 2
# Kas & Bank 1 (Tugas 3) — kontrol dua orang `kontrol.pindah_saldo_kas.min_orang` (izin `settings.manage`): U02 dan U04.
KB13_KUNCI_KONTROL = 1
# Kas & Bank 1 (Tugas 4) — kontrol dua orang `kontrol.pindah_dana.{min_orang,batas_nominal}` (izin `settings.manage`):
# U02 dan U04.
KB14_KUNCI_KONTROL = 2
# Kas & Bank 2 (C6) — kontrol dua orang `kontrol.kas_keluar_manual.{min_orang,batas_nominal}` (izin `settings.manage`):
# U02 dan U04.
KB22_KUNCI_KONTROL = 2
# Kas & Bank 3 (Tugas 1) — tiga kunci jarak opname kas `kas.opname_{kasir,kas_kecil,kas_besar}_hari` (izin
# `settings.manage`): U02 dan U04.
KB31_KUNCI = 3
# Kas & Bank 3 (Tugas 3) — kontrol dua orang `kontrol.selisih_kas.min_orang` (izin `settings.manage`) kini terpasang
# (`cash_count_service.setujui`, dulu bertanda tidak dipakai sejak Tugas 1 — U04 saja): U02 dan U04.
KB33_KUNCI_KONTROL = 1
# Kas & Bank 4 (Tugas 1) — dua kunci uang muka karyawan `kas.pd_terbuka_maks`, `kas.lpj_tenggat_hari` (izin
# `accounting.manage`) dan kontrol dua orang `kontrol.pindah_uang_muka_pemasok.min_orang` (izin `settings.manage`)
# terdaftar tetapi bertanda tidak dipakai sampai pembaca / titik pasangnya dibangun (Tugas 2 / Tugas 3): U04 saja.
KB41_KUNCI_BELUM = 2
# Kas & Bank 4 (Tugas 3) — kontrol dua orang `kontrol.pindah_uang_muka_pemasok.min_orang` (izin `settings.manage`) kini
# terpasang (`supplier_advance_cutover_service.setujui`, dulu bertanda tidak dipakai sejak Tugas 1 — U04 saja): U02
# dan U04.
KB43_KUNCI_KONTROL = 1
# G1-B (TAX-S) — jenis setor pajak `tax.setor_pajak_jenis` dan pagar kas manual `tax.setor_pajak_kata_kas_manual`
# (izin `accounting.manage`): U04 saja.
G1B_KUNCI = 2
# G1-A (uang cepat) — `finance.tunai_belum_disetor_dihitung` (10-CC-01, M3) dan `payment.alasan_min_huruf` (10-CC-03)
G1A_KUNCI = 2
# G2-F (stok WIP di mitra) — `makloon.peringatan_sebelum_tenggat_hari` (O10-1)
G2F_KUNCI = 1
# G2-C1 — `kontrol.satu_pemegang_boleh_sendiri` (O0-1) dan `kontrol.selisih_kas.batas_nominal` (M7 c, toleransi
# selisih opname), izin `settings.manage`: U02 dan U04.
G2C1_KUNCI_KONTROL = 2
# G2-A (M4, 10-DP-05) — `sales.ubah_pesanan_sesudah_instruksi_bayar`, izin `settings.manage`: U02 dan U04.
G2A_KUNCI = 1
# G2-B (KB-0, 11-D-26) — `insentif.jenis_uang_dibayar` (izin insentif, bukan settings.manage): U04 saja.
G2B_KUNCI = 1
# G2-D (4a, nilai yang dulu ditulis mati) — kunci baru per izin pengubah. `settings.manage` (U02 dan U04):
# `inventory.stock_analytics.age_buckets` (T6), `ar.followup_cooldown_days`, `ar.collection_horizon_days`,
# `sales.meja_ditolak_hari`, `desk.umur_jingga_hari`, `desk.umur_merah_hari` (T7), `bank.kwitansi_otomatis_selisih_rp`
# (T8), `kontrol.kas_keluar_manual.batas_harian` (T11). Izin lain (U04 saja):
# `ap.aging_buckets` (`accounting.manage`, T4), `notif.ar_overdue_critical_days` (`scheduler.configure`, T7), tiga
# `ar.meja_kredit_*_hari` (`credit_profile.approve`, T7), `makloon.batas_nilai_sisa_pct` (`makloon.configure`, T10).
G2D_KUNCI_SETTINGS = 8
G2D_KUNCI_LAIN = 6
# G3-E2 (AT-1) — lima kunci `aset.*` (kategori, bulan pertama, batas tanggal, penyusutan otomatis, tanggal), izin
# `accounting.manage`: U04 saja.
G3E2_KUNCI = 5
# G3-E1 (RB-1) — enam kunci baru: dua `kontrol.catat_mutasi.*` berizin settings.manage (U02 + U04), lalu tiga
# `bank.catat_mutasi_*` (akun keluar, akun masuk, lampiran) dan `kas.batas_biaya_tanpa_tagihan` (U04 saja).
G3E1_KUNCI_KONTROL = 2
G3E1_KUNCI = 6
# G4-E (N5-1) — tiga kunci `tugas.*` (tenggat bawaan, pemberitahuan lewat tenggat, berulang hanya hari kerja), izin
# `settings.manage`.
G4E_KUNCI = 3
# G4-B T2 (keputusan pemilik D3) — kontrol dua orang `kontrol.lapor_bayar.{min_orang,batas_nominal}` (izin
# `settings.manage`): U02 dan U04.
G4B_KUNCI_KONTROL = 2
# G5-D (MK-5) — kunci rumus hasil makloon berizin `makloon.configure` (U04 saja): `makloon.urutan_sumber_hasil` (T2),
# `makloon.konversi_berat_utama` (T3), `makloon.realisasi_jendela_bulan` (T4).
G5D_KUNCI = 3
# G4-C (VB-2) — `tagihan_biaya.aktif`, `tagihan_biaya.wajib_lampiran` (pengubah `settings.manage`).
G4C_KUNCI = 2
# G4-C (VB-2) — aksi kontrol `tagihan_biaya`: `kontrol.tagihan_biaya.min_orang` + `.batas_nominal`.
G4C_KUNCI_KONTROL = 2
# G5-C (KK-1/BK-1) — kunci kas kecil berizin `settings.manage` (U02 dan U04): T1 `kas.pengeluaran_lampiran`; T2
# `kontrol.pengeluaran_kas_kecil.{min_orang,batas_nominal}`; T3 `kontrol.reimbursement.{min_orang,batas_nominal}`,
# `kas.reimbursement_cara_bayar`, `kas.reimbursement_lampiran`; putaran susulan 2 (N5) `kas.kas_kecil_saldo_minus`.
G5C_KUNCI = 8
# G5-B (E7) — aksi kontrol `uang_muka_pemasok_langsung`: `kontrol.uang_muka_pemasok_langsung.min_orang` +
# `.batas_nominal` (T2), dan `finance.potong_uang_muka_pemasok` (T5); semua berizin `settings.manage`.
G5B_KUNCI_KONTROL = 2
G5B_KUNCI = 1
# G6-C (AT-2) — kunci aset berizin `accounting.manage` (U04 saja): `aset.sumber_hutang_tanpa_tagihan` (T6, O6-5),
# `aset.susutkan_bulan_pelepasan` (T11, 14-AT-16).
G6C_KUNCI = 2
# G6-A (VB-3, 09-NL-07) — pengingat akhir templat berulang `tagihan_biaya.pengingat_akhir_templat_hari` (settings.manage).
G6A_KUNCI = 1
# G6-D (kartu pihak Bagian 4, E8) — `gl.pihak_wajib_akun_kontrol` (T3) dan `gl.cek_buku_pembantu_toleransi` (T7),
# berizin `settings.manage`: U02 dan U04.
G6D_KUNCI = 2
# G6-B (MK-2) — `makloon.toleransi_selisih_faktur_pct`, `makloon.susut_di_atas_toleransi`,
# `makloon.posting_kiriman_sebagian` (O9-2, O9-5, O9-4); semua berizin `settings.manage`.
G6B_KUNCI = 3
# PLG-T4 — `pelanggan.hp_kembar`, `pelanggan.npwp_kembar` (pelanggan kembar lintas PT), berizin `settings.manage`.
PLG4_KUNCI = 2
# PLB-T5 — `pelanggan.hari_tanpa_belanja`, `pelanggan.tindakan_tanpa_belanja`, `pelanggan.hari_pengingat_sebelum` (toko tanpa
# belanja), berizin `settings.manage`.
PLB5_KUNCI = 3
# PLB-T9 — `pelanggan.wajib_foto_lokasi`, `pelanggan.verifikasi_sebelum_order` (verifikasi toko), berizin `settings.manage`;
# aksi kontrol dua orang `customer_verify` menambah `kontrol.customer_verify.min_orang` (tanpa nominal).
PLB9_KUNCI = 2
PLB9_KUNCI_KONTROL = 1
# GRG-T1 — `makloon.toleransi_kirim_pct` (toleransi kirim bahan makloon), berizin `makloon.configure` (bukan
# `settings.manage`): hanya U04 (jumlah registri).
GRG1_KUNCI = 1
# BSK-T1 — `inventory.bs_makloon_nilai_nol`, `inventory.bs_nilai_sisa_pct` (nilai barang BS), berizin
# `accounting.manage`: hanya U04 (tidak bisa diubah pemegang `settings.manage` saja); tab "settings-cfg-warehouse" kini
# juga terbuka bagi pemegang izin `accounting` (U14, `VIEW_RESOURCE_OVERRIDES`).
BSK1_KUNCI = 2
BSK8_KUNCI = 1   # BSK-T8 — `insentif.hitung_penjualan_bs` (izin `incentive.configure`)
# GRG-BSK-FIX (review akhir, I1) — `makloon.bs_lanjut_langkah` (roll BS ikut ke langkah makloon berikutnya), berizin
# `makloon.configure` (bukan `settings.manage`): hanya U04 (jumlah registri).
GRGBSK_FIX_KUNCI = 1
# BSK-T10 — aksi kontrol dua orang `hapus_bs` (penghapusan barang BS, bernominal) menambah
# `kontrol.hapus_bs.min_orang` dan `kontrol.hapus_bs.batas_nominal`, berizin `settings.manage`.
BSK10_KUNCI_KONTROL = 2
# RQC — `returns.alur_dua_tahap`, `returns.pemeriksaan_foto_min_per_roll`, `returns.ongkir_pelanggan_potong_retur`
# (retur QC dua tahap), berizin `sales_return.policy` — hanya U04 (bukan `settings.manage`, U02 tetap).
# G6-C — `returns.barang_kembali_terlambat_hari`, izin yang sama.
RQC_KUNCI = 4
# ADAPTASI P0 — `inventory.mode_adaptasi` & `inventory.tujuan_keluar_manual` (izin `inventory.configure`: U04 + U07) dan
# `kontrol.barang_keluar_manual.min_orang` (aksi kontrol tanpa nominal, `settings.manage`: U04). ADAPTASI P1b memasang
# titik aksi itu (posting BKL) → kuncinya aktif dan bisa diubah pemegang `settings.manage` (U02).
ADP_KUNCI = 2
ADP_KUNCI_KONTROL = 1
# G1-I — `sales.boleh_harga_nol` (X1-18), `inventory.reorder.titik_bawaan` & `jumlah_bawaan` (X1-12), berizin
# `settings.manage`: U02 + U04.
GB1I_KUNCI = 3
# G1-D — `allocation.city_fallback_order` (urutan kota pengambilan stok, dulu konstanta kode), berizin `settings.manage`;
# `allocation.mode` dan `allocation.priority_order` ditandai tidak dipakai (mesin alokasi tidak pernah membacanya).
GB1D_KUNCI = 1
GB1D_TIDAK_DIPAKAI = 2
# G6-A (gelombang besar) — lama bawaan delapan tahap pesanan khusus (`sales.special_order_lama_*`, izin `settings.manage`).
LAMA_TAHAP_KUNCI = 8
# G6-B (gelombang besar) — `amendment.perubahan_nilai_wajib_setuju` (keputusan pemilik 6), berizin `settings.manage`.
GB6B_KUNCI = 1
# G4-A — ongkos kirim ke pelanggan (`sales.ongkir_tagih_aktif`, `sales.ongkir_ppn_aktif`) dan yang dilihat sopir
# (`logistik.sopir_hanya_tugasnya`), berizin `settings.manage`.
GB4A_KUNCI = 3
# G8-A — e-katalog: masa berlaku, batas artikel, batas buka per menit (izin `settings.manage`).
G8A_KUNCI = 3
# G6-D (gelombang besar) — target, jarak, usulan kunjungan, dan prospek diam (izin `settings.manage`).
KUNJUNGAN_KUNCI = 6
#: G8-B — aturan tugas dari kejadian dokumen (`tugas.aturan_otomatis`).
GB8B_KUNCI = 1
#: G3-C — petugas mengambil SPK pemeriksaan sendiri dan daftar kode cacat (`qc.petugas_ambil_sendiri`, `qc.defect_codes`,
#: izin `settings.manage`).
GB3C_KUNCI = 2
#: G2-C — panjang sandi paling sedikit (`keamanan.panjang_sandi_min`).
GB2C_KUNCI = 1
#: G4-B — dua lama kirim barang retur (`returns.perkiraan_hari_ekspedisi`, `returns.perkiraan_hari_antar_gudang`).
GB4B_KUNCI = 2
#: P1-A — bulan ditutup berurutan (`periode.tutup_berurutan`).
GBP1A_KUNCI = 1
#: GQ-1 — QC pesanan (`qc.pesanan_sebelum_muat`, `qc.pesanan_contoh_gagal_semua`), berizin `settings.manage`.
GQ1_KUNCI = 2
# PP-14 (C08, C42): tiga aksi kontrol uang keluar (dua kunci per aksi), cara batas dihitung, pengubah PO, dan lama tanda rekening baru.
PP14_KUNCI = 9
PP15_KUNCI = 1   # PP-15: jarak hari untuk bertanya "mungkin sudah dicatat" (`tagihan_biaya.kembar_hari`), berizin `settings.manage`
PP13_KUNCI = 1   # PP-13: nota debit retur otomatis memotong saat membayar (`finance.potong_nota_debit_pemasok`), berizin `settings.manage`
PP12_KUNCI = 4   # PP-12: selisih tagihan barang terbesar, jarak tanggal ke belakang dan ke depan, dan selisih kecil faktur jasa
#: VP-1 — sakelar satu artikel beberapa pemasok (`katalog.pemasok_kedua`), berizin `settings.manage`.
VP1_KUNCI = 1
#: VP-2 — ditandai tidak dipakai sampai VP-3 sampai VP-5 terpasang.
VP1_TIDAK_DIPAKAI = 1
# T-08/U13 — antrean Meja Peran yang menahan barang dan yang menahan uang (`desk.antrean_menahan_*`).
MEJA_PERAN_KUNCI = 2
# TAMPILAN-2 (U04, 28 Des) — `ui.menu_produksi_sendiri` (izin `settings.manage`): menu produksi sendiri tampil atau tidak.
TPL2_KUNCI = 1
#: PP-08 dan PP-10 — `pricelist.ingat_harga_pt_hari`, `pricelist.batas_ubahan_wajar_pct`, dan `sales.special_order_uang_muka_persen`, berizin `settings.manage`.
PP08_KUNCI = 3
# PP-28 (C32) — `sales.tahan_tunggu_putusan_hari`: berapa lama barang ditahan selama menunggu keputusan manajer.
PP28_KUNCI = 1
# PP-28 (PG-1090) — `ar.giro_belum_cair_tetap_telat`, berizin `credit_profile.approve` seperti kunci kredit lain.
PP28_KUNCI_KREDIT = 1
# C4 — `logistik.ingatkan_resi_hari`, `logistik.ingatkan_sampai_hari`, dan `logistik.ingatkan_biaya_hari`, berizin `settings.manage`.
C4_KUNCI = 3
PIUTANG_TUNAI_KUNCI = 1   # jeda sebelum pesanan tunai diingatkan atau dijadikan tugas tagih
#: G2-D — `allocation.allow_intercompany` dan `allocation.allow_partial` tidak pernah dibaca mesin: ditandai tidak dipakai.
GB2D_TIDAK_DIPAKAI = 2


def _put(key, value, scope_type="entity", scope_id="ent_ksc"):
    return {"items": [{"key": key, "value": value, "scope_type": scope_type, "scope_id": scope_id,
                       "reason": "uji KF-T1"}]}


def _detail(r) -> str:
    d = r.json().get("detail")
    return d if isinstance(d, str) else str(d)


async def _orang(akun, sesi, peran):
    u = await akun(peran)
    return u, await sesi(u)


async def test_U01_pemegang_kelola_pengaturan_menyimpan_lapisan_pt(klien, akun, sesi, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"settings": ["view", "manage"]}, label="Kelola Pengaturan")
    _, h = await _orang(akun, sesi, rid)
    r = await klien.put("/api/config/values", headers=h, json=_put("sales.allow_partial_shipment", False))
    assert r.status_code == 200, r.text
    assert await resolver.value_of("sales.allow_partial_shipment", {"entity_id": "ent_ksc"}) is False


async def test_U02_bisa_ubah_232_kunci(klien, akun, sesi, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"settings": ["view", "manage"]}, label="Kelola Pengaturan 2")
    _, h = await _orang(akun, sesi, rid)
    r = await klien.get("/api/config/effective", headers=h)
    assert r.status_code == 200, r.text
    # PR-T2 — 232 kunci aktif berizin `settings.manage` saat KF-T1; tiga kunci `ai.*_roles` kini tidak dipakai
    # (diatur di Peran & Hak Akses) → 232 − 3 = 229. KF-T6 menambah kunci `kontrol.*` (KFT6_KUNCI) dan mematikan
    # sakelar lama (KFT6_TIDAK_DIPAKAI). PR-T4 mematikan empat kunci halaman awal (PRT4_TIDAK_DIPAKAI); KF-T2 empat kunci
    # lain (KFT2_TIDAK_DIPAKAI); KP-T4 10 kunci persetujuan berizin settings.manage (KPT4_TIDAK_DIPAKAI); KF-T3 satu kunci
    # e-Faktur (KFT3_TIDAK_DIPAKAI). Tidak tumpang tindih: kunci contra_bon milik KF-T2 (`qty_tolerance_percent`) bukan
    # salah satu dari tiga kunci persetujuan KP-T4. KA-1 — + enam kunci pengali komisi (KA1_KUNCI).
    assert sum(1 for it in r.json()["items"] if it["can_edit"]) == \
        229 + KFT6_KUNCI - KFT6_TIDAK_DIPAKAI - PRT4_TIDAK_DIPAKAI - KFT2_TIDAK_DIPAKAI - KPT4_TIDAK_DIPAKAI \
        - KFT3_TIDAK_DIPAKAI + KFT7_KUNCI + PK38_KUNCI + PMT1_KUNCI + CRT1_KUNCI_KONTROL + AGT1_KUNCI \
        + PK24_KUNCI_KONTROL + AGT5_KUNCI_KONTROL + KMT3_KUNCI_KONTROL - KMT4_TIDAK_DIPAKAI + R0_FIX7_KUNCI + MPT5_KUNCI \
        + KA1_KUNCI + BTP_KUNCI + LBT1_KUNCI + LB_R18_KUNCI + F1_KUNCI + KB13_KUNCI_KONTROL + KB14_KUNCI_KONTROL \
        + KB22_KUNCI_KONTROL + KB31_KUNCI + KB33_KUNCI_KONTROL + KB43_KUNCI_KONTROL + G2C1_KUNCI_KONTROL + G2A_KUNCI \
        + G2D_KUNCI_SETTINGS + G3E1_KUNCI_KONTROL + G4E_KUNCI + G4B_KUNCI_KONTROL + G4C_KUNCI + G4C_KUNCI_KONTROL + G5C_KUNCI \
        + G5B_KUNCI_KONTROL + G5B_KUNCI + G6A_KUNCI + G6D_KUNCI + G6B_KUNCI + PLG4_KUNCI + PLB5_KUNCI + PLB9_KUNCI + PLB9_KUNCI_KONTROL \
        + BSK10_KUNCI_KONTROL + ADP_KUNCI_KONTROL + G8A_KUNCI + KUNJUNGAN_KUNCI + GB1I_KUNCI \
        + GB1D_KUNCI - GB1D_TIDAK_DIPAKAI + LAMA_TAHAP_KUNCI + GB6B_KUNCI + GB8B_KUNCI + GB4A_KUNCI + GB3C_KUNCI \
        + GB2C_KUNCI - GB2D_TIDAK_DIPAKAI + GQ1_KUNCI + PP12_KUNCI + PP13_KUNCI + PP14_KUNCI + PP15_KUNCI + VP1_KUNCI - VP1_TIDAK_DIPAKAI + MEJA_PERAN_KUNCI + TPL2_KUNCI + PP08_KUNCI + PP28_KUNCI + C4_KUNCI + PIUTANG_TUNAI_KUNCI


async def test_U03_lapisan_grup_tetap_untuk_lintas_pt(klien, akun, sesi, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"settings": ["view", "manage"]}, label="Kelola Pengaturan 3")
    _, h = await _orang(akun, sesi, rid)
    r = await klien.put("/api/config/values", headers=h, json=_put("sales.allow_partial_shipment", False, "global", ""))
    assert r.status_code == 403, r.text
    # KF-T4 — glosarium: "badan usaha" → "PT" (pesan: "Aturan grup '…' hanya dapat diubah peran lintas PT.").
    assert "hanya dapat diubah peran lintas PT" in _detail(r)


async def test_U04_lihat_saja_tidak_bisa_ubah(klien, akun, sesi, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"settings": ["view"]}, label="Lihat Pengaturan")
    _, h = await _orang(akun, sesi, rid)
    r = await klien.put("/api/config/values", headers=h, json=_put("sales.allow_partial_shipment", True))
    assert r.status_code == 403, r.text
    assert "'Pusat Pengaturan'" in _detail(r)   # PR-T5 — modul pemilik `settings` (dulu modul gabungan)
    assert "settings.manage" not in _detail(r)
    r = await klien.get("/api/config/registry", headers=h)
    assert r.status_code == 200, r.text
    # PK-46 menambah lima kunci PPh 21 bertanggal; KF-T6 kunci kontrol.*; KF-T2 kunci retur & jadwal bayar antar-PT;
    # KP-T7 kunci pengingat & penjadwal; PK-36 kunci akun kontrol; KF-T7 nilai yang dulu ditulis mati; PK-37 kunci
    # periode tertutup mengunci dokumen; PK-38 kontrol dua orang bayar hutang; KP-T8 hidup/mati & model pengenal gambar;
    # PK-30 selisih panjang roll antar-PT; PM-T1 kontrol dua orang ubah rekening; AG-T1 masa berlaku kartu asisten;
    # TX-T1 tujuh kunci pajak (faktor, pembulatan, kode transaksi); PK-39 mode pemeriksaan anggaran; PK-26 porsi biaya
    # masuk roll yang sudah terjual; AG-T2 penyamaran nama pihak ke penyedia model; PK-24 kontrol dua orang
    # cairkan uang muka dan LPJ wajib berlampiran; PK-29 true-up persediaan hanya untuk saldo awal; PK-22
    # tanggal jurnal periodik; AG-T3 sakelar kartu uang masuk & batas kartu per hari; KM-T1 empat definisi angka insentif;
    # PM-T3 tiga kunci kwitansi/rekening; PY-T2 gaji/PT berubah di tengah bulan; TX-T2 pemicu faktur pajak;
    # AG-T5 sakelar kartu uang keluar & kontrol dua orang kartu asisten; PM-T4 tiga kunci titipan tunai sales; PY-T3 sepuluh aturan hitung gaji;
    # PY-T5 kapan slip terlihat karyawan.
    # KM-T3 kontrol dua orang lembar insentif. R0 — FIX-7 lima kunci masa simpan log teknis. KA-1 enam kunci pengali
    # komisi.
    assert r.json()["total"] == 310 + 5 + KFT6_KUNCI + KFT2_KUNCI + KPT7_KUNCI + PK36_KUNCI + KFT7_KUNCI + PK37_KUNCI \
        + PK38_KUNCI + KPT8_KUNCI + PK30_KUNCI + PMT1_KUNCI + CRT1_KUNCI + AGT1_KUNCI + PMT2_KUNCI + TXT1_KUNCI \
        + PK39_KUNCI + PK26_KUNCI + AGT2_KUNCI + PK24_KUNCI + PK29_KUNCI + PK22_KUNCI + AGT3_KUNCI + KMT1_KUNCI + PMT3_KUNCI \
        + PYT2_KUNCI + TXT2_KUNCI + AGT5_KUNCI + PMT4_KUNCI + PYT3_KUNCI + CRT3_KUNCI + PYT5_KUNCI + KMT3_KUNCI_KONTROL \
        + R0_FIX7_KUNCI + MPT1_KUNCI + MPT5_KUNCI + MPT5B_KUNCI + MPT4B_KUNCI + KA1_KUNCI + BTP_KUNCI + LBT1_KUNCI \
        + LB_R18_KUNCI + F1_KUNCI + KB13_KUNCI_KONTROL + KB14_KUNCI_KONTROL + KB22_KUNCI_KONTROL + KB31_KUNCI \
        + KB33_KUNCI_KONTROL + KB41_KUNCI_BELUM + KB43_KUNCI_KONTROL + G1B_KUNCI + G1A_KUNCI + G2E_KUNCI + G2F_KUNCI \
        + G2C1_KUNCI_KONTROL + G2A_KUNCI + G2B_KUNCI + G2D_KUNCI_SETTINGS + G2D_KUNCI_LAIN \
        + G3E2_KUNCI + G3E1_KUNCI + G4E_KUNCI + G4B_KUNCI_KONTROL + G5D_KUNCI + G4C_KUNCI + G4C_KUNCI_KONTROL + G5C_KUNCI \
        + G5B_KUNCI_KONTROL + G5B_KUNCI + G6C_KUNCI + G6A_KUNCI + G6D_KUNCI + G6B_KUNCI + PLG4_KUNCI + PLB5_KUNCI + PLB9_KUNCI + PLB9_KUNCI_KONTROL \
        + GRG1_KUNCI \
        + BSK1_KUNCI + BSK8_KUNCI + BSK10_KUNCI_KONTROL \
        + GRGBSK_FIX_KUNCI \
        + RQC_KUNCI \
        + ADP_KUNCI + ADP_KUNCI_KONTROL + G8A_KUNCI + KUNJUNGAN_KUNCI + GB1I_KUNCI \
        + GB1D_KUNCI + LAMA_TAHAP_KUNCI + GB6B_KUNCI + G9A_KUNCI + GB8B_KUNCI + GB4A_KUNCI + GB3C_KUNCI + GB2C_KUNCI + GB4B_KUNCI \
        + GBP1A_KUNCI + GQ1_KUNCI + PP12_KUNCI + PP13_KUNCI + PP14_KUNCI + PP15_KUNCI + VP1_KUNCI + MEJA_PERAN_KUNCI + TPL2_KUNCI + PP08_KUNCI + PP28_KUNCI + C4_KUNCI + PIUTANG_TUNAI_KUNCI + PP28_KUNCI_KREDIT


async def test_U05_manajer_kosong_tidak_lagi_lewat_nama_peran(klien, akun, sesi, peran_manajer_kosong):
    sebelum = await resolver.value_of("lot.require_dye_lot", {"entity_id": "ent_ksc"})
    _, h = await _orang(akun, sesi, await peran_manajer_kosong())
    r = await klien.put("/api/config/values", headers=h, json=_put("lot.require_dye_lot", not sebelum))
    assert r.status_code == 403, r.text
    r = await klien.get("/api/config/registry", headers=h)
    assert r.status_code == 403, r.text
    assert await resolver.value_of("lot.require_dye_lot", {"entity_id": "ent_ksc"}) == sebelum


async def test_U06_manajer_bawaan_tetap_berwenang(klien, sesi):
    h = await sesi("manager@kainnusantara.id")
    r = await klien.put("/api/config/values", headers=h, json=_put("lot.require_dye_lot", False, "global", ""))
    assert r.status_code == 200, r.text
    n = await resolver.value_of("rnd.max_rounds", {})
    r = await klien.put("/api/config/values", headers=h, json=_put("rnd.max_rounds", int(n) + 1, "global", ""))
    assert r.status_code == 200, r.text


async def test_U07_izin_konfigurasi_stok_hanya_kunci_lot(klien, akun, sesi, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"inventory": ["view", "configure"]}, label="Atur Stok")
    _, h = await _orang(akun, sesi, rid)
    r = await klien.put("/api/config/values", headers=h, json=_put("lot.require_dye_lot", True))
    assert r.status_code == 200, r.text
    r = await klien.put("/api/config/values", headers=h, json=_put("makloon.auto_claim", False))
    assert r.status_code == 403, r.text
    r = await klien.get("/api/config/registry", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["total"] == 8 + ADP_KUNCI   # ADAPTASI P0 — + mode adaptasi & tujuan barang keluar manual
    assert all(e["key"].startswith("lot.") or e["key"] in ("inventory.mode_adaptasi", "inventory.tujuan_keluar_manual")
               for e in r.json()["entries"])
    r = await klien.get("/api/config/effective", headers=h, params={"group": "pajak"})
    assert r.status_code == 403, r.text
    # KF-T4 — id kelompok lama `pajak` kini alias kelompok "Pajak, pembukuan & antar-PT" (`GROUP_ALIASES`).
    assert _detail(r).startswith("Anda belum punya akses untuk melihat pengaturan “Pajak, pembukuan & antar-PT”")


async def test_U08_migrasi_peran_beracuan_manajer_sekali_jalan(klien, kepala_admin, db):
    rid = "cr_manajer_lama_kft1"
    await db.custom_roles.insert_one({"id": rid, "label": "Manajer Lama KF", "description": "uji", "base_role": "manager",
                                      "levels": {}, "created_at": "2026-01-01", "updated_at": "2026-01-01"})
    await db.permission_settings.update_one({"id": "default"}, {"$set": {f"matrix.{rid}": {}}})
    await db.system_settings.update_one({"scope": "__migrations__"}, {"$unset": {"kft1_izin_pengaturan": ""}})
    migrasi = getattr(bootstrap, "migrate_kft1_settings_permissions")
    await migrasi()
    m1 = (await db.permission_settings.find_one({"id": "default"}))["matrix"][rid]
    for res, act in (("rnd", "manage"), ("inventory", "configure"), ("goods_receipt", "configure"),
                     ("makloon", "configure")):
        assert act in (m1.get(res) or []), (res, m1)
    assert "view" not in (m1.get("inventory") or [])
    doc1 = await db.permission_settings.find_one({"id": "default"}, {"_id": 0})
    await migrasi()
    assert await db.permission_settings.find_one({"id": "default"}, {"_id": 0}) == doc1
    perms = {k: list(v) for k, v in m1.items() if k != "inventory"}
    r = await klien.patch(f"/api/access/roles/{rid}", headers=kepala_admin, json={"permissions": perms})
    assert r.status_code == 200, r.text
    await migrasi()
    m3 = (await db.permission_settings.find_one({"id": "default"}))["matrix"][rid]
    assert "configure" not in (m3.get("inventory") or [])


async def test_U09_sopir_tidak_membaca_pusat_pengaturan(klien, akun, sesi, peran_sopir):
    _, h = await _orang(akun, sesi, peran_sopir)
    for path, params in (("/api/config/registry", {}), ("/api/config/effective", {}),
                         ("/api/config/explain", {"key": "tax.ppn_rate"}), ("/api/config/history", {}),
                         ("/api/config/simulators", {}), ("/api/config/health", {})):
        r = await klien.get(path, headers=h, params=params)
        assert r.status_code == 403, (path, r.text)
        if path != "/api/config/health":
            assert _detail(r).startswith("Anda belum punya akses untuk melihat pengaturan"), (path, r.text)


async def test_U10_md_tetap_32_kunci_rnd(klien, akun, sesi):
    _, h = await _orang(akun, sesi, "md")
    r = await klien.get("/api/config/registry", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["total"] == 32 + MPT1_KUNCI   # MP-T1 — rnd.release_requires_route
    n = await resolver.value_of("rnd.max_rounds", {"entity_id": "ent_ksc"})
    r = await klien.put("/api/config/values", headers=h, json=_put("rnd.max_rounds", int(n) + 1))
    assert r.status_code == 200, r.text
    r = await klien.get("/api/config/explain", headers=h, params={"key": "bank.auto_match_min_score"})
    assert r.status_code == 403, r.text


async def test_U11_pengaturan_efektif_disaring_untuk_pembaca_biasa(klien, kepala_admin, akun, sesi, peran_sopir):
    r = await klien.put("/api/config/values", headers=kepala_admin,
                        json=_put("bank.auto_match_min_score", 85, "global", ""))
    assert r.status_code == 200, r.text
    _, h = await _orang(akun, sesi, peran_sopir)
    s = (await klien.get("/api/settings/effective", headers=h)).json()
    assert "show_coming_soon" in s.get("ui", {})
    assert "ppn_rate" in s.get("tax", {}) and "is_pkp" in s.get("tax", {})
    assert "default_payment_term_code" in s.get("finance", {})
    for atas in ("bank", "commission", "approval", "ar", "role_home"):
        assert atas not in s, atas
    a = (await klien.get("/api/settings/effective", headers=kepala_admin)).json()
    assert a["bank"]["auto_match_min_score"] == 85
    assert "commission" in a


async def test_U12_baca_pengaturan_mentah_butuh_izin_lihat(klien, akun, sesi, peran_sopir):
    _, h = await _orang(akun, sesi, peran_sopir)
    r = await klien.get("/api/settings", headers=h)
    assert r.status_code == 403, r.text
    assert _detail(r) == B1
    r = await klien.get("/api/settings", headers=await sesi("manager@kainnusantara.id"))
    assert r.status_code == 200, r.text


async def test_U13_registry_tanpa_nama_peran():
    for e in registry.all_entries():
        assert "roles" not in e and "owner_role" not in e, e["key"]
    for k in KUNCI_TERBUKA:
        assert registry.get(k)["sensitif_baca"] is False, k
    with pytest.raises(TypeError):
        registry.E("x.y", group="tampilan", label="a", help="b", impact="c", roles=("manager",))


def _kelompok_layar() -> dict:
    js = (Path(__file__).resolve().parents[2] / "frontend/src/features/settings/config/configGroupViews.js").read_text()
    out = {}
    for view, groups in re.findall(r'"(settings-cfg-[a-z]+)":\s*\{[^}]*?groups:\s*\[([^\]]*)\]', js, re.S):
        out[view] = re.findall(r'"([a-z-]+)"', groups)
    return out


def test_U14_tab_pengaturan_mengikuti_izin_kuncinya():
    hitung = {"settings-config": {"settings"}}
    for view, groups in _kelompok_layar().items():
        res = {"settings"}
        for g in groups:
            res |= {e["permission"][0] for e in registry.by_group(g) if not e["key"].startswith("commission.")}
        hitung[view] = res
    # KF-T4 — delapan layar kelompok (+ Semua pengaturan). G7-L6 — `settings-cfg-documents` kembali jadi layar sendiri
    # (kelompok "Pengingat & dokumen"), jadi sembilan; `settings-cfg-notify` tetap alias.
    assert len(hitung) == 10
    for view, res in hitung.items():
        assert set(VIEW_RESOURCE_OVERRIDES.get(view, [])) == res, view
