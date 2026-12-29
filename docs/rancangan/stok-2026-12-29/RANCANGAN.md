# Rancangan: satu layar Stok

> Disetujui pemilik 29 Desember 2026: "Setuju keduanya". Keputusannya W10 sampai W19 di `docs/audit/pintu-2026-12-27/KEPUTUSAN_PEMILIK.md`; bila berbeda, keputusan itu yang berlaku.

29 Des 2026. Kode dibaca di `372867b2` (cabang kerja + alur kirim). Yang dibangun dan bedanya dari rancangan ini: bagian 10. Gambarnya di folder ini (`a` sampai `e`).
**Intinya:** stok dilihat di satu layar, komputer dan HP. Barang ditekan, rollnya terbuka. Jumlah roll selalu tampil bersama yard, meter, atau kg.
Tiap angka satu rumus di `stock_figures`, jadi angka yang sama tidak bisa berbeda di dua layar. Layar yang isinya sama **ditutup di penggabungan yang sama**.
Menjawab catatan pemilik no 12, temuan K03, K04, S01, dan bagian stok dari PP-52.

## 1. Semua tempat yang menampilkan stok sekarang

| No | Tempat | Yang memakai | Isinya | Nanti |
|---|---|---|---|---|
| | **Komputer** | | | |
| 1 | Stok Barang › Stok Tersedia | Pemilik, gudang, manajer, sales | Per barang: tersedia, dipesan, akan datang, fisik, siap dijanjikan | **diubah**: menjadi layar **Stok** |
| 2 | Stok Barang › Stok per Keadaan (4 tab) | Pemilik, gudang, manajer | Per barang (sama dengan 1), Ditahan, Diproses, Pesanan menunggu (sama dengan 10) | **DITUTUP** |
| 3 | Operasi Gudang › Saldo Stok | Pemilik, gudang, manajer | Angka yang sama dengan 1, dipecah per gudang dan PT | **DITUTUP** |
| 4 | Operasi Gudang › Roll | Pemilik, gudang, manajer | Daftar roll, tahan, patok | **diubah**: dipindah, menjadi tab Roll di sebelah Stok |
| 5 | Operasi Gudang › Mutasi | Gudang, Finance | Barang masuk dan keluar per periode | dipakai |
| 6 | Stok Barang › Lot & Asal Barang | Gudang, manajer | Lot, asal, penarikan | dipakai |
| 7 | Stok Barang › Stok di Mitra | Gudang, MD | Kain di mitra makloon | dipakai |
| 8 | Stok Barang › Barang BS | Gudang, sales | Karung, turun mutu, hapus | dipakai |
| 9 | Lokasi Rak | Gudang | Isi rak | **diubah**: angka tersedianya diambil dari rumus yang sama |
| 10 | Keep & Pending | Sales, Admin Sales, manajer | Barang yang ditahan dan yang ditunggu pesanan | **diubah**: menerima perkiraan pasokan dan tanggal janji dari no 2 |
| 11 | Analitik Stok | Manajer, admin gudang | Laju jual, umur, nilai | dipakai |
| 12 | Harga Pokok Stok | Finance | Roll yang belum punya harga pokok | dipakai |
| 13 | Jurnal › cocokkan persediaan | Finance | Nilai roll lawan buku besar | dipakai |
| 14 | Perkiraan Hasil Jadi | Pembelian, MD | Yang akan jadi dari bahan | dipakai |
| 15 | Produk & Varian, rincian varian | MD | Stok varian itu | **diubah**: tombol "Lihat rollnya" membuka jendela gambar `b` |
| 16 | Rincian barang di kasir dan katalog | Sales | Tersedia, dipesan, akan datang | **diubah**: baris stok BS yang menghitung sendiri (`SalesStockSummary`) dibuang |
| | **HP** | | | |
| 17 | Gudang › Stok | Gudang | Cari barang, per gudang, lalu roll | **diubah**: menjadi layar **Stok HP** untuk semua peran |
| 18 | Stok Barang | Sales, MD | Sama dengan 1 | **DITUTUP**, masuk ke 17 |
| 19 | Produk, kotak "Stok per gudang" | MD | Sama dengan 1, rumus sendiri | **DITUTUP**, diganti tautan ke 17 |
| 20 | Rincian barang | Sales | Sama dengan 16 | **diubah** bersama 16 (satu komponen) |
| 21 | Barang BS | Gudang | Seperti 8 | dipakai |
| 22 | Keep & Pending | Sales | Komponen yang sama dengan 10 | dipakai |

