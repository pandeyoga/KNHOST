# Urutan perbaikan

> Dibuat skrip (`python alat/pintu_resmi.py`) dari `hasil/B/putusan_paket.json`; jangan diubah dengan tangan.

Audit menemukan 1494 masalah, 250 di antaranya berat. Semua yang berat tertutup oleh **52 paket** di Tahap 0 sampai 2. Satu paket di sana adalah satu **sumber**: satu aturan yang bila dibetulkan menutup banyak masalah sekaligus.

Tahap 3 dan 4 (24 paket) mengumpulkan sisanya menurut modul. Isinya masih banyak perbaikan kecil yang berdiri sendiri, jadi jangan dibaca sebagai 24 perbaikan.

| Tahap | Isi | Paket | Berat | Sedang | Ringan |
|---|---|---|---|---|---|
| 0 | Penjaga supaya tidak bertambah | 2 | 2 | 8 | 18 |
| 1 | Stok dan uang yang salah walau dipakai biasa | 23 | 112 | 208 | 64 |
| 2 | Kejadian lapangan yang paling sering | 28 | 136 | 248 | 56 |
| 3 | Menutup pintu ganda per modul | 16 | 0 | 225 | 187 |
| 4 | Sisanya | 8 | 0 | 122 | 108 |

**Cara membaca**

* **Menunggu** hanya memuat nomor di `PINTU_RESMI.md` yang belum Anda jawab. Paketnya tetap boleh mulai, dengan saran sebagai isian awal yang bisa diubah.
* **Keputusan Anda yang dipakai** memuat nomor yang sudah dijawab. Isinya ditulis bila jawabannya berbeda dari saran.
* **Sesudah** menyebut paket yang harus selesai lebih dulu.
* **Semua** menghitung temuan audit ini dan masalah lama yang dikerjakan di paket yang sama.
* **Besar** adalah besar pekerjaannya: kecil, sedang, besar. Bukan perkiraan waktu.
* 14 temuan berat di Tahap 2 juga terasa di hari biasa (PG-007, 156, 361, 364, 417, 550, 576, 579, 602, 604, 722, 1025, 1283, 1306). Letaknya di sana karena sumbernya sama dengan kejadian lapangan, dan kebanyakan berupa tombol buntu, bukan angka yang salah.
* Setiap paket dipasang bersama pemeriksa otomatisnya. Tanpa itu paketnya belum dianggap selesai.
* Pekerjaan kecil yang menutup temuan berat dan boleh diselipkan lebih dulu: PP-09, PP-10, PP-74, PP-11, PP-22, PP-76, PP-45, PP-46, PP-49.
* Sampai paketnya terpasang, tim memakai cara di `SEMENTARA.md`. Untuk gaji Desember dan pergantian tahun, bagian gaji di sana penting dibaca sekarang.

## Ringkasan urutan

| No | Paket | Berat | Semua | Besar | Sesudah | Menunggu |
|---|---|---|---|---|---|---|
| PP-01 | Penjaga dan buku daftar pekerjaan | 0 | 0 | sedang | - | - |
| PP-02 | Tutup jalan lama yang tidak dipakai siapa pun | 2 | 28 | sedang | PP-01 | - |
| PP-03 | Surat jalan berisi roll yang benar-benar dimuat | 10 | 23 | besar | - | - |
| PP-04 | Barang datang masuk stok persis seperti yang dihitung | 7 | 23 | besar | - | - |
| PP-05 | Daftar besar tidak lagi terpotong diam-diam | 3 | 16 | sedang | - | - |
| PP-06 | Satu roll hanya punya satu pemegang | 9 | 26 | besar | - | - |
| PP-07 | Harga beli, satuan, dan gudang diisi satu cara di semua PO | 13 | 48 | besar | - | - |
| PP-08 | Harga yang disimpan adalah harga yang dipakai | 4 | 28 | sedang | - | - |
| PP-09 | Koreksi Harga berhenti menimpa pesanan | 2 | 6 | kecil | PP-08 | - |
| PP-10 | Cara bayar dan PPN toko dibaca di semua pesanan | 3 | 6 | kecil | - | - |
| PP-74 | Plafon kredit berarti sama di semua langkah | 1 | 12 | kecil | - | C30, C31 |
| PP-11 | Nilai barang masuk memakai isi PO yang sah | 2 | 5 | kecil | - | - |
| PP-12 | Isi tagihan pemasok diperiksa satu aturan | 6 | 23 | sedang | - | - |
| PP-13 | Nota debit dan uang muka selalu ditawarkan saat membayar | 4 | 7 | sedang | PP-12 | - |
| PP-14 | Satu aturan orang kedua untuk uang keluar, dan kabar untuk rekening yang diganti | 5 | 17 | sedang | - | C42 |
| PP-15 | Satu faktur, satu catatan, satu pembayaran | 8 | 24 | sedang | - | - |
| PP-16 | Retur ke pemasok lewat satu jalan | 7 | 17 | besar | PP-13 | C35 |
| PP-17 | Mutu kain tidak berubah sendiri | 4 | 9 | sedang | PP-06 | - |
| PP-18 | Opname membetulkan roll yang benar | 6 | 21 | sedang | PP-05, PP-06 | - |
| PP-19 | Satu kamus status, dibaca semua | 3 | 7 | sedang | - | - |
| PP-20 | Nomor, label, dan tag ikut rollnya | 4 | 23 | sedang | - | - |
| PP-21 | Siapa digaji bulan itu, dan dengan gaji berapa | 5 | 10 | sedang | - | - |
| PP-22 | Satu daftar hutang terbuka | 1 | 8 | kecil | - | - |
| PP-23 | Laporan grup tidak menghapus dua kali | 2 | 7 | sedang | - | - |
| PP-24 | Dokumen yang dikirim sama dengan isinya | 3 | 18 | sedang | - | C43 |
| PP-25 | Pesanan, truk, dan surat jalan selalu sama keadaannya | 8 | 35 | besar | PP-03 | - |
| PP-26 | Yang kurang bisa ditulis kurang | 8 | 23 | besar | PP-25, PP-06 | - |
| PP-27 | Pesanan bisa diubah seperti permintaan toko | 4 | 15 | sedang | - | - |
| PP-28 | Satu gerbang ke gudang, satu jalan kembali | 3 | 15 | sedang | - | C32 |
| PP-29 | HP jujur saat tanpa sinyal | 2 | 10 | sedang | - | - |
| PP-75 | Tertekan dua kali atau terputus di tengah, hasilnya tetap satu | 4 | 22 | sedang | - | - |
| PP-30 | PO yang berubah menarik semua lanjutannya | 8 | 22 | sedang | PP-07, PP-12 | - |
| PP-31 | Pesanan batal, semua yang lahir darinya ikut diputus | 2 | 12 | sedang | PP-30 | - |
| PP-32 | Pesanan khusus diubah dan dibatalkan utuh | 9 | 25 | besar | PP-30 | - |
| PP-33 | Harga pesanan khusus dikunci hanya bila semuanya siap | 6 | 18 | sedang | PP-10 | - |
| PP-34 | Motif dan barang khusus punya satu pemilik yang jelas | 4 | 14 | sedang | PP-32 | - |
| PP-76 | Gambar yang dicetak pemasok adalah versi yang disetujui | 2 | 5 | kecil | PP-34 | - |
| PP-35 | Yang disetujui adalah yang dilihat | 5 | 17 | sedang | - | - |
| PP-36 | Stok tidak bertambah atau berkurang tanpa alasan dan batas | 5 | 18 | sedang | PP-06 | C36 |
| PP-37 | Roll dibagi ke pesanan dengan satu saringan | 3 | 10 | sedang | PP-17 | - |
| PP-38 | Mutu barang datang diputus per roll di SPK | 5 | 13 | sedang | PP-17, PP-05 | - |
| PP-39 | Makloon, perbaikan, dan produksi tercatat utuh dan bisa dibatalkan | 8 | 17 | besar | PP-04, PP-26 | - |
| PP-40 | Retur pelanggan tuntas sampai rak dan pembukuan | 4 | 16 | sedang | PP-06, PP-20 | C34 |
| PP-41 | Uang yang tercatat selalu bisa dibatalkan dari dokumennya | 10 | 22 | besar | - | - |
| PP-42 | Baris mutasi bank mencari catatannya dulu | 7 | 16 | sedang | - | - |
| PP-43 | Setiap uang pelanggan punya satu kwitansi | 4 | 18 | sedang | PP-42 | - |
| PP-44 | Uang pelanggan dikembalikan sekali, dengan satu batas | 4 | 11 | sedang | PP-43, PP-41 | - |
| PP-45 | Buku besar dan saldo rekening tidak bisa berjalan sendiri | 3 | 9 | kecil | PP-41 | - |
| PP-46 | Faktur pajak batal bersama dokumennya | 3 | 14 | kecil | PP-12 | C33 |
| PP-47 | Yang disetujui pasti terbayar di gaji | 9 | 19 | besar | PP-21 | - |
| PP-48 | Antar-PT: uang dan barang saling tahu | 4 | 9 | sedang | PP-41 | - |
| PP-49 | Denda yang sudah disepakati tidak ditimpa | 1 | 4 | kecil | - | - |
| PP-50 | Absen melewati tengah malam | 1 | 11 | sedang | - | - |
| PP-51 | Gudang: penerimaan dan rak | 0 | 40 | sedang | PP-04 | - |
| PP-52 | Gudang: stok, tahan, potong, pindah | 0 | 44 | sedang | PP-06, PP-18, PP-36 | C37 |
| PP-53 | Kirim: perjalanan, mobil, ongkir | 0 | 26 | sedang | PP-25, PP-15 | - |
| PP-54 | Penjualan dan pelanggan | 0 | 44 | sedang | PP-28, PP-27 | - |
| PP-55 | Barang, satuan, dan harga | 0 | 36 | sedang | PP-08 | - |
| PP-56 | Pesanan khusus, R&D, desain, pemasaran | 0 | 42 | sedang | PP-32, PP-33, PP-34 | C40 |
| PP-57 | Pembelian dan pemasok | 0 | 26 | sedang | PP-07, PP-30, PP-16, PP-35 | C41 |
| PP-58 | Mutu, makloon, produksi | 0 | 20 | sedang | PP-38, PP-39 | C38 |
| PP-59 | Retur pelanggan | 0 | 25 | sedang | PP-40 | C43 |
| PP-60 | Piutang dan penagihan | 0 | 21 | sedang | PP-43, PP-44 | - |
| PP-61 | Hutang dan aset | 0 | 16 | kecil | PP-12, PP-13 | C39 |
| PP-62 | Kas dan bank | 0 | 9 | sedang | PP-42, PP-45 | - |
| PP-63 | Pembukuan, pajak, antar-PT | 0 | 15 | sedang | PP-48, PP-23 | - |
| PP-64 | SDM | 0 | 27 | sedang | PP-47, PP-21 | - |
| PP-65 | RFID, alat pindai, printer | 0 | 10 | sedang | PP-20 | - |
| PP-66 | Pengaturan, akun, dokumen | 0 | 12 | kecil | PP-24, PP-02 | - |
| PP-67 | Satu nama angka, satu rumus | 0 | 29 | besar | PP-19, PP-05, PP-22 | - |
| PP-68 | Satu daftar tunggu dan satu kabar per langkah | 0 | 77 | besar | PP-35 | - |
| PP-69 | Satu nama untuk satu hal | 0 | 76 | sedang | PP-01 | - |
| PP-77 | Satu cara mencari di semua kotak cari | 0 | 8 | sedang | - | - |
| PP-70 | Foto surat jalan yang tebal terbaca utuh | 0 | 16 | besar | - | - |
| PP-71 | Gerbang RFID bisa dipercaya sebelum dipakai harian | 0 | 15 | besar | - | - |
| PP-72 | Layar gudang dan kirim untuk pesanan besar | 0 | 44 | besar | PP-03, PP-25 | - |
| PP-73 | Tanya KN dan laporan siap pakai menjawab sama dengan layarnya | 0 | 62 | besar | PP-67 | - |

## Tahap 0. Penjaga supaya tidak bertambah

Dikerjakan paling dulu. Tanpa ini, setiap perbaikan bisa melahirkan pintu baru.

### PP-01. Penjaga dan buku daftar pekerjaan

