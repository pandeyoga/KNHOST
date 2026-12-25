# G5-B — Etalase sales: sorotan yang bisa diatur, titik warna, info stok tiga angka
Status: **selesai dengan catatan** (menunggu tinjauan), putaran 6. Dasar `cd59aec9`, cabang `kerja/G5-B`.
## Yang berubah bagi pengguna
- **Sorotan Etalase** (menu baru di Penjualan; komputer dan HP): bagian bernama per PT ("Produk fokus", "Promo akhir tahun"), pilih banyak barang
  sekaligus, urutan, catatan per barang, mulai–sampai, aktif/mati. Produk Terlaris tetap otomatis. Barang unggulan yang lama muncul sebagai bagian "Sorotan".
- Deretan di kasir dan katalog HP memakai **harga yang berlaku** untuk pelanggan itu. **Titik warna** di semua tempat memilih barang dan di keranjang. Tab baru **Pustaka Warna › Cocokkan Warna**: saran diterima satu klik, atau pilih lain.
- **Info stok tiga angka** di rincian barang (komputer dan HP): Tersedia, Dipesan, Akan datang yang masih bebas beserta tanggalnya; rincian per kota dan per kedatangan.
- **Barang yang akan datang tidak dijanjikan dua kali.** **Pesan dari yang akan datang** memesan paling banyak yang masih bebas; mengetik lebih
  tetap boleh dan layar menulis pembagiannya ("400 yd dari kedatangan, 200 yd belum ada pasokannya (perlu dibeli)").
- **Janji mengikuti barangnya.** PO ditutup kurang, batal, atau ditolak periksa mutu: bagiannya kembali "belum ada pasokannya", pesanan lain tidak tersentuh,
  dan salesnya mendapat "Pasokan pesanan berkurang". Barang yang sedang diperiksa atau dipindah ke gudang simpan tetap milik pesanannya.
- **Barang yang sudah dijanjikan hanya untuk pemilik janjinya** (putaran 4–5). Begitu tiba, bagian itu pindah dari "Tersedia" ke "Dipesan" dan tidak bisa
  diambil pekerjaan lain mana pun: "Roll RL-… sudah dijanjikan ke KSC/SO-…. Pilih roll lain." Yang meminta per jumlah memakai yang bebas saja.
- **Kain cacat tetap boleh ditahan atau dikembalikan ke pemasok.** Layarnya menyebut dulu pesanan yang terdampak; janjinya pindah dan salesnya dikabari sekali.
- **Roll yang bebas lewat jalan apa pun langsung menjadi hak Pending tertua** (putaran 6: juga dari order makloon batal, penyisihan dilepas, dan retur), jadi
  pesanan baru tidak mendahului. Yang menekan tidak menunggu pembagiannya; layar menulis "Barangnya sedang dibagikan ke N pesanan yang menunggu."
- **Lepas Reservasi Sebagian menanyakan "Untuk pesanan"** (putaran 6): bawaannya pesanan yang menunggu paling lama, disebut namanya sebelum disimpan; atau pilih
  pesanan yang mendesak, dan rollnya langsung ke sana. Sales pesanan yang terlewati dikabari sekali. Selama ada yang lain menunggu, rollnya tidak kembali ke pesanan asal.
## Cara kerjanya
- `services/pasokan_bebas.py` = satu hitungan terikat/bebas **per jumlah**: tautan permintaan pembelian dulu, lalu antrean kekurangan pesanan mengambil
  kedatangan paling awal. `services/stok_sales.py` = tiga angka; "Tersedia" dari `alokasi_pesanan.stok_layak`, sama dengan yang bisa dicadangkan.
- Saat pesanan disimpan, bagian kedatangannya dicatat di `backorders[].kedatangan` di bawah kunci per barang dan PT, lalu didahulukan di semua hitungan.
- `services/hak_roll.py` = satu pintu "roll ini boleh dipakai siapa". Bagiannya **dihitung** dari janji dan roll yang ada (tidak ada tanda di roll), diperiksa
  sekali lagi sesudah diambil, dan memakai satu aturan kelayakan (PT, mutu, kota, penyisihan, asal retur, lot): `alokasi_pesanan.layak`.
- `alokasi_pesanan.kedatangan_berubah` / `bagikan_ulang` / `barang_berubah` menyegarkan ikatan semua yang menunggu barang itu setiap pasokan atau roll berubah.
- Putaran 6: `services/pembagian.py` = satu tempat membagikan. Kaitnya di `roll_state.transition` menuju Tersedia dan `rebuild_balance`, niatnya (`bagi_pending`)
  ditulis sebelum rollnya bebas, dibagikan sesudah permintaannya dijawab. `services/lepas_reservasi.py` = melepas dan mengalihkan, dilanjutkan bila server mati.
  `backorders[].stok_sejak` = pesanan yang rollnya dilepas orang tidak mengambilnya lagi selama belum ada barang baru.
