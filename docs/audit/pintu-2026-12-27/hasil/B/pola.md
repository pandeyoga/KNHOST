# Mengapa ini terus terjadi: 14 sebab

> Dibuat skrip (`python alat/gabung.py`) dari `putusan_pola.json`; jangan diubah dengan tangan.

1494 temuan (250 berat, 811 sedang, 433 ringan; 7 yang terbantah dan 1 yang memang disengaja tidak dihitung) dikelompokkan menurut sebabnya. Satu temuan hanya masuk satu sebab, yaitu yang paling dekat. Memperbaiki sebabnya menutup banyak temuan sekaligus dan mencegah yang baru.

| Sebab | Temuan | Berat |
|---|---|---|
| 1. Aturannya dipasang di tombolnya, bukan di tempat hasilnya dicatat | 353 | 61 |
| 2. Satu catatan berubah, catatan yang bergantung padanya tidak ikut berubah | 234 | 55 |
| 3. Tiap pintu mengisi harga, satuan, gudang, tanggal, dan grade menurut caranya sendiri | 150 | 42 |
| 4. Bisa dicatat, tidak bisa dibatalkan atau dibetulkan | 67 | 25 |
| 5. Tombolnya ada tetapi selalu ditolak, atau pesannya menyuruh ke jalan yang tidak ada | 121 | 22 |
| 6. Tiap pintu tidak membawa nomor asalnya, jadi hal yang sama dicatat dua kali atau diketik ulang | 78 | 17 |
| 7. Kenyataan yang lebih sedikit dari catatan tidak punya pilihan | 19 | 8 |
| 8. Yang menunggu keputusan tidak berada di satu daftar, dan jendela keputusannya tidak seragam | 46 | 6 |
| 9. HP, alat pindai, dan gerbang dibuat sebagai aplikasi kedua | 66 | 5 |
| 10. Pintu lama tidak ditutup sesudah pintu baru dibuat | 37 | 4 |
| 11. Isian dan pengaturan disimpan, tetapi tidak ada yang membacanya | 37 | 3 |
| 12. Angka yang sama dihitung di banyak tempat | 151 | 2 |
| 13. Satu hal punya banyak nama, atau satu nama dipakai untuk hal berbeda | 80 | 0 |
| 14. Kabarnya tidak sampai ke orang yang harus bertindak | 55 | 0 |

## 1. Aturannya dipasang di tombolnya, bukan di tempat hasilnya dicatat

Setiap layar membawa penjaganya sendiri: izin, alasan, batas nilai, orang kedua, anggaran, dan akibat lanjutannya. Begitu ada tombol kedua untuk pekerjaan yang sama, penjaga itu harus ditulis lagi, dan biasanya ada yang tertinggal.

**Contoh terkuat**

* Rp20 juta ditolak lewat Selisih bayar, tetapi keluar lewat Kasus Keuangan oleh satu orang finance. (PG-471)
* Harga pesanan yang sudah disepakati ditimpa tanpa persetujuan dan tanpa kabar ke sales. (PG-009)
* Cara lama tidak membuat tugas untuk sisa barang; kirimannya besok ditolak di semua pintu. (PG-270)
* Sekali tekan menambah 100 kg siap jual tanpa alasan, nomor dokumen, dan pembukuan. (PG-314)

**Perbaikan di sumbernya:** Satu pekerjaan, satu fungsi di server yang memeriksa semua syarat dan mengerjakan semua akibatnya. Layar, HP, Tanya KN, dan tugas otomatis hanya memanggilnya. Pemeriksa otomatis menolak kode yang menulis stok, uang, atau status di luar fungsi itu.

**Berat (61):** PG-001, 006, 008, 009, 127, 143, 154, 155, 158, 201, 210, 212, 213, 215, 262, 265, 266, 268, 270, 312, 314, 336, 362, 373, 411, 412, 413, 414, 416, 441, 471, 475, 507, 510, 511, 513, 519, 533, 548, 574, 605, 643, 786, 806, 873, 910, 912, 913, 915, 921, 922, 923, 978, 1026, 1029, 1107, 1253, 1261, 1268, 1364, 1447

