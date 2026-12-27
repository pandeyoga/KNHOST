# Pola kerusakan tampilan pada data kosong dan data banyak (28 Desember 2026)

> Hanya mengumpulkan. Tidak ada kode yang diubah. Catatan pemilik T-01 sampai T-21 ada di `CATATAN_TAMPILAN_28DES.md`; laporan ini mencari sebab
> yang sama di balik catatan itu, menghitung semua tempatnya, dan mengusulkan pembetulan sekali untuk semua.

## Ringkasannya

Keluhan pemilik benar, dan bukan 21 masalah terpisah. Hampir semuanya berasal dari enam sebab:

1. **Isi halaman ditulis langsung di latar, tanpa kartu.** 43 layar. Ini yang disebut "flat", "seperti tidak ada elemen".
2. **Pesan kosong punya 26 bentuk.** Yang dirancang di Arah A malah hampir tidak pernah tampil, karena dua aturan gaya saling menimpa.
3. **Dua fitur memakai gaya sendiri** (Tanya KN dan Produk & Varian). Keduanya belum ikut Arah A sepenuhnya. 9 dari 21 catatan ada di sana.
4. **Daftar tanpa batas.** 48 daftar di 38 layar memanjang terus. Artikel dengan 60 varian menjadi halaman setinggi 11 layar.
5. **Aturan gaya yang mengenai benda lain, dan warna lama yang tertinggal.** Nama hari di kalender tidak terbaca di 191 isian tanggal.
6. **Layar tidak memberi arah saat kosong.** 61 layar kosong tidak menawarkan satu tombol pun.

Nomor 2, 4, dan 5 dibetulkan di sedikit berkas bersama dan langsung berlaku di semua layar. Nomor 1, 3, dan 6 tetap perlu menyentuh layarnya, tetapi
dengan komponen yang sudah ada. Urutannya ada di bagian "Urutan pembetulan".

## Mengapa ini lolos padahal tampilannya baru diperbaiki

Arah A memang memperbaiki yang diukurnya: warna latar, kartu, kepala tabel, kotak cari, dan kepala jendela. Laporannya menulis "semuanya sesuai"
untuk 231 layar, dan itu benar untuk hal-hal tadi. Yang tidak tertangkap:

* **Yang diperiksa adalah komponen bersama, bukan isi halaman.** Pertanyaannya "apakah kartu berwarna benar?", bukan "apakah tulisan ini punya kartu?".
  Tulisan yang tidak memakai komponen apa pun tidak pernah masuk hitungan.
* **Datanya selalu penuh.** Keadaan kosong tidak pernah difoto, dan keadaan banyak juga tidak. Di data contoh tidak ada artikel 29 varian.
* **Ukuran layarnya bukan milik pemilik.** Dipotret pada lebar 1536; pemilik memakai 1905 x 905.
* **Yang muncul sesudah diklik tidak dibuka.** Untuk kalender lebih parah: alat ukurnya memang diberi pengecualian untuk kalender, jadi kerusakannya
  dilewati dengan sengaja (`scripts/ui/ukur_bentuk.js` baris 49).
* **Pola lama dianggap boleh asal tidak bertambah.** Berkas gaya Produk & Varian tercatat punya 21 huruf terlalu kecil, dan pemeriksanya tetap hijau.
* **Dua permintaan pemilik ditafsirkan terlalu harfiah.** "Jangan hilang saat kosong" (U-8 dan U-15) dijawab dengan 16 kotak nol dan papan kosong.
  Yang diminta sebenarnya layar yang tetap memberi tahu orang harus apa.

Jadi perbaikan berikutnya tidak cukup "merapikan layar yang difoto". Pemeriksanya sendiri harus melihat keadaan kosong, keadaan banyak, dan isi yang
muncul sesudah diklik.

## Dua belas pola

Lembar foto tiap pola: `/tmp/claude-0/s/750330381627/scratchpad/tampil/sisir/pola/` (P1 sampai P10). "Layar" = menu atau tab menu; tab di dalam layar
dihitung sebagai keadaan. Diukur: 191 layar, 314 keadaan pada data kosong, 383 pada data banyak, 205 jendela dan rincian.

| No | Pola | Kena | Catatan pemilik | Lembar foto |
|---|---|---|---|---|
| 1 | Bagian halaman tanpa kartu | 43 layar, ditambah tombol lepas di 51 layar | T-02, T-05, T-09, T-12, T-14 | P1, P6 |
| 2 | Pesan kosong beda-beda | 26 bentuk; 23 layar melayang di latar | T-03, T-06 | P2 |
| 3 | Kosong tanpa arah | 61 layar tanpa tombol; 56 layar kartu angka serba nol; 4 layar "pilih dulu" | T-02, T-08, T-17 | P2 |
| 4 | Fitur dan kotak bergaya sendiri | 2 fitur, 4 layar lain | T-04 sampai T-07, T-10, T-12 sampai T-15, T-17 | P4 |
| 5 | Gaya global mengenai benda lain, palet lama | 191 isian tanggal; 105 tanda wajib | T-21 | P10 |
| 6 | Daftar tanpa batas, rincian tertinggal | 48 daftar di 38 layar; 14 rincian | T-11, T-18 | P5 |
| 7 | Jendela di atas jendela | sedikitnya 74 tombol di 38 layar | T-16, T-18 | P9 |
| 8 | Tab dan judul | 5 gaya tab; 17 judul berulang persis | T-03, T-10, T-14, T-17 | P6 |
| 9 | Kotak berdampingan tidak sejajar | 5 layar dan 5 rincian | T-01, T-13, T-15 | P3 |
| 10 | Meja Peran tidak menuntun | 4 meja | T-08 | P8 |
| 11 | Angka, satuan, nilai pengganti, catatan kerja | rinci di bawah | T-13, T-14, T-15, T-16, T-19, T-25 | P4 |
| 12 | Bisa diklik tetapi tidak kelihatan, dan sebaliknya | 52 layar; 4 meja | T-08, T-09 | P8 |

