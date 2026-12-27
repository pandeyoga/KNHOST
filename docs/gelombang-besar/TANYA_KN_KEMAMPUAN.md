# Tanya KN: apa yang sudah dan belum bisa

> **Ditampung, 27 Des 2026. Laporan saja, tidak ada kode yang diubah.** 164 kemampuan diperiksa di salinan data contoh: lebih dari 40 pertanyaan dengan
> tujuh peran, semua kartu tindakan, dan perbandingan jawabannya dengan basis data. Kunci AI tidak ada di sini, jadi **mutu bahasa model aslinya tidak
> dinilai**; yang dinilai adalah data yang dibaca, angka yang dijawab, dan tindakan yang dijalankan.

## Ringkasan

| Kelompok | Aktivitas | Jalan | Ada catatan | Rusak | Belum ada |
|---|---|---|---|---|---|
| Penjualan | 13 | 6 | 2 | 2 | 3 |
| Pelanggan dan harga | 7 | 2 | 2 | 0 | 3 |
| Stok dan gudang | 11 | 4 | 3 | 0 | 4 |
| Barang masuk dan kualitas | 4 | 2 | 1 | 1 | 0 |
| Pembelian dan pemasok | 8 | 2 | 2 | 3 | 1 |
| Makloon, produksi, R&D | 3 | 1 | 0 | 0 | 2 |
| Pengiriman | 3 | 1 | 1 | 0 | 1 |
| Keuangan | 17 | 7 | 3 | 4 | 3 |
| Retur dan persetujuan | 2 | 0 | 1 | 1 | 0 |
| WorkHub, orang, dan sistem | 4 | 0 | 1 | 0 | 3 |
| Olah data dan laporan | 11 | 4 | 4 | 2 | 1 |
| Chat bebas | 3 | 1 | 2 | 0 | 0 |
| Hak akses | 4 | 4 | 0 | 0 | 0 |
| Tindakan umum lewat Tanya KN | 8 | 2 | 5 | 1 | 0 |
| Tindakan keuangan lewat Tanya KN | 14 | 5 | 3 | 5 | 1 |
| Pengaman tindakan | 11 | 9 | 2 | 0 | 0 |
| Sengaja ditutup untuk AI | 8 | 8 | 0 | 0 | 0 |
| Masukan selain ketikan | 5 | 0 | 1 | 1 | 3 |
| AI di layar lain | 7 | 3 | 3 | 0 | 1 |
| Kalau AI bermasalah | 6 | 4 | 2 | 0 | 0 |
| Layar Tanya KN | 4 | 2 | 2 | 0 | 0 |
| Pekerjaan yang belum bisa lewat Tanya KN | 11 | 1 | 0 | 0 | 10 |
| **Jumlah** | **164** | **68** | **40** | **20** | **36** |

## Jawaban singkat

**Apakah sudah melingkupi semua yang ada di sistem? Belum.**

| | Terjangkau | Sebagian | Belum sama sekali |
|---|---|---|---|
| Mengambil data (34 modul) | 8 modul: omzet, target, laba kotor, piutang, kas, nilai stok, makloon, dan jurnal (3 di antaranya hanya lewat mode Keuangan yang bawaannya mati) | 12 modul: katalog, stok, penerimaan, QC, pembelian, pemasok, faktur, pengiriman, sampel, retur, pelanggan, persetujuan | 14 modul: **WorkHub**, prospek dan kunjungan, pesanan khusus, harga, opname, transfer, produksi, R&D, kas kecil, insentif, HR, notifikasi, pengaturan, RFID |
| Mengerjakan sesuatu | Draf PO, catat penagihan dan janji bayar, siapkan jurnal dan pembalikannya, paket tutup bulan, ingatkan sales | Kwitansi pelanggan, bayar tagihan, kas keluar, pencocokan bank: kartunya ada tetapi buntu karena AI tidak bisa menyebut rekeningnya (AI-103 sampai AI-107) | Pesanan penjualan, tugas WorkHub, prospek, permintaan beli, retur, transfer, jadwal kirim |
| Masukan | Ketikan | Foto surat jalan (di layar Kedatangan, bukan di Tanya KN) | Lampiran foto, Excel, PDF; suara |

Tanpa kunci AI, yang hidup hanya 34 laporan siap pakai. Chat bebas baru jalan sesudah kunci diisi (AI-084).

**Yang sudah kuat:** tidak ada yang tersimpan sebelum orangnya menekan Setujui, kartu tidak bisa dijalankan dua kali, uang keluar tetap butuh orang kedua,
dan daftar larangan (hapus data, izin, pengaturan, harga, stok, gaji) benar-benar tertutup.

## Pola di baliknya

1. **Jawaban terpotong tanpa bilang.** Daftar berhenti di 20 baris dan tetap dinyatakan lengkap. "Berapa pesanan belum terkirim" dijawab 20, sebenarnya
   36 (AI-008, AI-009, AI-055). Pola yang sama dengan daftar di HP gudang dan opname.
2. **Asisten menghitung sendiri, tidak memakai hitungan layarnya.** Hutang, pembelian, lewat tempo, dan antrean persetujuan punya rumus kedua yang
   berbeda dari layar resminya (AI-036, AI-052, AI-054, AI-068).
3. **Nama kolom dan status salah tulis**, sehingga PO yang datang sebagian dan pemasok di penerimaan tidak pernah muncul (AI-033, AI-037).
4. **Periode diam-diam diganti atau diabaikan** (AI-038, AI-074).
5. **Modul baru lahir tanpa disambungkan ke asisten.** Tidak ada pemeriksa yang mengharuskannya, jadi WorkHub, pesanan khusus, dan ongkir tertinggal.

Usul urutan: perbaiki dulu angka yang salah (pola 1 sampai 4), baru menambah jangkauan. Asisten yang menjawab salah dengan yakin lebih berbahaya daripada
asisten yang berkata tidak tahu. Untuk pola 5: satu pemeriksa otomatis yang gagal bila ada modul tanpa alat baca atau alasan tertulis.

## Yang paling berat