**Sedang (199):** PG-012, 013, 018, 025, 027, 028, 029, 030, 031, 033, 052, 054, 057, 076, 077, 079, 082, 085, 088, 089, 090, 092, 094, 096, 099, 100, 101, 103, 130, 137, 145, 146, 162, 163, 166, 176, 178, 179, 218, 223, 225, 229, 233, 239, 241, 243, 273, 275, 277, 280, 282, 288, 290, 293, 294, 296, 315, 316, 320, 321, 326, 327, 334, 335, 338, 372, 381, 395, 423, 428, 432, 450, 454, 459, 477, 480, 493, 496, 497, 522, 526, 539, 556, 558, 559, 560, 564, 570, 581, 583, 584, 585, 586, 591, 592, 593, 600, 610, 615, 617, 623, 624, 628, 649, 652, 654, 655, 672, 700, 701, 723, 733, 734, 735, 748, 772, 776, 777, 788, 797, 825, 834, 835, 836, 837, 845, 848, 852, 882, 884, 887, 890, 898, 924, 928, 930, 938, 945, 946, 949, 950, 952, 982, 987, 990, 1003, 1007, 1030, 1034, 1039, 1045, 1057, 1058, 1064, 1087, 1090, 1091, 1094, 1113, 1120, 1137, 1138, 1140, 1143, 1149, 1160, 1161, 1164, 1165, 1188, 1225, 1255, 1257, 1258, 1263, 1271, 1285, 1288, 1290, 1294, 1310, 1313, 1320, 1325, 1331, 1340, 1359, 1366, 1384, 1385, 1397, 1411, 1466, 1473, 1474, 1483, 1484, 1485, 1490

**Ringan (93):** PG-041, 062, 065, 066, 067, 068, 069, 104, 108, 110, 114, 116, 118, 121, 122, 185, 186, 189, 245, 247, 248, 252, 255, 304, 344, 352, 357, 400, 405, 437, 466, 501, 528, 542, 544, 572, 599, 601, 635, 638, 641, 642, 658, 674, 714, 783, 855, 863, 864, 865, 870, 894, 902, 904, 909, 960, 961, 965, 967, 970, 1012, 1014, 1015, 1018, 1050, 1098, 1100, 1124, 1125, 1128, 1130, 1131, 1132, 1195, 1197, 1218, 1249, 1250, 1265, 1267, 1278, 1300, 1302, 1315, 1349, 1356, 1360, 1398, 1399, 1424, 1461, 1476, 1494

## 2. Satu catatan berubah, catatan yang bergantung padanya tidak ikut berubah

Pesanan, truk, sample, desain, tagihan, kontrabon, dan kasus saling menunjuk, tetapi perubahan di satu sisi hanya ditulis di sisi itu. Pasangannya tetap berjalan dengan isi lama, atau buntu karena menunjuk sesuatu yang sudah batal. Termasuk benda yang sama yang dicatat di dua daftar, seperti dua macam Tahan dan dua macam saldo pelanggan.

**Contoh terkuat**

* Tujuan dan tanggal diganti sales, truknya tetap berangkat ke alamat lama tiga hari lebih cepat. (PG-365)
* Kain yang masih di tempat celup bisa dijual. (PG-415)
* Tagihannya batal, PPN masukannya tetap diklaim. (PG-516)
* Barang khusus masih bisa dibelikan PO untuk pesanan yang sudah batal. (PG-126)

**Perbaikan di sumbernya:** Setiap pekerjaan mengumumkan 'ini berubah' dan 'ini batal' di satu tempat; semua yang bergantung padanya terdaftar di sana dan wajib menjawab: ikut berubah, ikut batal, atau menahan. Satu benda hanya punya satu tempat mencatat keadaannya.