* **Sumbernya:** Belum ada mesin yang menahan pintu kedua, dan belum ada daftar pekerjaan yang bisa dicari.
* **Yang dirasakan sesudahnya:** Belum terasa di layar. Tetapi perbaikan berikutnya tidak lagi menambah pintu baru.
* **Modul lain yang ikut terdampak:** Semua modul
* **Sesudah:** -. **Menunggu keputusan:** -. **Besar:** sedang
* **Keputusan Anda yang dipakai:** P1, P2, P3, P4.
* **Pemeriksa otomatisnya:** Delapan pemeriksa di PENCEGAHAN.md dipasang sebagai penahan, dengan angka hari ini sebagai batas atas yang hanya boleh turun

### PP-02. Tutup jalan lama yang tidak dipakai siapa pun

* **Sumbernya:** Jalan lama tidak ditutup saat jalan barunya dibuat. 117 masih menerima perintah dengan aturan yang lebih longgar.
* **Yang dirasakan sesudahnya:** Tidak ada yang berubah di layar, kecuali tombol Sinkronkan di Buku Besar hilang. Stok dan pengaturan tidak bisa lagi diubah lewat jalan belakang.
* **Menutup 28 temuan** (2 berat, 8 sedang, 18 ringan).
  * Berat: PG-271, 574
  * Sedang dan ringan: PG-038, 042, 045, 047, 112, 119, 160, 164, 165, 192, 226, 249, 407, 434, 545, 572, 583, 596, 597, 598, 668, 670, 673, 678, 862, 1134
* **Modul lain yang ikut terdampak:** Gudang, penjualan, desain, pembelian, pengaturan, SDM, pembukuan
* **Sesudah:** PP-01. **Menunggu keputusan:** -. **Besar:** sedang
* **Pemeriksa otomatisnya:** Jumlah jalan yang tidak dipanggil layar atau alat hanya boleh turun

## Tahap 1. Stok dan uang yang salah walau dipakai biasa

Salahnya terjadi tanpa kejadian khusus, atau cukup karena memilih tombol yang lain.

### PP-03. Surat jalan berisi roll yang benar-benar dimuat

* **Sumbernya:** Isi surat jalan dihitung sistem dari semua roll yang sudah diambil, bukan dari roll yang dicek muat ke truk itu.
* **Yang dirasakan sesudahnya:** Satu truk, satu daftar roll, satu surat jalan. Truk besok tidak ikut terbit. Kalau satu barang belum boleh jalan, tidak ada satu roll pun yang keluar.
* **Menutup 23 temuan** (10 berat, 11 sedang, 2 ringan).
  * Berat: PG-359, 373, 410, 918, 976, 977, 978, 979, 981, 1426
  * Sedang dan ringan: PG-375, 396, 398, 744, 947, 983, 984, 986, 987, 1018, 1167, 1386, 1428
* **Modul lain yang ikut terdampak:** Penjualan, makloon, pindah gudang, alat pindai, piutang
* **Sesudah:** -. **Menunggu keputusan:** -. **Besar:** besar
* **Keputusan Anda yang dipakai:** A08, A23.
* **Pemeriksa otomatisnya:** Uji: roll di surat jalan sama dengan roll yang dipindai, untuk tiga truk, dua orang bersamaan, dan server mati di tengah

### PP-04. Barang datang masuk stok persis seperti yang dihitung

* **Sumbernya:** Satu penutup penerimaan dipakai dua cara lama dan baru, dengan isian berbeda. Yang diketik dan yang dipindai tidak dijumlah, dan gudangnya diambil dari PO.
* **Yang dirasakan sesudahnya:** 250 yard yang datang menjadi 250 yard di stok, di gudang yang benar. Kurang berapa pun, petugas melapor kendala, dari cara menghitung mana pun. Sisanya otomatis menunggu kiriman berikutnya. Roll yang dipindai rekan di saat terakhir ikut masuk.
* **Menutup 23 temuan** (7 berat, 16 sedang, 0 ringan).
  * Berat: PG-262, 263, 264, 265, 267, 268, 270
  * Sedang dan ringan: PG-275, 276, 282, 285, 286, 288, 290, 291, 882, 883, 886, 887, 889, 890, 899, 1410
* **Modul lain yang ikut terdampak:** Pembelian, mutu, hutang, stok
* **Sesudah:** -. **Menunggu keputusan:** -. **Besar:** besar
* **Keputusan Anda yang dipakai:** A01, C14, C15. C14: Berapa pun kurangnya, petugas melapor kendala.
* **Pemeriksa otomatisnya:** Uji: enam cara menghitung menghasilkan stok, PO, dan pembukuan yang sama; 98 dari 100 diminta lapor kendala di keenamnya; dua petugas bersamaan

### PP-05. Daftar besar tidak lagi terpotong diam-diam

* **Sumbernya:** Banyak bacaan berhenti di 500, 1.000, atau 20.000 baris. Peringatannya hanya tertulis di catatan server.
* **Yang dirasakan sesudahnya:** Barang datang 600 roll diperiksa semuanya. Opname gudang besar memuat semua roll dan tidak membuat aplikasi berhenti.
* **Menutup 16 temuan** (3 berat, 7 sedang, 6 ringan).
  * Berat: PG-873, 912, 913
  * Sedang dan ringan: PG-195, 237, 354, 399, 401, 659, 694, 746, 1118, 1162, 1220, 1301, 1357
* **Modul lain yang ikut terdampak:** Mutu, stok, persetujuan, laporan, Tanya KN
* **Sesudah:** -. **Menunggu keputusan:** -. **Besar:** sedang
* **Pemeriksa otomatisnya:** Bacaan yang menentukan stok, uang, atau putusan wajib lengkap atau gagal dengan pesan

### PP-06. Satu roll hanya punya satu pemegang

* **Sumbernya:** Pesanan, tahanan, perbaikan, retur, dan sisihan masing-masing menandai roll sendiri, dan tidak semuanya melihat tanda yang lain.
* **Yang dirasakan sesudahnya:** Kain yang masih dicelup, ditahan, atau menunggu keputusan retur tidak bisa dijual. Roll yang dijanjikan ke satu toko tidak bisa diambil bagian lain. Kartu roll menyebut siapa yang memegangnya.
* **Menutup 26 temuan** (9 berat, 15 sedang, 2 ringan).
  * Berat: PG-309, 411, 412, 413, 415, 416, 441, 911, 923
  * Sedang dan ringan: PG-316, 317, 318, 319, 321, 335, 428, 431, 450, 735, 849, 924, 926, 956, 958, 1007, 1047
* **Modul lain yang ikut terdampak:** Penjualan, mutu, perbaikan, produksi, retur, antar-PT
* **Sesudah:** -. **Menunggu keputusan:** -. **Besar:** besar
* **Keputusan Anda yang dipakai:** A04, A24.
* **Pemeriksa otomatisnya:** Status roll hanya boleh ditulis satu tempat, dan setiap penulis wajib menyebut pemegangnya

### PP-07. Harga beli, satuan, dan gudang diisi satu cara di semua PO

* **Sumbernya:** Tiga tempat merakit PO sendiri-sendiri. Yang tidak diketahui diisi tebakan: harga jual, satuan pemasok, gudang pertama.
* **Yang dirasakan sesudahnya:** PO dari permintaan, penawaran, kontrak, dan Tanya KN membuka form yang sama dan sudah terisi benar. Harga yang tidak diketahui kosong, tidak ditebak. Barang yang sudah dipesan tidak dibeli dua kali.
* **Menutup 48 temuan** (13 berat, 24 sedang, 11 ringan).
  * Berat: PG-198, 200, 202, 203, 204, 205, 209, 805, 807, 809, 810, 811, 1280
  * Sedang dan ringan: PG-216, 217, 218, 219, 220, 227, 228, 229, 230, 231, 232, 233, 234, 235, 241, 246, 251, 254, 256, 819, 825, 827, 829, 830, 834, 835, 837, 861, 863, 864, 865, 866, 1288, 1297, 1322
* **Modul lain yang ikut terdampak:** Penerimaan, hutang, stok yang akan datang, pesanan khusus, Tanya KN
* **Sesudah:** -. **Menunggu keputusan:** -. **Besar:** besar
* **Keputusan Anda yang dipakai:** A19, A20.
* **Pemeriksa otomatisnya:** Uji: PO yang sama dari sepuluh pintu menghasilkan harga, satuan, gudang, dan termin yang sama; kode yang memakai harga jual untuk membeli ditolak

### PP-08. Harga yang disimpan adalah harga yang dipakai

* **Sumbernya:** Mulai berlakunya harga dicatat dengan dua cara, dan harga PT diam-diam menang atas harga umum.
* **Yang dirasakan sesudahnya:** Harga yang diganti langsung dipakai di pesanan berikutnya. Setiap layar menulis harga mana yang berlaku. Harga di bawah harga pokok diperingatkan dan diminta alasannya. Menggabung barang tidak menghilangkan harga toko.
* **Menutup 28 temuan** (4 berat, 19 sedang, 5 ringan).
  * Berat: PG-072, 073, 074, 764
  * Sedang dan ringan: PG-014, 036, 040, 041, 081, 082, 083, 084, 085, 086, 087, 088, 090, 105, 107, 108, 757, 766, 767, 768, 769, 770, 771, 772
* **Modul lain yang ikut terdampak:** Penjualan, POS, pesanan khusus, sample, label
* **Sesudah:** -. **Menunggu keputusan:** -. **Besar:** sedang
* **Keputusan Anda yang dipakai:** A13, A14, C16. C16: Diperingatkan dan minta alasan.
* **Pemeriksa otomatisnya:** Uji: ganti harga dari tiap layar pada hari yang sama, lalu cek harga di pesanan

### PP-09. Koreksi Harga berhenti menimpa pesanan

* **Sumbernya:** Koreksi Harga menulis ulang harga pesanan langsung, dan memeriksa daftar faktur lama yang selalu kosong.
* **Yang dirasakan sesudahnya:** Harga pesanan hanya berubah lewat Ubah pesanan, dengan persetujuan dan kabar ke sales.
* **Menutup 6 temuan** (2 berat, 2 sedang, 2 ringan).
  * Berat: PG-008, 009
  * Sedang dan ringan: PG-730, 747, 753, 754
* **Modul lain yang ikut terdampak:** Piutang, faktur pajak, insentif
* **Sesudah:** PP-08. **Menunggu keputusan:** -. **Besar:** kecil
* **Keputusan Anda yang dipakai:** A13.
* **Pemeriksa otomatisnya:** Harga di pesanan hanya boleh ditulis satu tempat

### PP-10. Cara bayar dan PPN toko dibaca di semua pesanan

* **Sumbernya:** Pesanan membaca cara bayar bawaan PT, bukan yang diisi di kartu toko. Pilihan tanpa PPN hanya ada di kasir.
* **Yang dirasakan sesudahnya:** Toko tunai mendapat pesanan tunai. Uang muka pesanan khusus diatur per PT dan bisa dibedakan per pelanggan, jadi toko bayar di muka tidak lagi berhenti di tengah.
* **Menutup 6 temuan** (3 berat, 3 sedang, 0 ringan).
  * Berat: PG-005, 048, 1261
  * Sedang dan ringan: PG-023, 024, 060
* **Modul lain yang ikut terdampak:** Pesanan khusus, piutang
* **Sesudah:** -. **Menunggu keputusan:** -. **Besar:** kecil
* **Keputusan Anda yang dipakai:** C06. C06: Pengaturan uang muka pesanan khusus: bawaan per PT, bisa ditetapkan lain per pelanggan (wajib dengan persen, atau tidak wajib).
* **Pemeriksa otomatisnya:** Uji: ubah cara bayar di kartu toko, lalu buat pesanan dari enam pintu

### PP-74. Plafon kredit berarti sama di semua langkah

* **Sumbernya:** Angka nol di plafon dibaca sebagai tanpa batas. Plafonnya hanya diperiksa saat pesanan baru dibuat, dan izin lewat plafon tidak menyebut sampai nilai berapa.
* **Yang dirasakan sesudahnya:** Toko yang plafonnya dinolkan benar-benar berhenti utang. Pesanan yang ditambah atau dibuat bersamaan tetap ketahuan bila melewati plafon.
* **Menutup 12 temuan** (1 berat, 7 sedang, 4 ringan).
  * Berat: PG-1268
  * Sedang dan ringan: PG-044, 050, 052, 053, 061, 062, 1255, 1258, 1270, 1271, 1272
* **Modul lain yang ikut terdampak:** Penjualan, pelanggan, piutang, pesanan khusus
* **Sesudah:** -. **Menunggu keputusan:** C30, C31. **Besar:** kecil
* **Pemeriksa otomatisnya:** Setiap langkah yang menaikkan nilai atau melepas pesanan wajib menanyakan plafon ke satu tempat