- `GET /api/stock/figures/{id}` memuat `sales`. Koleksi `etalase_bagian`; rute `/api/etalase/*`, `GET /api/pos/sections`; izin `etalase.view` / `etalase.update`.
- Pengisian Pending menyimpan niat (`services/niat.py`, jenis `backorder_fill`), jadi server yang mati di tengahnya dilanjutkan atau dilepas tanpa dobel.
- Penjaga `verify_hak_roll.py` (INV-JANJI-01) menemukan setiap tulisan yang mengambil roll bebas tanpa bertanya ke `hak_roll`, juga lewat nama lain, impor
  langsung, dan skrip; putaran 6 juga menolak penyisihan yang dihapus tanpa menawarkan rollnya.
## Bukti uji
- **Putaran 6, gagal dulu di MongoDB asli, lalu lulus.** Dua pesanan batal dan pesanan baru datang bersamaan: B yang lama menunggu 0 dan pesanan baru 100
  → 27 dari 27 kali B 250, 100, 50 dan pesanan baru 0. Tertua sedang dibuka orang: dilewati → haknya tetap, terisi begitu kuncinya lepas. Lepas untuk pesanan
  mendesak bersamaan dengan pesanan baru, pekerjaan berkala, dan orang kedua: 29 dari 29 sampai ke pesanan yang dituju. Penyisihan dilepas, order makloon batal, dan
  pindahan antar-PT batal: 0 → sampai ke yang menunggu. Toko "tunggu satu lot": 17 kasus.
- Server dimatikan di 19 titik (batal, lepas untuk pesanan, lepas bawaan), lalu dinyalakan lagi: roll = saldo = mutasi = pesanan dan penerimanya benar di
  semuanya. Mati di antara dua roll yang dilepas: B terisi dua kali (100 lalu 150), jadi kabarnya juga dua. Uji acak 4 × 45 langkah: 0 temuan.
- Kueri di dalam permintaan batal pada 0, 1, 10, 40 pesanan menunggu: 163, 394, 1.443, 4.884 → 204, 269, 253, 207. Pembagiannya di latar.
- **Putaran 1–5:** tahan jumlah, WIP, perbaikan, dan bahan makloon yang memakan janji ditolak dengan nomor pesanannya; tahan roll, retur, opname, koreksi, potong
  uji boleh, dan yang berkurang tepat sebesar itu dengan satu kabar. Uji acak 304 putaran: 0 temuan. Uji server 1.291 dari 1.292, uji layar 58.
- Kecepatan: checkout 1 barang 11–12 → 4–5 detik pada 2.000 pesanan menunggu, di mesin yang sangat sibuk. **Target ≤ 2 detik belum terbukti**; dilanjutkan G5-D.
- Versi gabungan (G2-C r3, G3-C r5, G4-A r4, G4-B r2, G1-H r7): uji server 299 lulus (8 berkas unit ini, 5 tetangga), uji layar 35 lulus. Jendela Lepas Reservasi
  (1366 dan 390 px) dan kabar "sedang dibagikan" dilihat di peramban. Penjaga lulus: `hak_roll` (uji diri 55 kasus), `alokasi_pesanan`, `atomic_claim`,
  `roll_status_writer`, `keputusan_sekali`, `auth_coverage`. `doc_fence` merah satu baris milik G2-C (`sample_orders.resubmit_payment`).
## Dampak ke fitur lain
- `/api/pos/*` menolak pelanggan di luar cakupan sales dan tidak menampilkan barang khusus pelanggan/sales lain; "Produk Terlaris" tidak menghitung sample dan
  pengganti retur. `POST /api/pos/featured/{id}` tetap berjalan.
- Berkas di luar wilayah inti: jalur QC, makloon, antar-PT, pindah gudang, sampel, batal, tahan stok, WIP, perbaikan, retur beli, opname, `roll_state`, `niat.py`.
## Keputusan
- Sorotan Etalase jadi menu sendiri; Finance berizin sama dengan Manajer. Stok PT lain tidak dijumlahkan ke "Tersedia".
- Putaran 4: yang menunggu persetujuan lot toko tidak menahan lot lain; beberapa pemilik janji atas satu kedatangan dilayani menurut waktu mengikat.
- Putaran 6: stok bebas yang cocok selalu milik yang menunggu paling lama; Admin Sales yang ingin mendahulukan pesanan lain memakai Lepas Reservasi Sebagian.
- Pesanan yang melebihi pasokan tidak ditolak, hanya disebut. Yang sudah terikat tidak direbut pesanan yang lebih tua; yang belum terikat antre menurut umur.
## Belum
- **Belum diuji:** seluruh suite pada versi gabungan (hanya uji unit ini dan 5 berkas tetangga); peran selain Admin di jendela
  Lepas Reservasi; lebih dari 40 pesanan menunggu untuk satu barang; uji acak sesudah G3-C putaran 5 masuk.
- **Usulan:** harga khusus per lokasi belum ada di mesin harga; perlu keputusan letaknya di antara harga khusus, pelanggan, PT, dan umum.
- Sekitar 180 dari 285 barang di data uji belum punya warna (kebanyakan nomor warna pemasok); perlu dicocokkan MD.
