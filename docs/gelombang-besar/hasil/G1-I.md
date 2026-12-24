# G1-I — Harga nol, laporan mutasi, tugas terjadwal, mode adaptasi

Status: **SELESAI DENGAN CATATAN**. Dasar `a06f55d7`, cabang `kerja/G1-I`, satu commit per butir. Putaran 2 (9 butir),
3 (8 butir), dan 4 (3 butir) selesai; sudah digabung dengan ujung cabang kerja.

## Yang berubah bagi pengguna
1. **Pesanan berharga nol ditolak** (X1-18) di semua pintu pembuat pesanan: "Harga <barang> belum ditetapkan. Minta MD
   mengisi harganya dulu." Sample gratis tetap boleh, sample berbayar Rp0 ditolak. Sakelar per PT, bawaan tidak boleh.
   Harga khusus dibulatkan ke sen dulu baru diperiksa, satu fungsi di semua pintunya: 0,004 ditolak.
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
   awal pertama selalu bisa dicatat (Tutup Buku), rinciannya tampil sebelum disimpan. Mematikan mode sebelum itu diberi
   peringatan dan tombol ke pencatatannya. **Sesudah saldo awal dicatat, mode tidak bisa dinyalakan lagi**: alasannya, PT
   yang menahan, dan jalan yang benar (Stock Opname biasa) disebut. Menyalakan tidak bisa dijadwalkan.
9. **Saldo awal tidak tercatat dua kali** walau dua orang atau lebih mencatatnya bersamaan (persediaan dan rekening kas/bank).
   Yang kedua mendapati selisihnya sudah 0, atau diminta mencoba lagi. Reklas uang muka pelanggan sama.
10. **Lainnya.** Anulir penggajian menunjuk jalan koreksi yang ada (X1-09). Impor barang masuk memberi tahu bila kolom
   Kemasan bukan yard (X1-19). Roll PO yang turun grade tetap bisa diretur beli (X1-20).

## Bukti uji
* **Putaran 1 sampai 3.** Merah pada kode sebelumnya 56, 38, dan 24, lalu hijau (788, 721, dan 729 uji). Uji layar 52 lulus.
* **Putaran 3 di MongoDB asli dan peramban.** Batal scrap sesudah saldo awal selisih 0, saldo awal dari layar tersimpan.
* **Putaran 4.** Uji baru pada kode sebelumnya 15 gagal, sekarang lulus. Pemakai jalurnya 1.791 uji lulus; 7 merah
  juga merah di cabang kerja: `KFT4` indeks kunci (G6-A), `G3C_FX4` U5, `G1-E` riwayat (2), dan `harga_nol` U9 (2) dan U10.
* **MongoDB asli putaran 4.** Dua orang berjeda 0/40/60/80/120 ms (24 kali tiap jeda) dan enam serentak (80 kali): 0 ganda,
  dulu 22 dari 30. Pencatat dibekukan sampai kuncinya kedaluwarsa: ditolak basis data 8 dari 8, juga tanpa indeks sumber.
  Dimatikan paksa sebelum atau sesudah jurnal tertulis lalu diulang: tetap satu jurnal, rekening dan buku cocok.
* **Uji lama yang disesuaikan** karena aturannya berubah: `AGT5`, `G5B_R1_6`, `G5B_T8`, `G6A_T2` U4, `G6fix`, `KMT4`, `KFT1`,
  `ADP0`, `ADP4`, `tests/test_uat24_f5.py`; putaran 4: `GB_G1-I_saldo_awal_adaptasi` (2) dan `tests/test_bp_ADP1`/`ADP2`.
* **Penjaga statik** yang terkait (13) lolos; `verify_to_list_bound` merah sama seperti cabang kerja.

## Keputusan
* `penyesuaian_tanpa_jurnal` satu-satunya penentu "tanpa jurnal", disimpan di dokumen. Pengaturan tak terbaca → 503.
* `pembatalan_tanpa_jurnal` melihat buku: asli berjurnal → dibalik; asli tanpa → berjurnal bila saldo awal sudah dicatat.
* Pencatat yang membaca saldo lalu menulis selisihnya: satu kunci per PT atau rekening (`kunci_pesanan`), dipegang sejak
  sebelum membaca, dan jurnalnya ber-`_id` tetap sehingga penulis kedua ditolak walau kuncinya kedaluwarsa.
* Saldo awal yang dicatat selagi mode masih menyala: penyesuaian berikutnya tetap tanpa jurnal sampai mode dimatikan.
  Kartunya mengingatkan. BMM/BKL yang macet harus selesai sebelum saldo awal, karena sesudahnya mode tidak bisa dinyalakan.
* Tetap berjurnal di mode adaptasi: celup ulang, perbaikan, makloon, biaya angkut pembelian, pembalikan nilai retur. Barang
  pengganti retur dikecualikan dari harga nol. Tagihan belum dibukukan tidak bisa dibayar (pakai Uang Muka Pemasok).
* Ringkasan WhatsApp pertama memuat 24 jam terakhir, paling lama 7 hari; "Gagal" hanya bila tidak satu pun terkirim.

## Belum / di luar unit
* Diskon 100 persen di Ubah pesanan masih diterima di cabang kerja sampai perbaikan G6-B tergabung (`harga_nol` U9/U10).
* X1-16 (pulihkan unggahan, `deploy/`) dikerjakan di luar unit ini (`1c123ad6`). Pengiriman WhatsApp sungguhan belum diuji.
* Data lama tidak dimigrasi: 13 baris pindah kepemilikan/perbaikan dan 1 celup ulang (240 yd) tetap tampil selisih.
* Ongkir retur (`return_logistics_service.sync_journals`) masih membaca jurnal lalu menulis tanpa kunci.
* Batas hari masih UTC: `customer_feedback_service`, `inspection_service`, `rnd_kpi_export`, `work_desk_service`,
  `purchase_requisition_service`, `internal_request_service`, `po_board_service`, `pos_recommendation_service`,
  `master_governance`.
* `purchase_return_service.py` membaca master barang paling banyak 2.000; nomor pemasok otomatis bisa berbenturan (500).