### PP-11. Nilai barang masuk memakai isi PO yang sah

* **Sumbernya:** Penerimaan membaca harga yang masih menunggu persetujuan, dan menghitung ulang satuan dengan aturan hari itu.
* **Yang dirasakan sesudahnya:** Barang masuk bernilai sesuai PO yang disetujui, walau harga atau isi per roll sedang diubah.
* **Menutup 5 temuan** (2 berat, 2 sedang, 1 ringan).
  * Berat: PG-266, 765
  * Sedang dan ringan: PG-093, 094, 114
* **Modul lain yang ikut terdampak:** Pembelian, harga pokok, hutang
* **Sesudah:** -. **Menunggu keputusan:** -. **Besar:** kecil
* **Pemeriksa otomatisnya:** Uji: terima barang saat perubahan PO menunggu, lalu ditolak; nilai stok tidak berubah

### PP-12. Isi tagihan pemasok diperiksa satu aturan

* **Sumbernya:** Tagihan barang, jasa makloon, kampanye, dan biaya punya pemeriksa sendiri-sendiri. Diskon PO tidak ikut, PPN tidak dibatasi, dan barang yang belum datang bisa ditagih penuh.
* **Yang dirasakan sesudahnya:** Tagihan dari PO terisi diskon dan PPN yang benar. PPN yang salah ketik ditolak. Barang yang belum datang tidak menjadi hutang. Tagihan yang cocok boleh disahkan satu orang berapa pun nilainya; yang berselisih menunggu, dan penyetujunya selalu melihat selisihnya.
* **Menutup 23 temuan** (6 berat, 10 sedang, 7 ringan).
  * Berat: PG-512, 513, 517, 533, 1107, 1109
  * Sedang dan ringan: PG-236, 527, 528, 531, 532, 534, 542, 543, 1116, 1117, 1119, 1120, 1127, 1131, 1132, 1133, 1352
* **Modul lain yang ikut terdampak:** Pembelian, makloon, pemasaran, pajak
* **Sesudah:** -. **Menunggu keputusan:** -. **Besar:** sedang
* **Keputusan Anda yang dipakai:** A18, C12. C12: Satu orang boleh mengesahkan tagihan yang cocok, tanpa batas nilai.
* **Pemeriksa otomatisnya:** Uji: tagihan yang sama dari enam pintu ditolak atau diterima dengan alasan yang sama

### PP-13. Nota debit dan uang muka selalu ditawarkan saat membayar

* **Sumbernya:** Potongan disiapkan di dua tempat: uang muka hanya di bayar langsung, nota debit hanya di kontrabon.
* **Yang dirasakan sesudahnya:** Dari mana pun dibayar, layar menunjukkan uang muka dan barang yang sudah diretur, lalu memotongnya. Potongan yang salah bisa ditarik.
* **Menutup 7 temuan** (4 berat, 2 sedang, 1 ringan).
  * Berat: PG-511, 519, 521, 816
  * Sedang dan ringan: PG-522, 1123, 1129
* **Modul lain yang ikut terdampak:** Pembelian, retur ke pemasok
* **Sesudah:** PP-12. **Menunggu keputusan:** -. **Besar:** sedang
* **Pemeriksa otomatisnya:** Uji: tagihan dengan uang muka dan nota debit dibayar lewat lima pintu, kas keluarnya sama

### PP-14. Satu aturan orang kedua untuk uang keluar, dan kabar untuk rekening yang diganti

* **Sumbernya:** Batas dan orang kedua dipasang di tombolnya. Tombol yang lupa dipasangi mengeluarkan uang berapa pun.
* **Yang dirasakan sesudahnya:** Uang keluar di atas batas selalu menunggu orang kedua, dari layar mana pun. Rekening pemasok yang diganti langsung berlaku, tetapi Manajer dan Finance dikabari dan form bayar menandainya.
* **Menutup 17 temuan** (5 berat, 10 sedang, 2 ringan).
  * Berat: PG-154, 507, 510, 806, 1364
  * Sedang dan ringan: PG-027, 477, 544, 584, 585, 600, 836, 845, 1128, 1138, 1160, 1359
* **Modul lain yang ikut terdampak:** Pemasaran, aset, hutang, pajak, antar-PT, penjualan
* **Sesudah:** -. **Menunggu keputusan:** C42. **Besar:** sedang
* **Keputusan Anda yang dipakai:** A25, C08. C08: Rekening langsung berlaku. Manajer dan Finance dikabari, dan form bayar menandai rekening yang baru diganti.
* **Pemeriksa otomatisnya:** Kode yang mengeluarkan kas tanpa bertanya ke aturan orang kedua ditolak

### PP-15. Satu faktur, satu catatan, satu pembayaran

* **Sumbernya:** Ongkir, biaya masuk, tagihan biaya, dan draf bulanan memeriksa nomor faktur hanya di daftarnya sendiri.
* **Yang dirasakan sesudahnya:** Faktur ekspedisi atau listrik yang sama ditolak saat dicatat kedua kali. Draf bulanan bisa dibetulkan dan tahu tagihannya sudah ada.
* **Menutup 24 temuan** (8 berat, 14 sedang, 2 ringan).
  * Berat: PG-366, 367, 368, 369, 514, 515, 877, 1106
  * Sedang dan ringan: PG-159, 299, 376, 393, 394, 405, 454, 820, 821, 988, 1001, 1002, 1033, 1110, 1308, 1358
* **Modul lain yang ikut terdampak:** Pengiriman, retur, makloon, kampanye, kas kecil
* **Sesudah:** -. **Menunggu keputusan:** -. **Besar:** sedang
* **Keputusan Anda yang dipakai:** A12, A25, C02.
* **Pemeriksa otomatisnya:** Nomor faktur dan nomor surat jalan per pemasok hanya boleh muncul sekali di seluruh sistem

### PP-16. Retur ke pemasok lewat satu jalan

* **Sumbernya:** Lima pintu melahirkan retur, tiga cara menghitung harganya, dan hanya satu yang menunggu jawaban pemasok.
* **Yang dirasakan sesudahnya:** Roll yang keluar adalah roll yang dipilih, harganya harga PO bersih, dan hutang turun sesudah pemasok setuju. Kekurangannya dibuka lagi untuk dibeli. Batas harinya diatur; yang lewat batas tetap bisa diretur dan diberi tanda.
* **Menutup 17 temuan** (7 berat, 10 sedang, 0 ringan).
  * Berat: PG-211, 212, 213, 214, 215, 817, 818
  * Sedang dan ringan: PG-242, 243, 244, 846, 847, 848, 851, 852, 854, 1061
* **Modul lain yang ikut terdampak:** Hutang, retur pelanggan, mutu, pesanan khusus
* **Sesudah:** PP-13. **Menunggu keputusan:** C35. **Besar:** besar
* **Keputusan Anda yang dipakai:** A21, C11. C11: Pengaturan batas hari, terpisah untuk pelanggan dan pemasok, dan angka itu yang tercetak. Yang lewat batas tetap bisa diretur dan hanya diberi tanda.
* **Pemeriksa otomatisnya:** Uji: roll yang sama diretur dari lima pintu, nota debitnya sama; bulan ditutup di tengah

### PP-17. Mutu kain tidak berubah sendiri

* **Sumbernya:** Ganti mutu punya satu fungsi yang benar, tetapi perbaikan, makloon, pemotongan, dan koreksi menulis mutunya sendiri.
* **Yang dirasakan sesudahnya:** Roll B tetap B dari datang sampai terkirim, dengan kode, harga, nilai, dan label yang ikut berubah. Roll pesanan yang turun mutu mengabari salesnya.
* **Menutup 9 temuan** (4 berat, 4 sedang, 1 ringan).
  * Berat: PG-336, 414, 719, 1023
  * Sedang dan ringan: PG-315, 824, 898, 970, 1062
* **Modul lain yang ikut terdampak:** Penerimaan, makloon, perbaikan, retur, penjualan
* **Sesudah:** PP-06. **Menunggu keputusan:** -. **Besar:** sedang
* **Keputusan Anda yang dipakai:** A22.
* **Pemeriksa otomatisnya:** Kolom mutu di roll hanya boleh ditulis satu tempat

### PP-18. Opname membetulkan roll yang benar

* **Sumbernya:** Opname per barang tidak tahu roll mana yang hilang, dan penerapannya tidak mengenal roll yang dipesan, dipotong, atau di luar gudang.
* **Yang dirasakan sesudahnya:** Yang dikurangi adalah roll yang tidak ada. Dua opname tidak membetulkan dua kali. Pengiriman tetap jalan tanpa membuat opname buntu.
* **Menutup 21 temuan** (6 berat, 7 sedang, 8 ringan).
  * Berat: PG-311, 312, 313, 914, 915, 916
  * Sedang dan ringan: PG-324, 325, 347, 348, 928, 929, 930, 931, 932, 934, 962, 963, 964, 971, 1328
* **Modul lain yang ikut terdampak:** Penjualan, perbaikan, pembukuan
* **Sesudah:** PP-05, PP-06. **Menunggu keputusan:** -. **Besar:** sedang
* **Keputusan Anda yang dipakai:** A03, C17.
* **Pemeriksa otomatisnya:** Uji: dua opname bersamaan, roll dikirim di tengah, roll dipesan sebagian

### PP-19. Satu kamus status, dibaca semua

* **Sumbernya:** Daftar status yang masih berjalan dan yang sudah tutup ditulis sendiri-sendiri di puluhan tempat, sebagian memakai nama yang tidak pernah ada.
* **Yang dirasakan sesudahnya:** Saran pesan menghitung PO yang baru datang sebagian. Roll dari pesanan yang gugur bisa dijual lagi. Pilihan di pengaturan lot tidak lagi menggagalkan penerimaan.
* **Menutup 7 temuan** (3 berat, 4 sedang, 0 ringan).
  * Berat: PG-206, 874, 920
  * Sedang dan ringan: PG-388, 582, 740, 1225
* **Modul lain yang ikut terdampak:** Pembelian, penerimaan, pindah gudang, Tanya KN, laporan
* **Sesudah:** -. **Menunggu keputusan:** -. **Besar:** sedang
* **Pemeriksa otomatisnya:** Nama status yang tidak ada di kamus ditolak

### PP-20. Nomor, label, dan tag ikut rollnya

* **Sumbernya:** Roll yang dipotong, kembali, atau berganti barang lahir dengan nomor baru, tetapi label dan tagnya tetap yang lama.
* **Yang dirasakan sesudahnya:** Memindai kain di rak selalu menemukan roll yang benar. Tag hanya berlaku bila chipnya sudah ditulis. Potongan yang sudah dicek bisa langsung dimuat.
* **Menutup 23 temuan** (4 berat, 13 sedang, 6 ringan).
  * Berat: PG-643, 644, 1027, 1052
  * Sedang dan ringan: PG-297, 649, 652, 653, 654, 655, 657, 660, 792, 1065, 1202, 1203, 1204, 1205, 1206, 1207, 1372, 1373, 1374
* **Modul lain yang ikut terdampak:** Retur, perbaikan, makloon, cek muat, opname, gerbang
* **Sesudah:** -. **Menunggu keputusan:** -. **Besar:** sedang
* **Pemeriksa otomatisnya:** Setiap roll baru wajib menjawab: labelnya ada, atau masuk daftar cetak

### PP-21. Siapa digaji bulan itu, dan dengan gaji berapa

* **Sumbernya:** Tanggal keluar, tanggal pindah, dan tanggal mulai gaji dibaca menurut hari tombol ditekan.
* **Yang dirasakan sesudahnya:** Yang keluar bulan lalu tidak digaji lagi, yang keluar awal bulan tetap mendapat gaji terakhirnya, kenaikan mulai bulan depan tidak dibayar bulan ini, dan yang pindah PT digaji sekali.
* **Menutup 10 temuan** (5 berat, 4 sedang, 1 ringan).
  * Berat: PG-606, 1175, 1177, 1179, 1365
  * Sedang dan ringan: PG-623, 629, 638, 1190, 1192
* **Modul lain yang ikut terdampak:** Pajak karyawan, akun pengguna
* **Sesudah:** -. **Menunggu keputusan:** -. **Besar:** sedang
* **Keputusan Anda yang dipakai:** C26.
* **Pemeriksa otomatisnya:** Uji: masuk, keluar, dan pindah di setiap tanggal; jumlah bulan yang digaji tepat satu kali

### PP-22. Satu daftar hutang terbuka