**Berat (55):** PG-003, 004, 074, 123, 126, 129, 156, 157, 198, 309, 313, 363, 365, 371, 415, 468, 469, 516, 549, 565, 580, 603, 608, 609, 622, 644, 764, 765, 787, 811, 813, 815, 875, 876, 911, 917, 920, 976, 981, 1021, 1054, 1076, 1108, 1151, 1152, 1153, 1174, 1176, 1178, 1279, 1281, 1282, 1304, 1305, 1344

**Sedang (136):** PG-010, 011, 020, 026, 034, 035, 049, 051, 055, 056, 078, 083, 095, 134, 140, 141, 159, 161, 170, 180, 182, 216, 221, 231, 240, 244, 272, 278, 317, 319, 379, 380, 386, 387, 389, 390, 391, 392, 420, 421, 426, 447, 451, 452, 453, 479, 484, 485, 486, 488, 490, 492, 500, 530, 534, 535, 536, 541, 569, 578, 590, 594, 611, 613, 616, 618, 620, 621, 629, 630, 653, 669, 727, 742, 757, 758, 759, 770, 775, 790, 793, 803, 823, 824, 830, 832, 833, 838, 841, 844, 849, 878, 881, 926, 953, 954, 991, 992, 995, 1000, 1002, 1036, 1043, 1061, 1062, 1066, 1086, 1119, 1123, 1154, 1156, 1166, 1189, 1191, 1203, 1212, 1254, 1256, 1269, 1292, 1295, 1311, 1312, 1341, 1346, 1383, 1410, 1417, 1418, 1419, 1420, 1430, 1449, 1450, 1488, 1491

**Ringan (43):** PG-015, 070, 071, 107, 117, 187, 197, 259, 347, 402, 506, 656, 657, 675, 717, 754, 762, 779, 799, 906, 956, 966, 1069, 1070, 1074, 1219, 1260, 1274, 1275, 1277, 1297, 1303, 1316, 1317, 1319, 1321, 1328, 1348, 1350, 1362, 1363, 1370, 1434

## 3. Tiap pintu mengisi harga, satuan, gudang, tanggal, dan grade menurut caranya sendiri

Dokumen yang sama dirakit ulang di setiap pintu. Yang tidak diketik orang diisi dengan tebakan masing-masing: harga jual dijadikan harga beli, satuan ditukar tanpa mengubah jumlah, gudang pertama yang ada, tanggal hari ini, grade A.

**Contoh terkuat**

* Kurang 400 yard menjadi permintaan 400 roll, Rp1,3 miliar, seharusnya sekitar Rp22 juta. (PG-200)
* PO dari permintaan memakai harga jual Rp95.000, harga belinya Rp54.864. (PG-203)
* Opname mengurangi roll yang masih ada di rak, bukan roll yang hilang. (PG-311)
* Barang datang 250 yard, yang masuk stok hanya 150. (PG-264)

**Perbaikan di sumbernya:** Satu perakit per dokumen yang mengisi harga, satuan, gudang, termin, dan tanggal dari sumber yang sama, lalu dipakai semua pintu. Harga beli tidak pernah diisi dari harga jual; bila tidak diketahui dibiarkan kosong dan wajib diisi orang.

**Berat (42):** PG-005, 072, 073, 200, 203, 204, 205, 209, 211, 214, 264, 267, 311, 360, 367, 408, 410, 512, 517, 576, 587, 604, 606, 719, 805, 809, 812, 814, 817, 818, 972, 977, 979, 1023, 1025, 1027, 1052, 1175, 1177, 1280, 1306, 1365

**Sedang (81):** PG-023, 024, 036, 075, 087, 097, 136, 139, 142, 181, 219, 228, 230, 232, 234, 235, 276, 279, 284, 289, 337, 377, 429, 476, 481, 498, 527, 532, 557, 561, 562, 612, 631, 663, 664, 702, 724, 725, 736, 743, 766, 773, 821, 822, 839, 850, 899, 929, 932, 934, 937, 951, 984, 986, 1032, 1047, 1048, 1063, 1065, 1080, 1142, 1148, 1167, 1168, 1180, 1183, 1186, 1190, 1202, 1204, 1205, 1206, 1208, 1209, 1210, 1242, 1243, 1244, 1246, 1386, 1428

