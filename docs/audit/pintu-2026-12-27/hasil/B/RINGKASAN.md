# Angka ringkas daftar temuan

> Dibuat skrip (`python alat/gabung.py`); jangan diubah dengan tangan.

**1255 temuan**: 231 berat, 722 sedang, 302 ringan. Digabung dari 1402 catatan pemeriksa. 5 temuan lain terbantah saat dijalankan; tetap ada di daftar, tidak dihitung.

| Pembuktian | Semua | Berat |
|---|---|---|
| Terbukti saat dijalankan | 1002 | 229 |
| Terbukti sebagian | 21 | 2 |
| Dibaca dari kode, belum dijalankan | 232 | 0 |
| Terbantah | 5 | - |

Pekerjaan di aplikasi: 758, 480 di antaranya punya lebih dari satu pintu.

## Per bidang

| | Temuan | Berat | Sedang | Ringan | Sudah terbukti |
|---|---|---|---|---|---|
| penjualan | 92 | 15 | 58 | 19 | 82 |
| pelanggan | 32 | 1 | 19 | 12 | 26 |
| barang harga | 72 | 6 | 40 | 26 | 60 |
| pesanan khusus rnd | 49 | 12 | 27 | 10 | 36 |
| desain pemasaran | 46 | 5 | 28 | 13 | 32 |
| pembelian | 131 | 32 | 65 | 34 | 106 |
| penerimaan | 85 | 15 | 52 | 18 | 77 |
| stok | 110 | 21 | 60 | 29 | 87 |
| pengiriman | 99 | 25 | 52 | 22 | 85 |
| mutu makloon | 64 | 22 | 31 | 11 | 51 |
| retur | 49 | 5 | 32 | 12 | 36 |
| piutang | 70 | 12 | 41 | 17 | 54 |
| hutang | 69 | 19 | 33 | 17 | 61 |
| kas bank | 42 | 12 | 27 | 3 | 36 |
| akuntansi antar pt | 50 | 10 | 31 | 9 | 46 |
| sdm | 66 | 15 | 39 | 12 | 60 |
| perangkat | 26 | 2 | 17 | 7 | 24 |
| pengaturan akses | 30 | 2 | 18 | 10 | 18 |
| meja laporan | 73 | 0 | 52 | 21 | 46 |

## Per sebab

| | Temuan | Berat | Sedang | Ringan | Sudah terbukti |
|---|---|---|---|---|---|
| Aturannya dipasang di tombolnya, bukan di tempat hasilnya dicatat | 308 | 57 | 175 | 76 | 274 |
| Satu catatan berubah, catatan yang bergantung padanya tidak ikut berubah | 193 | 49 | 117 | 27 | 179 |
| Tiap pintu mengisi harga, satuan, gudang, tanggal, dan grade menurut caranya sendiri | 138 | 39 | 78 | 21 | 113 |
| Bisa dicatat, tidak bisa dibatalkan atau dibetulkan | 50 | 22 | 22 | 6 | 50 |
| Tombolnya ada tetapi selalu ditolak, atau pesannya menyuruh ke jalan yang tidak ada | 104 | 21 | 59 | 24 | 96 |
| Tiap pintu tidak membawa nomor asalnya, jadi hal yang sama dicatat dua kali atau diketik ulang | 67 | 16 | 35 | 16 | 51 |
| Kenyataan yang lebih sedikit dari catatan tidak punya pilihan | 18 | 8 | 10 | 0 | 18 |
| Yang menunggu keputusan tidak berada di satu daftar, dan jendela keputusannya tidak seragam | 46 | 6 | 33 | 7 | 36 |
| HP, alat pindai, dan gerbang dibuat sebagai aplikasi kedua | 63 | 4 | 34 | 25 | 30 |
| Pintu lama tidak ditutup sesudah pintu baru dibuat | 37 | 4 | 12 | 21 | 27 |
| Isian dan pengaturan disimpan, tetapi tidak ada yang membacanya | 32 | 3 | 16 | 13 | 20 |
| Angka yang sama dihitung di banyak tempat | 128 | 2 | 90 | 36 | 95 |
| Kabarnya tidak sampai ke orang yang harus bertindak | 37 | 0 | 32 | 5 | 21 |
| Satu hal punya banyak nama, atau satu nama dipakai untuk hal berbeda | 34 | 0 | 9 | 25 | 13 |

## Kapan munculnya

| | Temuan | Berat | Sedang | Ringan | Sudah terbukti |
|---|---|---|---|---|---|
| Dipakai biasa pun salah | 262 | 38 | 150 | 74 | 187 |
| Tergantung pintu yang dipakai | 503 | 72 | 305 | 126 | 404 |
| Muncul saat ada kejadian di lapangan | 490 | 121 | 267 | 102 | 432 |