**Hitungannya.** 22 tempat: 10 dipakai, 8 diubah, **4 DITUTUP**, sisa 18. Tempat orang mencari "barang ini ada berapa" (no 1, 2, 3, 4, 17, 18, 19):
**7 menjadi 3** (Stok, Roll, Stok HP). Tidak ada layar baru.

**Alamat server.** 7 ditutup: `/stock/buckets`, `/stock/holds`, `/stock/wip`, `/stock/pending-so`, `/stock/atp`, `/sales/stock-summary`,
`/products/{id}/stock-breakdown`. `/inventory/balances` tinggal dipakai layar Produksi Sendiri (tersembunyi, U04); tidak ada layar stok yang membacanya lagi.

**Yang dipindahkan dulu sebelum ditutup:** sebab ditahan dan diproses (menjadi kolom "Untuk" dan saringan keadaan di daftar roll); asal angka siap
dijanjikan (panel kanan gambar `b`); kartu stok dan rincian "Lainnya"; unduhan saldo per gudang; kode barang menurut pabrik; "Minta dari PT lain";
saringan menipis, habis, habis di semua PT; tampilan tersimpan di daftar roll.
Tombol **Tambah stok** tidak ikut pindah: gantinya Barang Masuk Manual, Pendaftaran awal, dan Opname (A02, sudah dijawab).
Tautan lama (`stock-buckets`, `operations` tab stok dan roll, kabar stok menipis, kartu Beranda, tab HP) diarahkan ke layar baru beserta saringannya.

## 2. Tujuh angka dan rumusnya

| Kartu | Artinya | Rumus (semua dari roll, di `stock_figures`) | Sekarang |
|---|---|---|---|
| Tersedia | Bisa dipesan sekarang tanpa memilih roll | Roll bebas, dikurangi yang disisihkan, dijanjikan, dicadangkan makloon, dan di bawah grade kodenya | Ada. Layar gudang masih memasukkan yang disisihkan, layar sales tidak |
| Dipesan | Sudah menjadi pekerjaan gudang | Roll yang dipegang pesanan yang sudah jalan | Ada, masih bercampur dengan Keep |
| Keep | Ditahan untuk pesanan yang belum jalan | Roll yang dipegang pesanan yang belum jalan: arti dari `keep_pending`, dipakai ulang | Hanya di layar Keep & Pending |
| Disisihkan | Dipatok untuk satu toko, belum ada pesanannya | `earmarked_for` jenis pelanggan atau pesanan | Hanya saringan "dipatok" |
| Di jalan | Sudah berupa roll, belum sampai di gudang tujuannya | Pindah gudang, antar-PT, barang masuk yang sudah jadi roll | Ada, tercampur dengan yang dibawa ke Transit |
| Dibawa ke Transit | Barang pesanan dari gudang penyimpanan ke Transit | Roll di dokumen `jenis = bawa_transit`, termasuk yang sedang kembali | Belum ada |
| Akan datang | Belum berupa roll | Sisa PO, antar-PT yang disetujui, hasil makloon, retur | Ada, tetapi ikut memuat pindah gudang dan bawaan Transit |

* Tiap roll hanya masuk **satu** kartu. Di bawah kartu ada satu kalimat untuk sisanya: "4 roll lagi belum bisa dipakai: 3 diperiksa, 1 di bawah kodenya".
  Jadi tersedia + dipesan + keep + disisihkan + sisanya = roll di gudang, dan orang bisa mencocokkannya dengan opname.