### 1. Bagian halaman tanpa kartu

**Terburuk:** Pengaturan › Integrasi, Kamus Aturan Kain, Pengaturan › WhatsApp, Dasbor Penjualan bagian bawah, rincian artikel. Judul, isian, daftar, dan
angka berjejer di abu-abu. Di 11 layar lain hanya judul daftarnya yang melayang, sedangkan tabelnya sudah kartu.

**Tombol lepas** adalah kembarannya: tombol atau isian yang berdiri sendiri di latar, di atas kartu angka atau di samping tab, padahal ada batang alat
(51 layar; misalnya Pengiriman, Monitor Gerbang, Barang BS, Kontrak Harga, Kunjungan Sales).

**Sumber:** tiap layar menulis `<h3>` dan daftarnya sendiri. Komponen kartunya ada, tetapi tidak wajib.
**Bentuk baku yang sudah ada:** `Kotak` dan `Bagian` di `components/Kotak.jsx`. `Bagian` sudah menyesuaikan diri: kartu di halaman, kotak tipis di jendela,
judul saja di dalam kartu lain.
**Cara membetulkan:** bungkus dengan `Bagian`; `DetailHeader` (dipakai Produk, Retur, Kedatangan) dijadikan kepala kartu ringkasan; `ApprovalTypeList`
diberi `Kotak`; tombol lepas masuk ke `ListToolbar actions`. Aturan usulan: di latar halaman hanya boleh ada tab, pita keterangan, dan kartu.
**Pemeriksa:** di peramban, tulisan yang latar terdekatnya warna halaman dan tidak berada di tab = merah.

### 2. Pesan kosong beda-beda

Empat bentuk terbanyak: tabel dengan ikon kecil dan satu kalimat besar (129 keadaan), tabel dengan teks abu tanpa ikon (23), tabel dengan ikon besar, judul,
dan penjelasan (16), dan teks atau ikon melayang di latar (23 layar). 24 layar menampilkan dua bentuk atau lebih sekaligus.

**Sumber, tiga lapis:**
* `ResponsiveTable` memanggil pesan kosong dalam ukuran rapat, lalu `standard.css` baris 189 (ikon 32 px) menimpa `components.css` baris 907 (ikon 52 px,
  rancangan Arah A). Kekuatan kedua aturan sama, yang dimuat belakangan menang. Akibatnya bentuk rancangan hanya tampil di 16 keadaan.
* `ResponsiveTable` menerima bentuk buatan layar (`empty={<…>}`, 64 tempat) dan menampilkannya apa adanya.
* 166 tempat di 152 berkas menulis "Belum ada …" sebagai teks biasa.

Kerangka tabel kosong juga dipatok 336 px. Di 7 layar dua kerangka kosong bertumpuk, sehingga isinya dua kotak besar tanpa apa-apa. Di 35 tempat pesannya
satu kalimat panjang yang seluruhnya ditebalkan 16 px.

**Bentuk terbaik yang sudah ada:** Anggaran, RFQ, Tagihan Berulang, Retur Pelanggan: ikon dalam ubin, judul pendek, satu baris penjelasan, satu tombol.
**Cara membetulkan:** satu bentuk di `EmptyState`; ukuran rapat dihapus dari tabel; `empty` menerima `{judul, ket, aksi}` saja; tinggi kerangka turun
menjadi sekitar 200 px; pemakaian di luar kartu otomatis mendapat kartu. Dua yang pertama saja sudah menyentuh 92 layar.
**Pemeriksa:** kode: `Belum ada|Tidak ada` di dalam `<p>`, `<td>`, `<span>` = merah (garis dasar 166, hanya boleh turun). Peramban: tepat satu bentuk.

### 3. Kosong tanpa arah

* 178 dari 193 keadaan yang seluruh isinya kosong tidak punya tombol di pesannya; 61 layar tidak punya ajakan sama sekali.
* 56 layar membuka diri dengan tiga sampai enam kartu bertulisan 0 atau Rp 0. Kartu itu benar, tetapi tidak menuntun apa pun saat semuanya nol.
* Enam daftar hanya berkata "Tidak ada data." (Pesanan Pembelian, Penjualan Saya tiga tab, Rapor Margin).
* **"Pilih … dulu" (v): empat layar.** Yang bisa langsung ditampilkan:

| Layar | Sekarang | Yang bisa langsung tampil |
|---|---|---|
| Harga per Pelanggan | "Pilih pelanggan dulu" | pelanggan yang sudah punya harga khusus, jumlah barang, tanggal terakhir berubah |
| Perkiraan Hasil Jadi | "Pilih artikel jadi" | artikel yang bahannya ada di stok atau di mitra |
| Buku Besar, tab per akun | "Pilih akun dulu" | akun yang bergerak bulan ini beserta saldonya |
| Analisis Keuangan | "Pilih tahun lain" | tahun terakhir yang ada isinya |

**Cara membetulkan:** `EmptyState` meminta tiga hal: kenapa kosong, apa langkah berikutnya, tombolnya. Kartu angka yang semuanya nol diringkas menjadi satu
baris. **Pemeriksa:** pesan kosong di layar yang punya izin membuat wajib menyertakan `onAction`, atau alasan tertulis kenapa tidak.

### 4. Fitur dan kotak bergaya sendiri

**Produk & Varian** (`features/catalog/catalog.css`): 40 warna ditulis langsung, tiga warna pokok lama sendiri (`--cat-ink`, `--cat-muted`, `--cat-line`), huruf
9,5 sampai 11,5 px, judul huruf besar biru, tab, pesan kosong, pita, dan kartu buatan sendiri, serta garis kartu yang lebih pucat dari kartu lain. Abu
lamanya kini di bawah batas terbaca karena latar halaman sudah lebih gelap (3,8:1).

**Tanya KN** (`features/tanya/tanya.css`): 327 baris, 145 kelas, 7 tidak dipakai. Sudah memakai warna bersama, tetapi menggambar sendiri keping, tabel, kartu,
tombol, dan panel kiri di tiap tab. Panel kirinya memakai abu yang beda 1,8 dari latar (mata butuh kira-kira 5).

**T-04, kotak pertanyaan terpotong, sebabnya sudah pasti dan sudah diuji di peramban:** baris kisi `.tanya-layout` tidak dibatasi, jadi daftar laporan yang
panjang meregangkannya 44 px melewati kotaknya. Dengan `grid-template-rows: minmax(0, 1fr)` kotak isiannya utuh. Halaman yang ikut bergulir 80 px berasal
dari ruang aman bawah 104 px di `#main-content`; di layar komputer ruang itu tidak lagi diperlukan.

**Yang bisa dihapus:** hampir seluruh `catalog.css` (diganti `Bagian`, `PageTabs`, `EmptyState`, `StatusBadge`, `ResponsiveTable`), dan dari `tanya.css`
kelas `tanya-chip`, `tanya-card`, `tanya-pill`, `tanya-search`, `tanya-icon-btn`, `tanya-cost-table`, `tanya-insight`, `tanya-action`, `tanya-plan-table`.
Yang memang khas dan boleh tinggal: gelembung percakapan, kotak tulis, dan foto varian.

**Kotak lain yang digambar sendiri padahal komponennya ada di layar yang sama:** Meja Cutting (`ToCutSummary` di sebelah `DeskQueueCard`, T-10), Transaksi Antar-PT
dan Retur Antar-PT (tab, kartu angka kedua), Kalender Konten dan Kalender Cuti, pemilih toko (`TokoPicker`, kaca pembesar tanpa ubin biru, T-17).

**Pemeriksa:** berkas `.css` di dalam `features/` = merah; warna langsung di `.css` mana pun selain `tokens.css` dihitung (sekarang hanya kode layar yang
dihitung; di berkas gaya masih ada sedikitnya 302); dua gaya kepala kartu di satu layar = merah.

### 5. Gaya global mengenai benda lain, dan palet lama

Diukur dengan membuka 449 keadaan: semua layar, jendela, kalender, pemilih, menu, jendela kecil, pencarian menu, panduan, dan laporan Tanya KN. Yang di bawah
4,5 banding 1:

| Yang tampil | Kontras | Sebab |
|---|---|---|
| Nama hari di kalender | 1,9 | aturan kepala tabel biru tua mengenai semua `<table>` di dalam jendela (`components.css` baris 729) |
| Hari ini di kalender (hijau) | 2,3 | palet lama `index.css`: `--accent` hijau |
| Tanggal terpilih | 4,0 | palet lama `index.css`: `--primary` biru muda |
| Tanda wajib isi `*` | 3,6 | `.req` merah lama (105 tempat) dan `text-red-500` |
| Abu di Produk & Varian | 3,8 sampai 4,3 | `catalog.css` |
| Lencana "Semua PT" di Template Dokumen | 4,2 | `badge-muted` lama |
| Contoh pertanyaan yang ditunjuk di Tanya KN | 4,3 | `tanya.css` |

Tabel cetakan, tabel perbandingan, papan, menu, dan pemilih lain lolos. Teks "Memuat…" yang berkedip sengaja tidak dihitung.