* **Sumbernya:** Lonceng, meja, dan Tanya KN menghitung jatuh tempo dan sisa hutang sendiri.
* **Yang dirasakan sesudahnya:** Yang diingatkan hanya hutang yang benar-benar jatuh tempo, dengan tanggal yang tertulis di tagihannya.
* **Menutup 8 temuan** (1 berat, 7 sedang, 0 ringan).
  * Berat: PG-518
  * Sedang dan ringan: PG-523, 535, 536, 537, 1121, 1122, 1353
* **Modul lain yang ikut terdampak:** Meja Keuangan, lonceng, Tanya KN, arus kas
* **Sesudah:** -. **Menunggu keputusan:** -. **Besar:** kecil
* **Keputusan Anda yang dipakai:** A29.
* **Pemeriksa otomatisnya:** Total hutang dari semua layar dibandingkan setiap hari

### PP-23. Laporan grup tidak menghapus dua kali

* **Sumbernya:** Penghapusan antar-PT disimpan sebagai satu baris yang ditimpa, dan usulan tangannya tidak mengurangi yang sudah otomatis.
* **Yang dirasakan sesudahnya:** Neraca grup tanggal lama tidak berubah bila hari ini ada angsuran. Tombol sarannya tidak lagi membuat neraca salah.
* **Menutup 7 temuan** (2 berat, 4 sedang, 1 ringan).
  * Berat: PG-587, 1151
  * Sedang dan ringan: PG-586, 588, 1154, 1157, 1169
* **Modul lain yang ikut terdampak:** Laporan pemilik, tutup buku
* **Sesudah:** -. **Menunggu keputusan:** -. **Besar:** sedang
* **Pemeriksa otomatisnya:** Piutang dan utang antar-PT sesudah dihapus wajib nol untuk setiap tanggal

### PP-24. Dokumen yang dikirim sama dengan isinya

* **Sumbernya:** Kirim WhatsApp membuang berkasnya, templat lama tidak dipakai mesin cetak, dan cetakan PO tidak memuat syaratnya.
* **Yang dirasakan sesudahnya:** Pelanggan menerima berkasnya. Yang diubah di templat benar-benar tercetak. PO memuat diskon, termin, gudang tujuan, dan penyetuju. Batas hari retur di surat jalan sama dengan pengaturannya.
* **Menutup 18 temuan** (3 berat, 13 sedang, 2 ringan).
  * Berat: PG-661, 662, 812
  * Sedang dan ringan: PG-663, 664, 665, 666, 675, 676, 736, 838, 839, 850, 1079, 1080, 1208, 1209, 1210
* **Modul lain yang ikut terdampak:** Penjualan, pembelian, retur, pajak
* **Sesudah:** -. **Menunggu keputusan:** C43. **Besar:** sedang
* **Keputusan Anda yang dipakai:** A29, A30, C11. C11: Pengaturan batas hari, terpisah untuk pelanggan dan pemasok, dan angka itu yang tercetak. Yang lewat batas tetap bisa diretur dan hanya diberi tanda.
* **Pemeriksa otomatisnya:** Uji: isi cetakan dibandingkan dengan isi dokumennya; kiriman tanpa berkas dianggap gagal

## Tahap 2. Kejadian lapangan yang paling sering

Barang kurang, toko berubah pikiran, truk gagal, transfer salah, orang pindah.

### PP-25. Pesanan, truk, dan surat jalan selalu sama keadaannya

* **Sumbernya:** Surat jalan, pengiriman, dan perjalanan adalah tiga catatan. Perubahan di satu tempat tidak ditulis di dua lainnya.
* **Yang dirasakan sesudahnya:** Ganti alamat sampai ke sopir dan surat jalannya. Truk yang belum berangkat tidak bisa ditulis diterima. Surat jalan yang salah selalu punya tombol batal.
* **Menutup 35 temuan** (8 berat, 27 sedang, 0 ringan).
  * Berat: PG-360, 361, 362, 363, 364, 365, 370, 371
  * Sedang dan ringan: PG-020, 372, 381, 383, 384, 385, 386, 387, 389, 390, 391, 392, 395, 982, 989, 990, 991, 992, 993, 994, 996, 998, 1000, 1003, 1004, 1269, 1331
* **Modul lain yang ikut terdampak:** Penjualan, piutang, stok, HP sopir
* **Sesudah:** PP-03. **Menunggu keputusan:** -. **Besar:** besar
* **Keputusan Anda yang dipakai:** A07, A09, A10, C01.
* **Pemeriksa otomatisnya:** Uji: ganti, gagal, kirim ulang, dan batal dari tiap pintu; ketiga catatan dibandingkan

### PP-26. Yang kurang bisa ditulis kurang

* **Sumbernya:** Setiap serah terima hanya mengenal semua atau tidak sama sekali.
* **Yang dirasakan sesudahnya:** Terima, muat, serahkan, dan kembali dicatat per roll: ada, tidak ada, rusak. Toko hanya ditagih yang diterimanya. Roll yang tertinggal menjadi tugas orang yang memegangnya.
* **Menutup 23 temuan** (8 berat, 12 sedang, 3 ringan).
  * Berat: PG-358, 876, 917, 919, 973, 975, 1022, 1028
  * Sedang dan ringan: PG-283, 329, 331, 349, 445, 745, 853, 888, 938, 941, 942, 965, 966, 1046, 1146
* **Modul lain yang ikut terdampak:** Pengiriman, pindah gudang, makloon, perbaikan, retur, piutang
* **Sesudah:** PP-25, PP-06. **Menunggu keputusan:** -. **Besar:** besar
* **Keputusan Anda yang dipakai:** A10, A23, C04, C05.
* **Pemeriksa otomatisnya:** Setiap layar serah terima wajib punya jawaban tidak ada

### PP-27. Pesanan bisa diubah seperti permintaan toko

* **Sumbernya:** Boleh tidaknya berubah dinilai untuk seluruh pesanan, dan pembelian per roll tidak punya cara mengurangi roll.
* **Yang dirasakan sesudahnya:** Toko mengurangi 5 roll, atau hanya kiriman lusa, langsung bisa diajukan. Permintaan yang menunggu terlihat oleh gudang dan tidak mati karena satu pindaian.
* **Menutup 15 temuan** (4 berat, 9 sedang, 2 ringan).
  * Berat: PG-007, 721, 722, 1253
  * Sedang dan ringan: PG-031, 032, 033, 034, 742, 743, 748, 752, 1256, 1259, 1260
* **Modul lain yang ikut terdampak:** Gudang, pengiriman, piutang
* **Sesudah:** -. **Menunggu keputusan:** -. **Besar:** sedang
* **Keputusan Anda yang dipakai:** A13, C04.
* **Pemeriksa otomatisnya:** Uji: kurang, tambah, dan ganti pada setiap tahap, per kiriman

### PP-28. Satu gerbang ke gudang, satu jalan kembali

* **Sumbernya:** Pesanan masuk gudang dari 13 pemicu dengan syarat berbeda, dan Lepas reservasi mengembalikannya ke keadaan yang tidak punya jalan keluar.
* **Yang dirasakan sesudahnya:** Pesanan yang belum disetujui atau sedang diajukan batal tidak pernah sampai ke gudang. Melepas roll tidak mematikan pesanan.
* **Menutup 15 temuan** (3 berat, 11 sedang, 1 ringan).
  * Berat: PG-002, 006, 718
  * Sedang dan ringan: PG-010, 011, 019, 025, 026, 028, 037, 726, 1008, 1090, 1257, 1263
* **Modul lain yang ikut terdampak:** Pesanan khusus, piutang, gudang
* **Sesudah:** -. **Menunggu keputusan:** C32. **Besar:** sedang
* **Keputusan Anda yang dipakai:** A15, C19.
* **Pemeriksa otomatisnya:** Hanya satu tempat yang boleh membuat tugas ambil; setiap keadaan pesanan wajib punya jalan maju dan jalan batal

### PP-29. HP jujur saat tanpa sinyal

* **Sumbernya:** Layar berkata akan dikirim nanti, tetapi sebagian besar tombol sopir dan gudang tidak masuk antrean.
* **Yang dirasakan sesudahnya:** Serah terima, foto, dan gagal kirim tersimpan di HP dan terkirim sendiri. Yang tidak boleh ditunda langsung berkata tidak bisa.
* **Menutup 10 temuan** (2 berat, 4 sedang, 4 ringan).
  * Berat: PG-974, 980
  * Sedang dan ringan: PG-043, 343, 636, 885, 933, 1019, 1055, 1333
* **Modul lain yang ikut terdampak:** Pengiriman, gudang, retur, absen
* **Sesudah:** -. **Menunggu keputusan:** -. **Besar:** sedang
* **Pemeriksa otomatisnya:** Setiap tombol di HP wajib menyatakan: masuk antrean, atau ditolak saat tanpa sinyal

### PP-75. Tertekan dua kali atau terputus di tengah, hasilnya tetap satu

* **Sumbernya:** Penjaga tekan dua kali dan penerus pekerjaan yang terputus hanya dipasang di sebagian tombol. Di tombol lain pekerjaannya berhenti separuh jalan, atau jalan dua kali.
* **Yang dirasakan sesudahnya:** Sinyal putus atau server mati tidak meninggalkan uang keluar tanpa catatan, kain berkurang tanpa pembukuan, atau dokumen yang menggantung.
* **Menutup 22 temuan** (4 berat, 5 sedang, 13 ringan).
  * Berat: PG-1262, 1279, 1304, 1307
  * Sedang dan ringan: PG-301, 526, 774, 782, 1273, 1275, 1276, 1277, 1285, 1287, 1292, 1296, 1317, 1348, 1362, 1363, 1370, 1378
* **Modul lain yang ikut terdampak:** Pesanan, pembelian, R&D, desain, kas, pajak, SDM
* **Sesudah:** -. **Menunggu keputusan:** -. **Besar:** sedang
* **Pemeriksa otomatisnya:** Setiap tombol yang menulis stok, uang, atau dokumen baru wajib terdaftar di penjaga kirim ulang, dan setiap pekerjaan bertahap punya penerusnya

### PP-30. PO yang berubah menarik semua lanjutannya

* **Sumbernya:** Ubah, batal, dan tutup PO tidak punya satu daftar siapa yang bergantung padanya.
* **Yang dirasakan sesudahnya:** PO yang turun menandai tagihan lamanya. PO yang sudah ditagih tidak bisa dibatalkan diam-diam. Hitungan gudang tidak hilang karena PO diedit.
* **Menutup 22 temuan** (8 berat, 12 sedang, 2 ringan).
  * Berat: PG-201, 210, 269, 813, 814, 815, 875, 1108
  * Sedang dan ringan: PG-221, 239, 240, 278, 280, 284, 832, 833, 843, 844, 868, 869, 878, 892
* **Modul lain yang ikut terdampak:** Penerimaan, hutang, permintaan beli, pesanan khusus
* **Sesudah:** PP-07, PP-12. **Menunggu keputusan:** -. **Besar:** sedang
* **Keputusan Anda yang dipakai:** C01.
* **Pemeriksa otomatisnya:** Uji pasangan: PO diubah, dibatalkan, dan ditutup sesudah tiap lanjutan yang mungkin

### PP-31. Pesanan batal, semua yang lahir darinya ikut diputus

* **Sumbernya:** Tombol batal yang benar ada, tetapi layar sample tidak memakainya, dan pembelian tidak terdaftar sebagai yang bergantung.
* **Yang dirasakan sesudahnya:** Uang toko tidak tertinggal di pesanan mati. Pembelian dan truk dikabari dan ditahan.
* **Menutup 12 temuan** (2 berat, 10 sedang, 0 ringan).
  * Berat: PG-004, 126
  * Sedang dan ringan: PG-021, 022, 135, 180, 594, 731, 732, 1166, 1254, 1383
* **Modul lain yang ikut terdampak:** Pembelian, pengiriman, pesanan khusus, titipan, antar-PT
* **Sesudah:** PP-30. **Menunggu keputusan:** -. **Besar:** sedang
* **Keputusan Anda yang dipakai:** A16, C01.
* **Pemeriksa otomatisnya:** Setiap dokumen yang menyimpan nomor pesanan wajib terdaftar di pembatalan pesanan

### PP-32. Pesanan khusus diubah dan dibatalkan utuh

