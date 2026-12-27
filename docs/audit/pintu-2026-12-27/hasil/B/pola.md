# Mengapa ini terus terjadi: dua belas sebab

> Dibuat skrip (`python alat/gabung.py`) dari `putusan_pola.json`; jangan diubah dengan tangan.

717 temuan (137 berat, 406 sedang, 174 ringan) dikelompokkan menurut sebabnya. Satu temuan hanya masuk satu sebab, yaitu yang paling dekat. Memperbaiki sebabnya menutup banyak temuan sekaligus dan mencegah yang baru.

| Sebab | Temuan | Berat |
|---|---|---|
| 1. Aturannya dipasang di tombolnya, bukan di tempat hasilnya dicatat | 199 | 38 |
| 2. Satu catatan berubah, catatan yang bergantung padanya tidak ikut berubah | 116 | 24 |
| 3. Tiap pintu mengisi harga, satuan, gudang, tanggal, dan grade menurut caranya sendiri | 68 | 22 |
| 4. Bisa dicatat, tidak bisa dibatalkan atau dibetulkan | 32 | 19 |
| 5. Tombolnya ada tetapi selalu ditolak, atau pesannya menyuruh ke jalan yang tidak ada | 54 | 16 |
| 6. Tiap pintu tidak membawa nomor asalnya, jadi hal yang sama dicatat dua kali atau diketik ulang | 33 | 8 |
| 7. Angka yang sama dihitung di banyak tempat | 83 | 2 |
| 8. Yang menunggu keputusan tidak berada di satu daftar, dan jendela keputusannya tidak seragam | 32 | 2 |
| 9. Pintu lama tidak ditutup sesudah pintu baru dibuat | 31 | 2 |
| 10. HP, alat pindai, dan gerbang dibuat sebagai aplikasi kedua | 30 | 2 |
| 11. Isian dan pengaturan disimpan, tetapi tidak ada yang membacanya | 17 | 2 |
| 12. Satu hal punya banyak nama, atau satu nama dipakai untuk hal berbeda | 22 | 0 |

## 1. Aturannya dipasang di tombolnya, bukan di tempat hasilnya dicatat

Setiap layar membawa penjaganya sendiri: izin, alasan, batas nilai, orang kedua, anggaran, dan akibat lanjutannya. Begitu ada tombol kedua untuk pekerjaan yang sama, penjaga itu harus ditulis lagi, dan biasanya ada yang tertinggal.

**Contoh terkuat**

* Rp20 juta ditolak lewat Selisih bayar, tetapi keluar lewat Kasus Keuangan oleh satu orang finance. (PG-471)
* Harga pesanan yang sudah disepakati ditimpa tanpa persetujuan dan tanpa kabar ke sales. (PG-009)
* Cara lama tidak membuat tugas untuk sisa barang; kirimannya besok ditolak di semua pintu. (PG-270)
* Sekali tekan menambah 100 kg siap jual tanpa alasan, nomor dokumen, dan pembukuan. (PG-314)

**Perbaikan di sumbernya:** Satu pekerjaan, satu fungsi di server yang memeriksa semua syarat dan mengerjakan semua akibatnya. Layar, HP, Tanya KN, dan tugas otomatis hanya memanggilnya. Pemeriksa otomatis menolak kode yang menulis stok, uang, atau status di luar fungsi itu.

**Berat (38):** PG-001, 006, 008, 009, 127, 154, 155, 158, 201, 210, 212, 213, 215, 262, 265, 266, 268, 270, 312, 314, 362, 411, 412, 413, 414, 416, 441, 471, 475, 507, 510, 511, 513, 519, 548, 574, 605, 643

**Sedang (115):** PG-012, 013, 018, 025, 027, 028, 029, 030, 031, 033, 052, 054, 057, 076, 077, 079, 082, 085, 088, 089, 090, 092, 094, 096, 099, 100, 101, 103, 130, 137, 143, 145, 146, 162, 163, 166, 176, 178, 179, 218, 223, 225, 229, 233, 239, 241, 243, 273, 275, 277, 280, 282, 288, 290, 293, 294, 296, 315, 316, 320, 321, 326, 327, 334, 335, 336, 338, 372, 373, 381, 395, 423, 428, 432, 450, 454, 459, 477, 480, 493, 496, 497, 522, 526, 528, 533, 539, 556, 558, 559, 560, 564, 565, 570, 581, 583, 584, 585, 586, 591, 592, 593, 610, 615, 617, 623, 624, 628, 649, 652, 654, 655, 672, 700, 701