**Ringan (27):** PG-039, 040, 111, 120, 306, 348, 349, 350, 465, 858, 868, 869, 903, 908, 1017, 1150, 1172, 1196, 1207, 1217, 1272, 1276, 1299, 1322, 1372, 1412, 1453

## 4. Bisa dicatat, tidak bisa dibatalkan atau dibetulkan

Pintu maju dibuat, pintu mundurnya tidak. Pesan penolakannya sering menyuruh 'batalkan lewat dokumen asalnya', padahal di sana tombolnya tidak ada. Orang lalu membuat catatan palsu atau jurnal tangan supaya angkanya cocok.

**Contoh terkuat**

* Transfer pengembalian yang gagal tetap tercatat keluar Rp4 juta; Kas, Kasus, dan admin sama-sama ditolak. (PG-472)
* Titipan bank yang salah alamat membuat pesanan orang lain lunas selamanya. (PG-473)
* Jumlah barang datang yang salah hitung tidak bisa dikoreksi di PO-nya; tagihan 250 yard lolos untuk 240 yard. (PG-269)
* Bayar antar-PT yang salah tidak punya jalan kembali. (PG-577)

**Perbaikan di sumbernya:** Tidak ada tombol catat tanpa pasangan batalnya. Untuk setiap pekerjaan uang dan stok, pembatalannya ditulis dan diuji bersamaan: semua yang ditulis saat maju dikembalikan saat mundur, dengan alasan dan orang kedua yang sama.

**Berat (25):** PG-125, 199, 263, 269, 370, 442, 467, 472, 473, 508, 509, 515, 521, 550, 551, 553, 554, 555, 577, 607, 718, 816, 1283, 1335, 1336

**Sedang (31):** PG-144, 184, 295, 446, 482, 489, 529, 648, 747, 769, 771, 774, 892, 897, 931, 943, 994, 998, 1092, 1116, 1184, 1193, 1259, 1270, 1284, 1286, 1291, 1309, 1339, 1345, 1353

**Ringan (11):** PG-193, 346, 540, 901, 963, 1129, 1314, 1347, 1367, 1369, 1371

## 5. Tombolnya ada tetapi selalu ditolak, atau pesannya menyuruh ke jalan yang tidak ada

Layar tidak tahu syarat yang dipakai server, dan pesan penolakan ditulis tanpa memastikan jalan keluarnya benar-benar ada. Orang berputar dari satu layar ke layar lain tanpa bisa menyelesaikan pekerjaannya.

**Contoh terkuat**

* Sekali Lepas reservasi, pesanan jadi draf yang tidak bisa dijalankan dari mana pun. (PG-002)
* Kain BS dari pemasok tidak bisa diterima: alasannya wajib, kotaknya tidak tersedia. (PG-419)
* Surat jalan yang sudah terbit tidak bisa naik truk mana pun lewat perjalanan. (PG-361)
* Layar menulis dokumen terkirim, pelanggan hanya menerima nama berkasnya. (PG-661)

**Perbaikan di sumbernya:** Server yang sama menjawab 'boleh atau tidak, dan bila tidak, lewat mana', lalu layar menampilkan tombol menurut jawaban itu. Setiap pesan penolakan menyebut pintu yang diuji otomatis bisa dibuka oleh peran yang membacanya.

**Berat (22):** PG-002, 007, 128, 148, 310, 361, 364, 369, 409, 417, 419, 547, 579, 602, 661, 721, 722, 785, 807, 810, 916, 1307

**Sedang (65):** PG-019, 032, 058, 080, 084, 102, 131, 135, 138, 183, 222, 261, 286, 383, 384, 385, 394, 396, 444, 449, 457, 483, 524, 525, 531, 568, 619, 626, 647, 756, 760, 831, 851, 854, 879, 880, 889, 891, 927, 1001, 1004, 1038, 1059, 1085, 1088, 1089, 1111, 1112, 1117, 1118, 1144, 1155, 1163, 1185, 1200, 1201, 1289, 1326, 1337, 1352, 1421, 1471, 1480, 1482, 1502