* **Sumbernya:** Pesanan khusus, pesanan penjualan, sample, desain, dan pembeliannya tidak punya satu tempat untuk berubah atau batal bersama.
* **Yang dirasakan sesudahnya:** Ada tombol Ubah dan Batalkan. Jumlah dan warna baru sampai ke PO. Yang batal tidak terus dibeli.
* **Menutup 25 temuan** (9 berat, 15 sedang, 1 ringan).
  * Berat: PG-123, 125, 129, 143, 148, 787, 1281, 1282, 1283
  * Sedang dan ringan: PG-035, 101, 131, 138, 140, 141, 142, 144, 790, 793, 794, 796, 1286, 1291, 1295, 1321
* **Modul lain yang ikut terdampak:** Pembelian, R&D, desain, penjualan
* **Sesudah:** PP-30. **Menunggu keputusan:** -. **Besar:** besar
* **Keputusan Anda yang dipakai:** A16, C01.
* **Pemeriksa otomatisnya:** Uji pasangan: ubah dan batal pada setiap tahap, lalu cek lima dokumen turunannya

### PP-33. Harga pesanan khusus dikunci hanya bila semuanya siap

* **Sumbernya:** Pesanan satu barang dan banyak barang diperiksa dengan aturan berbeda, dan keputusan pelanggan berlaku untuk barang yang belum digambar.
* **Yang dirasakan sesudahnya:** Barang khusus baru dibeli sesudah pelanggan setuju, barangnya punya kode, dan uang mukanya masuk bila toko itu diwajibkan. Toko yang tidak diwajibkan langsung jalan. Kalau pesanannya gagal terbentuk, tombol ulangnya terlihat.
* **Menutup 18 temuan** (6 berat, 9 sedang, 3 ringan).
  * Berat: PG-098, 124, 127, 128, 156, 786
  * Sedang dan ringan: PG-013, 096, 133, 139, 145, 146, 147, 152, 797, 801, 802, 1294
* **Modul lain yang ikut terdampak:** Pembelian, R&D, makloon, desain
* **Sesudah:** PP-10. **Menunggu keputusan:** -. **Besar:** sedang
* **Keputusan Anda yang dipakai:** C06. C06: Pengaturan uang muka pesanan khusus: bawaan per PT, bisa ditetapkan lain per pelanggan (wajib dengan persen, atau tidak wajib).
* **Pemeriksa otomatisnya:** Uji: satu dan dua barang melewati pemeriksaan yang sama; pembelian menolak bila pesanannya belum jadi; uang muka wajib, tidak wajib, dan yang dibedakan per pelanggan

### PP-34. Motif dan barang khusus punya satu pemilik yang jelas

* **Sumbernya:** Kepemilikan motif ditulis dari empat tempat tanpa memeriksa pemilik lama, dan tidak dilepas saat batal.
* **Yang dirasakan sesudahnya:** Motif milik satu toko tidak bisa direbut atau tertimpa. Barang dari pesanan yang batal bisa dilepas untuk dijual.
* **Menutup 14 temuan** (4 berat, 8 sedang, 2 ringan).
  * Berat: PG-155, 157, 158, 785
  * Sedang dan ringan: PG-163, 170, 179, 181, 187, 803, 1309, 1311, 1312, 1315
* **Modul lain yang ikut terdampak:** Desain, penjualan, stok
* **Sesudah:** PP-32. **Menunggu keputusan:** -. **Besar:** sedang
* **Keputusan Anda yang dipakai:** C07, C24.
* **Pemeriksa otomatisnya:** Kolom pemilik motif hanya boleh ditulis satu tempat

### PP-76. Gambar yang dicetak pemasok adalah versi yang disetujui

* **Sumbernya:** Berkas gambar motif tidak diberi nomor versi. Yang lama tetap terhitung untuk versi baru, dan proofing yang sedang berjalan tidak diberi tahu.
* **Yang dirasakan sesudahnya:** Surat perintah ke pemasok selalu memuat gambar versi yang disetujui terakhir, dan motif yang berganti langsung ditandai di proofing serta pesanannya.
* **Menutup 5 temuan** (2 berat, 1 sedang, 2 ringan).
  * Berat: PG-1305, 1306
  * Sedang dan ringan: PG-1310, 1316, 1319
* **Modul lain yang ikut terdampak:** R&D, pesanan khusus, pembelian
* **Sesudah:** PP-34. **Menunggu keputusan:** -. **Besar:** kecil
* **Keputusan Anda yang dipakai:** C01.
* **Pemeriksa otomatisnya:** Setiap berkas motif wajib menyebut versinya, dan yang memakainya wajib membandingkan versi

### PP-35. Yang disetujui adalah yang dilihat

* **Sumbernya:** Pengaman isi berubah sudah ada, tetapi hanya jalan bila layarnya mengirim versi yang dilihat.
* **Yang dirasakan sesudahnya:** Kalau isinya berubah sesudah jendela dibuka, sistem berkata sudah berubah dan menampilkan yang baru. Lonceng tidak lagi menyetujui buta.
* **Menutup 17 temuan** (5 berat, 8 sedang, 4 ringan).
  * Berat: PG-003, 207, 208, 720, 808
  * Sedang dan ringan: PG-015, 238, 257, 258, 671, 672, 728, 755, 867, 1233, 1234, 1320
* **Modul lain yang ikut terdampak:** Pembelian, harga, kredit, semua persetujuan
* **Sesudah:** -. **Menunggu keputusan:** -. **Besar:** sedang
* **Keputusan Anda yang dipakai:** A14, A18.
* **Pemeriksa otomatisnya:** Setiap tombol putusan wajib membawa versi yang dilihat; tanpa versi ditolak

### PP-36. Stok tidak bertambah atau berkurang tanpa alasan dan batas

* **Sumbernya:** Tambah stok, turun BS, ubah panjang, potong contoh, dan hasil perbaikan masing-masing menulis nilai tanpa batas wajar.
* **Yang dirasakan sesudahnya:** Salah ketik koma ditahan. Kain bernilai besar tidak bisa hilang oleh satu orang. Setiap tambahan punya alasan dan nilai.
* **Menutup 18 temuan** (5 berat, 12 sedang, 1 ringan).
  * Berat: PG-314, 910, 921, 922, 1029
  * Sedang dan ringan: PG-111, 292, 337, 338, 788, 789, 879, 945, 946, 952, 953, 1284, 1326
* **Modul lain yang ikut terdampak:** Penerimaan, sample, perbaikan, pembukuan
* **Sesudah:** PP-06. **Menunggu keputusan:** C36. **Besar:** sedang
* **Keputusan Anda yang dipakai:** A02, A06, C03.
* **Pemeriksa otomatisnya:** Kode yang mengubah panjang atau nilai roll tanpa lewat pintunya ditolak; uji angka tidak wajar

### PP-37. Roll dibagi ke pesanan dengan satu saringan

* **Sumbernya:** Tujuh cara mengunci roll memakai saringan yang berbeda untuk mutu, lot, dan janji ke pesanan lain.
* **Yang dirasakan sesudahnya:** Toko yang minta mutu A tidak mendapat B. Pengganti roll adalah roll utuh. Barang yang diambil dari PT lain masuk ke pesanan yang memintanya.
* **Menutup 10 temuan** (3 berat, 7 sedang, 0 ringan).
  * Berat: PG-001, 972, 1153
  * Sedang dan ringan: PG-017, 342, 724, 725, 727, 734, 1063
* **Modul lain yang ikut terdampak:** Penjualan, antar-PT, retur, gudang
* **Sesudah:** PP-17. **Menunggu keputusan:** -. **Besar:** sedang
* **Keputusan Anda yang dipakai:** C04.
* **Pemeriksa otomatisnya:** Semua penguncian roll wajib lewat satu saringan

### PP-38. Mutu barang datang diputus per roll di SPK

* **Sumbernya:** Dua jendela memutus barang yang sama, dan SPK yang sudah ditutup tidak punya jalan lanjut.
* **Yang dirasakan sesudahnya:** Petugas QC menutup kiriman tanpa pindah layar. Kain BS dari pemasok bisa diterima dengan alasan. Roll yang ditolak punya jalan kembali ke pemasok.
* **Menutup 13 temuan** (5 berat, 7 sedang, 1 ringan).
  * Berat: PG-310, 417, 418, 419, 425
  * Sedang dan ringan: PG-424, 432, 927, 1036, 1038, 1048, 1050, 1325
* **Modul lain yang ikut terdampak:** Penerimaan, retur ke pemasok
* **Sesudah:** PP-17, PP-05. **Menunggu keputusan:** -. **Besar:** sedang
* **Keputusan Anda yang dipakai:** A22.
* **Pemeriksa otomatisnya:** Setiap roll karantina wajib punya satu jalan keluar yang bisa dibuka peran QC

### PP-39. Makloon, perbaikan, dan produksi tercatat utuh dan bisa dibatalkan

* **Sumbernya:** Order makloon menganggap satu kali kirim, satu kali terima, satu klaim. Perbaikan ke mitra tidak punya surat jalan. Hasil makloon dan produksi yang salah dicatat tidak bisa dibatalkan.
* **Yang dirasakan sesudahnya:** Ongkos warna ikut tertagih. Mitra yang berhenti di tengah bisa diganti. Barang yang belakangan ditolak masih bisa diklaim. Kain yang keluar selalu punya kertas.
* **Menutup 17 temuan** (8 berat, 9 sedang, 0 ringan).
  * Berat: PG-408, 409, 1021, 1024, 1025, 1026, 1335, 1336
  * Sedang dan ringan: PG-421, 422, 426, 430, 1030, 1031, 1034, 1043, 1044
* **Modul lain yang ikut terdampak:** Hutang, stok di mitra, harga pokok
* **Sesudah:** PP-04, PP-26. **Menunggu keputusan:** -. **Besar:** besar
* **Keputusan Anda yang dipakai:** A23, A24, C20.
* **Pemeriksa otomatisnya:** Uji: kirim bertahap, ganti mitra, batal sebagian, klaim dua kali; bahan masuk sama dengan hasil, sisa, dan susut

### PP-40. Retur pelanggan tuntas sampai rak dan pembukuan

* **Sumbernya:** Alur dua tahap hanya mengenal barang yang dibawa sales atau truk, dan nilai barang yang turun mutu tidak ikut saat pindah PT. Roll yang belum diserahkan pun bisa diajukan retur.
* **Yang dirasakan sesudahnya:** Retur yang diantar toko tampil di gudang. Hanya roll yang sudah diserahkan yang bisa diretur. Roll yang salah dibuang bisa dihidupkan. Bila rusaknya ternyata karena toko, manajer memutus ditagih kembali atau menjadi kerugian, dan putusannya tercatat. Retur ke PT penjual tidak meninggalkan saldo minus.
* **Menutup 16 temuan** (4 berat, 10 sedang, 2 ringan).
  * Berat: PG-442, 1053, 1054, 1447
  * Sedang dan ringan: PG-444, 447, 449, 451, 452, 458, 1059, 1060, 1064, 1069, 1070, 1339
* **Modul lain yang ikut terdampak:** Gudang, antar-PT, pembukuan
* **Sesudah:** PP-06, PP-20. **Menunggu keputusan:** C34. **Besar:** sedang
* **Keputusan Anda yang dipakai:** C28. C28: Manajer memutus dan keputusannya tercatat: ditagih kembali ke toko, atau dibukukan sebagai kerugian.
* **Pemeriksa otomatisnya:** Setiap retur yang disetujui wajib tampil di satu daftar gudang sampai barangnya diputus

### PP-41. Uang yang tercatat selalu bisa dibatalkan dari dokumennya

* **Sumbernya:** Kas menolak batal dan menyuruh ke dokumen asalnya, tetapi banyak dokumen tidak punya tombol batal.
* **Yang dirasakan sesudahnya:** Salah rekening, salah nominal, atau transfer gagal dibetulkan dengan satu tombol, bukan jurnal tangan.
* **Menutup 22 temuan** (10 berat, 10 sedang, 2 ringan).
  * Berat: PG-199, 467, 508, 509, 550, 551, 553, 554, 555, 577
  * Sedang dan ringan: PG-489, 529, 560, 564, 568, 1092, 1140, 1141, 1184, 1193, 1314, 1347
* **Modul lain yang ikut terdampak:** Hutang, aset, SDM, antar-PT, denda
* **Sesudah:** -. **Menunggu keputusan:** -. **Besar:** besar
* **Pemeriksa otomatisnya:** Setiap jenis kas wajib punya pembatalnya, dan setiap pekerjaan uang diuji maju lalu mundur

### PP-42. Baris mutasi bank mencari catatannya dulu

