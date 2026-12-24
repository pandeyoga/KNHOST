# G5-B — Etalase sales: sorotan yang bisa diatur, titik warna, info stok tiga angka
Status: **selesai dengan catatan** (menunggu tinjauan). Dasar `cd59aec9`, cabang `kerja/G5-B`.
## Yang berubah bagi pengguna
- **Sorotan Etalase** (menu baru di Penjualan; komputer dan HP): bagian bernama per PT ("Produk fokus", "Promo akhir tahun"), pilih banyak barang
  sekaligus, urutan bagian dan barang, catatan singkat per barang, mulai–sampai, aktif/mati. Produk Terlaris tetap otomatis dan bisa diurutkan atau dimatikan.
  Barang bertanda unggulan yang lama muncul sebagai bagian "Sorotan". Form barang memilih bagian langsung dari layar produk.
- Deretan di kasir komputer dan katalog HP memakai **harga yang berlaku** untuk pelanggan itu, termasuk Terlaris di HP (dulu harga normal).
- **Titik warna** di pemilih varian, kartu produk, saringan warna, deretan, keranjang, checkout, pencarian barang, dan pesanan khusus. Warna yang belum
  dikenal tampil sebagai titik bergaris dengan namanya. Tab baru **Pustaka Warna › Cocokkan Warna**: saran diterima dengan satu klik, bisa dipilih lain
  atau dilepas. Nama yang hanya nomor ("14") dicocokkan per artikel.
- **Info stok tiga angka** di rincian barang (komputer dan HP): Tersedia, Dipesan, Akan datang yang masih bebas beserta perkiraan tanggal; rincian per kota
  dan per kedatangan (nomor, tanggal, untuk pesanan, masih bebas). Janji yang sudah lewat ditulis "terlambat dari …".
  Yang ada di gudang bisa dijumlahkan: tersedia, dipesan, ditahan untuk makloon, dan belum bisa dipesan.
- **Barang yang akan datang tidak dijanjikan dua kali.** Tombol **Pesan dari yang akan datang** memesan paling banyak sejumlah yang masih bebas. Mengetik lebih
  tetap boleh, dan layar menulis pembagiannya sebelum simpan ("400 yd dari kedatangan, 200 yd belum ada pasokannya (perlu dibeli)"), di rincian barang,
  checkout, dan ringkasan. Sesudah simpan, pesan dan rincian pesanan (komputer dan HP) menyebut yang benar-benar terikat ke dokumen mana.
- **Janji mengikuti barangnya.** PO ditutup kurang, batal, atau ditolak periksa mutu: bagiannya kembali "belum ada pasokannya", barang pesanan lain tidak
  tersentuh, dan salesnya mendapat "Pasokan pesanan berkurang". Barang yang sedang diperiksa tetap milik pesanannya ("sudah tiba, menunggu periksa mutu").
  PO yang disetujui sesudah pesanan disimpan langsung terikat menurut antrean.
## Cara kerjanya
- `services/pasokan_bebas.py` = satu hitungan terikat/bebas **per jumlah** (dulu satu PO dianggap terikat seluruhnya): tautan permintaan pembelian dulu, lalu
  antrean kekurangan pesanan mengambil kedatangan paling awal; draf antar-PT dan retur tidak dijanjikan. `services/stok_sales.py` = tiga angka;
  "Tersedia" dari `alokasi_pesanan.stok_layak`, jadi sama dengan yang benar-benar bisa dicadangkan. Selisihnya disebut (BS, diperiksa, dipindah, disisihkan).
- Pengikatan memakai pembagian yang sama: saat pesanan disimpan, bagian kedatangannya dicatat di baris kekurangan (`backorders[].kedatangan`) di bawah kunci
  per barang dan PT (`alokasi_pesanan.ikat_kedatangan`), lalu didahulukan di semua hitungan, di papan Pending, dan saat barangnya diterima. Ikatan hilang
  bersama kekurangannya. `POST` dan `GET /sales-orders` memuat `pasokan`; pratinjau alokasi memakai yang masih bebas.
- `alokasi_pesanan.kedatangan_berubah` dipanggil saat PO disetujui, diubah, ditutup, batal, atau hasil periksa mutunya keluar. Janji hanya dipenuhi roll dari
  dokumen itu sendiri. Makloon, antar-PT, dan pindah gudang disegarkan pekerjaan "Barang Pending Siap" (tiap 2 jam).
- `GET /api/stock/figures/{id}` kini memuat `sales`; param baru `customer_id` dan `gabung`. Dipakai juga oleh rincian angka stok dan Tanya KN
  (`list_records` jenis `stok_barang`). E-katalog memakai jumlah yang masih bebas untuk tulisan "akan datang", tetap tanpa angka.
