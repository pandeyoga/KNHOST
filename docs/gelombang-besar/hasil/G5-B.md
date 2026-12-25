# G5-B — Etalase sales: sorotan yang bisa diatur, titik warna, info stok tiga angka
Status: **selesai dengan catatan** (menunggu tinjauan). Dasar `cd59aec9`, cabang `kerja/G5-B`.
## Yang berubah bagi pengguna
- **Sorotan Etalase** (menu baru di Penjualan; komputer dan HP): bagian bernama per PT ("Produk fokus", "Promo akhir tahun"), pilih banyak barang
  sekaligus, urutan, catatan per barang, mulai–sampai, aktif/mati. Produk Terlaris tetap otomatis. Barang unggulan yang lama muncul sebagai bagian "Sorotan".
- Deretan di kasir komputer dan katalog HP memakai **harga yang berlaku** untuk pelanggan itu, termasuk Terlaris di HP (dulu harga normal).
- **Titik warna** di semua tempat memilih barang dan di keranjang; yang belum dikenal tampil sebagai titik bergaris dengan namanya. Tab baru **Pustaka Warna ›
  Cocokkan Warna**: saran diterima dengan satu klik, bisa dipilih lain atau dilepas; nama yang hanya nomor ("14") dicocokkan per artikel.
- **Info stok tiga angka** di rincian barang (komputer dan HP): Tersedia, Dipesan, Akan datang yang masih bebas beserta tanggalnya; rincian per kota dan per kedatangan.
- **Barang yang akan datang tidak dijanjikan dua kali.** Tombol **Pesan dari yang akan datang** memesan paling banyak sejumlah yang masih bebas. Mengetik lebih
  tetap boleh, dan layar menulis pembagiannya sebelum simpan ("400 yd dari kedatangan, 200 yd belum ada pasokannya (perlu dibeli)"). Sesudah simpan, rincian
  pesanan (komputer dan HP) menyebut yang benar-benar terikat ke dokumen mana.
- **Janji mengikuti barangnya.** PO ditutup kurang, batal, atau ditolak periksa mutu: bagiannya kembali "belum ada pasokannya", barang pesanan lain tidak
  tersentuh, dan salesnya mendapat "Pasokan pesanan berkurang". Barang yang sedang diperiksa tetap milik pesanannya ("sudah tiba, menunggu periksa mutu").
  PO yang disetujui sesudah pesanan disimpan langsung terikat menurut antrean.
- **Barang yang sudah dijanjikan hanya untuk pemilik janjinya** (putaran 4). Begitu tiba, bagian itu pindah dari "Tersedia" ke "Dipesan" dan tidak bisa
  diambil pesanan lain, antar-PT, pindah gudang, makloon, atau sampel; yang menunjuk rollnya mendapat "Roll RL-… sudah dijanjikan ke KSC/SO-…. Pilih roll
  lain." Selebihnya tetap bebas. Pesanan batal atau berkurang: bagiannya langsung pindah ke antrean berikutnya. Ambil sendiri hanya dijanjikan barang kotanya.
## Cara kerjanya
- `services/pasokan_bebas.py` = satu hitungan terikat/bebas **per jumlah** (dulu satu PO dianggap terikat seluruhnya): tautan permintaan pembelian dulu, lalu
  antrean kekurangan pesanan mengambil kedatangan paling awal; draf antar-PT dan retur tidak dijanjikan. `services/stok_sales.py` = tiga angka;
  "Tersedia" dari `alokasi_pesanan.stok_layak`, jadi sama dengan yang benar-benar bisa dicadangkan. Selisihnya disebut (BS, diperiksa, dipindah, disisihkan).
- Pengikatan memakai pembagian yang sama: saat pesanan disimpan, bagian kedatangannya dicatat di baris kekurangan (`backorders[].kedatangan`) di bawah kunci
  per barang dan PT (`alokasi_pesanan.ikat_kedatangan`), lalu didahulukan di semua hitungan, di papan Pending, dan saat barangnya diterima. Ikatan hilang
  bersama kekurangannya. `POST` dan `GET /sales-orders` memuat `pasokan`; pratinjau alokasi memakai yang masih bebas.
- `services/hak_roll.py` = satu pintu "roll ini boleh dipakai siapa" untuk semua pengambil stok, angka stok, dan pemenuhan. Bagiannya **dihitung** dari janji dan
  roll yang ada (tidak ada tanda di roll), jadi tidak bergantung siapa duluan; sesudah mengambil diperiksa sekali lagi dan dilepas bila memakan bagian orang
  lain. Kelayakan roll (PT, mutu, kota, penyisihan, asal retur, lot) satu aturan untuk janji dan pencadangan: `alokasi_pesanan.layak`.
- `alokasi_pesanan.kedatangan_berubah` / `bagikan_ulang` menyegarkan ikatan semua pesanan yang menunggu barang itu saat PO, periksa mutu, antar-PT, pindah gudang,
  makloon, atau pesanan lain berubah; permintaan yang bersamaan digabung (dokumen `giliran:` di `material_reservation_locks`) dan hitungan diulang bila
  rollnya berubah di tengah. Pengisian mencoba kunci pesanan sekali tanpa menunggu; yang sedang dibuka orang diisi begitu kuncinya lepas.