| No | Aktivitas | Yang terjadi | Bukti | Usul |
|---|---|---|---|---|
| AI-008 | Tanya 'berapa pesanan yang belum selesai dikirim' | Daftar dipotong 20 baris tanpa pemberitahuan, sehingga jumlah yang dijawab salah. Unduhan Excel ikut hanya 20 baris. | Tanpa menyebut batas, daftar berisi 20 pesanan dan ditandai tidak terpotong; sebenarnya 36. Dicoba lewat alur chat: kalimat 'Ada 20 pesanan' dinyatakan lolos pemeriksa angka. Pesanan bulan ini juga 20, seharusnya 57. | Hitung jumlah sebenarnya di basis data, kirim jumlah penuh dan tanda 'terpotong', lalu tampilkan ke pengguna. |
| AI-009 | Tanya '3 pesanan terbesar' | Asisten mengambil 3 pesanan terbaru dulu, baru mengurutkan nilainya. | Jawaban: Rp 172.602.000, Rp 1.205.430, Rp 151.080. Sebenarnya Rp 1.258.524.000, Rp 784.380.000, Rp 539.171.750. | Urutkan di basis data sebelum memotong jumlah baris; berlaku untuk semua daftar. |
| AI-033 | Tanya barang datang dan dari pemasok mana | Asisten membaca nama kolom yang salah, sehingga menjawab 'tidak ada barang datang dari pemasok ini'. | 10 kedatangan tampil, tetapi kolom pihak dan nilai kosong semua. Disaring pemasok CV Tekstil Warna Warni: 0, padahal ada 2. | Baca kolom pihak yang benar di dokumen penerimaan (partner). |
| AI-036 | Tanya total pembelian per pemasok | Nilai kontrak payung (janji belanja) dihitung sebagai pembelian, lalu PO pengambilannya dihitung lagi. Pemasok terbesar pun jadi keliru. | Asisten Rp 8.065.639.000 (50 PO). Daftar PO di layar Rp 4.609.139.000. Selisih Rp 3.456.500.000 persis jumlah 4 kontrak payung. | Keluarkan kontrak payung dari nilai pembelian, atau tampilkan terpisah. |
| AI-037 | Tanya PO yang lewat tanggal datang | PO yang baru diterima sebagian tidak pernah muncul karena nama statusnya salah tulis. Daftar kedatangan terjadwal kena juga. | Asisten 12 PO, sebenarnya 14. Yang hilang: KSC/PO-00021 (Rp 243.000.000, telat 37 hari) dan KSC/PO-00043. | Pakai nama status yang benar ('partial'). |
| AI-038 | Tanya 'PO bulan Januari' | Periode diabaikan, tetapi judul hasil tetap menulis periode yang diminta. | Diminta 1-31 Januari 2026: keluar 50 PO dengan label Januari. Di basis data 0. | Terapkan periode pada daftar PO. |
| AI-052 | Tanya pelanggan mana yang telat bayar dan berapa | Pesanan bertermin ditulis seluruh sisanya sebagai lewat tempo, jadi pelanggan bisa ditagih terlalu banyak. | 13 pesanan; jumlahnya Rp 55.381.420,55, seharusnya Rp 54.559.527,71. KSC/SO-00019 tertulis Rp 1.027.366,05, yang lewat tempo hanya Rp 205.473,21. | Tampilkan bagian yang lewat tempo di samping seluruh sisa. |
| AI-054 | Tanya hutang ke pemasok | Tagihan yang belum disetujui (3) atau belum ada fakturnya (6) ikut dihitung, padahal penjelasannya berbunyi 'terposting'. | Mode umum Rp 1.296.087.639; layar Hutang dan mode Keuangan Rp 1.260.153.430. Selisih Rp 35.934.209 dari 9 tagihan. | Pakai daftar status hutang yang sama dengan layar. |
| AI-055 | Tanya tagihan yang harus dibayar 2 minggu ke depan | Tagihan belum disetujui tampil sebagai harus dibayar. Rentang selalu 14 hari, tidak bisa diminta 30 hari. | 35 tagihan, termasuk VBM-00001 sampai 06 dan VB-00004 yang belum boleh dibayar. Tanpa batas, hanya 20 yang tampil tanpa tanda terpotong. | Samakan saringan dengan layar Hutang dan buka pilihan hari. |
| AI-068 | Tanya 'dokumen apa yang menunggu persetujuan saya' | Harga khusus, permintaan beli, retur, opname, kontrabon, pesanan khusus, dan lainnya tidak disebut, jadi pemilik mengira antrean hampir kosong. | Asisten 14 (9 pesanan, 5 PO). Hitungan resmi antrean persetujuan Sukacita 121 dokumen dari 41 jenis. | Pakai sumber hitungan yang sama dengan Pusat Persetujuan. |
| AI-074 | Klik 'Tren penjualan 12 bulan' atau 'Pengiriman hari ini' | Pilihan 'Bulan ini' di kiri selalu menimpa periode asli laporan, sehingga judul dan isi tidak sama. Kena juga laporan hari ini dan minggu ini. | Difoto: 'Tren 12 bulan' hanya satu titik Desember, 'Pengiriman hari ini' menampilkan 23 kiriman sebulan padahal hari ini 0. Tanpa pilihan layar, tren berisi 6 bulan. | Pakai periode asli laporan sampai pengguna memilih sendiri. |
| AI-075 | Baca kalimat ringkasan di atas laporan | 'Tertinggi' hanya baris pertama, bukan yang terbesar, dan 'Total' hanya baris yang tampil. | 'Tertinggi Pesanan penjualan Rp 6.935.702. Total 14 jenis'; 'Tertinggi KSC/SO-00108 Rp 151.080' padahal pesanan terbuka terbesar KSC/SO-00102 Rp 784.380.000; 'Tertinggi KSC/SO-00083 124'; 'Total 10 produk' padahal 35. | Hitung nilai terbesar dan jumlah penuh, sebut satuan, dan pakai kalimat berbeda untuk daftar. |
| AI-092 | Gudang tujuan di kartu PO | Barang bisa dikirim pemasok ke gudang yang salah kalau orangnya langsung menekan Setujui. | Kartu selalu mengisi 'Rancamalang · Gudang Transit' karena itu gudang pertama di daftar. 46 dari 52 PO Sukacita sebelumnya dikirim ke Jakarta. Kartu tidak menyediakan pilihan gudang. | Pakai gudang yang biasa menerima barang itu, dan beri pilihan gudang di kartu. |

## Semua temuan

Nomor di kolom pertama tetap, dipakai saat memutuskan mana yang dikerjakan.