* **Sumbernya:** Hanya Pindah Dana yang mencari catatan yang sudah ada. Kwitansi, biaya, pajak, dan setoran langsung membuat catatan kedua.
* **Yang dirasakan sesudahnya:** Sebelum mencatat, layar menawarkan catatan yang mungkin uang yang sama. Satu uang tidak lagi menjadi dua.
* **Menutup 16 temuan** (7 berat, 8 sedang, 1 ringan).
  * Berat: PG-547, 552, 565, 575, 1078, 1135, 1136
  * Sedang dan ringan: PG-525, 563, 566, 567, 1112, 1139, 1143, 1144, 1360
* **Modul lain yang ikut terdampak:** Piutang, hutang, pajak, setoran sales
* **Sesudah:** -. **Menunggu keputusan:** -. **Besar:** sedang
* **Keputusan Anda yang dipakai:** A25, A27, C02.
* **Pemeriksa otomatisnya:** Satu baris mutasi hanya boleh melahirkan atau menunjuk satu catatan

### PP-43. Setiap uang pelanggan punya satu kwitansi

* **Sumbernya:** Laporan bayar, titipan bank, dan kiriman HP mencatat uang sendiri, tanpa melihat kwitansi yang sudah ada.
* **Yang dirasakan sesudahnya:** Laporan sales dijawab dulu sebelum kwitansi baru dibuat. Titipan bank punya kwitansi dan bisa dibatalkan.
* **Menutup 18 temuan** (4 berat, 12 sedang, 2 ringan).
  * Berat: PG-473, 474, 475, 1077
  * Sedang dan ringan: PG-482, 494, 495, 497, 498, 499, 500, 506, 1087, 1088, 1089, 1091, 1346, 1350
* **Modul lain yang ikut terdampak:** Penjualan, bank, setoran sales
* **Sesudah:** PP-42. **Menunggu keputusan:** -. **Besar:** sedang
* **Keputusan Anda yang dipakai:** A27, C02.
* **Pemeriksa otomatisnya:** Pembayaran di pesanan hanya boleh ditulis lewat kwitansi

### PP-44. Uang pelanggan dikembalikan sekali, dengan satu batas

* **Sumbernya:** Selisih Bayar dan Kasus Keuangan mengurus uang yang sama dengan batas dan catatan berbeda.
* **Yang dirasakan sesudahnya:** Kelebihan bayar tidak bisa dikembalikan dua kali. Batasnya sama. Transfer yang gagal bisa dibatalkan.
* **Menutup 11 temuan** (4 berat, 5 sedang, 2 ringan).
  * Berat: PG-470, 471, 472, 1076
  * Sedang dan ringan: PG-492, 493, 496, 504, 505, 1085, 1086
* **Modul lain yang ikut terdampak:** Kas, retur
* **Sesudah:** PP-43, PP-41. **Menunggu keputusan:** -. **Besar:** sedang
* **Keputusan Anda yang dipakai:** A26.
* **Pemeriksa otomatisnya:** Uji: kelebihan yang sama dikembalikan lewat dua pintu, yang kedua ditolak

### PP-45. Buku besar dan saldo rekening tidak bisa berjalan sendiri

* **Sumbernya:** Jurnal manual dan balik jurnal bisa menyentuh kas tanpa mengubah rekeningnya. Kas keluar biasa mengenali pajak hanya dari kata-katanya.
* **Yang dirasakan sesudahnya:** Angka Kas & Bank selalu sama dengan saldo rekening. Setoran BPJS hanya lewat menunya. Kas kecil tidak bisa minus. Bukti foto diatur per PT: tidak wajib (bawaan), wajib semua, atau wajib di atas nominal.
* **Menutup 9 temuan** (3 berat, 5 sedang, 1 ringan).
  * Berat: PG-548, 549, 605
  * Sedang dan ringan: PG-556, 558, 559, 561, 562, 599
* **Modul lain yang ikut terdampak:** Pembukuan, pajak, SDM
* **Sesudah:** PP-41. **Menunggu keputusan:** -. **Besar:** kecil
* **Keputusan Anda yang dipakai:** A25, C10, C21. C10: Pengaturan bukti: tidak wajib (bawaan), wajib semua, atau wajib di atas nominal; C21: Tidak.
* **Pemeriksa otomatisnya:** Saldo rekening dan akunnya dibandingkan tiap hari; jurnal manual ke akun kas ditolak

### PP-46. Faktur pajak batal bersama dokumennya

* **Sumbernya:** Membatalkan tagihan atau faktur antar-PT hanya mengubah satu sisi. Mengganti pengaturan pajak di tengah jalan juga tidak dilihat pesanan yang sudah berjalan.
* **Yang dirasakan sesudahnya:** Rekap PPN kedua PT selalu cocok, dan tagihan pengganti bisa memakai nomor serinya.
* **Menutup 14 temuan** (3 berat, 8 sedang, 3 ringan).
  * Berat: PG-469, 516, 1344
  * Sedang dan ringan: PG-479, 480, 481, 530, 674, 1096, 1098, 1115, 1341, 1361, 1376
* **Modul lain yang ikut terdampak:** Hutang, antar-PT, pajak
* **Sesudah:** PP-12. **Menunggu keputusan:** C33. **Besar:** kecil
* **Pemeriksa otomatisnya:** Faktur pajak yang masih berlaku wajib menunjuk dokumen yang masih berlaku

### PP-47. Yang disetujui pasti terbayar di gaji

* **Sumbernya:** Lembur, komisi, dan masukan gaji hanya dibaca saat slip dihitung, menurut PT dan pilihan hari itu.
* **Yang dirasakan sesudahnya:** Yang disetujui terlambat atau tertinggal di PT lama masuk slip berikutnya. Slip yang sudah basi diberi tanda. Komisi tidak hilang saat beralih cara.
* **Menutup 19 temuan** (9 berat, 9 sedang, 1 ringan).
  * Berat: PG-603, 604, 607, 608, 609, 622, 1174, 1176, 1178
  * Sedang dan ringan: PG-620, 624, 625, 626, 632, 640, 1187, 1188, 1189, 1366
* **Modul lain yang ikut terdampak:** Insentif, kas, pajak karyawan
* **Sesudah:** PP-21. **Menunggu keputusan:** -. **Besar:** besar
* **Pemeriksa otomatisnya:** Setiap lembur, komisi, dan masukan yang disetujui wajib punya slip atau tanda menunggu

### PP-48. Antar-PT: uang dan barang saling tahu

* **Sumbernya:** Lunas, dikirim, dan diretur ditulis di satu kolom status yang saling menimpa.
* **Yang dirasakan sesudahnya:** Yang sudah dibayar tetap bisa dikirim. Gudang yang menolak bisa diberi tugas baru. Bayar memilih tanggal dan rekening.
* **Menutup 9 temuan** (4 berat, 5 sedang, 0 ringan).
  * Berat: PG-576, 579, 580, 1152
  * Sedang dan ringan: PG-578, 1161, 1165, 1168, 1340
* **Modul lain yang ikut terdampak:** Gudang, kas, pajak
* **Sesudah:** PP-41. **Menunggu keputusan:** -. **Besar:** sedang
* **Keputusan Anda yang dipakai:** C01, C13.
* **Pemeriksa otomatisnya:** Uji: bayar dulu, tolak gudang, retur, batal, dalam semua urutan

### PP-49. Denda yang sudah disepakati tidak ditimpa

* **Sumbernya:** Hitungan otomatis tiap pagi menulis ulang nominal yang sudah dipotong orang.
* **Yang dirasakan sesudahnya:** Denda yang dipotong hari ini tetap segitu besok.
* **Menutup 4 temuan** (1 berat, 2 sedang, 1 ringan).
  * Berat: PG-468
  * Sedang dan ringan: PG-476, 478, 501
* **Modul lain yang ikut terdampak:** Piutang
* **Sesudah:** -. **Menunggu keputusan:** -. **Besar:** kecil
* **Pemeriksa otomatisnya:** Uji: potong, nolkan, lalu jalankan hitungan pagi

### PP-50. Absen melewati tengah malam

* **Sumbernya:** Absen dihitung per tanggal, bukan per shift.
* **Yang dirasakan sesudahnya:** Yang lembur melewati tengah malam tercatat sampai pagi di satu hari kerja. Shift malam penuh sudah siap walau belum ada yang memakai.
* **Menutup 11 temuan** (1 berat, 8 sedang, 2 ringan).
  * Berat: PG-602
  * Sedang dan ringan: PG-610, 611, 613, 615, 616, 618, 628, 635, 1180, 1195
* **Modul lain yang ikut terdampak:** Lembur, gaji
* **Sesudah:** -. **Menunggu keputusan:** -. **Besar:** sedang
* **Keputusan Anda yang dipakai:** C09. C09: Lembur melewati tengah malam dan shift malam dihitung sampai pagi. Pengaturannya siap walau belum ada yang memakai.
* **Pemeriksa otomatisnya:** Uji: masuk 22.00 pulang 06.00 lewat HP, mesin, dan ketikan HR

## Tahap 3. Menutup pintu ganda per modul

Dikerjakan sesudah pintu resminya benar. Di sini tombol lamanya dicabut, dan temuan sedang serta ringan modulnya dibereskan.

### PP-51. Gudang: penerimaan dan rak

* **Sumbernya:** Pintu lama masih punya tombol, atau tiap layar menulis aturannya sendiri.
* **Yang dirasakan sesudahnya:** Satu cara terima di komputer dan HP. Kabar dan sisa PO terlihat di meja gudang. Pindah gedung di satu lokasi cukup dengan daftar roll.
* **Menutup 40 temuan** (0 berat, 22 sedang, 18 ringan).
  * Sedang dan ringan: PG-261, 272, 273, 274, 277, 279, 287, 289, 293, 294, 295, 296, 298, 300, 302, 304, 305, 306, 307, 308, 880, 881, 884, 891, 893, 894, 895, 896, 897, 900, 901, 902, 903, 904, 905, 906, 907, 908, 909, 1324
* **Modul lain yang ikut terdampak:** Pembelian, mutu
* **Sesudah:** PP-04. **Menunggu keputusan:** -. **Besar:** sedang
* **Keputusan Anda yang dipakai:** A01, A05, C23. C23: Cukup daftar roll untuk dibawa.
* **Pemeriksa otomatisnya:** Jumlah pintu berbeda aturan di modul ini turun, dan tidak ada jalan lama yang tertinggal

### PP-52. Gudang: stok, tahan, potong, pindah

* **Sumbernya:** Pintu lama masih punya tombol, atau tiap layar menulis aturannya sendiri.
* **Yang dirasakan sesudahnya:** Stok terinci dan Tambah stok hilang; satu angka Tersedia di semua layar.
* **Menutup 44 temuan** (0 berat, 27 sedang, 17 ringan).
  * Sedang dan ringan: PG-320, 322, 323, 326, 327, 330, 332, 333, 334, 339, 340, 341, 344, 346, 350, 351, 352, 353, 355, 356, 357, 936, 937, 943, 944, 948, 950, 951, 954, 955, 959, 960, 961, 967, 968, 969, 1327, 1329, 1416, 1417, 1418, 1419, 1420, 1422
* **Modul lain yang ikut terdampak:** Penjualan, mutu
* **Sesudah:** PP-06, PP-18, PP-36. **Menunggu keputusan:** C37. **Besar:** sedang
* **Keputusan Anda yang dipakai:** A02, A03, A04, A05, A06, A29.
* **Pemeriksa otomatisnya:** Jumlah pintu berbeda aturan di modul ini turun, dan tidak ada jalan lama yang tertinggal

### PP-53. Kirim: perjalanan, mobil, ongkir

* **Sumbernya:** Pintu lama masih punya tombol, atau tiap layar menulis aturannya sendiri.
* **Yang dirasakan sesudahnya:** Satu cara menyusun truk, satu daftar mobil, satu catatan ongkir.
* **Menutup 26 temuan** (0 berat, 9 sedang, 17 ringan).
  * Sedang dan ringan: PG-374, 377, 378, 379, 380, 382, 400, 402, 403, 404, 995, 997, 1006, 1009, 1010, 1011, 1012, 1013, 1014, 1015, 1016, 1017, 1020, 1332, 1334, 1434
* **Modul lain yang ikut terdampak:** Penjualan, kas, retur
* **Sesudah:** PP-25, PP-15. **Menunggu keputusan:** -. **Besar:** sedang
* **Keputusan Anda yang dipakai:** A07, A08, A09, A10, A11, A12.
* **Pemeriksa otomatisnya:** Jumlah pintu berbeda aturan di modul ini turun, dan tidak ada jalan lama yang tertinggal

