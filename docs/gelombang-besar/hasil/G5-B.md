# G5-B — Etalase sales: sorotan yang bisa diatur, titik warna, info stok tiga angka
Status: **selesai dengan catatan** (menunggu tinjauan). Dasar `cd59aec9`, cabang `kerja/G5-B`.
## Yang berubah bagi pengguna
- **Sorotan Etalase** (menu baru di Penjualan; komputer dan HP): bagian bernama per PT ("Produk fokus", "Promo akhir tahun"), pilih banyak barang
  sekaligus, urutan, catatan per barang, mulai–sampai, aktif/mati. Produk Terlaris tetap otomatis. Barang unggulan yang lama muncul sebagai bagian "Sorotan".
- Deretan di kasir komputer dan katalog HP memakai **harga yang berlaku** untuk pelanggan itu, termasuk Terlaris di HP (dulu harga normal).
- **Titik warna** di semua tempat memilih barang dan di keranjang. Tab baru **Pustaka Warna › Cocokkan Warna**: saran diterima dengan satu klik, bisa dipilih
  lain atau dilepas; nama yang hanya nomor ("14") dicocokkan per artikel.
- **Info stok tiga angka** di rincian barang (komputer dan HP): Tersedia, Dipesan, Akan datang yang masih bebas beserta tanggalnya; rincian per kota dan per kedatangan.
- **Barang yang akan datang tidak dijanjikan dua kali.** Tombol **Pesan dari yang akan datang** memesan paling banyak yang masih bebas. Mengetik lebih tetap
  boleh; layar menulis pembagiannya ("400 yd dari kedatangan, 200 yd belum ada pasokannya (perlu dibeli)"), dan sesudah simpan menyebut dokumen pengikatnya.
- **Janji mengikuti barangnya.** PO ditutup kurang, batal, atau ditolak periksa mutu: bagiannya kembali "belum ada pasokannya", pesanan lain tidak tersentuh,
  dan salesnya mendapat "Pasokan pesanan berkurang". Barang yang sedang diperiksa atau dipindah ke gudang simpan tetap milik pesanannya.
- **Barang yang sudah dijanjikan hanya untuk pemilik janjinya** (putaran 4–5). Begitu tiba, bagian itu pindah dari "Tersedia" ke "Dipesan" dan tidak bisa
  diambil pesanan lain, antar-PT, pindah gudang, makloon, sampel, tahan stok, WIP, produksi, atau perbaikan. Yang menunjuk rollnya mendapat "Roll RL-… sudah
  dijanjikan ke KSC/SO-…. Pilih roll lain."; yang meminta per jumlah memakai yang bebas saja, dan bila kurang diberi tahu pesanan mana yang berhak.
- **Kain cacat tetap boleh ditahan atau dikembalikan ke pemasok.** Layarnya menyebut dulu pesanan yang terdampak; sesudahnya janji langsung pindah ke barang
  lain dan salesnya mendapat satu kabar. Berlaku juga untuk opname, koreksi, turun mutu, dan potong uji.
- **Roll yang lepas (pesanan batal, turun, tutup sisa, tahanan dilepas) langsung ditawarkan ke Pending tertua**, jadi pesanan baru tidak mendahului.
## Cara kerjanya
- `services/pasokan_bebas.py` = satu hitungan terikat/bebas **per jumlah**: tautan permintaan pembelian dulu, lalu antrean kekurangan pesanan mengambil
  kedatangan paling awal. `services/stok_sales.py` = tiga angka; "Tersedia" dari `alokasi_pesanan.stok_layak`, sama dengan yang bisa dicadangkan.
- Saat pesanan disimpan, bagian kedatangannya dicatat di baris kekurangan (`backorders[].kedatangan`) di bawah kunci per barang dan PT, lalu didahulukan di
  semua hitungan, di papan Pending, dan saat barangnya diterima. `POST` dan `GET /sales-orders` memuat `pasokan`.
- `services/hak_roll.py` = satu pintu "roll ini boleh dipakai siapa". Bagiannya **dihitung** dari janji dan roll yang ada (tidak ada tanda di roll), diperiksa
  sekali lagi sesudah diambil, dan memakai satu aturan kelayakan (PT, mutu, kota, penyisihan, asal retur, lot): `alokasi_pesanan.layak`.
- `alokasi_pesanan.kedatangan_berubah` / `bagikan_ulang` / `barang_berubah` menyegarkan ikatan semua pesanan yang menunggu barang itu setiap kali pasokan,
  roll, atau pesanan lain berubah; permintaan bersamaan digabung. Pesanan yang sedang dibuka orang diisi begitu kuncinya lepas.
- `GET /api/stock/figures/{id}` memuat `sales`; dipakai juga Tanya KN. `services/warna_varian.py` menurunkan warna saat dibaca. Koleksi `etalase_bagian`; rute
  `/api/etalase/*`, `GET /api/pos/sections`; izin baru `etalase.view` / `etalase.update` (bawaan Admin, Manajer, Finance, MD).