* **Jumlah roll:** roll yang sebagian dipesan dihitung sekali, di Tersedia, dengan tulisan "20 dari 50 yard dipesan". Yard, meter, dan kg tidak dijumlahkan.
  Untuk PO, jumlah rollnya dari PO atau daftar surat jalan; bila tidak ada, "kira-kira 20 roll" dari rata-rata panjang (aturan U14).
* Kartu ditekan = menyaring daftar. Pesanan yang menunggu barang ditulis kecil di kolom Siap dijanjikan, dengan tautan ke Keep & Pending.

**Dicoba di kode sekarang** (data kecil buatan, sudah dihapus; skripnya `ukur_janji.py` di folder ini, bisa menjadi uji pertama yang gagal):
1. Bawaan ke Transit tampil sebagai "Transfer dalam perjalanan" di daftar Akan datang, padahal barangnya sudah milik pesanan.
2. 2 roll disisihkan: Tersedia 1.100 di layar gudang, 1.000 di layar sales.
3. 1 roll yang seluruh panjangnya dipesan untuk dipotong **tidak dihitung sebagai roll**: 8 roll di gudang tertulis 7 roll, padahal yardnya benar.
   Ini harus dibetulkan dulu, karena pemilik ingin jumlah roll selalu tampil.

## 3. Siap dijanjikan: satu rumus

Rumus dasarnya sudah satu (`atp_policy.compute_atp`), tetapi bahannya diambil sendiri-sendiri. Barang yang sama, dijalankan di kode sekarang (gambar `e`):

| Dibaca di | Kode | Tersedia | Akan datang | Siap dijanjikan |
|---|---|---|---|---|
| Stok Tersedia | `fulfillment_service.build_supply_index` | 1.100 | 1.300 | **2.400** |
| Stok per Keadaan, tabelnya | `stock_bucket_service.bucket_board` | 1.100 | 1.000 | **2.100** |
| Stok per Keadaan, jendelanya | `stock_bucket_service.atp_detail` | 1.100 | 1.300 | **2.400** |
| Unduhan saldo | `inventory_balances.atp_qty` (kolom yang dipakai unduhan) | 1.150 | tidak ditulis | **2.150** |
| Rincian barang sales (dijumlah sendiri) | `stok_sales.tiga_angka` | 1.000 | 1.550 | **2.550** |

Sebabnya: (a) `bucket_board` dan unduhan memakai angka simpanan, tanpa barang dari PT lain (300), dan baru segar bila ada roll barang itu yang
bergerak. PO yang baru masuk 14 hari belum ikut: dicoba, 2.300 lawan 1.000. (b) PO tanpa gudang tujuan dilewati papan, dihitung jendelanya: 1.300 lawan
2.300. (c) 250 yard bebas yang sedang pindah gudang hanya dihitung untuk sales. (d) Yang disisihkan masih dianggap bisa dijanjikan. Di
unduhan, kolom "Dipesan" juga hanya memuat yang sudah dialokasikan gudang (`committed_qty`), jadi roll yang baru dipesan tertulis 0.

**Usul: Siap dijanjikan = Tersedia + Di jalan yang belum dipesan + Akan datang dalam 14 hari − pesanan yang menunggu.** Contoh: 1.000 + 250 + 1.300 − 0 =
**2.550** di semua layar, unduhan, dan HP. Satu fungsi `stock_figures.siap_dijanjikan(barang, cakupan)` untuk banyak barang sekaligus, memperluas `atp_pair`.
`fulfillment_service`, `stok_sales`, dan unduhan memanggilnya; `bucket_board` dan `atp_detail` dihapus. 14 hari tetap pengaturan yang sudah ada.
Bila disaring per gudang, pesanan yang gudangnya belum ditentukan ditulis di baris sendiri, tidak hilang.

## 4. Yang dilihat tiap peran (gambar `d`)

| | Sales | Gudang | MD | Finance | Pemilik |
|---|---|---|---|---|---|
| Angka pertama | Tersedia | Tersedia di gudangnya | Siap dijanjikan | Nilai di gudang | Tersedia semua PT |
| Gudang | Kotanya | Gudang tugasnya, terpisah per gudang (W5) | Semua | Semua | Semua |
| Rak, lot, mutu, pemasok | Tidak | Ya | Ya | Ya | Ya |
| Toko pemegang roll | Tokonya sendiri | Ya | Ya | Ya | Ya |
| Harga pokok dan nilai | Tidak | Tidak | Tidak | Ya | Ya |