**Ringan (46):** PG-041, 062, 065, 066, 067, 068, 069, 104, 108, 110, 114, 116, 118, 121, 122, 185, 186, 189, 245, 247, 248, 252, 253, 255, 304, 344, 352, 357, 400, 405, 437, 466, 501, 542, 544, 572, 599, 600, 601, 635, 638, 641, 642, 658, 674, 714

## 2. Satu catatan berubah, catatan yang bergantung padanya tidak ikut berubah

Pesanan, truk, sample, desain, tagihan, kontrabon, dan kasus saling menunjuk, tetapi perubahan di satu sisi hanya ditulis di sisi itu. Pasangannya tetap berjalan dengan isi lama, atau buntu karena menunjuk sesuatu yang sudah batal. Termasuk benda yang sama yang dicatat di dua daftar, seperti dua macam Tahan dan dua macam saldo pelanggan.

**Contoh terkuat**

* Tujuan dan tanggal diganti sales, truknya tetap berangkat ke alamat lama tiga hari lebih cepat. (PG-365)
* Kain yang masih di tempat celup bisa dijual. (PG-415)
* Tagihannya batal, PPN masukannya tetap diklaim. (PG-516)
* Barang khusus masih bisa dibelikan PO untuk pesanan yang sudah batal. (PG-126)

**Perbaikan di sumbernya:** Setiap pekerjaan mengumumkan 'ini berubah' dan 'ini batal' di satu tempat; semua yang bergantung padanya terdaftar di sana dan wajib menjawab: ikut berubah, ikut batal, atau menahan. Satu benda hanya punya satu tempat mencatat keadaannya.

**Berat (24):** PG-003, 004, 074, 123, 126, 129, 156, 157, 198, 309, 313, 363, 365, 371, 415, 468, 469, 516, 549, 578, 580, 603, 608, 609

**Sedang (76):** PG-010, 011, 015, 020, 021, 026, 034, 035, 049, 051, 055, 056, 078, 083, 095, 134, 140, 141, 159, 161, 170, 180, 182, 216, 221, 231, 240, 244, 272, 278, 317, 319, 379, 380, 386, 387, 389, 390, 391, 392, 420, 421, 426, 447, 448, 451, 452, 453, 479, 484, 485, 486, 488, 490, 491, 492, 500, 530, 534, 535, 536, 569, 590, 594, 611, 613, 616, 618, 620, 621, 622, 629, 630, 644, 653, 669

**Ringan (16):** PG-070, 071, 107, 117, 187, 197, 259, 347, 402, 506, 637, 656, 657, 675, 715, 717

## 3. Tiap pintu mengisi harga, satuan, gudang, tanggal, dan grade menurut caranya sendiri

Dokumen yang sama dirakit ulang di setiap pintu. Yang tidak diketik orang diisi dengan tebakan masing-masing: harga jual dijadikan harga beli, satuan ditukar tanpa mengubah jumlah, gudang pertama yang ada, tanggal hari ini, grade A.

**Contoh terkuat**

* Kurang 400 yard menjadi permintaan 400 roll, Rp1,3 miliar, seharusnya sekitar Rp22 juta. (PG-200)
* PO dari permintaan memakai harga jual Rp95.000, harga belinya Rp54.864. (PG-203)
* Opname mengurangi roll yang masih ada di rak, bukan roll yang hilang. (PG-311)
* Barang datang 250 yard, yang masuk stok hanya 150. (PG-264)

**Perbaikan di sumbernya:** Satu perakit per dokumen yang mengisi harga, satuan, gudang, termin, dan tanggal dari sumber yang sama, lalu dipakai semua pintu. Harga beli tidak pernah diisi dari harga jual; bila tidak diketahui dibiarkan kosong dan wajib diisi orang.

**Berat (22):** PG-005, 072, 073, 200, 203, 204, 205, 209, 211, 214, 264, 267, 311, 360, 367, 408, 410, 512, 517, 576, 604, 606

**Sedang (37):** PG-023, 024, 036, 075, 087, 097, 136, 139, 142, 181, 219, 228, 230, 232, 234, 235, 276, 279, 284, 289, 337, 377, 429, 476, 481, 498, 527, 532, 557, 561, 562, 587, 612, 631, 663, 664, 702

