# G1-I — Harga nol, laporan mutasi, tugas terjadwal, mode adaptasi

Status: **SELESAI DENGAN CATATAN**. Dasar `a06f55d7`, cabang `kerja/G1-I`, satu commit per butir. Putaran 2 (5 penting,
4 kecil) dan putaran 3 (3 penting, 5 kecil) selesai; sudah digabung dengan ujung cabang kerja.

## Yang berubah bagi pengguna
1. **Pesanan berharga nol ditolak** (X1-18) di semua pintu pembuat pesanan: "Harga <barang> belum ditetapkan. Minta MD
   mengisi harganya dulu." Sample gratis tetap boleh, sample berbayar Rp0 ditolak. Sakelar per PT, bawaan tidak boleh.
   Diskon yang membuat harga akhir Rp0 ditolak di amandemen dan koreksi, apa pun sakelarnya.
2. **Koreksi pesanan** memeriksa semua barang tambahan sebelum stok disentuh; yang gagal mengembalikan roll yang sama.
3. **Bayar hutang tidak bisa mundur** ke sebelum tagihan dibukukan atau uang muka dibayar (X1-08).
4. **Laporan mutasi.** Retur beli yang dikembalikan pemasok tercatat sekali (X1-10), tiap mutasi menyebut lot (X1-11), celup
   ulang jadi barang lain keluar di barang asal dan masuk di barang tujuan. Hasil perbaikan atau celup ulang yang diterima
   dua kali bersamaan tercatat sekali; yang kedua diberi tahu dokumennya sedang diproses.
5. **Saran beli.** BS kiloan tidak disarankan. Titik dan jumlah pesan bawaan jadi pengaturan per PT, tetap 300/500,
   0 = tidak dipantau (X1-12).
6. **Tugas terjadwal.** "Hari ini" mulai 00.00 WIB (X1-13), ada status "Sebagian gagal" (X1-15), jadwal dipegang satu
   proses, dan proses yang kehilangan jadwalnya tidak menjalankan tugas lagi.
7. **Ringkasan WhatsApp** memuat semua pemberitahuan sejak ringkasan terakhir (X1-14); yang diulang hanya yang gagal.
8. **Mode adaptasi.** Semua penyesuaian nilai persediaan tanpa jurnal (X1-17), mutasinya tetap tercatat dan bertanda. Saldo
   awal pertama selalu bisa dicatat (Tutup Buku), rinciannya tampil sebelum disimpan. Mematikan mode sebelum itu tidak
   ditahan, tetapi diberi peringatan dan tombol ke pencatatannya. Penjelas selisih menyebut mode adaptasi.
9. **Lainnya.** Anulir penggajian menunjuk jalan koreksi yang ada (X1-09). Impor barang masuk memberi tahu bila kolom
   Kemasan bukan yard (X1-19). Roll PO yang turun grade tetap bisa diretur beli (X1-20).

## Bukti uji
* **Putaran 1 dan 2.** Merah pada kode sebelumnya 56 dan 38, lalu hijau (788 dan 721 uji). Merah bawaan di kode dasar:
  `PMT2`, `KB3_1` U13, `G4E_T6`, `PYT3` U9a/U10/U12, `PRN` M10.
* **Putaran 3.** Uji baru pada kode sebelumnya 24 gagal. Pohon akhir (sesudah gabung G2-B, G1-D, G3-A, G5-B, G6-A, G7-L4):
  729 lulus, 2 merah yang juga merah di cabang kerja sendiri: `ADP5` info luar cakupan dan `RFID_ABCD` M2_M3.
  Uji layar 52 lulus.
* **MongoDB asli, skrip peninjau** (sebelum gabungan itu). Batal scrap sesudah saldo awal selisih 0 (dulu 1.000.000), saldo awal boleh sesudah
  opname dan perbaikan (dulu ditolak), celup ulang dan perbaikan klik dua kali satu susut (dulu dua), hapus BS yang jurnalnya
  gagal lalu diulang tetap berjurnal.
* **Peramban** (admin, Kanda, sebelum gabungan itu): peringatan muncul di konfirmasi Simpan dan Ikuti nilai grup, tombol membuka Tutup Buku, rincian
  tampil, saldo awal tersimpan, selisih 0, peringatan hilang.
* **Uji lama yang disesuaikan** karena aturannya berubah: `AGT5`, `G5B_R1_6`, `G5B_T8`, `G6A_T2` U4, `G6fix`, `KMT4`, `KFT1`,
  `ADP0`, `ADP4`, dan `tests/test_uat24_f5.py`.
* **66 penjaga statik** sebelum gabungan itu: 57 lolos, 9 merah sama seperti cabang kerja. Sesudahnya 10 diulang: 9 lolos,
  `verify_config_convention` merah oleh 8 kunci `sales.special_order_lama_*` (G6-A).

## Keputusan
* `penyesuaian_tanpa_jurnal` (`adaptasi_service`) satu-satunya penentu "tanpa jurnal", diputus sekali saat dokumen diputus
  lalu disimpan. Pengaturan tak terbaca → ditolak 503.
* `pembatalan_tanpa_jurnal` melihat buku: asli berjurnal → dibalik; asli tanpa jurnal → berjurnal hanya bila saldo awal dicatat
  sesudahnya. Saat ini hanya batal scrap retur yang membatalkan sesudah diterapkan.
* `saldo_awal_pertama`: PT punya mutasi adaptasi dan belum bersaldo awal. Sesudah dicatat aturan lama berlaku, juga bila mode
  dinyalakan lagi. Kartu pengaturan tidak menyebut nominal.
* Tetap berjurnal di mode adaptasi: celup ulang, perbaikan, makloon, biaya angkut pembelian, pembalikan nilai retur.
* Barang pengganti retur dikecualikan dari harga nol. Tagihan belum dibukukan tidak bisa dibayar (pakai Uang Muka Pemasok).
* Ringkasan WhatsApp pertama memuat 24 jam terakhir, paling lama 7 hari; "Gagal" hanya bila tidak satu pun terkirim.

## Belum / di luar unit
* X1-16 (pulihkan unggahan, `deploy/`) dikerjakan di luar unit ini, commit `1c123ad6`.
* Data lama tidak dimigrasi: 13 baris pindah kepemilikan/perbaikan dan 1 celup ulang (240 yd) tetap tampil selisih.
* Pengiriman WhatsApp sungguhan belum diuji.
* Batas hari masih UTC: `customer_feedback_service`, `inspection_service`, `rnd_kpi_export`, `work_desk_service`,
  `purchase_requisition_service`, `internal_request_service`, `po_board_service`, `pos_recommendation_service`,
  `master_governance`.
* `purchase_return_service.py` membaca master barang paling banyak 2.000; nomor pemasok otomatis bisa berbenturan (500).