* Ditentukan izin, bukan nama peran. Sudah ada: `field_visibility` (mutu, lot, asal, pemasok) dan `costing.view`. **Baru satu:** `field_visibility.rak`,
  di pintu yang sama (`redaksi_respons`), jadi server tidak mengirim rak ke sales. Nama toko milik sales lain diganti "Sudah dipesan" di server.
* Dua versi warna tampil satu baris bagi sales (V1), dan dirinci per pemasok bagi MD.
* Nilai = harga pokok roll yang sudah ada; yang belum punya harga disebut jumlah rollnya dan ditautkan ke Harga Pokok Stok, tidak dihitung nol diam-diam.

## 5. Kejadian yang tidak lancar

| Kejadian | Jadinya |
|---|---|
| Pesanan batal sesudah dibawa ke Transit | Tetap di kartu Dibawa ke Transit, bertulisan "sedang kembali", sampai diterima di gudang asal |
| Keep habis waktunya, atau pesanan mulai jalan | Pindah ke Tersedia atau Dipesan pada pembacaan berikutnya; tidak ada angka yang disimpan sendiri |
| Antar-PT sudah dikirim | Dihitung sekali: Di jalan milik PT pembeli, tidak lagi di Akan datang |
| PO sebagian datang, atau dibatalkan | Akan datang = sisa yang belum diterima; PO batal hilang |
| Dua orang membuka saat barang bergerak | Hanya membaca; layar menyegarkan diri dari siaran stok yang sudah ada |
| Server mati saat roll sedang dipindah | Kartu dan daftar roll dihitung dari roll yang sama, jadi tidak saling berbeda |
| Roll lama tanpa rak, atau satuannya tidak bisa diubah | "Belum punya rak"; yang tidak bisa diubah disebut di bawah kartu |
| Bulan sudah ditutup | Tidak berpengaruh: layar ini keadaan sekarang. Nilai per tanggal tetap di Laporan Mutasi |
| Kain titipan (C37) | Tidak dibuatkan kartu sampai ada yang benar-benar dititipkan |

## 6. Supaya tidak lahir lagi yang kembar

* Penjaga `satu_pintu` diperketat: "Stok tersedia dan siap dijanjikan" sekarang dibaca 25 alamat, daftarnya hanya boleh berkurang. `compute_atp` hanya boleh
  dipanggil `stock_figures`; `atp_qty` dan `incoming_qty` simpanan tidak boleh dibaca layar atau unduhan; layar tidak menjumlah stok sendiri.
* Dua aturan baru di `memory/INVARIANTS.md`: jumlah tiap kartu = jumlah roll di daftarnya; angka yang sama keluar dari layar, HP, dan unduhan. Ujinya satu dunia
  kecil berisi semua keadaan di bagian 2, dibaca lewat semua alamat.
* `PINTU_RESMI.md` berubah dua baris: melihat stok = Stok (dari 8 pintu), mencari roll = tab Roll di Stok Barang (dulu Operasi Gudang: Roll).

## 7. Pembagian kerja

| Bagian | Isi | Taksiran |
|---|---|---|
| S1 server | Tujuh kartu, jumlah roll yang benar, `siap_dijanjikan`, izin rak, uji satu dunia | 2,5 sampai 3,5 jam |
| S2 layar | Stok, jendela roll, tab Roll, Stok HP; menutup 4 tempat; mengarahkan tautan lama | 2 sampai 3 jam |
| S3 | Pesanan menunggu ke Keep & Pending, unduhan, penjaga, uji lama yang memakai alamat tertutup | 1 sampai 1,5 jam |
| Tinjauan dan perbaikannya | Bukan oleh pembuatnya (menyentuh angka stok dan akses) | 1 sampai 1,5 jam |