- Putaran 5: pengisian Pending menyimpan niat (`services/niat.py`, jenis `backorder_fill`) dan menandai pesanannya dalam satu tulisan, jadi server yang mati
  di tengahnya dilanjutkan atau dilepas tanpa dobel. Cadangan makloon tidak lagi dihitung di atas barang yang sudah tiba untuk pesanan. Penjaga
  `verify_hak_roll.py` (INV-JANJI-01) menemukan sendiri setiap tulisan yang mengambil roll bebas; yang tidak bertanya ke `hak_roll` harus terdaftar beralasan.
## Bukti uji
- **Putaran 5, gagal dulu di MongoDB asli, lalu lulus** (A dijanjikan 300, barangnya sudah tiba): tahan jumlah, WIP, perbaikan, dan bahan makloon bisa mengambil
  100 → ditolak dengan nomor A, dan A penuh sesudahnya. Tahan roll, retur (biasa dan lewat pemasok), opname, koreksi, potong uji: boleh, A berkurang tepat
  sebesar itu, satu kabar. A batal: B yang lama menunggu 0 dan pesanan baru 300 → B yang mendapat 300; A turun ke 100 → B langsung 200. Toko "tunggu satu lot"
  200: lot 120 dilewati, lot 280 langsung mengisi penuh. Potong sampel di HP, tutup sisa, dan putaway lulus.
- **Server dimatikan tepat sebelum dan sesudah pesanannya tersimpan:** dulu terkunci selamanya, roll memegang 300 dan pesanan mencatat 180 → sesudah menyala
  lagi 120/100/80, masing-masing sekali; roll = saldo = mutasi = pesanan.
- Uji acak di MongoDB asli (pesan, PO, tiba, QC, batal, ubah, tutup PO bersamaan; putaran 5 ditambah tahan, WIP, tahan roll, retur, lepas tahanan): 304 putaran
  (182 di putaran 5), 0 temuan: janji ≤ barang, pemilik janji mendapat haknya, tampil = tersimpan, yang berkurang ada kabarnya.
- Kecepatan: checkout 1 barang 11–12 → 4–5 detik pada 2.000 pesanan menunggu, di mesin yang sangat sibuk. **Target ≤ 2 detik belum terbukti**; dilanjutkan G5-D.
- Putaran 5: uji server 1.291 dari 1.292 lulus (21 baru di `test_GB_G5-B_pintu.py`); satu merah, `test_GRG2_U10_izin_pt`, masih menuntut aturan sebelum orang gudang
  bekerja lintas PT (G3-A), di luar berkas unit ini. Uji layar 58 lulus; layar tahan dan kirim retur dilihat di peramban 1366 px. Putaran 1–4: 1.477 dan 77.
- Penjaga lulus: `hak_roll` (+ uji diri 30 kasus), `alokasi_pesanan`, `atomic_claim`, `doc_fence`, `roll_status_writer`, `pintu_status`, `ui_baku`, `line_scope`,
  `to_list_bound`, `auth_coverage`. Merah sebelum putaran ini, tanpa menyebut berkasnya: `entity_label`, `no_secrets`, `numeric_bounds`, `qty_dual`, `ref_unlink`.
## Dampak ke fitur lain
- `/api/pos/*` menolak pelanggan di luar cakupan sales dan tidak menampilkan barang khusus pelanggan/sales lain; "Produk Terlaris" tidak menghitung sample dan
  pengganti retur. `POST /api/pos/featured/{id}` tetap berjalan.
- Berkas di luar wilayah inti: `OrderBrief`, `SpecialOrderItemsEditor`, `ProductSelect`, `PantoneFinder`, `KNMultiSelect`, `MobileMdApp/Products`, `StockFigures`,
  `dashboard.py`, `ai_tools.py`, jalur QC, makloon, antar-PT, pindah gudang, sampel, batal, tahan stok, WIP, perbaikan, retur beli, opname, `niat.py` (satu baris).
## Keputusan
- Sorotan Etalase jadi menu sendiri; Finance berizin sama dengan Manajer. Stok PT lain tidak dijumlahkan ke "Tersedia".
- Putaran 4: yang menunggu persetujuan lot toko tidak menahan lot lain; beberapa pemilik janji atas satu kedatangan dilayani menurut waktu mengikat.
- Putaran 5: retur toko yang bebas lagi tetap dibagikan pekerjaan "Barang Pending Siap", tidak seketika.
- Pesanan yang melebihi pasokan tidak ditolak, hanya disebut. Yang sudah terikat tidak direbut pesanan yang lebih tua; yang belum terikat antre menurut umur.
## Belum
- **Usulan:** harga khusus per lokasi belum ada di mesin harga; perlu keputusan letaknya di antara harga khusus, pelanggan, PT, dan umum.
- Sekitar 180 dari 285 barang di data uji belum punya warna (kebanyakan nomor warna pemasok); perlu dicocokkan MD.