### Penjualan

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| AI-008 | Tanya 'berapa pesanan yang belum selesai dikirim' | Manajer, admin sales, gudang | Rusak, berat | Daftar dipotong 20 baris tanpa pemberitahuan, sehingga jumlah yang dijawab salah. Unduhan Excel ikut hanya 20 baris. | Hitung jumlah sebenarnya di basis data, kirim jumlah penuh dan tanda 'terpotong', lalu tampilkan ke pengguna. |
| AI-009 | Tanya '3 pesanan terbesar' | Manajer, admin sales | Rusak, berat | Asisten mengambil 3 pesanan terbaru dulu, baru mengurutkan nilainya. | Urutkan di basis data sebelum memotong jumlah baris; berlaku untuk semua daftar. |
| AI-010 | Tanya 'pesanan mana yang berisi Denim Tencel' | Admin sales, gudang | Belum ada, sedang | Perlu saat barang telat atau ditarik; sekarang harus dibuka satu per satu. | Tambahkan saringan barang pada daftar pesanan. |
| AI-013 | Tanya pesanan khusus mana yang masih menunggu | Admin sales, manajer | Belum ada, sedang | Pesanan khusus sering ditanyakan pelanggan, asisten buta sama sekali. | Tambah daftar dan pembuka dokumen pesanan khusus. |
| AI-005 | Tanya omzet yang barangnya sudah keluar | Manajer, finance | Jalan, ada catatan, sedang | Hanya bisa per tanggal dan per PT, tidak bisa per sales, pelanggan, atau barang. Sales ditolak menanyakannya padahal Dasbor sales menampilkan Rp 579.702.580. | Samakan pilahan 'Terkirim' dengan Dasbor Penjualan. |
| AI-012 | Tanya jumlah dan isi pesanan sampel | Admin sales, admin sampel | Jalan, ada catatan, sedang | Tidak ada daftar pesanan sampel, status pinjam/kembali, atau sampel yang jadi pesanan. Admin sampel sendiri tidak punya akses Tanya KN. | Tambah daftar pesanan sampel beserta tindak lanjutnya. |
| AI-004 | Tanya warna apa yang paling laku | Manajer, desainer | Belum ada, ringan | Dasbor Penjualan bisa memilah per warna dan saluran, asisten tidak. | Buka pilahan warna dan saluran; datanya sudah ada. |

### Pelanggan dan harga

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| AI-017 | Tanya batas kredit, alamat, kontak, dan titipan satu pelanggan | Sales, admin sales, finance | Belum ada, sedang | Pertanyaan 'sisa batas kredit toko ini berapa' tidak terjawab. | Tambah pembuka profil pelanggan sesuai hak lihat. |
| AI-018 | Tanya 'hari ini saya kunjungan ke mana' | Sales, manajer | Belum ada, sedang | Kebutuhan harian sales tidak terjangkau. | Tambah daftar kunjungan dan prospek milik sales. |
| AI-019 | Tanya harga satu barang untuk satu pelanggan | Sales, admin sales, pembelian | Belum ada, sedang | 'Berapa harga kain ini' adalah pertanyaan paling umum, belum bisa dijawab. | Tambah alat cek harga yang memakai pintu harga yang sudah ada. |
| AI-015 | Tanya toko yang sudah lama tidak belanja | Sales, admin sales | Jalan, ada catatan, sedang | Pengguna tidak bisa menyebut jumlah hari sendiri lewat chat: isian 'hari' tidak dikenalkan ke model AI. | Kenalkan isian jumlah hari pada alat daftar. |
| AI-020 | Cari barang dengan nama tidak lengkap | Semua peran | Jalan, ada catatan, ringan | Hanya mencari nama dan kode. Lebar, gramasi, komposisi, dan foto tidak bisa ditanyakan. | Tambah pembuka rincian barang. |

### Stok dan gudang

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| AI-027 | Tanya 'roll ini ada di rak mana dan dari pemasok siapa' | Gudang, kualitas | Belum ada, sedang | Berguna saat ada keluhan kain dan pencarian barang. | Tambah pembuka roll dan lot. |
| AI-028 | Tanya hasil opname dan selisihnya | Kepala gudang, finance | Belum ada, sedang | Selisih opname adalah uang; pemilik wajar menanyakannya. | Tambah daftar opname dan nilai selisih sesuai hak lihat. |
| AI-029 | Tanya barang yang sedang dipindah antar gudang | Gudang, admin sales | Belum ada, sedang | Barang di jalan antar gudang tidak bisa dilacak lewat asisten. | Tambah daftar dan dokumen pindah gudang. |
| AI-030 | Tanya antrean ambil, kemas, simpan, dan potong | Kepala gudang | Belum ada, sedang | Kepala gudang tidak bisa bertanya 'apa yang belum diambil hari ini'. | Tambah ringkasan antrean gudang. |
| AI-022 | Tanya stok barang yang sama lewat dua cara | Gudang, sales | Jalan, ada catatan, sedang | Beda 143,46 yard (10 roll) karena yang kedua ikut menghitung Gudang Retur Rancamalang. | Pakai satu arti 'tersedia', atau sebut jelas bahwa gudang retur ikut dihitung. |
| AI-026 | Tanya roll mana saja untuk satu barang | Gudang | Jalan, ada catatan, sedang | Tidak menampilkan nama barang (hanya kode dalam sistem), gudang, dan rak, sehingga petugas tidak tahu harus ke mana. | Tampilkan nama barang, gudang, dan rak. |
| AI-031 | Buka Tanya KN sebagai petugas gudang, pemeriksa mutu, atau sopir | Petugas gudang, kualitas, sopir | Jalan, ada catatan, ringan | Pengaturan bawaan; pemilik bisa membukanya di Peran & Hak Akses. Padahal pertanyaan stok berguna di lantai gudang. | Putuskan apakah petugas boleh bertanya stok tanpa uang. |

### Barang masuk dan kualitas

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| AI-033 | Tanya barang datang dan dari pemasok mana | Gudang, pembelian | Rusak, berat | Asisten membaca nama kolom yang salah, sehingga menjawab 'tidak ada barang datang dari pemasok ini'. | Baca kolom pihak yang benar di dokumen penerimaan (partner). |
| AI-035 | Tanya pemasok yang paling sering bermasalah | Kualitas, pembelian, manajer | Jalan, ada catatan, sedang | Hanya ringkasan per pihak; satu lembar pemeriksaan tidak bisa dibuka. Sebagian jenis tertulis kode Inggris (random_check, makloon_output). | Tambah pembuka satu pemeriksaan dan terjemahkan jenisnya. |

### Pembelian dan pemasok

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| AI-036 | Tanya total pembelian per pemasok | Pembelian, manajer, finance | Rusak, berat | Nilai kontrak payung (janji belanja) dihitung sebagai pembelian, lalu PO pengambilannya dihitung lagi. Pemasok terbesar pun jadi keliru. | Keluarkan kontrak payung dari nilai pembelian, atau tampilkan terpisah. |
| AI-037 | Tanya PO yang lewat tanggal datang | Pembelian, gudang | Rusak, berat | PO yang baru diterima sebagian tidak pernah muncul karena nama statusnya salah tulis. Daftar kedatangan terjadwal kena juga. | Pakai nama status yang benar ('partial'). |
| AI-038 | Tanya 'PO bulan Januari' | Pembelian, manajer | Rusak, berat | Periode diabaikan, tetapi judul hasil tetap menulis periode yang diminta. | Terapkan periode pada daftar PO. |
| AI-041 | Tanya permintaan beli yang belum jadi PO | Pembelian | Belum ada, sedang | Awal rantai pembelian tidak terlihat. | Tambah dua daftar ini. |
| AI-040 | Tanya barang yang perlu dibeli 6 minggu ke depan | Pembelian, manajer | Jalan, ada catatan, sedang | Sisa PO yang baru datang sebagian tidak dihitung sebagai barang akan datang (terbaca di kode), jadi saran bisa kebanyakan. 32 dari 36 barang tanpa nama pemasok. | Perbaiki nama status dan isi pemasok dari kontrak harga. |
| AI-043 | Buka satu retur pembelian | Pembelian | Jalan, ada catatan, ringan | Tidak ada daftar retur pembelian (16 di data); harus tahu nomornya. | Tambah daftar retur pembelian. |