**Ringan (34):** PG-037, 061, 113, 195, 250, 504, 546, 676, 709, 752, 753, 782, 857, 872, 958, 969, 971, 1016, 1067, 1075, 1096, 1103, 1133, 1170, 1298, 1329, 1334, 1343, 1355, 1368, 1373, 1374, 1396, 1493

## 6. Tiap pintu tidak membawa nomor asalnya, jadi hal yang sama dicatat dua kali atau diketik ulang

Dokumen berikutnya tidak diberi tahu dari mana asalnya: tagihan tidak tahu catatan ongkirnya, kwitansi tidak tahu laporan bayarnya, mutasi bank tidak tahu kas yang sudah ada. Sistem tidak bisa melihat bahwa itu hal yang sama, dan orang mengetik lagi isian yang sudah pernah diisi.

**Contoh terkuat**

* Uang Rp3 juta menjadi dua kwitansi, pesanannya tercatat terbayar Rp6 juta. (PG-474)
* Satu perjalanan ditagih dan disahkan dua kali, Rp400.000 untuk ongkir Rp200.000. (PG-366)
* Kelebihan Rp4 juta dikembalikan dua kali, Rp8 juta keluar. (PG-470)
* Setoran pajak dari menu dicatat lagi dari baris banknya. (PG-575)

**Perbaikan di sumbernya:** Setiap catatan uang dan barang wajib menyimpan nomor asalnya, dan sistem menolak catatan kedua untuk asal yang sama. Bila asalnya belum diketahui, tawarkan calon yang cocok lebih dulu sebelum membuat catatan baru. Semua tombol simpan memakai tanda kirim sekali.

**Berat (17):** PG-202, 366, 368, 470, 474, 514, 552, 575, 877, 914, 1077, 1078, 1106, 1135, 1136, 1179, 1262

**Sedang (37):** PG-017, 227, 292, 298, 299, 343, 376, 378, 422, 443, 478, 499, 563, 567, 625, 632, 650, 699, 761, 796, 820, 827, 829, 847, 988, 1033, 1044, 1110, 1114, 1115, 1139, 1147, 1187, 1194, 1213, 1287, 1308

**Ringan (24):** PG-043, 196, 254, 301, 464, 543, 781, 801, 802, 860, 866, 871, 962, 1051, 1169, 1199, 1266, 1273, 1296, 1327, 1332, 1338, 1358, 1378

## 7. Kenyataan yang lebih sedikit dari catatan tidak punya pilihan

Layarnya hanya menyediakan "semua" atau "tidak sama sekali". Di lapangan yang datang, yang dimuat, atau yang diterima sering kurang satu dua roll. Karena tidak ada tempat menuliskannya, orang memilih yang terdekat, lalu stok, tagihan, dan barang di rak tidak sama lagi.

**Contoh terkuat**

* Toko menerima 15 dari 20 roll; sopir hanya bisa menekan Serahkan semua, dan 20 roll tetap ditagih. (PG-975)
* Petugas memindai 58 dari 60 roll; sistem mencatat 60 roll berangkat. (PG-918)
* Mitra mengembalikan 6 dari 10 roll; 4 sisanya harus ditulis nol atau tidak ada yang bisa diterima. (PG-1028)
* Pindah gudang yang dibatalkan tidak bisa ditutup karena satu roll tidak ikut pulang. (PG-919)

**Perbaikan di sumbernya:** Setiap serah terima (terima, muat, serahkan, kembali) dicatat per roll dengan tiga jawaban: ada, tidak ada, atau rusak. Yang tidak ada langsung menjadi tugas orang yang memegangnya, dan jumlah di stok serta tagihan mengikuti yang ada.

**Berat (8):** PG-358, 918, 919, 973, 975, 1022, 1024, 1028

**Sedang (11):** PG-283, 329, 445, 745, 853, 888, 896, 983, 1046, 1146, 1448