### PP-54. Penjualan dan pelanggan

* **Sumbernya:** Pintu lama masih punya tombol, atau tiap layar menulis aturannya sendiri.
* **Yang dirasakan sesudahnya:** Penjualan Saya hilang. Izin kredit, tindak lanjut, dan pindah sales punya satu tempat.
* **Menutup 44 temuan** (0 berat, 25 sedang, 19 ringan).
  * Sedang dan ringan: PG-012, 016, 018, 029, 030, 039, 046, 049, 051, 054, 055, 056, 057, 058, 059, 063, 065, 066, 067, 068, 069, 070, 071, 723, 733, 737, 738, 739, 749, 750, 751, 756, 758, 759, 760, 761, 762, 763, 1265, 1266, 1267, 1274, 1384, 1385
* **Modul lain yang ikut terdampak:** Piutang, gudang
* **Sesudah:** PP-28, PP-27. **Menunggu keputusan:** -. **Besar:** sedang
* **Keputusan Anda yang dipakai:** A15, A17, C18.
* **Pemeriksa otomatisnya:** Jumlah pintu berbeda aturan di modul ini turun, dan tidak ada jalan lama yang tertinggal

### PP-55. Barang, satuan, dan harga

* **Sumbernya:** Pintu lama masih punya tombol, atau tiap layar menulis aturannya sendiri.
* **Yang dirasakan sesudahnya:** Satu form barang, satu daftar harga. Sumber restock diganti rute.
* **Menutup 35 temuan** (0 berat, 19 sedang, 16 ringan).
  * Sedang dan ringan: PG-075, 076, 077, 078, 079, 080, 089, 091, 092, 095, 097, 099, 100, 102, 103, 104, 109, 110, 113, 115, 116, 117, 118, 120, 121, 122, 773, 775, 776, 777, 778, 779, 781, 783, 1278
* **Masalah lama di luar audit ini:** 1, 0 di antaranya berat.
  * Lainnya: domain MS-04
* **Modul lain yang ikut terdampak:** Penjualan, pembelian, R&D
* **Sesudah:** PP-08. **Menunggu keputusan:** -. **Besar:** sedang
* **Keputusan Anda yang dipakai:** A13, A14, A29.
* **Pemeriksa otomatisnya:** Jumlah pintu berbeda aturan di modul ini turun, dan tidak ada jalan lama yang tertinggal

### PP-56. Pesanan khusus, R&D, desain, pemasaran

* **Sumbernya:** Pintu lama masih punya tombol, atau tiap layar menulis aturannya sendiri.
* **Yang dirasakan sesudahnya:** ACC desain satu jendela di komputer dan HP. Sample ke pelanggan punya surat jalan.
* **Menutup 42 temuan** (0 berat, 23 sedang, 19 ringan).
  * Sedang dan ringan: PG-130, 132, 134, 136, 137, 150, 151, 153, 161, 162, 166, 167, 171, 172, 173, 174, 175, 176, 178, 182, 183, 184, 185, 186, 189, 191, 193, 194, 196, 197, 791, 798, 799, 800, 1289, 1290, 1298, 1299, 1300, 1302, 1303, 1313
* **Modul lain yang ikut terdampak:** Penjualan, pembelian
* **Sesudah:** PP-32, PP-33, PP-34. **Menunggu keputusan:** C40. **Besar:** sedang
* **Keputusan Anda yang dipakai:** A16, C22, C24, C25.
* **Pemeriksa otomatisnya:** Jumlah pintu berbeda aturan di modul ini turun, dan tidak ada jalan lama yang tertinggal

### PP-57. Pembelian dan pemasok

* **Sumbernya:** Pintu lama masih punya tombol, atau tiap layar menulis aturannya sendiri.
* **Yang dirasakan sesudahnya:** Satu form PO, satu layar kontrak, satu jalan retur.
* **Menutup 26 temuan** (0 berat, 8 sedang, 18 ringan).
  * Sedang dan ringan: PG-222, 223, 224, 225, 245, 247, 248, 250, 252, 253, 255, 259, 260, 822, 823, 826, 841, 855, 856, 857, 858, 860, 870, 871, 872, 1407
* **Modul lain yang ikut terdampak:** Hutang, gudang
* **Sesudah:** PP-07, PP-30, PP-16, PP-35. **Menunggu keputusan:** C41. **Besar:** sedang
* **Keputusan Anda yang dipakai:** A12, A18, A19, A20, A21.
* **Pemeriksa otomatisnya:** Jumlah pintu berbeda aturan di modul ini turun, dan tidak ada jalan lama yang tertinggal

### PP-58. Mutu, makloon, produksi

* **Sumbernya:** Pintu lama masih punya tombol, atau tiap layar menulis aturannya sendiri.
* **Yang dirasakan sesudahnya:** Jendela QC lama dan Rework hilang. Petugas mutu menemukan tugasnya di satu tempat.
* **Menutup 20 temuan** (0 berat, 11 sedang, 9 ringan).
  * Sedang dan ringan: PG-420, 423, 427, 429, 435, 436, 437, 438, 439, 440, 1032, 1037, 1039, 1041, 1045, 1049, 1051, 1337, 1338, 1502
* **Modul lain yang ikut terdampak:** Gudang, hutang
* **Sesudah:** PP-38, PP-39. **Menunggu keputusan:** C38. **Besar:** sedang
* **Keputusan Anda yang dipakai:** A22, A23, A24.
* **Pemeriksa otomatisnya:** Jumlah pintu berbeda aturan di modul ini turun, dan tidak ada jalan lama yang tertinggal

### PP-59. Retur pelanggan

* **Sumbernya:** Pintu lama masih punya tombol, atau tiap layar menulis aturannya sendiri.
* **Yang dirasakan sesudahnya:** Satu formulir, satu daftar barang tiba, satu jadwal jemput. Batas hari retur pelanggan diatur; yang lewat batas tetap bisa diajukan dan diberi tanda.
* **Menutup 25 temuan** (0 berat, 14 sedang, 11 ringan).
  * Sedang dan ringan: PG-443, 446, 453, 456, 457, 459, 460, 461, 462, 463, 464, 465, 466, 1056, 1057, 1058, 1066, 1067, 1068, 1071, 1072, 1073, 1074, 1075, 1343
* **Modul lain yang ikut terdampak:** Gudang, pengiriman
* **Sesudah:** PP-40. **Menunggu keputusan:** C43. **Besar:** sedang
* **Keputusan Anda yang dipakai:** C11, C28. C11: Pengaturan batas hari, terpisah untuk pelanggan dan pemasok, dan angka itu yang tercetak. Yang lewat batas tetap bisa diretur dan hanya diberi tanda; C28: Manajer memutus dan keputusannya tercatat: ditagih kembali ke toko, atau dibukukan sebagai kerugian.
* **Pemeriksa otomatisnya:** Jumlah pintu berbeda aturan di modul ini turun, dan tidak ada jalan lama yang tertinggal

### PP-60. Piutang dan penagihan

* **Sumbernya:** Pintu lama masih punya tombol, atau tiap layar menulis aturannya sendiri.
* **Yang dirasakan sesudahnya:** Satu form hasil penagihan. Toko yang baru dihubungi tidak ditagih ulang.
* **Menutup 21 temuan** (0 berat, 12 sedang, 9 ringan).
  * Sedang dan ringan: PG-483, 484, 485, 486, 487, 490, 502, 503, 571, 1082, 1084, 1093, 1094, 1095, 1097, 1100, 1101, 1103, 1104, 1345, 1349
* **Modul lain yang ikut terdampak:** Penjualan, bank
* **Sesudah:** PP-43, PP-44. **Menunggu keputusan:** -. **Besar:** sedang
* **Keputusan Anda yang dipakai:** A26, A27, C19.
* **Pemeriksa otomatisnya:** Jumlah pintu berbeda aturan di modul ini turun, dan tidak ada jalan lama yang tertinggal

### PP-61. Hutang dan aset

* **Sumbernya:** Pintu lama masih punya tombol, atau tiap layar menulis aturannya sendiri.
* **Yang dirasakan sesudahnya:** Barang belum ditagih di satu layar. Tolak berarti satu hal.
* **Menutup 16 temuan** (0 berat, 8 sedang, 8 ringan).
  * Sedang dan ringan: PG-520, 524, 538, 539, 540, 541, 546, 1111, 1113, 1114, 1124, 1125, 1126, 1130, 1355, 1356
* **Modul lain yang ikut terdampak:** Pembelian
* **Sesudah:** PP-12, PP-13. **Menunggu keputusan:** C39. **Besar:** kecil
* **Keputusan Anda yang dipakai:** A25, A29.
* **Pemeriksa otomatisnya:** Jumlah pintu berbeda aturan di modul ini turun, dan tidak ada jalan lama yang tertinggal

### PP-62. Kas dan bank

* **Sumbernya:** Pintu lama masih punya tombol, atau tiap layar menulis aturannya sendiri.
* **Yang dirasakan sesudahnya:** Setiap jenis biaya punya satu pintu yang jelas, dan setiap form uang punya tempat bukti yang mengikuti pengaturan yang sama.
* **Menutup 9 temuan** (0 berat, 8 sedang, 1 ringan).
  * Sedang dan ringan: PG-557, 569, 570, 1137, 1142, 1147, 1148, 1149, 1150
* **Modul lain yang ikut terdampak:** Hutang, SDM
* **Sesudah:** PP-42, PP-45. **Menunggu keputusan:** -. **Besar:** sedang
* **Keputusan Anda yang dipakai:** A25, C10, C21. C10: Pengaturan bukti: tidak wajib (bawaan), wajib semua, atau wajib di atas nominal; C21: Tidak.
* **Pemeriksa otomatisnya:** Jumlah pintu berbeda aturan di modul ini turun, dan tidak ada jalan lama yang tertinggal

### PP-63. Pembukuan, pajak, antar-PT

* **Sumbernya:** Pintu lama masih punya tombol, atau tiap layar menulis aturannya sendiri.
* **Yang dirasakan sesudahnya:** Buka dan tutup bulan memakai satu aturan.
* **Menutup 15 temuan** (0 berat, 10 sedang, 5 ringan).
  * Sedang dan ringan: PG-581, 589, 590, 591, 592, 593, 601, 1155, 1156, 1163, 1164, 1170, 1171, 1172, 1173
* **Modul lain yang ikut terdampak:** Kas, pajak
* **Sesudah:** PP-48, PP-23. **Menunggu keputusan:** -. **Besar:** sedang
* **Keputusan Anda yang dipakai:** C13.
* **Pemeriksa otomatisnya:** Jumlah pintu berbeda aturan di modul ini turun, dan tidak ada jalan lama yang tertinggal

### PP-64. SDM

* **Sumbernya:** Pintu lama masih punya tombol, atau tiap layar menulis aturannya sendiri.
* **Yang dirasakan sesudahnya:** Cuti hanya dari pengajuan. Jatah cuti bisa diatur.
* **Menutup 27 temuan** (0 berat, 16 sedang, 11 ringan).
  * Sedang dan ringan: PG-612, 614, 617, 619, 621, 627, 630, 631, 633, 634, 639, 641, 642, 1182, 1183, 1185, 1186, 1191, 1194, 1196, 1197, 1198, 1199, 1367, 1368, 1369, 1371
* **Modul lain yang ikut terdampak:** Gaji, akun pengguna
* **Sesudah:** PP-47, PP-21. **Menunggu keputusan:** -. **Besar:** sedang
* **Keputusan Anda yang dipakai:** A28, C09, C26. C09: Lembur melewati tengah malam dan shift malam dihitung sampai pagi. Pengaturannya siap walau belum ada yang memakai.
* **Pemeriksa otomatisnya:** Jumlah pintu berbeda aturan di modul ini turun, dan tidak ada jalan lama yang tertinggal

### PP-65. RFID, alat pindai, printer

* **Sumbernya:** Pintu lama masih punya tombol, atau tiap layar menulis aturannya sendiri.
* **Yang dirasakan sesudahnya:** Satu buku lintasan gerbang. Alat mati tertulis mati.
* **Menutup 10 temuan** (0 berat, 8 sedang, 2 ringan).
  * Sedang dan ringan: PG-645, 646, 647, 648, 650, 651, 656, 658, 1200, 1201