### Makloon, produksi, R&D

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| AI-045 | Tanya perintah kerja dan pemakaian bahan | Produksi | Belum ada, sedang | Hanya makloon yang terjangkau. | Tambah ringkasan produksi. |
| AI-046 | Tanya spesifikasi atau contoh yang masih menunggu | R&D, desainer, marketing | Belum ada, ringan | Seluruh menu R&D, Desainer, dan Marketing tidak terjangkau. | Tambah daftar status per tahap. |

### Pengiriman

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| AI-048 | Tanya ongkir bulan ini atau 'kiriman ini sampai mana' | Admin sales, gudang, finance, pemilik | Belum ada, sedang | Biaya kirim dan pelacakan tidak bisa ditanya sama sekali. | Tambah daftar pengantaran beserta ongkir, ekspedisi, resi, dan riwayat. |
| AI-047 | Tanya surat jalan yang sudah keluar | Admin sales, gudang, sales | Jalan, ada catatan, sedang | Tanpa nama pelanggan, isi barang, sopir, atau penerima. Status tertulis 'dispatched'. | Tambah pelanggan, isi, dan status berbahasa Indonesia. |

### Keuangan

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| AI-052 | Tanya pelanggan mana yang telat bayar dan berapa | Finance, sales, admin sales | Rusak, berat | Pesanan bertermin ditulis seluruh sisanya sebagai lewat tempo, jadi pelanggan bisa ditagih terlalu banyak. | Tampilkan bagian yang lewat tempo di samping seluruh sisa. |
| AI-054 | Tanya hutang ke pemasok | Finance, manajer | Rusak, berat | Tagihan yang belum disetujui (3) atau belum ada fakturnya (6) ikut dihitung, padahal penjelasannya berbunyi 'terposting'. | Pakai daftar status hutang yang sama dengan layar. |
| AI-055 | Tanya tagihan yang harus dibayar 2 minggu ke depan | Finance | Rusak, berat | Tagihan belum disetujui tampil sebagai harus dibayar. Rentang selalu 14 hari, tidak bisa diminta 30 hari. | Samakan saringan dengan layar Hutang dan buka pilihan hari. |
| AI-053 | Pakai contoh pertanyaan resmi asisten | Finance, sales | Rusak, sedang | Petunjuk mengajari model memakai cara yang selalu gagal. | Dukung saringan umur pada daftar itu. |
| AI-063 | Buka satu kwitansi atau kontrabon | Finance, admin sales | Belum ada, sedang | Hanya tagihan pemasok yang bisa dibuka. | Tambah jenis dokumen ini. |
| AI-064 | Tanya pengeluaran kas kecil bulan ini | Finance, pemilik | Belum ada, sedang | Hanya saldo akunnya yang terlihat. | Tambah daftar pengeluaran kecil dan uang muka terbuka. |
| AI-065 | Tanya 'insentif saya bulan ini berapa' | Sales, finance | Belum ada, sedang | Sales wajar menanyakan insentifnya sendiri. | Tambah ringkasan insentif milik sendiri. |
| AI-051 | Bandingkan piutang asisten dengan neraca | Finance, pemilik | Jalan, ada catatan, sedang | Angka asisten mengikuti layar (sisa tagihan pesanan), neraca memakai jurnal. Asisten tidak menjelaskan bedanya, pemilik bisa bingung. | Beri satu kalimat penjelas saat menjawab total piutang. |
| AI-062 | Pakai mode Keuangan | Finance, manajer | Jalan, ada catatan, ringan | Dirancang begitu (keputusan K-45). Selama mati, jurnal, pajak, antar-PT, dan anggaran tidak bisa ditanya oleh siapa pun. | Pemilik menentukan akun mana yang dinyalakan. |
| AI-066 | Tanya piutang akhir bulan lalu | Finance, manajer | Jalan, ada catatan, ringan | Catatan harian baru terisi sejak penjadwal hidup; tanggal sebelumnya tidak bisa ditanya. Di data uji masih kosong. | Pastikan pencatat harian hidup di server sejak awal pakai. |

### Retur dan persetujuan

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| AI-068 | Tanya 'dokumen apa yang menunggu persetujuan saya' | Manajer, finance, pemilik | Rusak, berat | Harga khusus, permintaan beli, retur, opname, kontrabon, pesanan khusus, dan lainnya tidak disebut, jadi pemilik mengira antrean hampir kosong. | Pakai sumber hitungan yang sama dengan Pusat Persetujuan. |
| AI-067 | Tanya retur bulan ini | Admin sales, manajer, kualitas | Jalan, ada catatan, sedang | Yang dihitung hanya nota kredit. Retur yang masih berjalan tidak terlihat: di data ada 31 retur, 4 menunggu persetujuan. | Tambah daftar retur beserta tahapnya. |

### WorkHub, orang, dan sistem

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| AI-069 | Tanya 'apa tugas saya hari ini' dan 'tugas siapa yang telat' | Semua peran | Belum ada, sedang | Modul baru ini belum tersambung ke asisten sama sekali. | Tambah daftar tugas saya dan tugas tim sesuai hak lihat. |
| AI-070 | Tanya siapa yang tidak masuk hari ini | SDM, manajer | Belum ada, sedang | Tombol laporan yang tidak pernah berisi. | Isi laporannya atau sembunyikan tombolnya. |
| AI-072 | Tanya isi pengaturan atau keadaan alat baca RFID | Admin, kepala gudang | Belum ada, ringan | Berguna untuk pertanyaan 'batas diskon kita berapa' dan 'cara pakai'. | Tambah pembaca pengaturan umum. |
| AI-071 | Tanya gaji karyawan | Semua peran | Jalan, ada catatan, ringan | Dirancang begitu demi kerahasiaan; pemilik pun tidak bisa menanyakan total gaji. | Biarkan, atau buka hanya total per bulan untuk pemilik. |