**Temuan pentingnya: ada dua palet.** Komponen di `components/ui/` (kalender, dan bawaan tombol, lencana, saklar) membaca warna lama di `index.css`; sisanya
membaca `tokens.css`. Selama keduanya hidup, warna lama akan terus muncul. **Cara membetulkan:** `index.css` merujuk ke token `--kn-*`; aturan kepala tabel
dibatasi ke tabel data (`.data-table` dan `ResponsiveTable`), bukan semua `<table>`.
**Pemeriksa:** kontras diukur di peramban pada komponen yang dibuka satu per satu. Pemeriksa kontras sekarang hanya menghitung pasangan token, dan salah
satunya masih memakai warna latar halaman yang lama (`#F4F5F8`).

### 6. Daftar tanpa batas, dan rincian yang tertinggal

Diuji dengan 80 baris per daftar, 60 barang per dokumen, dan satu artikel 60 varian.

* **Artikel 60 varian: 10.179 px, 11 layar.** Rincian di kanan habis di 935 px, jadi memilih varian ke-20 mengubah sesuatu yang tidak terlihat.
* 48 daftar di 38 layar tanpa halaman dan tanpa gulir sendiri; 19 di antaranya juga tanpa kotak cari. Terpanjang: papan Permintaan Desain (satu kolom 5.752 px),
  Sample R&D, Bagan Akun, Klaim Makloon, Barang Masuk, Pindah Gudang, Data Gudang, Opname, Perbaikan.
* 14 rincian menampilkan semua barang sekaligus: Pesanan Khusus (60 barang = 19.955 px), Retur (13.218 px), Barang Keluar, PO, RFQ, Tagihan Pemasok, dan lainnya.
* Rincian di kanan tertinggal: Produk & Varian, Pusat Persetujuan (35 jenis di kiri), rincian Retur, rincian Pelanggan, Peran & Hak Akses.

**Sumber:** `ResponsiveTable` menampilkan berapa pun yang diberi; halaman harus dipasang sendiri oleh tiap layar (310 dari 561 pemakaian tidak memasangnya di
berkas yang sama). **Bentuk baku yang ada:** `usePagedRows` dan `PaginationBar`; untuk kiri-kanan, `KanalPanel` (tinggi setinggi layar, tiap sisi bergulir
sendiri). **Cara membetulkan:** di atas 25 baris `ResponsiveTable` memasang halaman sendiri kecuali diminta tidak; `Papan` menampilkan 10 kartu lalu "Lihat
semua"; satu komponen "daftar kiri, rincian kanan" yang rinciannya menempel. **Pemeriksa:** uji di peramban dengan data banyak: tidak ada daftar lebih tinggi
dari 1,5 layar tanpa halaman atau gulir sendiri.

### 7. Jendela di atas jendela

Rincian pertama tiap layar dibuka lalu tiap tombolnya ditekan (paling banyak sembilan). Sedikitnya 74 tombol membuka jendela kedua:

| Jenis | Jumlah | Nilai |
|---|---|---|
| Tanya pendek atau alasan ("Setujui lembur?") | 22 | wajar, biarkan |
| Isian ("Ubah", "Beri uang muka", "Tarik barang") | 38 | form pendek boleh tinggal; yang membuka form penuh sebaiknya mengganti isi jendela yang sama |
| Baca saja (riwayat, pratinjau dokumen, kartu pelanggan, rincian baris) | 14 | jadikan bagian atau tab di jendela yang sama |

**Isinya hanya satu kalimat kosong:** Riwayat labdip (terbukti di R&D dan di foto pemilik). Tujuh jendela baca lain dipotret saat masih memuat, jadi tidak bisa dinilai.

Tujuh jendela kedua lebih lebar dari yang di bawahnya: Kartu pelanggan (1.400 px di atas 672 px), Ubah resep makloon, Ubah barang pemasok, Biaya kampanye, dan tiga Pratinjau
(Barang Keluar, Faktur Pajak, Template Dokumen). Yang jelas harus jadi bagian: Riwayat labdip, Pemasok dan produk (Pustaka Warna), Riwayat pagu, bukti
tawar-menawar harga, dan Pratinjau. Tanda tangan dan Kirim WhatsApp dipakai di banyak dokumen; cukup satu keputusan untuk keduanya.

**Cara membetulkan:** `DetailPopup` diberi "isi pengganti": tombol Ubah menukar isi, ada panah kembali. **Pemeriksa:** jendela yang dibuka dari jendela harus
terdaftar beserta alasannya; lebar anak tidak boleh melebihi induk.

### 8. Tab dan judul

* **Lima gaya tab:** tab menu (168 layar, putih, garis 3 px, aktif berlatar biru), tab dalam (40 layar, tulisan di latar, garis 2 px), tab buatan sendiri (Antar-PT),
  daftar tegak (Pusat Persetujuan), dan keping saringan yang dipakai sebagai tab (Operasi Gudang, Kas Kecil, Barang BS, Pustaka Warna, Keep & Pending).
  Keping itu lahir dari aturan kita sendiri: INV-UI-14 melarang tab tingkat dua di layar yang sudah menjadi tab menu, tetapi 27 layar tetap punya, sehingga dua cara hidup bersama.
