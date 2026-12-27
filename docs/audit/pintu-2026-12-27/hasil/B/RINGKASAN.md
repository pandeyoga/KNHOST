# Angka ringkas daftar temuan

> Dibuat skrip (`python alat/gabung.py`); jangan diubah dengan tangan.

**1494 temuan**: 250 berat, 811 sedang, 433 ringan. Digabung dari 1661 catatan pemeriksa. 7 temuan lain terbantah saat dijalankan dan 1 memang disengaja menurut keputusan pemilik; tetap ada di daftar, tidak dihitung.

| Pembuktian | Semua | Berat |
|---|---|---|
| Terbukti saat dijalankan | 1231 | 248 |
| Terbukti sebagian | 20 | 2 |
| Dibaca dari kode, belum dijalankan | 243 | 0 |
| Terbantah | 7 | - |
| Memang disengaja | 1 | - |

Pekerjaan di aplikasi: 788, 508 di antaranya punya lebih dari satu pintu.

## Per bidang

| | Temuan | Berat | Sedang | Ringan | Sudah terbukti |
|---|---|---|---|---|---|
| penjualan | 112 | 17 | 67 | 28 | 100 |
| pelanggan | 42 | 2 | 23 | 17 | 33 |
| barang harga | 76 | 6 | 40 | 30 | 63 |
| pesanan khusus rnd | 74 | 17 | 38 | 19 | 57 |
| desain pemasaran | 63 | 9 | 34 | 20 | 50 |
| pembelian | 143 | 32 | 70 | 41 | 119 |
| penerimaan | 92 | 15 | 53 | 24 | 85 |
| stok | 126 | 21 | 68 | 37 | 104 |
| pengiriman | 119 | 26 | 58 | 35 | 103 |
| mutu makloon | 74 | 24 | 33 | 17 | 62 |
| retur | 63 | 6 | 38 | 19 | 51 |
| piutang | 87 | 13 | 46 | 28 | 69 |
| hutang | 81 | 19 | 38 | 24 | 73 |
| kas bank | 43 | 12 | 27 | 4 | 37 |
| akuntansi antar pt | 55 | 10 | 33 | 12 | 50 |
| sdm | 74 | 17 | 40 | 17 | 63 |
| perangkat | 30 | 2 | 19 | 9 | 28 |
| pengaturan akses | 43 | 2 | 21 | 20 | 31 |
| meja laporan | 97 | 0 | 65 | 32 | 73 |

## Per sebab

| | Temuan | Berat | Sedang | Ringan | Sudah terbukti |
|---|---|---|---|---|---|
| Aturannya dipasang di tombolnya, bukan di tempat hasilnya dicatat | 353 | 61 | 199 | 93 | 319 |
| Satu catatan berubah, catatan yang bergantung padanya tidak ikut berubah | 234 | 55 | 136 | 43 | 210 |
| Tiap pintu mengisi harga, satuan, gudang, tanggal, dan grade menurut caranya sendiri | 150 | 42 | 81 | 27 | 127 |
| Bisa dicatat, tidak bisa dibatalkan atau dibetulkan | 67 | 25 | 31 | 11 | 63 |
| Tombolnya ada tetapi selalu ditolak, atau pesannya menyuruh ke jalan yang tidak ada | 121 | 22 | 65 | 34 | 109 |
| Tiap pintu tidak membawa nomor asalnya, jadi hal yang sama dicatat dua kali atau diketik ulang | 78 | 17 | 37 | 24 | 59 |
| Kenyataan yang lebih sedikit dari catatan tidak punya pilihan | 19 | 8 | 11 | 0 | 19 |
| Yang menunggu keputusan tidak berada di satu daftar, dan jendela keputusannya tidak seragam | 46 | 6 | 33 | 7 | 37 |
| HP, alat pindai, dan gerbang dibuat sebagai aplikasi kedua | 66 | 5 | 34 | 27 | 37 |
| Pintu lama tidak ditutup sesudah pintu baru dibuat | 37 | 4 | 12 | 21 | 29 |
| Isian dan pengaturan disimpan, tetapi tidak ada yang membacanya | 37 | 3 | 18 | 16 | 25 |
| Angka yang sama dihitung di banyak tempat | 151 | 2 | 100 | 49 | 118 |
| Satu hal punya banyak nama, atau satu nama dipakai untuk hal berbeda | 80 | 0 | 15 | 65 | 58 |
| Kabarnya tidak sampai ke orang yang harus bertindak | 55 | 0 | 39 | 16 | 41 |

## Kapan munculnya