## 8. Yang menunggu keputusan tidak berada di satu daftar, dan jendela keputusannya tidak seragam

Pusat Persetujuan, Kotak Kerja, beranda, lonceng, dan HP masing-masing mengumpulkan antreannya sendiri. Ada jenis yang tidak tampil di mana pun, ada yang tampil dua kali, dan sebagian tombol menyetujui tanpa memperlihatkan isi yang terbaru.

**Contoh terkuat**

* PO dilihat Rp10 juta, yang disetujui sudah Rp100 juta. (PG-207)
* Lonceng menyetujui sekali tekan dengan nilai yang bisa sudah lama. (PG-208)
* Tujuh jenis keputusan, termasuk rekening bank dan kenaikan gaji, tidak muncul di Pusat Persetujuan. (PG-687)
* Kotak Kerja berkata 'semua yang menunggu Anda', isinya hanya empat jenis. (PG-696)

**Perbaikan di sumbernya:** Satu daftar antrean di server untuk semua jenis; setiap layar hanya menyaringnya. Satu jendela keputusan: menampilkan isi terbaru, meminta alasan yang sama, bisa menolak, dan menolak bila isinya sudah berubah.

**Berat (6):** PG-207, 208, 720, 808, 1053, 1109

**Sedang (33):** PG-053, 147, 168, 169, 177, 237, 238, 325, 330, 538, 671, 687, 688, 689, 691, 692, 693, 694, 695, 696, 697, 698, 728, 741, 755, 791, 893, 1083, 1158, 1159, 1234, 1235, 1236

**Ringan (7):** PG-046, 257, 710, 712, 713, 859, 1216

## 9. HP, alat pindai, dan gerbang dibuat sebagai aplikasi kedua

Pekerjaan yang sama ditulis ulang untuk alat lain dengan isian yang lebih sedikit dan lingkup yang berbeda. Yang tidak ada isiannya diisi diam-diam atau ditolak server.

**Contoh terkuat**

* Alat pindai mengecek muat seluruh pesanan, padahal truknya hanya membawa sebagian. (PG-359)
* Harga borongan mitra tersimpan sebagai harga per satuan karena HP tidak menanyakannya. (PG-124)
* ACC desain di HP selalu ditolak. (PG-167)
* Barang pindahan yang batal di jalan hanya bisa diterima kembali dari komputer. (PG-331)

**Perbaikan di sumbernya:** Daftar isian dan pilihan tiap pekerjaan dikirim dari server; komputer, HP, dan alat pindai menampilkan daftar yang sama dengan bentuk berbeda. Bila satu alat memang tidak bisa, ia mengatakannya dan menunjuk pintu yang bisa.

**Berat (5):** PG-124, 359, 974, 980, 1426

**Sedang (34):** PG-022, 059, 133, 167, 291, 297, 318, 331, 332, 333, 374, 375, 430, 792, 794, 885, 886, 900, 933, 936, 942, 947, 948, 993, 997, 1008, 1035, 1037, 1041, 1055, 1056, 1060, 1093, 1416

**Ringan (27):** PG-063, 109, 150, 194, 300, 302, 324, 351, 398, 438, 636, 716, 905, 959, 964, 1009, 1010, 1011, 1013, 1019, 1020, 1049, 1068, 1071, 1073, 1104, 1333

## 10. Pintu lama tidak ditutup sesudah pintu baru dibuat

Setiap perbaikan menambah pintu, yang lama dibiarkan untuk berjaga-jaga. Alamatnya masih menerima perintah dengan aturan lama yang lebih longgar, dan kadang masih punya tombol.

**Contoh terkuat**

* Alamat lama melahirkan 100 yard siap jual tanpa PO, tanpa jurnal, walau pintu resminya sudah ditutup. (PG-271)
* Alamat lama setelan lot, makloon, penerimaan, SDM, dan gaji masih mengubah nilai tanpa riwayat. (PG-668)
* Dua cara terima barang terbuka bersamaan untuk PO yang sama. (PG-285)
* Jendela periksa mutu lama menyimpan hasil yang tidak dibaca SPK-nya. (PG-425)