* **Tab yang ditunjuk tetikus mirip yang aktif (w):** tulisannya sama birunya dan latarnya hanya beda sedikit. Cukup hilangkan warna biru saat ditunjuk.
* **Judul berulang persis di 17 layar** ("Kotak Kerja › Kotak Kerja", Tanya KN, keempat Meja, Pusat Persetujuan, Pusat Export, Pusat Dokumen, Pesanan Khusus, dan lainnya); di puluhan
  layar lain hampir sama ("Pesanan Sample › Pesanan Sample (SOS)"). **Sumber:** `TopBar` di `CoreWidgets.jsx` hanya membuang kembarannya bila jejaknya lebih dari
  satu tingkat dan letaknya paling akhir. Satu baris.

**Bentuk baku:** tab dalam menjadi kepala kartu yang isinya di bawahnya, menempel seperti batang alat dan tabel. **Pemeriksa:** jejak yang sama dengan judul = merah.

### 9. Kotak berdampingan tidak sejajar

Beranda (tinggi 223 dan 288 px, kepala 42 dan 49 px, kepala tabel meleset 7 px), Profil Saya, BI SDM, Analitik Stok, Desainer PDF; rincian artikel (foto 496 px, tulisannya 48 px; kartu Informasi
112 dan 348 px), Retur, Pelanggan, dan Pesanan Khusus. **Sumber:** 17 berkas memakai `items-start`, dan tanda tanya atau tombol di kepala kotak menambah tingginya 7 px.
**Cara membetulkan:** satu komponen "dua kotak" yang tingginya sama dan bertumpuk di layar sempit; kepala `Kotak` tinggi tetap. **Pemeriksa:** beda tinggi atau beda kepala lebih dari 1 px
antara dua kartu sebaris = merah.

### 10. Meja Peran

Data penuh, layar pemilik (dan layar 1366 x 650):

| Meja | Antrean berisi | Panjang | Pekerjaan pertama yang mendesak | Tombol baris |
|---|---|---|---|---|
| Admin Sales | 9 dari 16 | 2,9 layar (4,1) | "Perlu diperiksa & dilepas ke gudang", 27 pesanan Rp 1,27 miliar, baru terlihat sesudah menggulir 1.500 px | 4 langsung membuka tindakannya; 5 membuka rincian yang berisi tombol yang sama lagi |
| MD | 8 dari 9 | 2,4 layar (3,3) | permintaan pembelian Rp 795 juta di baris kedua | 2 langsung; 6 lewat rincian |
| Gudang | 7 dari 10 | 2,4 layar (3,3) | 35 surat jalan di urutan pertama | 4 langsung; 3 lewat rincian |
| Sample | 2 dari 2 | 1 layar | jelas | 2 langsung |

* **Mana dulu?** Tidak terjawab. Urutannya umur tertua (`deskQueueOrder.js`), jadi pencetakan surat jalan berumur 154 hari mengalahkan pesanan yang menahan omzet hari ini.
  Tidak ada ringkasan di atas.
* **Berapa kali menekan?** Dua kali bila tombolnya langsung; tiga kali atau lebih bila lewat rincian, dan sebagian berakhir di layar lain.
* **Ruang terbuang:** tiap kartu dipatok 444 px (`DESK_CARD_CLASS`), jadi antrean berisi satu baris sama tingginya dengan yang berisi lima; barisnya dipotong per lima dengan halaman sendiri.
* **Kosong:** 16, 9, 10, dan 2 kotak "Tidak ada yang menunggu". Tidak ada yang ditawarkan.

**Usul satu susunan untuk keempatnya, dari komponen yang sudah ada:**

1. `MetricRow`, empat kartu yang bisa ditekan: perlu dikerjakan, lewat batas, nilainya, menunggu orang lain.
2. Kiri, dalam `Kotak`: daftar antrean (nama, jumlah, umur tertua) seperti Pusat Persetujuan. Yang nol dilipat menjadi satu baris "7 antrean bersih".
3. Kanan: satu `ResponsiveTable` dengan `ListToolbar` dan halaman. Bawaannya "Semua, paling mendesak dulu". Tabel gabungan ini sudah ada di Kotak Kerja (`DaftarPekerjaan`, `gabungBaris`), jadi tidak dibuat baru.
4. Tombol baris selalu langsung ke tindakannya; klik nama membuka rincian. Sesudah selesai, baris berikutnya disorot.
5. Kosong semua: satu `EmptyState` dalam kartu dan dua atau tiga `LinkCard` menurut meja (Admin Sales: buat pesanan, pantau pesanan; MD: buat permintaan desain, saran beli; Gudang: barang akan datang, opname; Sample: buat sample katalog).

**Yang perlu diputuskan pemilik:** urutan kepentingan antar-antrean. Usul: yang menahan barang keluar, lalu yang menahan uang masuk, lalu yang lewat batas, terakhir pekerjaan rapi-rapi. Disimpan sebagai pengaturan, bukan di kode.

### 11. Angka, satuan, nilai pengganti, catatan kerja