| | Temuan | Berat | Sedang | Ringan | Sudah terbukti |
|---|---|---|---|---|---|
| Dipakai biasa pun salah | 364 | 45 | 193 | 126 | 285 |
| Tergantung pintu yang dipakai | 547 | 73 | 322 | 152 | 457 |
| Muncul saat ada kejadian di lapangan | 583 | 132 | 296 | 155 | 509 |

## Yang disangkut

| | Temuan | Berat | Sedang | Ringan | Sudah terbukti |
|---|---|---|---|---|---|
| Uang | 472 | 179 | 293 | 0 | 450 |
| Stok | 194 | 97 | 97 | 0 | 183 |
| Pajak | 38 | 14 | 24 | 0 | 35 |
| Barang salah kirim | 43 | 27 | 15 | 1 | 43 |
| Hanya waktu orang | 878 | 18 | 428 | 432 | 666 |

Satu temuan bisa menyangkut lebih dari satu hal, jadi jumlah tabel ini melebihi jumlah temuan. Kelompok dan yang disangkut untuk temuan sedang dan ringan sebagian besar perkiraan skrip dari kalimatnya; yang berat diperiksa satu per satu.

## Berat yang berubah sesudah dibuktikan

| Nomor | Dulu | Sekarang | Alasan |
|---|---|---|---|
| PG-015 Menghapus pengajuan harga langganan meninggalkan harga yang menunggu selamanya | sedang | ringan | Dijalankan (C/P03): hanya Admin yang bisa menghapus pengajuan, dan Nonaktifkan masih bisa menutup harganya |
| PG-098 Kode barang MTO dari pesanan khusus lama melewati R&D dan langsung boleh dijual | sedang | berat | Dijalankan (C/P04): barang bertanda perlu dilengkapi terjual Rp4.662.000 dengan harga target, melanggar keputusan pemilik K-56 |
| PG-143 Barang khusus tunggal bisa diganti barang lain lewat Ubah pesanan, yang banyak ditolak | sedang | berat | Dijalankan (C/P04): barangnya diganti, tetapi pembelian tetap membuat PO Rp11.322.000 untuk kain khusus yang tidak dipesan siapa pun |
| PG-148 Spesifikasi yang ditolak membuat sample-nya buntu | sedang | berat | Dijalankan (C/P04): harga tetap bisa dikunci sesudah spesifikasinya ditolak, lalu pesanan penjualannya memakai kode barang yang tidak pernah bisa dibeli atau dipenuhi |
| PG-261 Surat jalan yang dipecah ke dua gedung dalam satu PT: kedatangan kedua tidak bisa mulai dihitung | berat | sedang | Dijalankan (C/P07): nyata, tetapi dua gedung hanya terjadi bila peran gudang penerimaan diganti saat PO lama masih terbuka |
| PG-324 Opname RFID dari komputer dan alat pindai menghitung PT yang berbeda | sedang | ringan | Dijalankan (C/P17): hanya terjadi bila manajer atau admin yang memulai dari komputer; orang gudang selalu menghitung semua PT di gudangnya |
| PG-373 Roll yang sama bisa dipindai di dua tugas pesanan yang sama, padahal daftarnya menyembunyikannya | sedang | berat | Dijalankan (C/P09): kiriman kedua ditolak dan tidak ada jalan keluar; nilai pesanannya ikut turun |
| PG-521 Potongan uang muka bisa ditarik dari tagihan, tidak dari kontrabon | sedang | berat | Dijalankan (C/P13): potongan Rp45.000.000 yang salah tidak bisa ditarik dari pintu mana pun sesudah pembayaran pertama |
| PG-528 Tagihan barang yang cocok bersih menjadi hutang tanpa orang kedua berapa pun nilainya | sedang | ringan | Jawaban pemilik C12 (28 Des 2026): tagihan yang cocok memang boleh disahkan satu orang berapa pun nilainya; yang tersisa tulisan pengaturannya |
| PG-533 Memilih "cocokkan ke jumlah dipesan" membuat tagihan bisa dibayar penuh sebelum barang datang | sedang | berat | Dijalankan (C/P13): barang yang belum datang satu yard pun menjadi hutang dan dibayar penuh oleh satu orang pada pengaturan bawaan |
| PG-578 Bila antar-PT dibayar sebelum gudang menyetujui, selisih panjang roll tidak bisa ditagih atau dikembalikan | berat | sedang | Dijalankan (C/P15): hanya muncul bila roll diukur ulang di antara keputusan dan tugas gudang, dan nilainya sebesar selisih panjang (Rp93.240 di uji) |
| PG-587 Draf eliminasi dari Cari saldo antar-PT menghapus lagi yang sudah dihapus otomatis | sedang | berat | Dijalankan (C/P15): tombol sarannya membuat neraca grup salah Rp773 juta pada pengaturan bawaan |
| PG-622 Slip yang sudah dihitung tidak tahu lembur, absen, cuti, gaji, atau komisi berubah sesudahnya | sedang | berat | Dijalankan (C/P16): lembur yang disetujui di antara draf dan posting hilang dari slip tanpa peringatan dan tanpa susulan |
| PG-644 Roll potongan yang tagnya ditulis alat pindai tetap dianggap belum dicek | sedang | berat | Dijalankan (E5, C/P17): kiriman yang memuat satu potongan tidak bisa berangkat pada pengaturan bawaan bila tidak ada printer label RFID |
| PG-690 Di HP gudang Kotak Kerja tidak bisa dibuka; yang ada hanya Tugas saya | sedang | ringan | Dijalankan (C/P19): kabarnya membuka Kotak Kerja dengan benar di HP; sisanya hanya alamat langsung yang dialihkan |
| PG-894 Pilihan 'Tidak diwajibkan' untuk nomor lot tetap memperingatkan | sedang | ringan | Dijalankan (F2): kain celup tanpa nomor lot justru ditolak dalam aturan apa pun; yang tersisa peringatan yang tetap muncul walau sudah dimatikan |
| PG-940 Barang yang menggantung di jalan dan opname yang macet tidak muncul di meja siapa pun | ringan | sedang | Dijalankan (E5): gudang asal tidak pernah diberi tahu rollnya harus dicari, bukan hanya tampilannya |
| PG-972 Roll utuh yang ditolak QC diganti beberapa potongan, satu di antaranya hanya 4 yard | sedang | berat | Dijalankan (E5): potongan 15 sampai 36 cm ikut dikirim sebagai barang jual, dan satu potongan menahan seluruh truk |
| PG-984 Surat Pengambilan Barang kehilangan roll yang belum diambil begitu satu roll dipindai | berat | sedang | Dijalankan (F1): kekurangannya tetap tampil di layar tugas dan pesanannya belum selesai diambil; stok dan uang tidak berubah |
| PG-1006 Surat jalan menulis klaim paling lama 7 hari, sistem menerima retur sampai 21 hari | berat | sedang | Dijalankan (F1): tidak ada uang, stok, atau barang yang tercatat salah; akibatnya salah paham dengan pelanggan, dan perlu putusan pemilik |
| PG-1261 Pesanan tanpa PPN hanya bisa dibuat dari checkout | sedang | berat | Dijalankan (F2): pesanan khusus toko tanpa PPN tetap ditagih PPN Rp825.000 dan tidak ada pintu untuk membetulkannya; hanya mengenai toko tanpa PPN |
| PG-1262 Keputusan pemenuhan yang terkirim dua kali bisa melahirkan dua transaksi antar-PT | sedang | berat | Dijalankan (D/P19, F2): dua permintaan beli 302,59 yard langsung disetujui untuk satu kekurangan, dan dua transaksi antar-PT lahir dari keputusan yang sama, pada pengaturan bawaan |
| PG-1335 Penerimaan akhir hasil makloon yang salah tidak bisa dibatalkan | sedang | berat | Dijalankan (F2): stok, nilai persediaan, dan hutang jasa yang salah terima tidak bisa dibatalkan dari pintu mana pun |
| PG-1336 Perintah produksi yang telanjur diselesaikan tidak bisa dibatalkan | sedang | berat | Dijalankan (F2): salah ketik hasil produksi membuat 1.000 yard yang tidak ada masuk stok, dan membetulkannya membukukan rugi Rp7.938.000 oleh satu orang |
| PG-1344 Membatalkan faktur pengganti antar-PT membuat transaksinya tanpa faktur pajak sama sekali | sedang | berat | Dijalankan (F2): PPN keluaran dan masukan Rp387.816 satu transaksi hilang dari laporan dua PT tanpa tanda; sejenis dengan PG-469 |
| PG-1364 Rekening gaji karyawan bisa diganti satu orang tanpa persetujuan dan tanpa kabar | sedang | berat | Dasarnya disamakan dengan rekening pemasok (PG-806): satu orang bisa mengarahkan uang satu bulan ke rekening lain, dan yang mengesahkan tidak diberi tahu |
| PG-1365 Karyawan yang baru didaftarkan sesudah gajian tidak mendapat rapel bulan sebelumnya | sedang | berat | Dijalankan (F2): setengah bulan gaji karyawan baru tidak pernah dibayar dan tidak ada tanda apa pun, pada pengaturan bawaan |

