"""Daftar AKSI kontrol "harus dua orang" (KF-T6) — data murni, tanpa impor modul aplikasi.

Dipisah dari `config_catalog_kontrol.py` (G2-C1) supaya dibaca juga oleh `permissions_config` (izin
`putus_sendiri.<aksi>`, satu aksi per aksi kontrol) dan `access_modules` (label izinnya) tanpa memuat registry Pusat
Pengaturan — registry itu sendiri mengimpor kedua berkas tadi, dan memuatnya lebih awal menggeser urutan pendaftaran
kunci. `config_catalog_kontrol` melengkapi tiap aksi dengan titik pasang (`titik`), izin memutus (`izin`), dan
sub-judul, lalu mendaftarkan kuncinya. Aksi baru ditambahkan di SINI (satu baris), lalu titik & izinnya di katalog.
"""
from typing import Any, Dict, List, Tuple

#: Kelompok layar (urutan tampil di tab Kontrol dua orang).
BAGIAN: Tuple[str, ...] = ("Pembelian & hutang", "Penjualan & piutang", "Gudang & produksi", "SDM", "Buku besar")


def _a(aksi: str, label: str, kelompok: str, awal: str, punya_nominal: bool, bagian: str,
       titik: Tuple[str, ...] = ()) -> Dict[str, Any]:
    return {"aksi": aksi, "label": label, "kelompok": kelompok, "awal": awal,
            "punya_nominal": punya_nominal, "bagian": bagian, "titik": titik}


_PB, _PJ, _GD, _SDM, _BB = BAGIAN