* **(p) Titik desimal.** Rincian artikel ("1.48 m", "160.5 gsm"), Sample R&D dan Spesifikasi ("lebar 1.5 cm"), Klaim Makloon dan Pusat Persetujuan ("55.00%"), rincian Makloon ("87.81 kg"),
  Perbaikan ("48.47"), Amandemen ("7.00%"). Sumber layar: `FamilyHero.jsx` 27-28, `FamilyInfoTab.jsx` 25-26, `AdminView.jsx` 70, `SampleTypeCard.jsx` 31, `SpecialOrderChainPanel.jsx` 59,
  `InspectLineModal.jsx` 200. Sumber server: 25 tempat menulis angka ke kalimat tanpa format Indonesia. Pembantunya sudah ada di layar (`formatQty`, `formatPct`); di server baru ada `rupiah`.
  **Lebar kain juga berbeda satuan:** m di Produk, cm di R&D dan inspeksi, tanpa satuan di Data Produk.
* **(q) Catatan kerja internal.** Keterangan artikel memuat nama berkas, "PERKIRAAN", dan kode batch, tampil di dua tempat. Sumbernya bukan hanya skrip sekali jalan: impor Barang Masuk Manual
  menulis kalimat yang sama setiap kali dipakai (`bmm_import_service.py` 1102, 1144, 1202-1206). Seharusnya masuk catatan riwayat. Lainnya: nama tempat penyimpanan data di Pusat Export › Cakupan data, kode
  `office_supplies` di Kategori Beban, `cr_jaminan` di Alasan Koreksi, `supplier_sku` di Impor Barang Pemasok, rumus `basis_qty * rate` di Kontrak Harga.
* **(r) Angka yang sama berulang.** 12 layar dan 19 rincian menulis satu angka tiga kali atau lebih. Terparah: rincian artikel (stok di kartu kiri, bawah judul, kotak Tersedia, dan ringkasan), rincian Makloon, Barang Belum
  Ditagih, Hutang dan Piutang (kartu, kaki tabel, dan total).
* **(s) Stok 0 merah padahal PT lain punya.** Sumber satu: `StockFigures.jsx` baris 28 memerahkan stok cakupan sendiri tanpa melihat total grup. Kena enam pemakaian; terbukti di rincian artikel dan Status Stok. Usul: "0 di PT ini · 62 yard di Cipta
  Sandang", tanpa merah; merah hanya bila seluruh grup nol. `badge` di berkas yang sama sudah membedakannya.
* **(u) Nilai pengganti seolah asli.** Warna `#B8B2A7` untuk warna yang belum diisi: 32 dari 111 warna di data contoh (penandanya sudah ada di server: `HEX_PENGGANTI`, `warna_varian.py`). Lebar 1,48 dan gramasi 160 dari impor. Harga Rp 0 di
  rincian artikel. Usul: "Belum diisi" berwarna kuning dengan tautan mengisi, dan kotak warna bergaris silang.
* **(z) Isian tanpa satuan.** Tanpa satuan sama sekali: Jumlah hasil (Buat Order Makloon), Jumlah bahan (Perkiraan Hasil Jadi), Jumlah (Permintaan Internal), Jumlah minimum (dua form Harga Khusus), Harga jual dasar (varian), Harga (Kontrak
  Harga), Perkiraan harga (Permintaan Pembelian), Harga internal (isi massal), Tarif (Perbaikan), Batas nilai kontrak. **Kata umum "unit" atau "satuan":** Harga Beli Bahan (Rp/unit) dan Qty Bahan di Buat Order Makloon,
  Harga per unit di kontrak antar-PT, Kebutuhan dan Biaya olah per unit di BOM, Harga per satuan di Retur ke Pemasok, RFQ, Kontrak Pembelian, Harga Pemasok, Keputusan Sample, dan Harga Khusus. Daftar lengkap baris kodenya: `data/satuan.json`. Bentuk baku: isian
  dengan satuan menempel di kanan, seperti di Aturan Hasil Makloon; satuannya wajib diisi oleh pemanggil.

### 12. Bisa diklik tetapi tidak kelihatan, dan sebaliknya

Di 52 layar baris tabel membuka rincian, tetapi tidak ada tanda selain bentuk tetikus: tidak ada nomor biru, tidak ada panah. Sebaliknya kotak nol di Meja (`kn-antrean-nol`) bertepi, berbayangan, dan setinggi tombol,
padahal mati. Di Dasbor Penjualan dua daftar bersebelahan berbeda: satu berpanah, satu tidak. **Cara membetulkan:** `ResponsiveTable` dengan `onRowClick` memberi warna biru pada kolom pertama; `BarisKerja` (sudah berpanah) dipakai untuk semua daftar pendek yang bisa ditekan.

### Yang diperiksa dan ternyata baik

Batang alat hanya berisi satu benda di 7 layar (Kotak Kerja, Lokasi Rak, BI SDM, Monitor Gerbang, Harga per Pelanggan, Keep & Pending, Meja Admin Sales). Huruf besar semua tinggal di Tanya KN dan Produk & Varian. Tidak ada kartu bertumpuk tiga lapis. Kecuali Tanya KN,
tidak ada kotak isian atau tombol yang terpotong di ketiga ukuran layar. Teks yang terpotong tanpa keterangan: pilihan gerbang RFID dan pilihan rekening di Rekonsiliasi; di 1366 px juga nama antrean Meja. Tombol utama di luar layar pertama pada 1366 x 650: Tutup Buku, WhatsApp, Setoran & Pajak.

