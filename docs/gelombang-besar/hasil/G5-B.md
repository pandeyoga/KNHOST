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
  Tombol **Pesan dari yang akan datang** memasukkan barang ke keranjang; kekurangannya berjalan lewat Pending seperti biasa.
- Kartu barang HP tidak lagi memotong angka stok; ringkasan checkout berlatar terang; keterangan PT di saringan POS menjadi satu baris dengan bantuan "?".

## Cara kerjanya
- `services/pasokan_bebas.py` = satu hitungan terikat/bebas **per jumlah** (dulu satu PO dianggap terikat seluruhnya): tautan permintaan pembelian dulu, lalu
  antrean kekurangan pesanan mengambil kedatangan paling awal; draf antar-PT dan retur tidak dijanjikan. `services/stok_sales.py` = tiga angka;
  "Tersedia" dari `alokasi_pesanan.stok_layak`, jadi sama dengan yang benar-benar bisa dicadangkan. Selisihnya disebut (BS, diperiksa, dipindah, disisihkan).
- `GET /api/stock/figures/{id}` kini memuat `sales`; param baru `customer_id` dan `gabung`. Dipakai juga oleh rincian angka stok dan Tanya KN
  (`list_records` jenis `stok_barang`). E-katalog memakai jumlah yang masih bebas untuk tulisan "akan datang", tetap tanpa angka.
- `services/warna_varian.py` menurunkan warna saat dibaca (`warna_hex`); tidak ada barang yang ditulis. Komponen bersama: `TitikWarna.jsx`, `StokSales.jsx`.
- Koleksi `etalase_bagian`; rute `/api/etalase/*`, `GET /api/pos/sections`; izin baru `etalase.view` / `etalase.update` (bawaan Admin, Manajer, Finance, MD).

## Bukti uji
- Uji baru `test_GB_G5-B_{stok,sorotan,warna}.py` (33 lulus; hitungan stok dihitung tangan) dan layar `gbG5bEtalase.test.js` (13 lulus). Kode dan uji pertama ditulis bersamaan, jadi tahap
  gagalnya tidak terbukti; untuk pencocokan nomor per artikel uji gagal lebih dulu, lalu lulus.
- Uji lama terkait lulus: e-katalog (katalog, izin, halaman umum), Pending, pemenuhan, transit retur, izin bawaan, stok mitra, perkiraan makloon,
  sapuan izin, peta endpoint; layar `stockFigures`, `uat24F5`, `roleReach`, `serverAccessReach`, `phase4R1`, dan semua uji `config`.
  Dua uji tabel pagar (`test_G3A_T6::test_tabel_pagar_nol_basi…`, `test_G2C2_T5::test_SW03_tabel_nyata…`) merah dengan 14 baris yang sama di dasar cabang.
- Uji lama terhadap server uji: `tests/test_uat24_f5.py -k p12` 3 lulus (Terlaris, unggulan lewat rute lama, rekomendasi).
- Uji lama disesuaikan: `test_PRT9_izin_bawaan` (tiga izin baru gelombang ini dicatat), `roleReach` (+`etalase`).
- Peramban, komputer 1366 px dan HP 390 px (sales, MD): etalase, rincian barang, "Pesan dari yang akan datang" sampai ringkasan checkout,
  Sorotan Etalase (buat bagian berisi 3 barang, langsung tampil di katalog HP), Cocokkan Warna; tanpa galat dan tanpa geser samping. Sesudah bangun
  layar terakhir hanya tanggal, urutan, dan lebar kolom kedatangan yang diubah; itu diperiksa dengan meniru kolomnya di peramban, belum dari hasil bangun.
- Server uji: pesanan 100 kg atas barang berstok 0 dengan PO 350 kg → menunggu stok, kedatangan terikat 100 dan bebas 250; dibatalkan → bebas 350 lagi
- Penjaga: 26 penjaga layar, izin, pengaturan, dan alokasi hijau. Yang merah (`verify_ui_standard`, `verify_auth_coverage`, `verify_list_export`,
  `verify_to_list_bound`, `verify_qty_dual`, `verify_entity_label`, `verify_line_scope`, `verify_numeric_bounds`) sama dengan dasar cabang

## Dampak ke fitur lain
- `/api/pos/*` sekarang menolak pelanggan di luar cakupan sales dan tidak menampilkan barang khusus pelanggan/sales lain.
- "Produk Terlaris" tidak lagi menghitung sample dan pengganti retur; nilai rupiahnya tidak dikirim. `POST /api/pos/featured/{id}` tetap berjalan.
- Bagian sorotan e-katalog mengikuti Sorotan Etalase PT-nya.
- Berkas di luar wilayah inti: `OrderBrief`, `SpecialOrderItemsEditor` (titik warna), `ProductSelect`, `PantoneFinder` (kirim id), `KNMultiSelect` (daftar
  selebar pemicunya), `MobileMdApp/Products`, `StockFigures`, `return_qc2_transit.py`, `dashboard.py`, `ai_tools.py`, `petaEndpointIzin.json`.
## Keputusan
- Sorotan Etalase jadi menu sendiri karena tab Produk & Harga sudah di batasnya. Finance mendapat izin yang sama dengan Manajer.
- Isi "Sorotan" lama dibaca langsung dari tanda di barang sampai isinya diubah di PT itu; sesudah itu berdiri sendiri.
- Stok PT lain disebut terpisah dan tidak dijumlahkan ke "Tersedia", karena pemenuhannya lewat Admin Sales.
## Belum
- **Usulan:** harga khusus per lokasi belum ada di mesin harga (urutannya sekarang: harga khusus disetujui, harga
  pelanggan, harga PT, harga umum). Perlu keputusan di mana harga lokasi diletakkan.
- Dari 285 barang di data uji, sekitar 180 belum punya warna (kebanyakan nomor warna pemasok); perlu dicocokkan MD.
- "Sering dibeli" masih memuat harga umum dari server; layar menimpanya dengan harga berlaku bila sudah dimuat.