**Perbaikan di sumbernya:** Pintu baru belum dianggap selesai sebelum pintu lamanya ditutup atau diarahkan. Pemeriksa otomatis mendaftar semua alamat yang tidak dipanggil layar atau alat mana pun dan menolak bila jumlahnya bertambah.

**Berat (4):** PG-098, 271, 418, 425

**Sedang (12):** PG-160, 164, 165, 226, 285, 431, 460, 596, 646, 668, 670, 989

**Ringan (21):** PG-038, 042, 045, 047, 112, 119, 153, 192, 249, 407, 434, 545, 597, 598, 673, 678, 862, 867, 968, 1072, 1134

## 11. Isian dan pengaturan disimpan, tetapi tidak ada yang membacanya

Kotaknya tersedia dan nilainya tersimpan, jadi orang mengira aturannya berjalan. Bagian yang seharusnya memakainya membaca tempat lain, atau angkanya ditulis mati di layar.

**Contoh terkuat**

* Cara bayar yang diisi di data pelanggan tidak pernah dipakai saat pesanan dibuat. (PG-048)
* Kop dan tata letak dasar yang diatur tidak mengubah cetakan apa pun. (PG-662)
* 'Boleh kirim sebagian' dimatikan, pengiriman sebagian tetap jalan. (PG-382)
* Aturan kirim WhatsApp otomatis bisa dibuat untuk pemicu yang tidak pernah jalan. (PG-667)

**Perbaikan di sumbernya:** Pengaturan hanya boleh tampil bila ada yang membacanya, dan itu diperiksa otomatis: ubah nilainya, hasilnya harus berubah. Isian yang tidak dipakai dihapus dari layar.

**Berat (3):** PG-048, 662, 874

**Sedang (18):** PG-060, 093, 220, 382, 424, 456, 461, 665, 666, 667, 846, 1006, 1031, 1095, 1182, 1211, 1361, 1376

**Ringan (16):** PG-115, 151, 308, 356, 571, 778, 800, 861, 1097, 1126, 1127, 1173, 1198, 1377, 1379, 1381

## 12. Angka yang sama dihitung di banyak tempat

Tiap layar, unduhan, kabar, dan Tanya KN menulis rumusnya sendiri: ada yang membuang pesanan batal, ada yang tidak; ada yang satu PT, ada yang semua; ada yang berhenti di 100 atau 500 baris.

**Contoh terkuat**

* Lonceng menagih hutang menurut tanggal yang dihitungnya sendiri, bukan jatuh tempo di tagihan. (PG-518)
* Tanya KN menyarankan pesan lagi barang yang PO-nya masih berjalan. (PG-206)
* Toko tertulis Sehat di daftar, tertahan saat pesanannya dibuat. (PG-050)
* Satu target dibandingkan dengan tiga angka penjualan. (PG-634)

**Perbaikan di sumbernya:** Satu nama angka, satu fungsi di server, satu kalimat penjelas. Layar tidak menghitung ulang. Daftar angka di hasil audit ini menjadi daftar resminya, dan pemeriksa otomatis membandingkan hasil dua tempat yang memakai nama sama.

**Berat (2):** PG-206, 518

**Sedang (100):** PG-014, 050, 081, 086, 091, 132, 171, 172, 173, 174, 175, 217, 224, 236, 242, 274, 287, 322, 323, 339, 340, 341, 342, 354, 388, 393, 427, 448, 462, 463, 487, 494, 495, 520, 523, 537, 566, 582, 588, 589, 614, 627, 633, 634, 645, 651, 679, 680, 681, 682, 683, 684, 685, 686, 730, 737, 738, 739, 740, 744, 746, 767, 768, 819, 826, 883, 955, 996, 1079, 1082, 1084, 1121, 1122, 1141, 1157, 1162, 1192, 1220, 1221, 1222, 1223, 1226, 1227, 1228, 1229, 1230, 1231, 1232, 1233, 1245, 1390, 1402, 1403, 1404, 1422, 1456, 1458, 1467, 1468, 1481