## Yang disangkut

| | Temuan | Berat | Sedang | Ringan | Sudah terbukti |
|---|---|---|---|---|---|
| Uang | 440 | 167 | 273 | 0 | 415 |
| Stok | 181 | 93 | 88 | 0 | 167 |
| Pajak | 32 | 12 | 20 | 0 | 28 |
| Barang salah kirim | 35 | 22 | 12 | 1 | 35 |
| Hanya waktu orang | 690 | 16 | 373 | 301 | 495 |

Satu temuan bisa menyangkut lebih dari satu hal, jadi jumlah tabel ini melebihi jumlah temuan. Kelompok dan yang disangkut untuk temuan sedang dan ringan sebagian besar perkiraan skrip dari kalimatnya; yang berat diperiksa satu per satu.

## Berat yang berubah sesudah dibuktikan

| Nomor | Dulu | Sekarang | Alasan |
|---|---|---|---|
| PG-015 Menghapus pengajuan harga langganan meninggalkan harga yang menunggu selamanya | sedang | ringan | Dijalankan (C/P03): hanya Admin yang bisa menghapus pengajuan, dan Nonaktifkan masih bisa menutup harganya |
| PG-098 Kode barang MTO dari pesanan khusus lama melewati R&D dan langsung boleh dijual | sedang | berat | Dijalankan (C/P04): barang bertanda perlu dilengkapi terjual Rp4.662.000 dengan harga target, melanggar keputusan pemilik K-56 |
| PG-143 Barang khusus tunggal bisa diganti barang lain lewat Ubah pesanan, yang banyak ditolak | sedang | berat | Dijalankan (C/P04): barangnya diganti, tetapi pembelian tetap membuat PO Rp11.322.000 untuk kain khusus yang tidak dipesan siapa pun |
| PG-148 Spesifikasi yang ditolak membuat sample-nya buntu | sedang | berat | Dijalankan (C/P04): harga tetap bisa dikunci sesudah spesifikasinya ditolak, lalu pesanan penjualannya memakai kode barang yang tidak pernah bisa dibeli atau dipenuhi |
| PG-261 Surat jalan yang dipecah ke dua gedung dalam satu PT: kedatangan kedua tidak bisa mulai dihitung | berat | sedang | Dijalankan (C/P07): nyata, tetapi dua gedung hanya terjadi bila peran gudang penerimaan diganti saat PO lama masih terbuka |
| PG-373 Roll yang sama bisa dipindai di dua tugas pesanan yang sama, padahal daftarnya menyembunyikannya | sedang | berat | Dijalankan (C/P09): kiriman kedua ditolak dan tidak ada jalan keluar; nilai pesanannya ikut turun |
| PG-521 Potongan uang muka bisa ditarik dari tagihan, tidak dari kontrabon | sedang | berat | Dijalankan (C/P13): potongan Rp45.000.000 yang salah tidak bisa ditarik dari pintu mana pun sesudah pembayaran pertama |
| PG-533 Memilih "cocokkan ke jumlah dipesan" membuat tagihan bisa dibayar penuh sebelum barang datang | sedang | berat | Dijalankan (C/P13): barang yang belum datang satu yard pun menjadi hutang dan dibayar penuh oleh satu orang pada pengaturan bawaan |
| PG-578 Bila antar-PT dibayar sebelum gudang menyetujui, selisih panjang roll tidak bisa ditagih atau dikembalikan | berat | sedang | Dijalankan (C/P15): hanya muncul bila roll diukur ulang di antara keputusan dan tugas gudang, dan nilainya sebesar selisih panjang (Rp93.240 di uji) |
| PG-587 Draf eliminasi dari Cari saldo antar-PT menghapus lagi yang sudah dihapus otomatis | sedang | berat | Dijalankan (C/P15): tombol sarannya membuat neraca grup salah Rp773 juta pada pengaturan bawaan |
| PG-622 Slip yang sudah dihitung tidak tahu lembur, absen, cuti, gaji, atau komisi berubah sesudahnya | sedang | berat | Dijalankan (C/P16): lembur yang disetujui di antara draf dan posting hilang dari slip tanpa peringatan dan tanpa susulan |
| PG-644 Roll potongan yang tagnya ditulis alat pindai tetap dianggap belum dicek | sedang | berat | Dijalankan (E5, C/P17): kiriman yang memuat satu potongan tidak bisa berangkat pada pengaturan bawaan bila tidak ada printer label RFID |
| PG-690 Di HP gudang Kotak Kerja tidak bisa dibuka; yang ada hanya Tugas saya | sedang | ringan | Dijalankan (C/P19): kabarnya membuka Kotak Kerja dengan benar di HP; sisanya hanya alamat langsung yang dialihkan |
| PG-940 Barang yang menggantung di jalan dan opname yang macet tidak muncul di meja siapa pun | ringan | sedang | Dijalankan (E5): gudang asal tidak pernah diberi tahu rollnya harus dicari, bukan hanya tampilannya |
| PG-972 Roll utuh yang ditolak QC diganti beberapa potongan, satu di antaranya hanya 4 yard | sedang | berat | Dijalankan (E5): potongan 15 sampai 36 cm ikut dikirim sebagai barang jual, dan satu potongan menahan seluruh truk |
| PG-984 Surat Pengambilan Barang kehilangan roll yang belum diambil begitu satu roll dipindai | berat | sedang | Dijalankan (F1): kekurangannya tetap tampil di layar tugas dan pesanannya belum selesai diambil; stok dan uang tidak berubah |
| PG-1006 Surat jalan menulis klaim paling lama 7 hari, sistem menerima retur sampai 21 hari | berat | sedang | Dijalankan (F1): tidak ada uang, stok, atau barang yang tercatat salah; akibatnya salah paham dengan pelanggan, dan perlu putusan pemilik |