**Ringan (9):** PG-039, 040, 111, 120, 306, 348, 349, 350, 465

## 4. Bisa dicatat, tidak bisa dibatalkan atau dibetulkan

Pintu maju dibuat, pintu mundurnya tidak. Pesan penolakannya sering menyuruh 'batalkan lewat dokumen asalnya', padahal di sana tombolnya tidak ada. Orang lalu membuat catatan palsu atau jurnal tangan supaya angkanya cocok.

**Contoh terkuat**

* Transfer pengembalian yang gagal tetap tercatat keluar Rp4 juta; Kas, Kasus, dan admin sama-sama ditolak. (PG-472)
* Titipan bank yang salah alamat membuat pesanan orang lain lunas selamanya. (PG-473)
* Jumlah barang datang yang salah hitung tidak bisa dikoreksi di PO-nya; tagihan 250 yard lolos untuk 240 yard. (PG-269)
* Bayar antar-PT yang salah tidak punya jalan kembali. (PG-577)

**Perbaikan di sumbernya:** Tidak ada tombol catat tanpa pasangan batalnya. Untuk setiap pekerjaan uang dan stok, pembatalannya ditulis dan diuji bersamaan: semua yang ditulis saat maju dikembalikan saat mundur, dengan alasan dan orang kedua yang sama.

**Berat (19):** PG-125, 199, 263, 269, 370, 442, 467, 472, 473, 508, 509, 515, 550, 551, 553, 554, 555, 577, 607

**Sedang (10):** PG-144, 184, 295, 329, 446, 482, 489, 521, 529, 648

**Ringan (3):** PG-193, 346, 540

## 5. Tombolnya ada tetapi selalu ditolak, atau pesannya menyuruh ke jalan yang tidak ada

Layar tidak tahu syarat yang dipakai server, dan pesan penolakan ditulis tanpa memastikan jalan keluarnya benar-benar ada. Orang berputar dari satu layar ke layar lain tanpa bisa menyelesaikan pekerjaannya.

**Contoh terkuat**

* Sekali Lepas reservasi, pesanan jadi draf yang tidak bisa dijalankan dari mana pun. (PG-002)
* Kain BS dari pemasok tidak bisa diterima: alasannya wajib, kotaknya tidak tersedia. (PG-419)
* Surat jalan yang sudah terbit tidak bisa naik truk mana pun lewat perjalanan. (PG-361)
* Layar menulis dokumen terkirim, pelanggan hanya menerima nama berkasnya. (PG-661)

**Perbaikan di sumbernya:** Server yang sama menjawab 'boleh atau tidak, dan bila tidak, lewat mana', lalu layar menampilkan tombol menurut jawaban itu. Setiap pesan penolakan menyebut pintu yang diuji otomatis bisa dibuka oleh peran yang membacanya.

**Berat (16):** PG-002, 007, 128, 261, 310, 358, 361, 364, 369, 409, 417, 419, 547, 579, 602, 661

**Sedang (29):** PG-019, 032, 058, 080, 084, 102, 131, 135, 138, 148, 183, 222, 286, 383, 384, 385, 394, 396, 444, 449, 457, 483, 524, 525, 531, 568, 619, 626, 647

**Ringan (9):** PG-037, 061, 113, 195, 250, 504, 546, 676, 709

## 6. Tiap pintu tidak membawa nomor asalnya, jadi hal yang sama dicatat dua kali atau diketik ulang

Dokumen berikutnya tidak diberi tahu dari mana asalnya: tagihan tidak tahu catatan ongkirnya, kwitansi tidak tahu laporan bayarnya, mutasi bank tidak tahu kas yang sudah ada. Sistem tidak bisa melihat bahwa itu hal yang sama, dan orang mengetik lagi isian yang sudah pernah diisi.

**Contoh terkuat**

* Uang Rp3 juta menjadi dua kwitansi, pesanannya tercatat terbayar Rp6 juta. (PG-474)
* Satu perjalanan ditagih dan disahkan dua kali, Rp400.000 untuk ongkir Rp200.000. (PG-366)
* Kelebihan Rp4 juta dikembalikan dua kali, Rp8 juta keluar. (PG-470)
* Setoran pajak dari menu dicatat lagi dari baris banknya. (PG-575)

**Perbaikan di sumbernya:** Setiap catatan uang dan barang wajib menyimpan nomor asalnya, dan sistem menolak catatan kedua untuk asal yang sama. Bila asalnya belum diketahui, tawarkan calon yang cocok lebih dulu sebelum membuat catatan baru. Semua tombol simpan memakai tanda kirim sekali.