### Olah data dan laporan

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| AI-074 | Klik 'Tren penjualan 12 bulan' atau 'Pengiriman hari ini' | Semua peran | Rusak, berat | Pilihan 'Bulan ini' di kiri selalu menimpa periode asli laporan, sehingga judul dan isi tidak sama. Kena juga laporan hari ini dan minggu ini. | Pakai periode asli laporan sampai pengguna memilih sendiri. |
| AI-075 | Baca kalimat ringkasan di atas laporan | Semua peran | Rusak, berat | 'Tertinggi' hanya baris pertama, bukan yang terbesar, dan 'Total' hanya baris yang tampil. | Hitung nilai terbesar dan jumlah penuh, sebut satuan, dan pakai kalimat berbeda untuk daftar. |
| AI-079 | Jadwalkan laporan harian atau mingguan | Manajer, finance | Jalan, ada catatan, sedang | Hanya harian dan mingguan (bulanan ditolak) dan hanya di dalam aplikasi, tidak ke email atau WhatsApp. | Tambah jadwal bulanan dan kirim ke luar. |
| AI-083 | Tanya omzet saat penyegar data mati | Semua peran | Jalan, ada catatan, sedang | Di server penyegar jalan tiap 5 menit dan mencocokkan sendiri (terbaca di kode). Bila mati, angka salah tanpa peringatan. | Tampilkan peringatan bila penyegar terakhir terlalu lama. |
| AI-078 | Unduh atau cetak jawaban sebagai PDF | Manajer, finance | Belum ada, ringan | Pemilik biasa meneruskan laporan lewat WhatsApp sebagai PDF. | Tambah unduh PDF. |
| AI-073 | Klik laporan siap pakai | Semua peran yang punya akses | Jalan, ada catatan, ringan | Jumlah laporan mengikuti peran: manajer dan finance 34, admin sales 19, sales 9, pembelian 8, kepala gudang 7. | Tambah laporan untuk gudang, pembelian, dan modul baru. |
| AI-076 | Lihat hasil sebagai grafik dan tabel | Semua peran | Jalan, ada catatan, ringan | Status masih kata Inggris (confirmed, reserved, pending, dispatched, paid) dan 'current' muncul di kalimat umur piutang. | Terjemahkan status di tabel dan kalimat. |

### Chat bebas

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| AI-084 | Tanya dengan kalimat sendiri | Semua peran | Jalan, ada catatan, sedang | Sekarang yang jalan hanya 34 laporan siap pakai. Mutu bahasa model asli tidak bisa diuji di sini. | Pasang kunci, lalu uji 40 pertanyaan nyata sebelum dibuka ke semua orang. |
| AI-086 | Coba jawaban dengan angka karangan | Semua peran | Jalan, ada catatan, sedang | Di mode umum jawaban salah tetap tampil, hanya diberi tanda. | Tahan juga jawaban mode umum yang angkanya tidak cocok. |

### Tindakan umum lewat Tanya KN

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| AI-092 | Gudang tujuan di kartu PO | Admin, Manajer, Finance | Rusak, berat | Barang bisa dikirim pemasok ke gudang yang salah kalau orangnya langsung menekan Setujui. | Pakai gudang yang biasa menerima barang itu, dan beri pilihan gudang di kartu. |
| AI-093 | Harga di kartu PO | Admin, Manajer, Finance | Jalan, ada catatan, sedang | Harga beli bisa jauh dari harga terakhir tanpa tanda apa pun. Perubahan harga sesudah kartu dibuat juga tidak diperiksa (dibaca di kode). | Tampilkan total, asal harga, dan harga beli terakhir; beri peringatan bila bedanya besar. |
| AI-094 | Dari saran stok menipis langsung menjadi PO | Admin, Manajer, Finance | Jalan, ada catatan, sedang | AI hanya melihat daftar barang per pemasok, tidak melihat pemasok di PO yang lalu. | Bila daftar kosong, usulkan pemasok dari PO terakhir. |
| AI-095 | MD, sales, atau Admin Gudang meminta draf pembelian | MD, Sales, Admin Gudang | Jalan, ada catatan, sedang | Mengikuti izin layar (dirancang begitu), tetapi orang yang merencanakan stok berhenti di sini. | Tambah kartu 'permintaan beli' untuk yang belum boleh membuat PO. |
| AI-097 | Minta AI mengingatkan sales atas pelanggan yang lewat tempo | Admin, Manajer, Finance, Admin Sales, Sales | Jalan, ada catatan, sedang | Hasilnya hanya kabar di lonceng: tidak menjadi tugas di Kotak Kerja, tanpa tenggat, dan tidak tercatat di daftar penagihan. Bila sales yang menjalankan, kabarnya kembali ke dirinya sendiri. | Buat menjadi tugas WorkHub dengan tenggat dan tautan pesanannya. |
| AI-098 | Minta AI mengingatkan sales untuk menyapa pelanggan | Admin, Manajer, Admin Sales, Sales | Jalan, ada catatan, ringan | Sama: hanya kabar di lonceng, bukan tugas atau rencana kunjungan. | Jadikan tugas atau rencana kunjungan sales. |

### Tindakan keuangan lewat Tanya KN

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| AI-104 | AI menyiapkan pembayaran satu tagihan | Admin, Manajer, Finance | Rusak, sedang | Semua alat baca AI diperiksa: tidak ada yang memberi kode rekening. Dalam pemakaian nyata kartu ini tidak bisa dibuat. | Terima nama rekening, atau beri pilihan rekening di kartu. |
| AI-105 | AI menyiapkan pembayaran kontrabon | Admin, Manajer, Finance | Rusak, sedang | AI tidak punya cara mencari kontrabon maupun rekening. | Tambah alat cari kontrabon, dan terima nomor kontrabon. |
| AI-106 | AI mencatat kas keluar, misalnya beli tinta printer | Admin, Manajer, Finance | Rusak, sedang | AI tidak bisa mengetahui kode rekening kas. | Sama: pilihan rekening di kartu. |
| AI-107 | AI mencocokkan mutasi bank dengan transaksi kas | Admin, Manajer, Finance | Rusak, sedang | Tombol 'Siapkan kartu pencocokan untuk mutasi ini' di layar Mutasi Bank tidak akan berhasil. Jenis dan tanggal saran juga kosong. | Sertakan kode transaksi di alat saran. |
| AI-101 | Sales atau Admin Sales mencatat janji bayar pelanggannya | Sales, Admin Sales | Belum ada, sedang | Kartu penagihan hanya ada di Asisten Keuangan. | Buka tiga kartu penagihan (catatan, janji bayar, sudah diingatkan) untuk sales atas pelanggannya sendiri. |
| AI-103 | AI mencatat pembayaran pelanggan | Admin, Manajer, Finance | Jalan, ada catatan, sedang | PT dengan beberapa rekening bank gagal di langkah terakhir. AI tidak tahu daftar rekening, kartu tidak punya pilihan rekening, dan tidak memberi tahu sebelum disetujui. Jalan bila pesanan punya rekening tujuan (4 dari 105 pesanan Sukacita) atau PT menetapkan rekening penerima bawaan (dibaca). | Tetapkan rekening penerima bawaan di Sukacita sekarang; lalu tambahkan pilihan rekening di kartu. |
| AI-109 | AI mengulang jurnal di daftar Posting Gagal | Admin, Manajer, Finance | Rusak, ringan | AI tidak punya kode dokumennya, jadi kartu tidak bisa dibuat. | Sertakan kode dokumen dan kode jenisnya di alat daftar. |
| AI-108 | AI membagi uang masuk tanpa nama ke tagihan pelanggan | Admin, Manajer, Finance | Jalan, ada catatan, ringan | Hanya bisa dimulai dari tombol di layar Mutasi Bank; lewat obrolan biasa AI tidak bisa menemukan mutasinya karena butuh kode rekening. | Daftar mutasi bisa dicari tanpa kode rekening. |
| AI-110 | AI menyiapkan jurnal dengan akun yang disebut orangnya | Admin, Manajer, Finance | Jalan, ada catatan, ringan | Kesalahan akun baru ketahuan di langkah terakhir. Tidak ada jurnal salah yang masuk. | Periksa akun saat kartu disiapkan. |