## Terbantah saat dijalankan

| Nomor | Yang sebenarnya |
|---|---|
| PG-064 'Kunjungan berbuah pesanan' menghitung kunjungan yang belum selesai di sebagian layar | Tidak bisa terjadi lewat pintu mana pun: hasil dan pesanan hanya tertulis saat kunjungan diselesaikan, jadi kunjungan berjalan selalu kosong (0 dari 2 di data contoh). Papan tim juga hanya menghitung yang selesai. Bedanya tinggal pada cara menulis kodenya. |
| PG-491 Membalik pemakaian saldo dari layar Saldo tidak memberi tahu retur dan pesanan penggantinya | Yang dilaporkan (saldo kembali tetapi catatan retur tidak berubah) tidak bisa terjadi: tombolnya selalu gagal 404 "Data pemakaian saldo pelanggan tidak ditemukan", karena baris buku pemakaian pengganti menunjuk id retur, bukan id pemakaiannya. Saldo, pesanan, dan retur tidak berubah. Membatalkan pesanan pengganti mengembalikan semuanya dengan benar (saldo Rp8.385.495, hak tukar Rp4.237.980) |
| PG-595 Barang dari PT lain yang dibuat lewat Transaksi baru tidak tersambung ke pesanan yang menunggu | Yang salah: keputusan Admin Sales memang menyimpan pesanannya (KSC/SO-00110), tetapi begitu barang tiba hasilnya sama di tiga pintu: 100 yard masuk ke pesanan lama KSC/SO-00109, pesanan yang dituju tetap kurang 100. Jadi bedanya bukan antar pintu; semua pintu tidak menyisihkan |
| PG-637 Jatah cuti yang baru diatur tidak langsung terlihat di Profil Saya | Pengaturan itu tidak ada: tidak terdaftar di Pusat Pengaturan dan tidak ditulis rute mana pun. Angka 12 tertulis di kode, jadi tidak ada yang bisa diubah dan tidak ada yang basi. Masalah sebenarnya lebih besar: jatah cuti PT tidak bisa diatur sama sekali. |
| PG-690 Di HP gudang Kotak Kerja tidak bisa dibuka; yang ada hanya Tugas saya | Menekan kabarnya membuka Kotak Kerja tab Kanal di HP, pesannya terbaca dan bisa dibalas. Yang benar hanya: alamat Kotak Kerja yang dibuka langsung dialihkan ke Barang masuk |
| PG-1293 Mengunci harga Pesanan Khusus menimpa harga umum dan pemilik barang yang sudah dijual ke toko lain | Tiga jalannya ditolak: pilih pemenang 409 'Kombinasi sudah dimiliki SKU ...', tunjuk sasaran 409 'Pilih SKU konsep yang belum terhubung', setujui spesifikasi 400 'SKU sudah dipakai'. Kunci harga tetap jalan dengan kode baru MTO-261228-0001; harga, harga pokok, dan pemilik barang lama tidak berubah |
| PG-1354 Uang muka ke pemasok jasa yang dibuat lewat Kasus masuk ke akun pemasok barang | Server menolak 400: 'pemasok non-produk: uang muka dan pengembaliannya belum bisa dicatat lewat kasus', tidak ada jurnal. Jadi tidak ada yang masuk ke akun yang salah; pemasok barang dan mitra memang satu akun. Daftar uang muka terbuka menampilkan akun 1-1420 Rp39.000.000 cocok dengan daftarnya, hanya nama vendornya yang tidak dirinci di sana |