**Berat (8):** PG-202, 366, 368, 470, 474, 514, 552, 575

**Sedang (19):** PG-017, 227, 292, 298, 299, 343, 376, 378, 422, 443, 478, 499, 563, 567, 595, 625, 632, 650, 699

**Ringan (6):** PG-043, 196, 254, 301, 464, 543

## 7. Angka yang sama dihitung di banyak tempat

Tiap layar, unduhan, kabar, dan Tanya KN menulis rumusnya sendiri: ada yang membuang pesanan batal, ada yang tidak; ada yang satu PT, ada yang semua; ada yang berhenti di 100 atau 500 baris.

**Contoh terkuat**

* Lonceng menagih hutang menurut tanggal yang dihitungnya sendiri, bukan jatuh tempo di tagihan. (PG-518)
* Tanya KN menyarankan pesan lagi barang yang PO-nya masih berjalan. (PG-206)
* Toko tertulis Sehat di daftar, tertahan saat pesanannya dibuat. (PG-050)
* Satu target dibandingkan dengan tiga angka penjualan. (PG-634)

**Perbaikan di sumbernya:** Satu nama angka, satu fungsi di server, satu kalimat penjelas. Layar tidak menghitung ulang. Daftar angka di hasil audit ini menjadi daftar resminya, dan pemeriksa otomatis membandingkan hasil dua tempat yang memakai nama sama.

**Berat (2):** PG-206, 518

**Sedang (52):** PG-014, 050, 081, 086, 091, 132, 171, 172, 173, 174, 175, 217, 224, 236, 242, 274, 287, 322, 323, 339, 340, 341, 342, 388, 393, 427, 462, 463, 487, 494, 495, 520, 523, 537, 566, 582, 588, 589, 614, 627, 633, 634, 645, 651, 679, 680, 681, 682, 683, 684, 685, 686

**Ringan (29):** PG-044, 064, 105, 191, 251, 260, 305, 307, 353, 354, 355, 399, 401, 403, 404, 435, 436, 439, 440, 502, 503, 541, 639, 659, 704, 705, 706, 708, 711

## 8. Yang menunggu keputusan tidak berada di satu daftar, dan jendela keputusannya tidak seragam

Pusat Persetujuan, Kotak Kerja, beranda, lonceng, dan HP masing-masing mengumpulkan antreannya sendiri. Ada jenis yang tidak tampil di mana pun, ada yang tampil dua kali, dan sebagian tombol menyetujui tanpa memperlihatkan isi yang terbaru.

**Contoh terkuat**

* PO dilihat Rp10 juta, yang disetujui sudah Rp100 juta. (PG-207)
* Lonceng menyetujui sekali tekan dengan nilai yang bisa sudah lama. (PG-208)
* Tujuh jenis keputusan, termasuk rekening bank dan kenaikan gaji, tidak muncul di Pusat Persetujuan. (PG-687)
* Kotak Kerja berkata 'semua yang menunggu Anda', isinya hanya empat jenis. (PG-696)

**Perbaikan di sumbernya:** Satu daftar antrean di server untuk semua jenis; setiap layar hanya menyaringnya. Satu jendela keputusan: menampilkan isi terbaru, meminta alasan yang sama, bisa menolak, dan menolak bila isinya sudah berubah.

**Berat (2):** PG-207, 208

**Sedang (24):** PG-016, 053, 147, 168, 169, 177, 237, 238, 281, 325, 330, 538, 671, 687, 688, 689, 691, 692, 693, 694, 695, 696, 697, 698

**Ringan (6):** PG-046, 257, 258, 710, 712, 713

## 9. Pintu lama tidak ditutup sesudah pintu baru dibuat

Setiap perbaikan menambah pintu, yang lama dibiarkan untuk berjaga-jaga. Alamatnya masih menerima perintah dengan aturan lama yang lebih longgar, dan kadang masih punya tombol.

**Contoh terkuat**

* Alamat lama melahirkan 100 yard siap jual tanpa PO, tanpa jurnal, walau pintu resminya sudah ditutup. (PG-271)
* Alamat lama setelan lot, makloon, penerimaan, SDM, dan gaji masih mengubah nilai tanpa riwayat. (PG-668)
* Dua cara terima barang terbuka bersamaan untuk PO yang sama. (PG-285)
* Jendela periksa mutu lama menyimpan hasil yang tidak dibaca SPK-nya. (PG-425)