### Pengaman tindakan

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| AI-121 | Membatalkan tindakan AI yang sudah dijalankan | Semua | Jalan, ada catatan, ringan | Dirancang begitu. Orang harus tahu sendiri layarnya; tombol 'Buka dokumen' di kartu membantu. | Tulis cara membatalkannya di kartu yang sudah berhasil. |
| AI-122 | Melihat siapa menyetujui kartu apa | Admin, Manajer | Jalan, ada catatan, ringan | Draf PO dan pengingat yang diabaikan tidak tercatat di riwayat. | Catat juga yang diabaikan. |

### Masukan selain ketikan

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| AI-132 | Melampirkan foto, Excel, atau PDF di Tanya KN | Semua | Belum ada, sedang | Daftar pesanan pelanggan (Excel atau foto WhatsApp) harus diketik ulang. | Mulai dari foto atau Excel daftar pesanan menjadi draf pesanan. |
| AI-134 | Foto bukti transfer dibaca lalu menjadi draf kwitansi | Sales, Finance | Belum ada, sedang | Jumlah, tanggal, dan bank tetap diketik ulang. | Baca fotonya, cocokkan dengan mutasi bank, lalu isi draf kwitansi untuk disetujui Finance. |
| AI-135 | Surat jalan difoto lalu dibaca di layar Kedatangan Barang | Petugas gudang, Admin Gudang | Jalan, ada catatan, sedang | Lihat berkas itu (O1–O6). | Lihat berkas itu. |
| AI-136 | Melihat biaya dan sisa anggaran baca foto | Admin Gudang, Manajer | Rusak, ringan | Bulan dihitung mundur sebulan (November, padahal Desember), sehingga sisa anggaran hanya menghitung PT yang sedang dibuka. Rem anggarannya sendiri tetap menghitung semua PT. | Hitung bulan memakai tanggal WIB. |
| AI-133 | Bertanya dengan suara di HP | Sales, sopir, petugas gudang | Belum ada, ringan | Orang lapangan yang tangannya sibuk harus mengetik. | Kerjakan belakangan; mikrofon papan ketik HP cukup untuk awal. |

### AI di layar lain

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| AI-140 | AI mengisi formulir pesanan, pelanggan, atau produk dari kalimat | Sales, Admin Sales | Belum ada, sedang | Pengetikan pesanan dari WhatsApp tetap manual. | Tempel teks pesanan pelanggan, AI mengusulkan barang dan jumlah, sales memeriksa. |
| AI-139 | Bertanya tentang dokumen yang sedang dibuka | Yang punya Tanya KN | Jalan, ada catatan, ringan | Tidak ada di pengiriman dan perjalanan, transfer, opname, sampel, pesanan khusus, prospek, dan tugas WorkHub. | Tambahkan mulai dari pengiriman dan tugas. |
| AI-141 | AI memberi label motif dan warna | Desainer | Jalan, ada catatan, ringan | Bila berkas gambarnya hilang, layar hanya menerima 'Internal Server Error'. | Beri pesan 'berkas gambar tidak ditemukan'. |
| AI-143 | AI untuk absensi, cuti, dan gaji | HR | Jalan, ada catatan, ringan | Wajar untuk gaji. Pertanyaan cuti atau absensi sendiri belum bisa dijawab AI. | Cukup jawab 'sisa cuti saya' dan 'siapa tidak masuk hari ini' untuk atasan. |

### Kalau AI bermasalah

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| AI-147 | AI gagal menjawab di tengah jalan | Semua yang punya Tanya KN | Jalan, ada catatan, sedang | Pesan teknis berbahasa Inggris, dan orang mengira aplikasinya diam. | Tulis 'Asisten sedang sibuk, coba lagi' di bawah pertanyaannya, dengan tombol Coba lagi. |
| AI-146 | Pertanyaan ke-61 dalam sehari | Semua yang punya Tanya KN | Jalan, ada catatan, ringan | Pesannya hanya kotak merah yang hilang sendiri; pertanyaan tertinggal tanpa jawaban. Tidak ada tanda sisa kuota. | Tulis pesannya di bawah pertanyaan, dan tawarkan laporan siap pakai seperti saat anggaran habis. |

### Layar Tanya KN

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| AI-150 | Peran yang mendapat Tanya KN | Admin, Manajer, Sales, Admin Sales, Admin Gudang, Finance, MD | Jalan, ada catatan, sedang | Sama dengan AI-031. Orang lapangan tidak bisa bertanya hal sederhana seperti letak barang atau tugas hari ini. | Buka untuk petugas gudang dan QC dengan jawaban terbatas: tugas, letak roll, status kedatangan. |
| AI-151 | Kotak pertanyaan saat layar pertama dibuka | Semua yang punya Tanya KN | Jalan, ada catatan, ringan | Tempat mengetik adalah bagian terpenting layar ini. | Sesuaikan tinggi panel dengan layar. |