## Terbantah saat dijalankan

| Nomor | Yang sebenarnya |
|---|---|
| PG-064 'Kunjungan berbuah pesanan' menghitung kunjungan yang belum selesai di sebagian layar | Tidak bisa terjadi lewat pintu mana pun: hasil dan pesanan hanya tertulis saat kunjungan diselesaikan, jadi kunjungan berjalan selalu kosong (0 dari 2 di data contoh). Papan tim juga hanya menghitung yang selesai. Bedanya tinggal pada cara menulis kodenya. |
| PG-491 Membalik pemakaian saldo dari layar Saldo tidak memberi tahu retur dan pesanan penggantinya | Yang dilaporkan (saldo kembali tetapi catatan retur tidak berubah) tidak bisa terjadi: tombolnya selalu gagal 404 "Data pemakaian saldo pelanggan tidak ditemukan", karena baris buku pemakaian pengganti menunjuk id retur, bukan id pemakaiannya. Saldo, pesanan, dan retur tidak berubah. Membatalkan pesanan pengganti mengembalikan semuanya dengan benar (saldo Rp8.385.495, hak tukar Rp4.237.980) |
| PG-595 Barang dari PT lain yang dibuat lewat Transaksi baru tidak tersambung ke pesanan yang menunggu | Yang salah: keputusan Admin Sales memang menyimpan pesanannya (KSC/SO-00110), tetapi begitu barang tiba hasilnya sama di tiga pintu: 100 yard masuk ke pesanan lama KSC/SO-00109, pesanan yang dituju tetap kurang 100. Jadi bedanya bukan antar pintu; semua pintu tidak menyisihkan |
| PG-637 Jatah cuti yang baru diatur tidak langsung terlihat di Profil Saya | Pengaturan itu tidak ada: tidak terdaftar di Pusat Pengaturan dan tidak ditulis rute mana pun. Angka 12 tertulis di kode, jadi tidak ada yang bisa diubah dan tidak ada yang basi. Masalah sebenarnya lebih besar: jatah cuti PT tidak bisa diatur sama sekali. |
| PG-690 Di HP gudang Kotak Kerja tidak bisa dibuka; yang ada hanya Tugas saya | Menekan kabarnya membuka Kotak Kerja tab Kanal di HP, pesannya terbaca dan bisa dibalas. Yang benar hanya: alamat Kotak Kerja yang dibuka langsung dialihkan ke Barang masuk |

## Masalah yang sudah diketahui sebelum audit

456 masalah lama diputus satu per satu di `masalah_lama.jsonl`: 197 sudah tercakup, 68 ditambahkan ke daftar, 83 sudah tidak ada, 108 di luar audit ini (bukan soal pintu ganda, tetap dicatat).

## Keluaran yang sudah masuk

* Gelombang A: P01, P02, P03, P04, P05, P06, P07, P08, P09, P10, P11, P12, P13, P14, P15, P16, P17, P18, P19
* Gelombang C: P01, P02, P03, P04, P05, P06, P07, P08, P09, P10, P11, P12, P13, P14, P15, P16, P18, P19
* Gelombang D: P02, P03, P06, P07, P08, P09, P10, P11, P12, P13, P14, P15, P16
* Gelombang E: E1, E2, E3, E4, E5, E6, E7
* Gelombang L: L1, L2, L3, L4, L5, L6, L7, L7b, L8, L9