**Ringan (49):** PG-044, 105, 191, 251, 260, 305, 307, 353, 355, 399, 401, 403, 404, 435, 436, 439, 440, 502, 503, 639, 659, 704, 705, 706, 708, 711, 749, 750, 751, 763, 798, 856, 907, 1101, 1171, 1247, 1301, 1324, 1330, 1357, 1394, 1423, 1425, 1435, 1440, 1463, 1464, 1479, 1492

## 13. Satu hal punya banyak nama, atau satu nama dipakai untuk hal berbeda

Nama ditulis di tiap layar tanpa daftar bersama, sehingga orang tidak tahu dua layar membicarakan hal yang sama, atau mengira dua hal berbeda itu sama.

**Contoh terkuat**

* 'Lepas' berarti maju ke gudang di satu tombol dan membuang pesanan di tombol sebelahnya. (PG-010)
* 'Batalkan retur' di alur baru hanya membatalkan uangnya. (PG-455)
* 'Barang terkirim' berarti surat jalan terbit, belum tentu truknya jalan. (PG-397)
* Retur tertulis Selesai padahal barangnya masih di toko. (PG-458)

**Perbaikan di sumbernya:** Satu kamus nama untuk pekerjaan, status, dan angka; layar mengambil tulisannya dari sana. Kata kerja yang berakibat berbeda tidak boleh sama.

**Sedang (15):** PG-328, 397, 455, 458, 726, 840, 941, 1081, 1224, 1387, 1388, 1405, 1429, 1431, 1486

**Ringan (65):** PG-106, 149, 152, 188, 190, 246, 256, 303, 345, 406, 433, 505, 573, 640, 660, 677, 703, 707, 780, 784, 957, 1099, 1102, 1248, 1252, 1323, 1342, 1391, 1393, 1395, 1400, 1401, 1406, 1407, 1408, 1409, 1413, 1414, 1415, 1432, 1433, 1436, 1437, 1438, 1439, 1441, 1442, 1443, 1444, 1445, 1446, 1451, 1452, 1454, 1455, 1459, 1460, 1465, 1469, 1470, 1472, 1475, 1495, 1496, 1498

## 14. Kabarnya tidak sampai ke orang yang harus bertindak

Kabar ditulis satu per satu di tiap pintu, dengan peran penerima yang diketik di sana. Pintu lain untuk pekerjaan yang sama lupa mengabari, mengabari peran yang tidak berwenang, atau memakai alamat layar yang tidak dikenal lonceng. Kabar yang sudah beres juga tidak ditarik.

**Contoh terkuat**

* PO di atas Rp25 juta hanya dikabarkan ke Admin, padahal Manajer juga berwenang. (PG-842)
* Empat jenis kabar dikirim ke Manajer atau Admin Gudang tetapi tidak pernah tampil di lonceng mereka. (PG-1240)
* Pindah gudang berpindah tangan tiga kali tanpa satu kabar pun. (PG-939)
* Pesanan pelanggan batal, pembelian barangnya jalan terus karena tidak diberi tahu. (PG-732)

**Perbaikan di sumbernya:** Satu daftar kejadian: tiap perpindahan tangan punya satu penerima yang dihitung dari siapa yang boleh mengerjakan langkah berikutnya, bukan dari nama peran. Kabar terbit dan padam dari perubahan status dokumennya, bukan dari tombolnya.

**Sedang (39):** PG-016, 021, 281, 729, 731, 732, 789, 795, 804, 828, 842, 843, 895, 925, 935, 939, 940, 944, 985, 999, 1005, 1040, 1042, 1145, 1181, 1214, 1215, 1237, 1238, 1239, 1240, 1241, 1351, 1375, 1389, 1427, 1457, 1487, 1489

**Ringan (16):** PG-253, 258, 715, 1105, 1251, 1318, 1380, 1382, 1392, 1462, 1477, 1478, 1497, 1499, 1500, 1501