**Perbaikan di sumbernya:** Pintu baru belum dianggap selesai sebelum pintu lamanya ditutup atau diarahkan. Pemeriksa otomatis mendaftar semua alamat yang tidak dipanggil layar atau alat mana pun dan menolak bila jumlahnya bertambah.

**Berat (2):** PG-271, 418

**Sedang (13):** PG-098, 160, 164, 165, 226, 285, 425, 431, 460, 596, 646, 668, 670

**Ringan (16):** PG-038, 042, 045, 047, 112, 119, 153, 192, 249, 407, 434, 545, 597, 598, 673, 678

## 10. HP, alat pindai, dan gerbang dibuat sebagai aplikasi kedua

Pekerjaan yang sama ditulis ulang untuk alat lain dengan isian yang lebih sedikit dan lingkup yang berbeda. Yang tidak ada isiannya diisi diam-diam atau ditolak server.

**Contoh terkuat**

* Alat pindai mengecek muat seluruh pesanan, padahal truknya hanya membawa sebagian. (PG-359)
* Harga borongan mitra tersimpan sebagai harga per satuan karena HP tidak menanyakannya. (PG-124)
* ACC desain di HP selalu ditolak. (PG-167)
* Barang pindahan yang batal di jalan hanya bisa diterima kembali dari komputer. (PG-331)

**Perbaikan di sumbernya:** Daftar isian dan pilihan tiap pekerjaan dikirim dari server; komputer, HP, dan alat pindai menampilkan daftar yang sama dengan bentuk berbeda. Bila satu alat memang tidak bisa, ia mengatakannya dan menunjuk pintu yang bisa.

**Berat (2):** PG-124, 359

**Sedang (17):** PG-022, 059, 133, 167, 283, 291, 297, 318, 324, 331, 332, 333, 374, 375, 430, 445, 690

**Ringan (11):** PG-063, 109, 150, 194, 300, 302, 351, 398, 438, 636, 716

## 11. Isian dan pengaturan disimpan, tetapi tidak ada yang membacanya

Kotaknya tersedia dan nilainya tersimpan, jadi orang mengira aturannya berjalan. Bagian yang seharusnya memakainya membaca tempat lain, atau angkanya ditulis mati di layar.

**Contoh terkuat**

* Cara bayar yang diisi di data pelanggan tidak pernah dipakai saat pesanan dibuat. (PG-048)
* Kop dan tata letak dasar yang diatur tidak mengubah cetakan apa pun. (PG-662)
* 'Boleh kirim sebagian' dimatikan, pengiriman sebagian tetap jalan. (PG-382)
* Aturan kirim WhatsApp otomatis bisa dibuat untuk pemicu yang tidak pernah jalan. (PG-667)

**Perbaikan di sumbernya:** Pengaturan hanya boleh tampil bila ada yang membacanya, dan itu diperiksa otomatis: ubah nilainya, hasilnya harus berubah. Isian yang tidak dipakai dihapus dari layar.

**Berat (2):** PG-048, 662

**Sedang (10):** PG-060, 093, 220, 382, 424, 456, 461, 665, 666, 667

**Ringan (5):** PG-115, 151, 308, 356, 571

## 12. Satu hal punya banyak nama, atau satu nama dipakai untuk hal berbeda

Nama ditulis di tiap layar tanpa daftar bersama, sehingga orang tidak tahu dua layar membicarakan hal yang sama, atau mengira dua hal berbeda itu sama.

**Contoh terkuat**

* 'Lepas' berarti maju ke gudang di satu tombol dan membuang pesanan di tombol sebelahnya. (PG-010)
* 'Batalkan retur' di alur baru hanya membatalkan uangnya. (PG-455)
* 'Barang terkirim' berarti surat jalan terbit, belum tentu truknya jalan. (PG-397)
* Retur tertulis Selesai padahal barangnya masih di toko. (PG-458)

**Perbaikan di sumbernya:** Satu kamus nama untuk pekerjaan, status, dan angka; layar mengambil tulisannya dari sana. Kata kerja yang berakibat berbeda tidak boleh sama.

**Sedang (4):** PG-328, 397, 455, 458

**Ringan (18):** PG-106, 149, 152, 188, 190, 246, 256, 303, 345, 406, 433, 505, 573, 640, 660, 677, 703, 707