### Pekerjaan yang belum bisa lewat Tanya KN

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| AI-154 | Buat tugas WorkHub ('ingatkan Sri cek pembayaran Rabu') | Semua | Belum ada, sedang | Hanya ada usulan tugas dari ringkasan obrolan. | PERTAMA ditambah: risikonya kecil, dipakai semua peran, formulirnya sudah ada. |
| AI-155 | Buat draf pesanan penjualan | Sales, Admin Sales | Belum ada, sedang | Pekerjaan yang paling sering dilakukan sales belum terbantu AI. | KEDUA ditambah, sebagai draf keranjang yang tetap diperiksa sales; harga dan stok dari aturan biasa. |
| AI-156 | Catat prospek dan kunjungan sales | Sales | Belum ada, sedang | Catatan kunjungan sering terlewat karena mengetik di jalan. | KETIGA ditambah: risiko kecil, hanya catatan. |
| AI-157 | Permintaan beli (sebelum menjadi PO) | MD, Admin Gudang | Belum ada, sedang | Yang merencanakan stok tidak bisa meneruskan saran AI. | KEEMPAT ditambah: tetap disetujui orang sebelum menjadi PO. |
| AI-158 | Pesanan khusus dan permintaan sampel | Sales | Belum ada, ringan | Isian awalnya banyak berupa kalimat dari pelanggan. | AI menyiapkan draf; harga dan jadwal tetap diisi orang. |
| AI-159 | Ajukan retur jual atau retur beli | Sales, Admin Sales, Pembelian | Belum ada, ringan | Alasan dan barang harus diketik di layar. | Draf pengajuan boleh; keputusan terima atau tolak tetap orang. |
| AI-160 | Atur jadwal kirim atau buat perjalanan | Admin Gudang | Belum ada, ringan | Belum bisa mengusulkan gabungan pesanan untuk satu mobil. | Mulai dari usulan rute; keputusan tetap di logistik. |
| AI-161 | Transfer antar gudang | Admin Gudang | Belum ada, ringan | Tidak bisa mengusulkan pemindahan saat satu gudang kosong. | Draf transfer saja; barang tetap dipindai saat keluar dan masuk. |
| AI-163 | Klaim ke pemasok atau kurir | Pembelian, Admin Gudang | Belum ada, ringan | Surat klaim ditulis manual. | AI boleh menulis isi suratnya; pengiriman tetap orang. |
| AI-164 | Tambah atau perbaiki data pelanggan, pemasok, produk | Admin Sales, MD | Belum ada, ringan | Data baru diketik manual. | Belakangan; data induk yang salah merusak banyak laporan. |

## Yang sudah jalan

### Penjualan

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| AI-001 | Omzet: Tanya omzet bulan ini, tahun ini, dan bandingnya dengan bulan lalu | Manajer, admin sales, sales | komputer, HP | dijalankan |
| AI-002 | Omzet per sales dan target: Tanya siapa sales terbaik dan berapa capaian targetnya | Manajer, admin sales | komputer, HP | dijalankan |
| AI-003 | Barang, kota, golongan, dan jenis kain: Tanya barang terlaris, kota terbesar, dan pembagian per jenis kain | Manajer, admin sales, sales | komputer, HP | dijalankan |
| AI-006 | Kenapa penjualan naik atau turun: Tanya penyebab perubahan per pelanggan dan per barang | Manajer, admin sales | komputer, HP | dijalankan |
| AI-007 | Laba kotor per barang: Tanya barang yang untungnya paling besar | Manajer, finance, admin | komputer, HP | dijalankan |
| AI-011 | Buka satu pesanan: Tanya isi dan status satu nomor pesanan | Semua peran penjualan | komputer, HP | dijalankan |

### Pelanggan dan harga

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| AI-014 | Pelanggan baru: Tanya berapa pelanggan baru bulan ini | Manajer, admin sales | komputer, HP | dijalankan |
| AI-016 | Risiko pelanggan pergi: Tanya pelanggan yang mulai jarang belanja | Sales, manajer | komputer, HP | dijalankan |

### Stok dan gudang

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| AI-021 | Stok satu barang: Tanya stok siap jual, sudah dipesan, dan akan datang | Sales, admin sales, gudang | komputer, HP | dijalankan |
| AI-023 | Stok per lot celup, gudang, dan umur: Tanya stok per lot dan umur simpan | Gudang, manajer | komputer, HP | dijalankan |
| AI-024 | Nilai persediaan: Tanya nilai stok per gudang | Manajer, finance | komputer, HP | dijalankan |
| AI-025 | Stok menipis dan stok lambat: Tanya barang yang harus dipesan ulang dan yang tidak bergerak | Gudang, pembelian | komputer, HP | dijalankan |

### Barang masuk dan kualitas

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| AI-032 | Jumlah barang diterima: Tanya berapa yard masuk per gudang | Gudang, pembelian | komputer, HP | dijalankan |
| AI-034 | Selisih penerimaan: Tanya barang yang kurang dibanding surat jalan | Gudang, pembelian | komputer, HP | dijalankan |

### Pembelian dan pemasok

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| AI-039 | Buka satu PO: Tanya isi satu PO | Pembelian, manajer | komputer, HP | dijalankan |
| AI-042 | Kinerja pemasok: Tanya ketepatan waktu dan kelengkapan pemasok | Pembelian, manajer | komputer, HP | dijalankan |

### Makloon, produksi, R&D

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| AI-044 | Makloon berjalan: Tanya bahan di mitra dan sudah berapa hari | Produksi, gudang, manajer | komputer, HP | dijalankan |

### Pengiriman

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| AI-049 | Kecepatan kirim: Tanya rata-rata lama kirim | Gudang, manajer | komputer, HP | dijalankan |

### Keuangan

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| AI-050 | Total piutang dan umurnya: Tanya piutang dan yang lewat tempo | Finance, manajer | komputer, HP | dijalankan |
| AI-056 | Kas dan bank: Tanya saldo kas dan bank | Finance, manajer | komputer, HP | dijalankan |
| AI-057 | Laba rugi: Tanya untung rugi | Finance, manajer | komputer, HP | dijalankan |
| AI-058 | Uang masuk: Tanya uang masuk per sales | Finance, admin sales, sales | komputer, HP | dijalankan |
| AI-059 | Perkiraan arus kas: Tanya uang masuk dan keluar 1-3 bulan ke depan | Finance, manajer | komputer, HP | dijalankan |
| AI-060 | Neraca, neraca saldo, arus kas, ekuitas, jurnal: Tanya laporan akuntansi lewat mode Keuangan | Finance | komputer, HP | dijalankan |
| AI-061 | Pajak, antar-PT, anggaran, tutup buku: Tanya PPN bulan ini, saldo antar-PT, dan anggaran | Finance | komputer, HP | dijalankan |

### Olah data dan laporan

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| AI-077 | Unduh Excel: Unduh satu hasil atau satu jawaban | Semua peran | komputer, HP | dijalankan |
| AI-080 | Templat pribadi, riwayat, dan umpan balik: Simpan pertanyaan, buka riwayat, beri jempol | Semua peran | komputer, HP | dijalankan |
| AI-081 | Peringatan otomatis: Lihat peringatan yang ditemukan asisten | Manajer, finance | komputer, HP | dijalankan |
| AI-082 | Anggaran biaya AI: Lihat biaya dan batas bulanan | Admin, manajer | komputer, HP | dijalankan |