- `services/warna_varian.py` menurunkan warna saat dibaca (`warna_hex`); tidak ada barang yang ditulis. Komponen bersama: `TitikWarna.jsx`, `StokSales.jsx`.
- Koleksi `etalase_bagian`; rute `/api/etalase/*`, `GET /api/pos/sections`; izin baru `etalase.view` / `etalase.update` (bawaan Admin, Manajer, Finance, MD).
## Bukti uji
- Putaran 1: tahap gagal di kode lama tidak terbukti kecuali untuk pencocokan nomor per artikel. Putaran 2: gagal dulu (server 10, layar 9), lalu lulus.
  Balapan HTTP di MongoDB asli 11 kali: selalu satu pesanan terikat penuh dan satu 0; dibatalkan, bebasnya kembali utuh.
- Putaran 3 (`test_GB_G5-B_janji.py`, 10 uji): 9 gagal di kode lama; satu lagi penjaga kabar palsu yang memang sudah lulus. HTTP di MongoDB asli: PO Januari
  datang 150 dari 300 lalu ditutup → B 150, A 400 utuh; 300 ditolak → B 0, A 400; 400 di karantina dan pesanan naik 300 → 320 → 320 tetap miliknya;
  dua PO dan satu pesanan bersamaan 3 kali → tidak ada PO yang dijanjikan melebihi isinya. Uji server
  354 + 286 lulus, 209 diulang sesudah gabungan; uji layar 42 lulus. Peramban 1366 dan 390 px memakai bangunan sebelum gabungan katalog per halaman.
- Peramban 1366 px dan HP 390 px (tanpa galat, tanpa geser samping): ketik 550 dan 4.000 kg atas stok 0 dan bebas 350 → pembagiannya tertulis; keranjang, ringkasan,
  simpan, dan rincian pesanan menyebut 350 kg terikat ke KSC/PO-00034. Katalog HP dengan 278 kartu: harga semua kartu cocok dengan harga berlaku (102 di antaranya
  harga PT). "Semua PT" dengan pelanggan Kanda: harga, sorotan, rekomendasi, dan stok kota semuanya meminta PT Kanda.
- Tiga angka: untuk 285 barang di data uji, jumlah per barang dan per kota sama dengan stok gudang.
- Penjaga: `verify_alokasi_pesanan`, `doc_fence`, `pintu_status`, `atomic_claim`, `ui_baku`, `line_scope` lulus. Yang merah sama persis dengan dasarnya
  `6e0a8bbe`: `verify_auth_coverage`, `entity_label`, `no_secrets`, `numeric_bounds`, `qty_dual`, `ref_unlink`, `ui_standard`.
  Gagal juga di dasarnya: 2 uji `test_g3_phase02b.py` (tag RFID, asal retur) dan 6 uji `test_global_stock.py` (jumlah lot tetap).
## Dampak ke fitur lain
- `/api/pos/*` sekarang menolak pelanggan di luar cakupan sales dan tidak menampilkan barang khusus pelanggan/sales lain.
- "Produk Terlaris" tidak lagi menghitung sample dan pengganti retur; nilai rupiahnya tidak dikirim. `POST /api/pos/featured/{id}` tetap berjalan.
- Bagian sorotan e-katalog mengikuti Sorotan Etalase PT-nya.
- Berkas di luar wilayah inti: `OrderBrief`, `SpecialOrderItemsEditor` (titik warna), `ProductSelect`, `PantoneFinder` (kirim id), `KNMultiSelect` (daftar
  selebar pemicunya), `MobileMdApp/Products`, `StockFigures`, `return_qc2_transit.py`, `dashboard.py`, `ai_tools.py`, `petaEndpointIzin.json`.
## Keputusan
- Sorotan Etalase jadi menu sendiri karena tab Produk & Harga sudah di batasnya. Finance mendapat izin yang sama dengan Manajer.
- Stok PT lain disebut terpisah dan tidak dijumlahkan ke "Tersedia", karena pemenuhannya lewat Admin Sales.
- Pesanan yang melebihi pasokan tidak ditolak; yang belum ada pasokannya selalu disebut. Yang sudah terikat tidak direbut pesanan yang lebih tua; pesanan lama
  yang belum terikat tetap dihitung di antrean lebih dulu daripada pesanan baru.
## Belum
- **Usulan:** harga khusus per lokasi belum ada di mesin harga (urutannya sekarang: harga khusus disetujui, harga
  pelanggan, harga PT, harga umum). Perlu keputusan di mana harga lokasi diletakkan.
- Dari 285 barang di data uji, sekitar 180 belum punya warna (kebanyakan nomor warna pemasok); perlu dicocokkan MD.
