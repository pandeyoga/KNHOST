# G1-I — Harga nol, laporan mutasi, tugas terjadwal, mode adaptasi

Status: **SELESAI DENGAN CATATAN**. Dasar `a06f55d7`, cabang `kerja/G1-I`, satu commit per butir.

## Yang berubah bagi pengguna
1. **Pesanan berharga nol ditolak** (X1-18) di semua pintu pembuat pesanan: "Harga <barang> belum ditetapkan. Minta MD mengisi
   harganya dulu." Kasir komputer dan HP mengatakannya sebelum disimpan. Sample tetap boleh. Barang baru dari impor barang masuk
   ditandai "Harga jual belum ada" di antrean MD. Sakelar per PT "Boleh menjual dengan harga nol", bawaan tidak.
2. **Bayar hutang tidak bisa mundur** ke sebelum tagihan dibukukan atau uang muka dibayar (X1-08).
3. **Laporan mutasi.** Retur beli yang dikembalikan pemasok tercatat sekali (X1-10). Tiap mutasi menyebut lot, jadi tingkat lot
   cocok dengan roll; hasil perbaikan pemasok memakai lot sungguhan (X1-11).
4. **Saran beli.** BS kiloan tidak lagi disarankan. Titik dan jumlah pesan bawaan jadi pengaturan per PT, tetap 300/500, 0 = tidak
   disarankan (X1-12).
5. **Tugas terjadwal.** "Hari ini" mulai 00.00 WIB (X1-13). Ringkasan WhatsApp memuat semua pemberitahuan sejak ringkasan
   terakhir (X1-14). Tugas yang sebagian butirnya gagal berstatus "Sebagian gagal" beserta jumlahnya (X1-15).
6. **Mode adaptasi.** Turun mutu ke BS dan opname mengoreksi stok tanpa jurnal (X1-17).
7. **Anulir penggajian** yang tagihan antar-PT-nya sudah dibayar menunjuk jalan koreksi yang memang ada (X1-09).
8. **Impor barang masuk** memberi tahu bila kolom Kemasan bukan yard; barisnya tetap masuk (X1-19).
9. **Retur beli.** Roll PO yang turun grade tetap muncul di pemilih roll dan menjadi baris retur sendiri (X1-20).

## Bukti uji
* **Merah lebih dulu.** Uji baru pada kode lama: X1-18/08/10/12–15 → 30 gagal, 2 lulus (pembanding); X1-17/11/19/20 → 26 gagal,
  6 lulus (pembanding). Pada kode akhir semua uji unit ini dan berkas yang pernah merah karenanya: 788 lulus, 0 gagal; layar 64 lulus.
* **Uji berkas terkait** (bukan uji penuh). Yang masih merah juga merah pada kode dasar: `PMT2` (token rekening), `KB3_1` U13,
  `G4E_T6`, `PYT3` U9a/U10/U12, `PRN` M10 (bergantung urutan berkas).
* **Uji lama yang disesuaikan** karena aturannya berubah: `AGT5`, `G5B_R1_6`, `G5B_T8`, `G6A_T2` U4, `G6fix` (X1-08), `KMT4` (X1-09),
  `KFT1` (3 kunci baru), dan `tests/test_uat24_f5.py` (X1-11; uji server, belum dijalankan).
* **Dijalankan di salinan data acuan.** Turun mutu dan opname per roll di Kanda 0 jurnal, opname KSC tetap 3 jurnal; laporan mutasi
  per produk, gudang, dan lot jumlahnya sama; pesanan Rp0 ditolak tanpa meninggalkan dokumen; retur dua baris dibuat lewat layar.
* **Layar yang dilihat**: retur beli, impor, pengaturan, Pengingat Otomatis (komputer); katalog sales (HP dan komputer). Perbaikan
  permintaan harga kasir komputer dibuat sesudahnya: terbukti lewat uji layar, belum dilihat di peramban.
* 60 penjaga statik tanpa database: 48 lolos, 10 merah sama persis dengan kode dasar, 2 tidak bisa dinilai (menunggu database).

## Dampak ke fitur lain
* `bs_nilai.turunkan_nilai` membaca mode adaptasi sendiri; bila pengaturan tak terbaca, ditolak 503. Jurnal selisih opname kini
  satu fungsi (`stock_count_service.jurnal_selisih`); garis dasar penjaga jurnal turun dari 4 panggilan menjadi 2.
* Dasbor menambah tanda `harga_pt_ada` pada barang berharga umum nol. Angka harganya tidak diubah. Kasir komputer kini meminta harga
  pelanggan untuk barang yang sedang tampil; dulu hanya 60 barang pertama, sisanya menampilkan harga umum.
* Berkas yang juga diubah unit lain, di bagian berbeda: `purchase_return_service.py`, `PurchaseReturns.jsx` (G1-G); `SalesPortal.jsx`
  (G1-D, G8-A).

## Keputusan
* Barang pengganti retur dikecualikan dari aturan harga nol (harganya potret transaksi asal).
* Tagihan yang belum dibukukan tidak bisa dibayar; uang yang keluar lebih dulu dicatat sebagai Uang Muka Pemasok.
* Barang yang dikembalikan pemasok dicatat sebagai keterangan, bukan mutasi stok, sehingga data lama ikut cocok tanpa migrasi.
* Barang bercap lama 300/500 mengikuti bawaan PT; angka yang disimpan pengguna bertanda sendiri. Ambang stok menipis tetap terpisah.
* Ringkasan WhatsApp pertama memuat 24 jam terakhir, paling lama 7 hari ke belakang.
* Pendaftaran awal di mode adaptasi juga tanpa jurnal, sama dengan opname.
* Pelunasan antar-PT tidak diberi aksi batal; koreksi lewat penggajian Susulan atau baris penyesuaian Lembar Insentif.

## Belum / di luar unit
* **X1-16 (titik henti `deploy/`)**: perintah pulihkan tidak mengembalikan arsip unggahan (`deploy/backup.sh:13`). Perlu keputusan.
* Baris pindah kepemilikan dan hasil perbaikan lama tetap tampil selisih di tingkat lot (13 baris di data acuan); tidak dimigrasi.
* `bs_penghapusan.py` (hapus BS) masih berjurnal di mode adaptasi. Perlu keputusan apakah ikut A-1.
* Batas hari yang masih memakai tanggal UTC: `customer_feedback_service.py:146`, `inspection_service.py:1843`,
  `rnd_kpi_export.py:105`, `work_desk_service.py:879`, `purchase_requisition_service.py:482`, `internal_request_service.py:71`,
  `po_board_service.py:359`, `pos_recommendation_service.py:128`, `master_governance.py:54`.
* Celup ulang yang mengganti SKU belum mencatat mutasi keluar roll asal (1 barang, 240 yd di data acuan).
* `purchase_return_service.py` membaca master barang paling banyak 2.000: retur barang sesudahnya ditolak "tidak ditemukan".
* Nomor pemasok otomatis bisa berbenturan dengan nomor yang sudah ada dan berakhir 500 (terlihat saat impor di data acuan).