- `GET /api/stock/figures/{id}` memuat `sales` (param `customer_id`, `gabung`); dipakai juga Tanya KN. E-katalog memakai jumlah yang masih bebas, tanpa angka.
- `services/warna_varian.py` menurunkan warna saat dibaca (`warna_hex`). Koleksi `etalase_bagian`; rute `/api/etalase/*`, `GET /api/pos/sections`;
  izin baru `etalase.view` / `etalase.update` (bawaan Admin, Manajer, Finance, MD).
## Bukti uji
- **Putaran 4, gagal dulu di `85c76dc7` (MongoDB asli), lalu lulus:** QC lulus bersamaan dengan 4 pesanan baru: 6 dari 6 kali pemilik janji mendapat 0 →
  6 dari 6 penuh. PO Januari yang ternyata BS tidak lagi mengambil PO Februari milik pesanan lain. Pesanan di depannya batal atau dikurangi: 300 dan 250 langsung
  tersimpan ke berikutnya; PO ditutup sesudahnya → ada kabar dan Riwayat. Ambil di Jakarta tidak dijanjikan barang Bandung.
- Uji acak di MongoDB asli (pesan, PO, tiba, QC, batal, ubah jumlah, tutup PO bersamaan): sembilan rangkaian, 122 putaran (52 di antaranya dengan kode akhir), 0 temuan: janji ≤ barang, pemilik janji
  mendapat haknya, yang tampil sama dengan yang tersimpan, setiap janji yang berkurang ada kabarnya, tanpa jalan buntu.
- Kecepatan (2.000 pesanan menunggu, 2.400 roll; mesin bersama sangat sibuk, jadi dibandingkan dengan dasarnya): checkout 1 barang 11–12 → 4–5 detik (kerja
  prosesor < 1 detik), pratinjau 0,5–0,7, tiga angka 0,7–0,8, sorotan 0,9–1,5 detik. Lebih lambat hanya bila ratusan pesanan terjanji sudah tiba tetapi belum
  terisi: daftar barang 2,5–6 → 4–7 detik. **Target ≤ 2 detik untuk checkout belum bisa dibuktikan di mesin ini**; ukur ulang di mesin yang longgar.
- Uji server 837 lulus (12 uji baru `test_GB_G5-B_hak.py`; 584 di antaranya sesudah digabung dengan ujung bersama `3b53bfbf`); uji layar 35 lulus. Putaran 1–3: uji server 354 + 286 dan uji layar 42 lulus.
- Peramban 1366 px dan HP 390 px (putaran 1–3): pembagian jumlah tertulis sampai rincian pesanan; tiga angka 285 barang sama dengan stok gudang per kota.
- Penjaga: `alokasi_pesanan`, `doc_fence`, `pintu_status`, `atomic_claim`, `ui_baku`, `line_scope`, `to_list_bound`, `config_fallback` lulus. Merah, tanpa menyebut
  berkas putaran ini: `auth_coverage`, `entity_label`, `no_secrets`, `numeric_bounds`, `qty_dual`, `ref_unlink`, `ui_standard`.
## Dampak ke fitur lain
- `/api/pos/*` menolak pelanggan di luar cakupan sales dan tidak menampilkan barang khusus pelanggan/sales lain; "Produk Terlaris" tidak lagi menghitung
  sample dan pengganti retur, nilai rupiahnya tidak dikirim. `POST /api/pos/featured/{id}` tetap berjalan.
- Berkas di luar wilayah inti: `OrderBrief`, `SpecialOrderItemsEditor`, `ProductSelect`, `PantoneFinder`, `KNMultiSelect`, `MobileMdApp/Products`, `StockFigures`,
  `AtpDetailPanel`, `return_qc2_transit.py`, `dashboard.py`, `ai_tools.py`; putaran 4 juga jalur QC, makloon, antar-PT, pindah gudang, sampel, dan batal pesanan.
## Keputusan
- Sorotan Etalase jadi menu sendiri (tab Produk & Harga penuh); Finance berizin sama dengan Manajer. Stok PT lain tidak dijumlahkan ke "Tersedia".
- Putaran 4: yang menunggu persetujuan lot toko tidak menahan lot lain; beberapa pemilik janji atas satu kedatangan dilayani menurut waktu mengikat. ATP
  tidak berubah ("menunggu" di sana hanya yang barangnya belum ada). Roll bebas yang tidak dijanjikan tetap menunggu pekerjaan "Barang Pending Siap".
- Pesanan yang melebihi pasokan tidak ditolak, hanya disebut. Yang sudah terikat tidak direbut pesanan yang lebih tua; yang belum terikat antre menurut umur.
## Belum
- **Usulan:** harga khusus per lokasi belum ada di mesin harga; perlu keputusan letaknya di antara harga khusus, pelanggan, PT, dan umum.
- Sekitar 180 dari 285 barang di data uji belum punya warna (kebanyakan nomor warna pemasok); perlu dicocokkan MD.