#: 35 aksi (tabel A–C spesifikasi). `kelompok`: A = dulu diatur sakelar, B = dulu ditulis mati melarang,
#: C = dulu tanpa pemeriksaan. `titik` (diisi serah-terima (b), `_TITIK` di bawah) = fungsi yang memanggil
#: `tolak_bila_pelaku_sama("<aksi>", …)` — jadi `consumers` registry dan dikenali `config_health`.
KONTROL_AKSI: List[Dict[str, Any]] = [
    # A — dulu sakelar `approval.matrix_sod` / `amendment.dual_control`
    _a("acc_desain", "ACC desain", "A", "2", False, _GD),
    _a("acc_sample", "Keputusan sample", "A", "2", False, _GD),
    _a("po_custom", "Pesanan khusus (PO custom)", "A", "2", True, _PJ),
    _a("permintaan_pembelian", "Permintaan pembelian (PR) dan order makloon", "A", "2", True, _PB),
    _a("harga_khusus", "Harga khusus", "A", "2", False, _PJ),
    _a("amandemen", "Koreksi / amandemen dokumen", "A", "2", True, _BB),
    # B — dulu ditulis mati melarang
    _a("setujui_po", "Persetujuan PO", "B", "2", True, _PB),
    _a("po_tingkat_berikut", "PO berjenjang: tingkat berikutnya", "B", "2", False, _PB),
    _a("tagihan_pemasok", "Tagihan pemasok", "B", "2", True, _PB),
    _a("biaya_masuk", "Voucher biaya masuk", "B", "2", True, _PB),
    _a("kontrabon", "Kontrabon", "B", "2", True, _PB),
    _a("tagihan_kampanye", "Tagihan kampanye", "B", "2", True, _PB),
    _a("retur_antar_pt", "Retur antar-PT", "B", "2", True, _PJ),
    _a("buka_periode", "Buka periode buku", "B", "1", False, _BB),
    _a("susut_makloon", "Susut bahan di mitra makloon", "B", "2", True, _GD),
    _a("pengecualian_retur", "Pengecualian retur", "B", "2", False, _PJ),
    _a("klaim_desain", "Klaim kepemilikan desain", "B", "2", False, _PJ),
    _a("registrasi_stok_awal", "Stok awal: penyetuju nilai ≠ penyetuju hitungan", "B", "2", False, _GD),
    # C — dulu tanpa pemeriksaan (bawaan satu orang)
    _a("transfer_gudang", "Transfer gudang / antar-PT", "C", "1", False, _GD),
    _a("stok_opname", "Stok opname", "C", "1", False, _GD),
    _a("retur_penjualan", "Retur penjualan", "C", "1", True, _PJ),
    _a("retur_pembelian", "Retur pembelian", "C", "1", True, _PB),
    _a("cuti", "Cuti", "C", "1", False, _SDM),
    _a("lembur", "Lembur", "C", "1", False, _SDM),
    _a("proses_gaji", "Pengesahan gaji", "C", "1", True, _SDM),
    _a("uang_muka", "Uang muka / kasbon", "C", "1", True, _SDM),
    _a("lpj_uang_muka", "Pertanggungjawaban uang muka", "C", "1", True, _SDM),
    # PK-38 — nama diperluas: aksi ini kini juga mencakup kasus keuangan yang menutup piutang tanpa uang masuk.
    _a("pengurang_piutang", "Pengurang piutang tanpa uang masuk", "C", "1", True, _PJ),
    # CR-T3 — izin kredit (lewat plafon, telat, termin): label "Izin kredit" (spesifikasi menamainya aksi `izin_kredit`;
    # id aksi KF-T6 dipertahankan supaya nilai `kontrol.lewat_batas_kredit.*` yang sudah tersimpan tetap berlaku).
    _a("lewat_batas_kredit", "Izin kredit", "C", "1", True, _PJ),
    _a("klaim_makloon", "Klaim selisih makloon", "C", "1", True, _GD),
    _a("permintaan_internal", "Permintaan internal antar-PT", "C", "1", False, _GD),
    _a("permintaan_desain", "Permintaan desain", "C", "1", False, _GD),
    _a("nilai_pesanan", "Persetujuan nilai pesanan", "C", "1", True, _PJ),
    _a("buka_kembali_tutup_buku", "Buka kembali tutup buku", "C", "1", False, _BB),
    _a("jurnal_manual", "Jurnal manual", "C", "1", True, _BB),
    # PK-38 (IA-12, K-17) — bayar kontrabon: pembanding = PENYETUJU kontrabon; bawaan satu orang.
    _a("bayar_hutang", "Bayar hutang", "C", "1", True, _PB),
    # PM-T1 — membuat rekening dan mengubah field peka rekening (nomor, bank, atas nama, peruntukan, cara bayar,
    # bawaan penerimaan, tampil di dokumen, aktif); tanpa nominal, bawaan satu orang.
    _a("ubah_rekening", "Ubah rekening kas/bank", "C", "1", False, _BB),
    # CR-T1 (K-28) — memutus pengajuan perubahan profil kredit pelanggan (plafon, termin, hari blokir, blokir manual);
    # bernominal = plafon BARU (0 bila plafon tidak diubah), bawaan satu orang.
    _a("ubah_profil_kredit", "Ubah profil kredit pelanggan", "C", "1", True, _PJ),
    # PK-24 (K-17) — mencairkan uang muka yang sudah disetujui; pembanding = PEMOHON PD (penerima dana); bernominal =
    # nilai PD, bawaan satu orang.
    _a("cairkan_uang_muka", "Cairkan uang muka", "C", "1", True, _SDM),
    # AG-T5 (K-44) — kartu tindakan asisten golongan C (bayar tagihan pemasok, bayar kontrabon, kas manual, jurnal manual,
    # balik jurnal): pembanding = pembuat kartu yang menyetujuinya (`first_by`); bernominal = nominal kartu (total
    # debit untuk jurnal), bawaan satu orang.
    _a("asisten_uang_keluar", "Tindakan uang keluar dan jurnal lewat asisten", "C", "1", True, _BB),
    # KM-T3 (K-25) — mengesahkan lembar insentif; pembanding = PENGAJU lembar (`submitted_by`); bernominal = total lembar
    # (yang terbesar antara sebelum dan sesudah koreksi pemutus), bawaan satu orang.
    _a("lembar_insentif", "Pengesahan lembar insentif", "C", "1", True, _SDM),
    # Kas & Bank 1 (Tugas 3, spesifikasi §5.3) — menyetujui pindah saldo kas lama ke akun per rekening satu PT (sekali
    # per PT, menyalakan akun per rekening); pembanding = PENYIAP usulan; tanpa nominal. Kelompok B, bawaan DUA orang:
    # aksi baru yang rancangannya sudah mewajibkan orang kedua ("Finance menyetujui (orang kedua)").
    _a("pindah_saldo_kas", "Pindah saldo kas ke akun per rekening", "B", "2", False, _BB),
    # Kas & Bank 1 (Tugas 4, spesifikasi §5.2 / §7 butir 5) — menyetujui Pindah Dana antar rekening satu PT; pembanding =
    # PEMBUAT dokumen; bernominal = nominal yang dipindah (tanpa biaya transfer). Kelompok C, bawaan SATU orang
    # (perpindahan internal); dinaikkan per PT lewat jumlah orang atau batas nominal.
    _a("pindah_dana", "Pindah dana antar rekening", "C", "1", True, _BB),
    # Kas & Bank 2 (C6, spesifikasi §5.2 / §7 butir 3–4) — kas KELUAR manual di atas batas PT menjadi pengajuan yang
    # baru terbit sesudah disetujui orang kedua; pembanding = PENGAJU; bernominal = nominal kas. Kelompok C, bawaan SATU
    # orang dengan batas Rp 1.000.000 ("di atas" = lebih dari, `_BATAS_KHUSUS`); "2" = semua kas keluar manual.
    _a("kas_keluar_manual", "Kas keluar manual", "C", "1", True, _BB),
    # Kas & Bank 3 (C3, spesifikasi §5.3 / §7 butir 5) — menyetujui selisih opname kas (dibukukan ke selisih kas atau
    # piutang karyawan); pembanding = PENGHITUNG opname. Kelompok B. G2-C1 (keputusan pemilik M7 c, 29 Nov: "selisih
    # sampai toleransi (mis. Rp5.000; angkanya per PT) dibukukan sendiri; di atas itu tetap orang kedua") — bernominal =
    # |selisih yang dipotret|, bawaan SATU orang dengan toleransi Rp 5.000 (`_BATAS_KHUSUS`); di atas toleransi orang
    # kedua, juga Admin (`ADMIN_TETAP_DUA_ORANG_AWAL`). Dulu bawaan "2" tanpa nominal (setiap selisih ≠ 0).
    _a("selisih_kas", "Selisih opname kas", "B", "1", True, _BB),
    # Kas & Bank 4 (C8, spesifikasi §5.4 / §7 butir 7) — menyetujui pindah saldo uang muka pemasok satu PT ke akunnya
    # sendiri (sekali per PT, menyalakan akun uang muka pemasok); pembanding = PENYIAP usulan; tanpa nominal. Kelompok B,
    # bawaan DUA orang (juga Admin — `ADMIN_TETAP_DUA_ORANG_AWAL`), pola `pindah_saldo_kas`.
    _a("pindah_uang_muka_pemasok", "Pindah saldo uang muka pemasok ke akun sendiri", "B", "2", False, _BB),
    # G3-E1 (RB-1, keputusan pemilik O5-1, 29 Nov: "sama dengan kas keluar (Rp1.000.000 per PT, bisa diubah) + aturan
    # O0-1") — membebankan mutasi bank KELUAR langsung dari Rekonsiliasi (biaya bank, biaya berakun pilihan, prive).
    # Uang sudah keluar dari bank; yang disetujui pembebanannya. Pembanding = PENGAJU; bernominal = nominal mutasi.
    # Kelompok C, bawaan SATU orang dengan batas Rp 1.000.000 (`_BATAS_KHUSUS`), pola `kas_keluar_manual`.
    _a("catat_mutasi", "Catat beban dari mutasi bank", "C", "1", True, _BB),
    # G4-B T2 (keputusan pemilik D3, 29 Nov: "Larang satu orang melapor bayar sekaligus menerima laporannya sendiri? Ya",
    # dibaca bersama M7 a "longgar … D3" dan O0-1) — menerima laporan bayar pelanggan; pembanding = PELAPOR
    # (`payment_reports.created_by`); bernominal = nominal laporan. Kelompok B, bawaan DUA orang (keputusan pemilik; pola
    # `pindah_saldo_kas`). TIDAK di daftar selalu-dua-orang (M7 a): pemegang izin putus sendiri (bawaan Admin) dan
    # satu-satunya pemegang `payment_report.decide` di PT boleh menerima laporannya sendiri, tercatat.
    _a("lapor_bayar", "Terima lapor bayar", "B", "2", True, _PJ),
    # G4-C (VB-2, keputusan pemilik F6 + M7 a "longgar") — menyetujui tagihan biaya (pemasok non-produk, tanpa PO);
    # pembanding = pembuat, setiap pengubah draf, dan pengaju; bernominal = total tagihan. Kelompok C, bawaan SATU orang
    # dengan batas Rp 1.000.000 (`_BATAS_KHUSUS`, "di atas" = lebih dari). TIDAK masuk "Aksi yang selalu dua orang"
    # (M7 a): pemegang izin putus sendiri / satu-satunya pemegang izin memutus di PT (O0-1) boleh memutus sendiri.
    _a("tagihan_biaya", "Tagihan biaya", "C", "1", True, _PB),
    # G5-C (KK-1, keputusan pemilik O7-2: "angka sendiri per lokasi, bawaan Rp1.000.000" + O0-1) — pengeluaran kas kecil
    # di atas batas lokasi rekening kas kecilnya menjadi pengajuan yang baru terbit (kas + jurnal) sesudah disetujui
    # orang kedua; pembanding = PENGAJU; bernominal = nominal pengeluaran. Kelompok C, bawaan SATU orang; batasnya
    # berlapis grup → PT → LOKASI (`_BATAS_KHUSUS`, pola `kas_keluar_manual`). Longgar (M7 a): di luar daftar
    # selalu-dua-orang.
    _a("pengeluaran_kas_kecil", "Pengeluaran kas kecil", "C", "1", True, _BB),
    # G5-C (KK-1, O7-5) — menyetujui klaim reimbursement karyawan (jurnal beban / hutang reimburse); pembanding = PENGAJU
    # dan orang yang diganti uangnya; bernominal = total klaim. Kelompok C, bawaan SATU orang tanpa batas (0 = tidak
    # dipakai) — aturan baru tanpa perilaku hari ini (`00` §4.1). Longgar (M7 a).
    _a("reimbursement", "Klaim reimbursement karyawan", "C", "1", True, _SDM),
    # G5-B (E7 "dengan persetujuan" + M7 a "longgar … E7" + O0-1) — menyetujui Uang Muka Pemasok tanpa PO/tagihan (juga
    # jaminan vendor biaya & uang muka mitra makloon); pembanding = pembuat, setiap pengubah draf, dan pengaju; bernominal
    # = nominal uang muka. Kelompok B, bawaan DUA orang (rancangan E7: pengaju ≠ penyetuju; pola `lapor_bayar`). TIDAK
    # di daftar selalu-dua-orang (M7 a): pemegang izin putus sendiri / satu-satunya pemegang izin memutus di PT boleh
    # memutus sendiri, tercatat.
    _a("uang_muka_pemasok_langsung", "Uang muka pemasok tanpa PO", "B", "2", True, _PB),
    # PLB-T9 (spec §6.7) — memutus verifikasi toko (foto depan toko + lokasi); pembanding = PENGAMBIL foto
    # (`verification.captured_by_id`); tanpa nominal. Kelompok B, bawaan DUA orang (keputusan perancang 8: yang memutus
    # orang lain dari pengambil foto). Longgar (M7 a): pemegang izin putus sendiri / satu-satunya pemegang `customer.verify`
    # di PT boleh memutus sendiri, tercatat.
    _a("customer_verify", "Verifikasi toko", "B", "2", False, _PJ),
]
# BSK (BS kiloan, spec §11) — memutus pengajuan penghapusan barang BS; pembanding = PENGAJU (`diajukan_oleh`);
# bernominal = nilai buku barang yang dihapus (`total_nilai`). Kelompok C, bawaan SATU orang.
KONTROL_AKSI.append(_a("hapus_bs", "Penghapusan barang BS", "C", "1", True, _GD))
# ADAPTASI (spec 2026-12-20 mode adaptasi inventory §6.2, B-3; keputusan pemilik A-3) — memposting Barang Keluar Manual
# (BKM); pembanding = PEMBUAT draf; tanpa nominal (mode adaptasi tanpa jurnal). Kelompok C, bawaan SATU orang ("2" =
# pembuat draf ≠ pemosting). Titik pasangnya dibangun bersama endpoint posting BKM (rencana Task 2).
KONTROL_AKSI.append(_a("barang_keluar_manual", "Barang keluar manual", "C", "1", False, _GD))
# PP-14 (C42; PG-154, 507, 600, 1138, 1160) — uang keluar yang dulu tidak punya aturan orang kedua. Kelompok C, bawaan SATU orang tanpa batas
# (butir d: tidak lebih ketat daripada sekarang); tiap PT menyalakannya lewat jumlah orang atau batas nominal. Pembandingnya yang membuat atau
# mengesahkan dokumennya; uang yang keluar tanpa dokumen diarahkan ke tagihan (`services/uang_keluar.py`).
KONTROL_AKSI.append(_a("uang_keluar_langsung", "Uang keluar tanpa tagihan", "C", "1", True, _BB))
KONTROL_AKSI.append(_a("setor_pajak", "Setor pajak dan setoran gaji", "C", "1", True, _BB))
KONTROL_AKSI.append(_a("uang_antar_pt", "Uang antar-PT", "C", "1", True, _BB))