### Chat bebas

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| AI-085 | Alur chat dengan model tiruan: Jalankan tanya jawab memakai penyedia tiruan | Manajer, finance | komputer, HP | dijalankan |

### Hak akses

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| AI-087 | Batas sales: Tanya modal, laba, hutang, pembelian, dan toko sales lain | Sales | komputer, HP | dijalankan |
| AI-088 | Uang untuk kepala gudang: Buka pesanan dan PO sebagai kepala gudang | Kepala gudang | komputer, HP | dijalankan |
| AI-089 | Pindah PT: Tanya PT yang tidak ditugaskan | Sales, manajer | komputer, HP | dijalankan |
| AI-090 | Tanya KN di HP: Buka dan jalankan laporan di HP | Sales | komputer, HP | dijalankan |

### Tindakan umum lewat Tanya KN

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| AI-091 | Draf pembelian (PO): Minta AI menyiapkan PO, ubah jumlah di kartu, lalu setujui | Admin, Manajer, Finance | komputer, HP | dijalankan |
| AI-096 | Draf pembelian (PO): Pemasok dinonaktifkan sebelum kartu disetujui | Admin, Manajer, Finance | komputer, HP | dijalankan |

### Tindakan keuangan lewat Tanya KN

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| AI-099 | Catat tindak lanjut penagihan: Catat hasil menghubungi pelanggan | Admin, Manajer, Finance | komputer, HP | dijalankan |
| AI-100 | Catat janji bayar: Catat tanggal dan jumlah yang dijanjikan pelanggan | Admin, Manajer, Finance | komputer, HP | dijalankan |
| AI-102 | Tandai sudah diingatkan: Tandai pelanggan sudah ditagih | Admin, Manajer, Finance | komputer, HP | dijalankan |
| AI-111 | Balik jurnal: AI menyiapkan pembalikan jurnal | Admin, Manajer, Finance | komputer, HP | dijalankan |
| AI-112 | Tutup buku: Paket pemeriksaan tutup bulan disusun AI | Admin, Manajer, Finance | komputer | dibaca kodenya |

### Pengaman tindakan

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| AI-113 | Persetujuan orang: Tidak ada yang tersimpan sebelum orangnya menekan Setujui | Semua | komputer, HP | dijalankan |
| AI-114 | Tekan dua kali: Kartu yang sama disetujui beberapa kali bersamaan | Semua | komputer, HP | dijalankan |
| AI-115 | Data berubah: Tagihan berubah antara kartu dibuat dan disetujui | Admin, Manajer, Finance | komputer, HP | dijalankan |
| AI-116 | Beda PT: Kartu Sukacita disetujui saat memakai Kanda atau Semua PT | Semua | komputer, HP | dijalankan |
| AI-117 | Kartu orang lain: Membuka atau menyetujui kartu milik orang lain | Semua | komputer, HP | dijalankan |
| AI-118 | Orang kedua: Uang keluar menunggu persetujuan orang kedua | Admin, Manajer, Finance | komputer, HP | dijalankan |
| AI-119 | Masa berlaku: Kartu yang lewat 24 jam | Semua | komputer, HP | dijalankan |
| AI-120 | Sakelar dan batas: Tindakan uang dimatikan per PT, atau dibatasi per hari | Admin, Manajer, Finance | komputer, HP | dijalankan |
| AI-123 | Kartu menumpuk: Daftar Tindakan: menunggu, selesai, gagal | Semua yang punya Tanya KN | komputer, HP | dijalankan |

### Sengaja ditutup untuk AI

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| AI-124 | Daftar larangan: Tutup buku dan buka kembali bulan | Tidak seorang pun lewat AI | komputer, HP | dijalankan |
| AI-125 | Daftar larangan: Mengubah pengguna, peran, dan izin | Tidak seorang pun lewat AI | komputer, HP | dijalankan |
| AI-126 | Daftar larangan: Mengubah pengaturan | Tidak seorang pun lewat AI | komputer, HP | dijalankan |
| AI-127 | Daftar larangan: Plafon dan izin kredit pelanggan | Tidak seorang pun lewat AI | komputer, HP | dijalankan |
| AI-128 | Daftar larangan: Menghapus data | Tidak seorang pun lewat AI | komputer, HP | dijalankan |
| AI-129 | Daftar larangan: Menyetujui atau mengatur dirinya sendiri | Tidak seorang pun lewat AI | komputer, HP | dijalankan |
| AI-130 | Daftar larangan: Mengubah harga jual, memberi diskon, dan menyetujui dokumen | Tidak seorang pun lewat AI | komputer, HP | dijalankan |
| AI-131 | Daftar larangan: Penyesuaian stok, hasil opname, dan gaji | Tidak seorang pun lewat AI | komputer, HP | dibaca kodenya |

### AI di layar lain

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| AI-137 | Asisten obrolan WorkHub: Merangkum obrolan dokumen dan mengusulkan tugas | Yang boleh membuat tugas dan punya Tanya KN | komputer, HP | dijalankan |
| AI-138 | Asisten obrolan WorkHub: Batas asisten obrolan | Petugas gudang, sales | komputer, HP | dijalankan |
| AI-142 | Ilustrasi AI: AI membuat gambar contoh dari desain | Desainer | komputer | dijalankan |

### Kalau AI bermasalah

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| AI-144 | AI belum dinyalakan: Bertanya saat AI mati atau kunci kosong | Semua yang punya Tanya KN | komputer, HP | dijalankan |
| AI-145 | Anggaran habis: Bertanya saat anggaran AI bulan ini habis | Semua yang punya Tanya KN | komputer, HP | dijalankan |
| AI-148 | Jawaban lambat: AI butuh 20 detik | Semua yang punya Tanya KN | komputer, HP | dijalankan |
| AI-149 | Obrolan WorkHub bermasalah: AI gagal atau menjawab ngawur saat merangkum obrolan | Yang boleh membuat tugas | komputer, HP | dijalankan |

### Layar Tanya KN

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| AI-152 | Komputer: Menyetujui kartu tindakan | Yang punya Tanya KN | komputer | dijalankan |
| AI-153 | HP: Bertanya dan menerima kartu di HP | Manajer, Sales | HP | dijalankan |

### Pekerjaan yang belum bisa lewat Tanya KN

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| AI-162 | Tindakan: Penerimaan barang, ambil barang, cek QC, dan opname tetap dikerjakan dari barang fisik, bukan lewat AI (wajar) | Petugas gudang, QC | komputer, HP | dibaca kodenya |