## Urutan pembetulan

| Urut | Pekerjaan | Berkas utama | Yang langsung membaik |
|---|---|---|---|
| 1 | Kalender dan palet lama | `components.css`, `index.css` | semua isian tanggal, tanda wajib |
| 2 | Satu bentuk kosong, kerangka lebih pendek | `EmptyState.jsx`, `ResponsiveTable.jsx`, `standard.css` | 92 layar |
| 3 | Judul berulang, tab saat ditunjuk, kepala kotak, tanda baris bisa ditekan, stok 0, tinggi Tanya KN | `CoreWidgets.jsx`, `components.css`, `ResponsiveTable.jsx`, `StockFigures.jsx`, `tanya.css` | satu atau beberapa baris masing-masing |
| 4 | Halaman otomatis di atas 25 baris | `ResponsiveTable.jsx`, `Papan.jsx` | 38 layar |
| 5 | Kartu untuk semua bagian, tombol lepas masuk batang alat | `DetailParts.jsx`, `ApprovalTypeList.jsx`, 43 layar | rasa "flat" |
| 6 | Produk & Varian dan Tanya KN pindah ke komponen bersama | hapus `catalog.css`, susutkan `tanya.css` | 9 catatan pemilik |
| 7 | Satu susunan Meja Peran | `DeskFrame`, `DeskQueueGrid`, `DaftarPekerjaan` | 4 meja |
| 8 | Jendela bertumpuk, angka dan satuan, catatan kerja, layar "pilih dulu" | menurut pola 3, 7, dan 11 | |

Nomor 1 sampai 4 sebaiknya sekali jalan, lalu semua layar difoto ulang pada tiga keadaan data sebelum menyentuh layar satu per satu.

**Pemeriksa yang dibuat bersamaan, bukan sesudahnya:** `scripts/ui/ukur_bentuk.js` dijalankan pada tiga data (kosong, contoh, banyak) dan ukuran layar pemilik, ditambah ukuran dari laporan ini (skripnya sudah jadi: `ukur_kosong.js`, `kontras.js`). `verify_ui_satu_bentuk.py`
ditambah tiga aturan keras: tidak ada `.css` di `features/`, tidak ada palet kedua, tidak ada aturan warna untuk `<table>` telanjang.

---

## Rincian teknis

### Cara mengukur

* Jalur uji 2, akun Admin, PT Sukacita. **Kosong:** semua transaksi dihapus; data induk, pengguna, gudang, roll tersedia, dan pengaturan tetap. **Penuh:** jalur 1, data contoh apa adanya. **Banyak:** data contoh disalin sampai 80 baris per daftar. Sesudahnya basis data uji dipulihkan
  (jumlah isi tiap koleksi sama dengan data dasar) dan kedua jalur dimatikan.
* Ukuran 1905 x 905, 1500 x 820, 1366 x 650. Semua permintaan simpan dan alamat luar ditolak. 304 foto keadaan kosong dilihat dengan mata dalam lembar gabungan.
* Data mentah, skrip, dan foto: `/tmp/claude-0/s/750330381627/scratchpad/tampil/sisir/` (`data/kosong`, `data/penuh`, `data/banyak`, `data/lapis*`, `data/kontras`, `data/pola_layar.json`, `data/tanpa_batas.json`, `data/meja_penuh.txt`). Folder itu sementara; bila akan dijadikan pemeriksa, skripnya perlu dipindah ke `scripts/ui/`.

### Batasnya

* Hanya akun Admin dan satu PT. Peran lain dan HP tidak diperiksa.
* Keadaan kosong dibuat dari data contoh, bukan salinan server pemilik. Stok roll masih ada, jadi layar stok tidak ikut kosong.
* Jendela dibuka dari tombol utama dan baris pertama saja; angka jendela bertumpuk dan rincian panjang adalah batas bawah. T-16 di Pustaka Warna tidak terjangkau alat (kartu warna bukan baris tabel) dan dimasukkan dari foto pemilik.
* Jumlah "tanpa kartu" memakai ambang (ada judul dan tingginya lebih dari 90 px, atau ada daftar, atau dua angka). Keterangan satu baris di antara batang alat dan tabel tidak dihitung; itu ada di 33 layar lagi.
* Daftar isian tanpa satuan (z) dibaca dari kode, bukan dari peramban. Pemeriksa yang disebut di tugas, `verify_bentuk_layar.py`, tidak ada; yang dimaksud `verify_ui_satu_bentuk.py` (INV-UI-18).

### Huruf pada tugas dan polanya

(a) 2 · (b) 2 · (c) 9 · (d) 4: panel Tanya KN dan kolom papan (`kn-papan-kolom`, beda 3,3 dari latar, bertepi sehingga masih terbaca) · (e) 4 dan "yang ternyata baik" · (f) "yang ternyata baik" dan 1 · (g) 8 · (h) 8 · (i) 4 · (j) 3 · (k) "yang ternyata baik" · (l) 1 · (m) 12 · (n) 6 · (o) 4 · (p) (q) (r) (s) (u) (z) 11 · (t) 7 · (v) 3 · (w) 8 · (x) 4 · (y) 5.

### Daftar layar