* **Modul lain yang ikut terdampak:** Gudang, pengiriman
* **Sesudah:** PP-20. **Menunggu keputusan:** -. **Besar:** sedang
* **Keputusan Anda yang dipakai:** C27.
* **Pemeriksa otomatisnya:** Jumlah pintu berbeda aturan di modul ini turun, dan tidak ada jalan lama yang tertinggal

### PP-66. Pengaturan, akun, dokumen

* **Sumbernya:** Pintu lama masih punya tombol, atau tiap layar menulis aturannya sendiri.
* **Yang dirasakan sesudahnya:** Satu hal diatur di satu layar.
* **Menutup 12 temuan** (0 berat, 5 sedang, 7 ringan).
  * Sedang dan ringan: PG-667, 669, 1211, 1212, 1213, 1216, 1217, 1218, 1219, 1377, 1379, 1381
* **Modul lain yang ikut terdampak:** Semua modul
* **Sesudah:** PP-24, PP-02. **Menunggu keputusan:** -. **Besar:** kecil
* **Keputusan Anda yang dipakai:** A29, A30.
* **Pemeriksa otomatisnya:** Jumlah pintu berbeda aturan di modul ini turun, dan tidak ada jalan lama yang tertinggal

## Tahap 4. Sisanya

Angka, kabar, nama, dan masalah lama yang bukan soal pintu ganda.

### PP-67. Satu nama angka, satu rumus

* **Sumbernya:** Tiap layar, unduhan, dan Tanya KN menulis rumusnya sendiri.
* **Yang dirasakan sesudahnya:** Piutang, stok, dan penjualan sama di Beranda, meja, HP, unduhan, dan Tanya KN.
* **Menutup 29 temuan** (0 berat, 18 sedang, 11 ringan).
  * Sedang dan ringan: PG-679, 680, 681, 682, 683, 684, 695, 702, 704, 705, 706, 708, 710, 711, 712, 716, 1226, 1227, 1228, 1229, 1232, 1242, 1243, 1244, 1245, 1246, 1249, 1250, 1492
* **Modul lain yang ikut terdampak:** Semua laporan
* **Sesudah:** PP-19, PP-05, PP-22. **Menunggu keputusan:** -. **Besar:** besar
* **Pemeriksa otomatisnya:** 73 angka yang tampil di banyak tempat dibandingkan otomatis, lima angka tiap putaran

### PP-68. Satu daftar tunggu dan satu kabar per langkah

* **Sumbernya:** Antrean dan kabar ditulis di tiap layar dengan nama peran, bukan dari siapa yang boleh mengerjakan.
* **Yang dirasakan sesudahnya:** Yang menunggu Anda ada di satu daftar, jumlahnya sama di mana pun, dan kabarnya padam sendiri sesudah beres.
* **Menutup 77 temuan** (0 berat, 55 sedang, 22 ringan).
  * Sedang dan ringan: PG-168, 169, 177, 281, 448, 687, 688, 689, 691, 692, 693, 696, 697, 698, 699, 700, 713, 714, 715, 717, 729, 741, 795, 804, 828, 831, 842, 859, 925, 935, 939, 940, 985, 999, 1005, 1040, 1042, 1083, 1105, 1145, 1158, 1159, 1181, 1214, 1215, 1235, 1236, 1237, 1238, 1239, 1240, 1241, 1251, 1318, 1330, 1351, 1375, 1380, 1382, 1389, 1392, 1427, 1457, 1460, 1461, 1462, 1477, 1478, 1487, 1488, 1489, 1491, 1497, 1498, 1499, 1500, 1501
* **Modul lain yang ikut terdampak:** Semua modul
* **Sesudah:** PP-35. **Menunggu keputusan:** -. **Besar:** besar
* **Pemeriksa otomatisnya:** Setiap keadaan menunggu wajib punya satu daftar dan satu penerima yang boleh memutusnya

### PP-69. Satu nama untuk satu hal

* **Sumbernya:** Nama dan tulisan keadaan dibuat di tiap layar tanpa daftar bersama, dan tidak semua layar membaca keadaan dari dokumennya.
* **Yang dirasakan sesudahnya:** Dikirim, Terkirim, Diterima, Selesai, dan Batalkan berarti sama di semua layar, kabar, dan cetakan. Yang baru sebagian ditulis sebagian.
* **Menutup 76 temuan** (0 berat, 18 sedang, 58 ringan).
  * Sedang dan ringan: PG-106, 149, 188, 190, 303, 328, 345, 397, 406, 433, 455, 573, 677, 703, 707, 780, 784, 840, 957, 1035, 1081, 1099, 1102, 1224, 1248, 1252, 1323, 1342, 1387, 1388, 1390, 1391, 1393, 1394, 1395, 1400, 1401, 1404, 1405, 1406, 1408, 1409, 1412, 1413, 1414, 1415, 1423, 1429, 1431, 1432, 1433, 1435, 1436, 1437, 1438, 1439, 1440, 1441, 1442, 1443, 1444, 1445, 1446, 1448, 1449, 1450, 1451, 1452, 1453, 1455, 1459, 1465, 1469, 1470, 1472, 1486
* **Modul lain yang ikut terdampak:** Semua modul
* **Sesudah:** PP-01. **Menunggu keputusan:** -. **Besar:** sedang
* **Pemeriksa otomatisnya:** Kata kerja yang berakibat berbeda tidak boleh sama; tulisan keadaan yang tidak diambil dari kamusnya ditolak

### PP-77. Satu cara mencari di semua kotak cari

* **Sumbernya:** Tiap kotak cari menulis sendiri apa yang dicarinya dan bagaimana mencocokkannya.
* **Yang dirasakan sesudahnya:** Nomor HP, nomor roll, label pemasok, kode lama, dan nomor dokumen ditemukan di mana pun diketik, juga dengan huruf kecil atau spasi di ujungnya.
* **Menutup 8 temuan** (0 berat, 4 sedang, 4 ringan).
  * Sedang dan ringan: PG-949, 1397, 1398, 1399, 1421, 1424, 1474, 1476
* **Modul lain yang ikut terdampak:** Semua modul
* **Sesudah:** -. **Menunggu keputusan:** -. **Besar:** sedang
* **Pemeriksa otomatisnya:** Kotak cari yang tidak memakai pencari bersama ditolak; uji: satu kata dicari di semua kotak

### PP-70. Foto surat jalan yang tebal terbaca utuh

* **Sumbernya:** Pembaca foto berhenti di 5 halaman, di batas panjang jawaban, atau sesudah 60 detik.
* **Yang dirasakan sesudahnya:** Surat jalan 20 halaman terbaca semua. Halaman yang gagal disebut namanya. Memotret halaman dua kali tidak menggandakan roll.
* **Menutup 1 temuan** (0 berat, 1 sedang, 0 ringan).
  * Sedang dan ringan: PG-1411
* **Masalah lama di luar audit ini:** 15, 5 di antaranya berat.
  * FS-01: Surat jalan lebih dari 5 halaman ditolak seluruhnya, tidak satu halaman pun dibaca
  * FS-02: Surat jalan 5 halaman berisi 160 roll juga gagal, walau masih di dalam batas
  * FS-03: Pembaca hanya ditunggu 60 detik, surat jalan besar gagal sesudah 3 menit
  * FS-04: Halaman yang tidak terbaca hilang diam-diam dari hasil
  * FS-05: Halaman yang difoto dua kali menggandakan roll atau menghapus semua rinciannya
  * Lainnya: FS-06, FS-08, FS-11, FS-13, FS-18, FS-19, FS-20, FS-21, FS-22, FS-23
* **Modul lain yang ikut terdampak:** Penerimaan
* **Sesudah:** -. **Menunggu keputusan:** -. **Besar:** besar
* **Pemeriksa otomatisnya:** Uji dengan surat jalan 5, 12, dan 20 halaman

### PP-71. Gerbang RFID bisa dipercaya sebelum dipakai harian

* **Sumbernya:** Gerbang belum bisa membedakan truk, sinyal lemah, dan dua pintu yang bersebelahan.
* **Yang dirasakan sesudahnya:** Layar gerbang menunjukkan barang yang lewat dan yang belum. Dua truk tidak tercampur.
* **Menutup 1 temuan** (0 berat, 1 sedang, 0 ringan).
  * Sedang dan ringan: PG-1473
* **Masalah lama di luar audit ini:** 14, 3 di antaranya berat.
  * R-02: Belum ada layar yang menunjukkan barang apa yang sedang terbaca
  * R-05: Muatan yang sinyalnya lemah dianggap gerbang kosong
  * R-07: Pintu masuk dan keluar yang bersebelahan belum bisa dibedakan
  * Lainnya: H-06, H-07, H-12, H-13, P-04, P-06, P-09, P-11, R-11, R-12, R-13
* **Modul lain yang ikut terdampak:** Pengiriman, alat pindai, printer
* **Sesudah:** -. **Menunggu keputusan:** -. **Besar:** besar
* **Keputusan Anda yang dipakai:** C27.
* **Pemeriksa otomatisnya:** Uji lapangan dengan alat asli, sesudah keputusan di docs/rfid

### PP-72. Layar gudang dan kirim untuk pesanan besar

* **Sumbernya:** Layar disusun untuk pesanan kecil. Pesanan 133 roll membuat tombol dan daftarnya hilang dari pandangan.
* **Yang dirasakan sesudahnya:** Satu halaman menceritakan semua truk satu pesanan. Muatan diisi per roll. Sopir tahu semua gudang jemputnya. Sopir tidak menerima uang, jadi HP-nya tidak punya isian uang.
* **Menutup 1 temuan** (0 berat, 1 sedang, 0 ringan).
  * Sedang dan ringan: PG-1430
* **Masalah lama di luar audit ini:** 43, 4 di antaranya berat.
  * SG-01: Jendela tahan roll tertutup kepala tabel dan tombol Unduh
  * SG-07: Pesanan 133 roll: tombol simpan jauh di bawah dan letak rak kosong
  * SK-01: Tidak ada satu halaman yang menceritakan pesanan dengan banyak mobil
  * SK-03: Muatan mobil diisi dalam yard, padahal barang dimuat per roll
  * Lainnya: SG-04, SG-08, SG-12, SG-13, SK-18, SH-07, SH-08, SH-09, SH-10, SH-14, SH-18, KS-08, KS-05, KS-01, KS-10, KS-14, KS-18, KS-17, G-03, G-12, G-14, G-16, G-18, G-28, G-35, G-38, G-41, G-50, G-60, G-63, G-65, G-66, L-13, L-22, L-28, L-34, L-38, C10, C141
* **Modul lain yang ikut terdampak:** Gudang, pengiriman, HP
* **Sesudah:** PP-03, PP-25. **Menunggu keputusan:** -. **Besar:** besar
* **Keputusan Anda yang dipakai:** C29. C29: Tidak ada pencatatan uang di HP sopir.
* **Pemeriksa otomatisnya:** Uji layar dengan pesanan 133 dan 927 roll

### PP-73. Tanya KN dan laporan siap pakai menjawab sama dengan layarnya

* **Sumbernya:** Tanya KN punya penyaring, batas baris, dan tulisannya sendiri, tidak memakai yang dipakai layarnya. Yang tidak dikenalnya dijawab kosong, bukan ditolak.
* **Yang dirasakan sesudahnya:** Jumlahnya utuh, toko dan tanggal yang diminta benar-benar dipakai, dan jawabannya sama dengan layarnya. Judul, isi, dan kalimat ringkasannya cocok.
* **Menutup 37 temuan** (0 berat, 24 sedang, 13 ringan).
  * Sedang dan ringan: PG-488, 685, 686, 701, 709, 1221, 1222, 1223, 1230, 1231, 1247, 1396, 1402, 1403, 1425, 1454, 1456, 1458, 1463, 1464, 1466, 1467, 1468, 1471, 1475, 1479, 1480, 1481, 1482, 1483, 1484, 1485, 1490, 1493, 1494, 1495, 1496
* **Masalah lama di luar audit ini:** 25, 0 di antaranya berat.
  * Lainnya: T-17, T-24, T-25, T-26, T-27, T-29, T-30, T-31, T-32, T-33, T-34, T-36, T-37, W-05, W-06, W-11, W-12, W-13, W-14, W-15, W-16, W-18, W-20, C46, C54
* **Modul lain yang ikut terdampak:** Semua laporan, Kotak Kerja
* **Sesudah:** PP-67. **Menunggu keputusan:** -. **Besar:** besar
* **Pemeriksa otomatisnya:** Uji: pertanyaan yang sama dijawab tiap alat Tanya KN dan layarnya, lalu dibandingkan; judul dan kalimat laporan dibandingkan dengan isinya