Jumlah **6,5 sampai 9,5 jam kerja agen**; S1 dan S2 beriringan, jadi sekitar **5 sampai 7 jam** dari mulai sampai siap digabung. Pembandingnya: layar alur kirim 1 jam
46 menit (tanpa server dan tinjauan); PP-17, yang mengubah arti Tersedia, 2 jam 18 menit antara catatan pertama dan perbaikan tinjauannya. Tidak bisa dirilis sepotong:
S1 tanpa S2 membuat dua layar lama berubah angka tanpa penjelasan. Mulai **sesudah alur kirim masuk** (memakai `bawa_transit`).

**Risiko terbesar:** kecepatan. Keep dan Disisihkan per barang menambah pembacaan roll untuk semua barang. Papan yang sekarang sudah menyimpan ringkasannya 60
detik; kartunya ikut di situ, dan diukur di data besar sebelum digabung. Kedua: 39 berkas layar gudang, HP, dan menu berbeda antara
cabang kerja dan alur kirim, jadi jangan dimulai sebelum keduanya satu.

## 8. Diputuskan sendiri, bisa diubah

1. Tab Roll tetap ada di samping Stok, karena petugas sering mencari menurut nomor roll, warna, atau rak, bukan menurut barang.
2. Yang disisihkan dikeluarkan dari Tersedia di semua layar, sama dengan yang sudah dilihat sales.
3. Kolom "Stok fisik" diganti kalimat "Ada di gudang, 121 roll" di atas kartu. Tetap ada di unduhan.
4. Lencana Habis dan Menipis tetap, dengan batas dari pengaturan yang ada.

## 9. Yang hanya bisa dijawab pemilik

Diperiksa ke `KEPUTUSAN_PEMILIK.md`: A02 sampai A06, A29, C37, V1, W2, W5 sudah menjawab sisanya.

1. **Siap dijanjikan** ikut menghitung barang dari PT lain yang sudah disetujui dan barang yang sedang pindah gudang? **Usul: ya.** Keduanya pasti datang.
2. **Disisihkan** dan **Keep**: apakah bedanya memang ini? Disisihkan = dipatok untuk satu toko, belum ada pesanan. Keep = sudah ada pesanan, belum jalan. **Usul: ya.**
3. Staf gudang boleh melihat jumlah stok di gudang lain? **Usul: jumlahnya saja** ("Gudang lain 12 roll"), tanpa rincian rollnya.

## 10. Yang dibangun, dan keputusan kecil yang diambil sambil jalan

Dibangun 29 Desember 2026. Tebakan di bawah ini bisa diubah pemilik.

| Hal | Yang dipakai sekarang |
|---|---|
| Retur pelanggan yang belum tiba | Tampil di kartu Akan datang, tidak ikut Siap dijanjikan: mutunya belum diketahui sampai diperiksa |
| Hasil makloon yang belum tiba | Ikut Siap dijanjikan bila perkiraan tibanya dalam 14 hari, sama dengan PO |
| Barang antar-PT, kedua PT-nya sama-sama tampil | Dihitung sekali. Yang sedang berjalan tidak ditambahkan lagi ke Siap dijanjikan, karena masih ada di PT penjualnya |
| Roll di draf perbaikan, Barang BS, dan barang di gudang retur | Tidak ikut Tersedia di layar mana pun. Dulu sebagian layar masih menghitungnya |
| Disaring satu gudang | PO dan pesanan yang gudangnya belum ditentukan ditulis di baris sendiri di jendela barangnya |
| "Gudang lain 12 roll" untuk staf gudang | Semua roll di gudang lain, bukan hanya yang tersedia |
| Cadangan makloon yang rollnya belum dipilih | Disebut panjangnya saja ("100 yard disiapkan untuk makloon, rollnya belum dipilih"); di Lokasi Rak panjang itu masih Tersedia, karena belum ada raknya |
| Tombol Unduh | Di kaki daftarnya seperti semua daftar lain, bukan di atas seperti di gambar. Isinya mengikuti saringan yang sedang dipakai |
| Kartu roll (riwayat dan dokumen asalnya) | Dibuka oleh pemegang izin melihat rak; sales melihat daftar rollnya saja |