**Pola 1, isi tanpa kartu (32):** admin, approval-inbox, approval-rules, bank-reconciliation, client-dataset-import, closing, color-library, cs-rfid-gate, cs-stock-analytics, domain-registry, entity-masters, hr-attendance (Impor Sidik Jari), hr-my-profile, hr-payroll-remittances,
incentive-rules, incentive-scheme, interco-returns, interco-transactions, logistics, permission-matrix, petty-cash (Uang muka terbuka), reports, sales-dashboard, scheduler, settings-cfg-finance, settings-cfg-sales, settings-cfg-system, settings-cfg-warehouse, settings-config, settings-dual-control,
settings-whatsapp, tanya-kn. **Judul daftar melayang (11):** cashflow-forecast, collection-worklist, finance-tower, makloon-estimate, operations (Kesehatan), pdf-templates, profitability, return-policies, sales-admin-desk, settings-devices, wms-locations. Rincian artikel (md-products), Pesanan Khusus, dan Kedatangan
juga kena; terlihat hanya sesudah dibuka.

**Pola 1, tombol lepas (51):** admin, approval-rules, budget, client-dataset-import, closing, color-library, contra-bons, cs-rfid-gate, cs-rfid-lokasi, domain-registry, expense-categories, expense-vendors, finance-cases, finance-tower, general-ledger, goods-receipts, hr-attendance, hr-payroll-remittances, hr-visits,
incentive-scheme, interco-returns, internal-prices, inventory-lots, logistics, makloon-claim-recap, makloon-claims, makloon-estimate, md-products, mkt-accounts, operations, petty-cash, process-recipes, return-policies, rnd-reports, rnd-revalidation, rnd-samples, rnd-specs, sample-orders, scheduler, settings-cfg-finance,
settings-cfg-sales, settings-cfg-system, settings-cfg-warehouse, settings-config, settings-whatsapp, stock-bs, supplier-contracts, supplier-internal-prices, tanya-kn, vehicle-logs, wms-locations.

**Pola 2, kosong melayang (23):** admin-home, cs-price-list, design-requests, finance-desk, general-ledger, hr-leave, hr-live-tracking, hr-my-profile, hr-payroll-remittances, incentive-rules, interco-returns, makloon-estimate, md-desk, my-desk, profitability, rnd-designs, rnd-revalidation, rnd-samples, sales-admin-desk,
sample-admin-desk, settings-config, tax-output-recon, warehouse-admin-desk. **Teks abu di dalam tabel (23 keadaan):** cash-management, finance-desk-pantau, goods-receipts (Selisih pemasok), hr-pay-inputs, hr-payroll-remittances, interco-transactions (Pinjaman), makloon-claim-recap, makloon-claims, tab Pantau di keempat Meja dan Kotak
Kerja, petty-cash (tiga bagian), posting-failures, scheduler, settings-receiving-ocr (dua tab), settings-whatsapp, stock-bs (Penghapusan). **Sudah berbentuk baik (16 keadaan):** budget, cs-pajak (Setor pajak), general-ledger, input-tax, purchase-requisitions, purchase-returns, recurring-bills, recurring-journals, return-claims,
return-manifests, returns, rfq, sample-orders, tax-invoices, tax-output-recon.

**Pola 6, daftar tanpa batas (48):** design-requests, rnd-samples (Papan, Daftar, Galeri), rnd-revalidation, chart-of-accounts, makloon-claims, incentive-scheme, md-warehouses, sample-orders (Lokasi Cutting), operations (Pindah Gudang, Opname, Kesehatan), expense-categories, mkt-accounts, entity-masters, goods-receipts (dua tab),
pdf-templates, incentive-rules, interco-transactions (Saldo, Pinjaman, Rapor Margin), cs-rfid-gate (Alarm, dua daftar), mkt-campaigns, repair-orders, cs-rfid-tags (Ganti Tag), amendments, mkt-calendar, general-ledger (Neraca Saldo), cs-kpi, wms-locations (Simpan antar gedung, dua daftar), hr-pay-components, interco-returns, hr-org-units,
financial-statements, designer-kpi (Ronde terlambat), approval-rules, cs-pajak (PPh), approval-inbox, hr-attendance (Rekap), md-uoms, petty-cash (Uang muka terbuka), my-desk (Saya minta), doc-trace. Bagan Akun, Neraca Saldo, Laba-Rugi, dan kalender bulan memang wajar panjang; cukup kepala tabel yang menempel.

**Pola 8, judul berulang persis (17):** approval-inbox, closing, document-center, export-center, general-ledger, hr-pay-components, hr-pay-inputs, hr-payroll-remittances, hr-payroll-runs, md-desk, my-desk, sales-admin-desk, sample-admin-desk, settings-dual-control, special-orders, tanya-kn, warehouse-admin-desk.

**Pola 12, baris bisa ditekan tanpa tanda (52):** ada di `data/penuh` (bidang `samar`); antara lain bank-accounts, cash-management, crm-leads, finance-cases, goods-receipts, inventory-board, inventory-lots, logistics, md-products, payment-plans, process-recipes, stock-buckets, supplier-contracts, supplier-items, vehicle-logs, wms-outbound.