## Memang disengaja

| Nomor | Keputusannya |
|---|---|
| PG-1264 Mengurangi sedikit harus disetujui manajer, menghapus seluruh sisanya bisa sendiri | Keputusan pemilik 25 Nov 2026 (docs/superpowers/specs/2026-11-25-batal-tutup-sisa-pesanan-design.md, A1-1 dan A2-1): batal dan tutup sisa langsung bila belum ada uang masuk dan barangnya belum disiapkan gudang; selain itu perlu persetujuan |

## Masalah yang sudah diketahui sebelum audit

479 masalah lama diputus satu per satu di `masalah_lama.jsonl`: 214 sudah tercakup, 77 ditambahkan ke daftar, 90 sudah tidak ada, 98 di luar audit ini (bukan soal pintu ganda, tetap dicatat).

## Keluaran yang sudah masuk

* Gelombang A: P01, P02, P03, P04, P05, P06, P07, P08, P09, P10, P11, P12, P13, P14, P15, P16, P17, P18, P19
* Gelombang C: P01, P02, P03, P04, P05, P06, P07, P08, P09, P10, P11, P12, P13, P14, P15, P16, P18, P19
* Gelombang D: P01, P02, P03, P04, P05, P06, P07, P08, P09, P10, P11, P12, P13, P14, P15, P16, P17, P18, P19
* Gelombang E: E1, E2, E3, E4, E5, E6, E7
* Gelombang L: L1, L10, L11, L12, L2, L3, L4, L5, L6, L7, L7b, L8, L9
