# Masukan tampilan lanjutan (ditampung, belum dikerjakan)

Dimulai 26 Des 2026, sesudah versi `9a7d1125` masuk ke `main`. Pemilik mengirim catatan dan tangkapan layar lebih dulu;
analisis pola, usulan, dan pengerjaan menunggu semua catatan terkumpul.

Penilaian pemilik: secara keseluruhan tampilan sudah seragam, dan itu baik.

## Catatan umum

| No | Catatan pemilik (kata-katanya sendiri) |
|---|---|
| U-1 | "secara overall sekarang menjadi monoton dan kurang modern" |
| U-2 | "beberapa flat karena tidak ada perbedaan section" |

## Contoh dari tangkapan layar

| No | Layar | Catatan pemilik | Terkait |
|---|---|---|---|
| U-3 | Kualitas › Antrean QC Kedatangan, komputer. Yang ditandai: kepala halaman (tombol menu, nama grup, judul, tanda tanya) | "terlalu besar jadi komposisinya kurang bagus" | Kepala halaman dipakai semua layar komputer |
| U-4 | Menu samping komputer. Yang ditandai: batang gulir | "terlalu jadul" | Menu samping dipakai semua layar komputer; tabel dan jendela yang bergulir perlu ikut diperiksa |
| U-5 | Kualitas › Antrean QC Kedatangan, komputer. Yang ditandai: baris cari, saringan, jumlah barang, dan tombol Unduh | "flat karena warna dengan background sama" | Contoh nyata U-2; baris ini dipakai semua layar daftar |
| U-6 | Kualitas › Antrean QC Kedatangan, komputer. Yang ditandai: kepala tabel | "table seperti ini flat" | Contoh nyata U-2, satu sebab dengan U-5; tabel bersama dipakai semua layar daftar |
| U-7 | Kualitas › Antrean QC Kedatangan, komputer. Yang ditandai: tampilan kosong di dalam tabel (ikon dan "Tidak ada barang yang menunggu diperiksa…") | "terlalu kecil dan seperti tidak ada section atau element yang membuat jadi seperti table karena flat saja semuanya" | Tampilan kosong dipakai semua layar daftar; satu sebab dengan U-6 |
| U-8 | Meja MD › Antrean dan Meja Admin Sales › Pantau, komputer | "banyak meja yang kosong, adminsales isi namun kontenya tidak lengkap seperti yang diawal sebelum perubahan kenapa jadi seprti ini ?" | Pertanyaan; sudah diperiksa, lihat pengamatan U-8 |
| U-9 | Meja Admin Sales › Pantau, komputer. Yang ditandai: kartu Pelacak SO aktif, kartu Keep & Pending, dan baris cari di dalamnya | "cards table dan header table semua tidak ada pembedanya seperti flat background dan latar sama semua putih" | Pola yang sama dengan U-2, U-5, U-6, sekarang juga untuk kartu |
| U-10 | Pusat Persetujuan › Inbox Persetujuan, komputer. Yang ditandai: daftar jenis persetujuan di kiri dan tabel di kanan | "lihat section menjadi tidak jelas karena tidak ada border flat dan tidak ada perbedaan dengan latar jadi tiap elementnya seperti menyatu semua" | Pola yang sama dengan U-2, U-5, U-6, U-9; berlaku untuk layar dua panel |
| U-11 | Tanya KN › Laporan, komputer. Yang ditandai: kotak pertanyaan di atas percakapan | "kotak kolom chat malah diatas" | Hanya Tanya KN |
| U-12 | Daftar produk (Produk & Harga), komputer. Gambarnya hanya baris alat: cari, tiga saringan, Saringan lain, Tabel, Alat data master, Tambah produk | "ukuran dan jenisnya tidak seragam" | Baris alat dipakai semua layar daftar; menguatkan U-5 |
| U-13 | Satuan & Konversi, komputer. Yang ditandai: kolom "Faktor ke satuan dasar" | "sebenarnya rata kiri atau rata kanan ?" | Aturan: teks rata kiri, angka murni rata kanan |
| U-14 | Produk & Harga › Koreksi Harga, komputer | "sangat kosong" | Pola yang sama dengan U-7, U-8 |
| U-15 | R&D › Sample R&D › Papan, komputer | "papan jadi hilang" | Pola yang sama dengan U-7, U-8; papan Permintaan Desain berlaku sama |
| U-16 | Buat sample, komputer. Yang ditandai: kalender isian tanggal | "harus bisa pilih tahun biar cepat" | Kalender bersama `components/KNDatePicker.jsx`, dipakai di 126 berkas layar |
| U-17 | Keuangan › Piutang dan Keuangan › Hutang, komputer. Yang ditandai: deretan tab | "hutang dan piutang bukanya secara hakekatnya mirip / identik hanya bedanya cashin dan cashout saja ? bisakah dibuat mirip uxnya agar tidak membingungkan ? coba tolong pahami terlusuri" | Hasil telusur di pengamatan U-17 |
| U-18 | Layar analitik, komputer | "anallitik ui ux visualisasi datanya masih minim dan semua komponen design ui element untuk visualisasi data masih sangat basic dan tidak modern" | Tanpa gambar; hasil telusur di pengamatan U-18 |
| U-19 | Pusat Export › Buat berkas › langkah 1, komputer | "ini masih membingunkan bisa diperbaiki" | Hasil telusur di pengamatan U-19 |
| U-20 | Kotak Kerja › Pantau pesanan, komputer. Yang ditandai: separuh kanan layar dan bagian bawah kartu | "banyak ruang kosong" | Separuh kanan kosong = salah susun, lihat pengamatan U-20 |

Pengamatan pelaksana (bukan kata pemilik):
- U-3: judul "Antrean QC Kedatangan" muncul dua kali, di kepala halaman dan di tab tepat di bawahnya, jadi teks terbesar di layar tidak menambah keterangan. Isi layarnya sendiri kosong, sehingga kepala halaman makin menonjol.
- U-4: yang tampil batang gulir bawaan Windows, tebal, berwarna abu-abu tua, lengkap dengan panah atas dan bawah, dan jalurnya memisahkan menu dari isi halaman.
- U-5: halaman, baris cari, kepala tabel, dan isi tabel semuanya putih; pemisahnya hanya garis tipis. Kotak cari dan saringan juga lebih tinggi dan bergaris lebih gelap daripada tombol Unduh di baris yang sama.
- U-6: kepala tabel tidak punya warna latar, tabelnya tidak punya bingkai, dan judul kolomnya abu-abu berukuran sama dengan teks biasa, jadi batas awal dan akhir tabel tidak terlihat, apalagi saat isinya kosong.
- U-7: ikonnya kecil, keterangan dan penjelasannya digabung dalam satu kalimat tebal, dan areanya hanya setinggi beberapa baris. Di bawahnya lebih dari separuh layar putih kosong tanpa batas, jadi tidak terlihat bahwa ini tabel yang belum berisi.
- U-9: halaman, kartu, kepala kartu, baris cari, kepala tabel, dan isi tabel semuanya putih; pembatasnya hanya garis abu-abu tipis. Di layar yang sama ada dua gaya tabel kosong (teks abu-abu biasa di Pelacak SO, ikon dengan teks tebal di Keep & Pending).
- U-10: daftar kiri dan tabel kanan tidak berbingkai dan tidak punya garis pemisah, padahal fungsinya berbeda (memilih jenis di kiri, bekerja di kanan).
- U-11: di versi lama kotak pertanyaan berada di bawah percakapan seperti aplikasi obrolan pada umumnya; versi baru memindahkannya ke atas.
- U-12: dalam satu baris ada lima bentuk: tiga saringan bersudut dan berhuruf berbeda-beda, dua tombol putih yang lebih pendek, satu pilihan "Tabel" yang tampak seperti saringan padahal mengganti bentuk tampilan, dan tombol biru yang lebih tinggi. Tombolnya juga turun ke baris kedua.
- Sebab bersama U-2, U-5, U-6, U-9, U-10: versi lama memakai latar halaman berwarna dengan kartu putih di atasnya. Versi baru mengganti latar halaman menjadi putih (`.app-shell` di `frontend/src/styles/layout.css`, sejak `f85fc99e`), sedangkan kartu, tabel, dan panel tetap putih, sehingga pembedanya hilang di semua layar sekaligus.
- U-8: versi lama dan baru dijalankan di atas salinan data uji yang sama. Isi antrean Meja MD, Gudang, dan Finance sama. Meja Admin Sales bertambah satu antrean (barang retur belum kembali), dan satu tagihan bersisa 50 sen tidak lagi ditagih. Yang berubah bentuknya: antrean kosong dulu digambar sebagai kartu besar masing-masing, sekarang dilebur menjadi satu baris nama (`DeskQueueGrid.jsx`). Belum dipastikan: mengapa di aplikasi pemilik Pelacak SO, Keep, dan Pending semuanya nol.
- U-12: saringan daftar produk memakai gaya sendiri (`features/catalog/CatalogFilters.jsx`), tidak memakai `components/FilterSelect.jsx`. Layar lain yang serupa perlu didata.
- U-13: isinya kalimat ("1 yard = 0,9144 meter"), bukan angka murni, jadi seharusnya rata kiri. Karena rata kanan, tulisannya menempel ke kolom Sumber. Kolom lain yang berisi kalimat tetapi rata kanan perlu didata.
- Layar pemilik memakai pembesaran 125%, jadi pemeriksaan tampilan berikutnya memakai ukuran yang sama.
- Sebab bersama U-7, U-8, U-14, U-15: bagian yang belum berisi disembunyikan, jadi layar tanpa data kehilangan bentuknya. Usulan: kerangka layar (kolom papan, langkah, kartu antrean) tetap tampil dalam ukuran ringkas walau isinya nol.
- U-14: langkah 2 (pilih dokumen) dan langkah 3 (alasan, terapkan) baru muncul sesudah langkah 1 dihitung. Penjelasan cara kerja yang dulu ada di atas formulir juga sudah dihapus (`features/settings/config/ImpactPicker.jsx`).
- U-15: kolom papan hanya digambar bila ada sedikitnya satu permintaan (`features/rnd/RndSamplesView.jsx`, `features/design/DesignRequestsView.jsx`). Versi lama juga begitu, tetapi pesan kosongnya masih berupa kartu berikon; sekarang tinggal satu baris teks abu-abu.
- U-16: kalender hanya punya tombol bulan sebelumnya dan berikutnya, jadi pindah satu tahun perlu 12 kali klik. Usulan: judul "Oktober 2026" menjadi pilihan bulan dan pilihan tahun, dengan tombol panah tetap ada. Pustaka kalendernya sudah mendukung (`captionLayout`), dan rentang tahunnya mengikuti batas tanggal tiap isian.
- U-17, yang sama: kedua sisi punya daftar per pihak dengan kelompok umur, daftar per dokumen, uang muka, jadwal bayar, dan pencocokan dengan buku besar. Yang berbeda hanya susunan dan namanya:
  - Tab pertama Piutang = per pelanggan. Tab pertama Hutang = per dokumen; daftar per pemasok baru ada di tab keempat.
  - Piutang punya tombol utama "Terima pembayaran" di bilah atas. Hutang tidak punya tombol "Bayar pemasok" yang setara; membayar hanya dari baris.
  - Uang muka pelanggan punya tab sendiri. Uang muka ke pemasok hanya ada di dalam rincian pemasok.
  - "Barang belum ditagih" ada di dua tempat dengan cara hitung berbeda: tab sendiri (dari buku besar, termasuk makloon) dan tab di dalam Kontrabon (dari penerimaan gudang).
  - Kasus hanya ada di Piutang, padahal isinya juga soal pemasok (mis. "Kelebihan bayar ke supplier").
  - Nama kartu dan kolom berbeda untuk hal yang sama: "Belum lunas" dan "Total hutang", "Lewat jatuh tempo" dan "Sudah lewat jatuh tempo".
- U-17, yang memang berbeda: Piutang punya batas kredit, denda, dan pengingat; Hutang punya pencocokan faktur, kontrabon, dan persetujuan tagihan. Bagian ini tidak dipaksakan sama.
- U-17, usulan urutan tab: 1 Per Pelanggan / Per Pemasok; 2 Tagihan / Tagihan; 3 Uang Muka & Saldo / Uang Muka & Potongan; 4 Rencana & Denda / Kontrabon; 5 Kredit & Plafon / Barang Belum Ditagih. Pemasok Non-produk menjadi saringan di Per Pemasok, Tagihan Berulang masuk ke tab Tagihan, dan Kasus menjadi satu pintu yang bisa dibuka dari kedua sisi.
- Temuan angka saat menelusuri U-17 (bukan tampilan, belum diperbaiki): kartu "Lewat jatuh tempo" di Saldo & Umur dan di Penagihan & Penerimaan tidak sama untuk pesanan yang dicicil. Penagihan menghitung seluruh sisa pesanan begitu satu cicilan telat (`customer_service.py`, `overdue` per pesanan), sedangkan Saldo & Umur hanya menghitung cicilan yang telat. Yang benar: Saldo & Umur. Contoh di data uji: KSC/SO-00019.
- U-18: menu Analitik (Ringkasan, BI SDM, Analitik Stok) tidak punya satu pun grafik tren; isinya kartu angka, tabel, dan batang mendatar. Grafik yang ada tersebar di Dasbor Penjualan, Beranda Keuangan, dan Laporan. Lima belas berkas menggambar grafiknya sendiri-sendiri, tanpa komponen grafik bersama (yang bersama baru warnanya, `utils/warnaGrafik.js`), dan hampir semuanya batang atau garis biasa.
- U-18, usulan: satu perangkat grafik bersama (kartu angka dengan garis kecil dan pembanding, garis dan area, batang bertumpuk, lingkaran, peta panas), semuanya bisa disorot, dibandingkan antarperiode, dan diklik ke rinciannya. Menu Analitik memakai perangkat itu lebih dulu.
- U-19: layar terbuka dengan "Permintaan Pembelian (PR)" sudah terpilih padahal pengguna belum memilih (`ExportCenterView.jsx` memakai data pertama dari server), dan pilihannya tidak terlihat karena ada di bawah daftar. Pilihannya berupa teks polos tanpa bentuk tombol. Satu langkah memuat tiga pekerjaan (data, periode, syarat). Daftarnya punya penggulung sendiri di dalam halaman yang juga bergulir, dan tombol Lanjut ada di luar layar. Istilahnya teknis: "Pekerjaan", "Cakupan data", "1 baris = 1 permintaan pembelian (pr)".
- U-19, usulan: tidak ada yang terpilih dari awal; data tampil sebagai kartu per bagian; sesudah dipilih, daftarnya terlipat menjadi satu baris "Data: … (Ganti)", lalu periode; syarat menjadi "Saringan tambahan" yang terlipat; tombol Lanjut selalu terlihat; tab dinamai "Unduh data", "Unduhan tersimpan", dan "Riwayat unduhan".
- U-20, separuh kanan kosong: ini salah susun, bukan rancangan. Kartu Pelacak SO (`features/sales_admin/SoTrackerCard.jsx`, `self-start`) dibuat untuk susunan dua kolom di meja. Di Kotak Kerja kartu itu berdiri sendiri di dalam `.view-container` yang bersusun ke bawah, jadi lebarnya mengecil mengikuti isinya. Perbaikan: selebar layar bila berdiri sendiri.
- U-20, bagian bawah kosong: tab ini hanya berisi satu tabel, dan tabelnya nol baris (pola U-7, U-8, U-14, U-15). Usulan: deretan tahap pesanan beserta jumlahnya di atas tabel (tetap tampil walau nol dan bisa diklik sebagai saringan), lalu tabel dengan keadaan kosong yang baku.
- Pemeriksaan otomatis yang belum ada: kartu atau tabel utama yang lebarnya jauh di bawah lebar layar. Sapuan layar sebelumnya hanya mencari galat dan isi yang terpotong, jadi kasus ini lolos.

## Pola dan rencana (26 Des 2026, menunggu pilihan pemilik)

Pemilik meminta ringkasan pola dan rencana perbaikan. Belum ada kode tampilan yang diubah.

| Pola | Catatan | Sebab | Perbaikan |
|---|---|---|---|
| P-1 Putih di atas putih | U-2, U-5, U-6, U-9, U-10 | Latar halaman dibuat putih saat penyeragaman (`styles/layout.css`, `f85fc99e`), sama dengan kartu dan tabel | Latar berwarna lembut; baris saringan, kepala tabel, dan isi tabel menjadi satu kartu; diatur di berkas gaya bersama |
| P-2 Layar kehilangan bentuk saat kosong | U-7, U-8, U-14, U-15, U-20 | Bagian yang nol disembunyikan atau dikecilkan | Kerangka selalu tampil; satu tampilan kosong baku: ikon, sebab, langkah berikutnya |
| P-3 Bagian yang belum memakai komponen bersama | U-4, U-12, U-13, U-18 | Gulir bawaan browser, baris alat produk sendiri, 15 berkas menggambar grafik masing-masing | Satu gulir tipis, satu baris alat, satu aturan rata kiri/kanan, satu perangkat grafik |
| P-4 Susunan tidak mengikuti cara orang bekerja | U-3, U-11, U-16, U-17, U-19 | Tiap layar disusun sendiri tanpa membandingkan layar kembarannya | Kepala halaman satu baris; Tanya KN kotak tulis di bawah; kalender bulan + tahun; Hutang dan Piutang kembar; Pusat Export bertahap |

U-1 ("monoton dan kurang modern") adalah akibat gabungan P-1 sampai P-4.

Arah tampilan yang ditawarkan: A terang; B menu gelap (saran pelaksana); C warna per bagian.
Contoh dibuat dengan gaya sisipan di atas layar asli dan data uji.

Urutan kerja sesudah arah dipilih:
1. Dasar bersama: latar, kartu, tabel, kepala halaman, gulir, kalender (U-2 sampai U-6, U-9, U-10, U-12, U-13, U-16).
2. Tampilan kosong dan kerangka layar (U-7, U-8, U-14, U-15, U-20).
3. Hutang dan Piutang kembar, Pusat Export, Tanya KN (U-11, U-17, U-19), sekaligus selisih "Lewat jatuh tempo" pada pesanan bertermin.
4. Perangkat grafik dan layar analitik (U-18); contoh ditunjukkan dulu sebelum dipasang.

Pemeriksa otomatis yang ikut dibuat: latar halaman tidak boleh sama dengan latar kartu; kartu atau tabel utama tidak boleh jauh lebih
sempit dari layar; grafik hanya lewat perangkat bersama; tampilan kosong hanya lewat komponen baku. Sesudah tiap langkah semua layar
komputer dan HP difoto ulang dan dibandingkan.

## Putaran 2: Arah A yang tidak datar (26 Des 2026, disetujui pemilik 27 Des dengan kepala tabel biru tua)

Pemilik condong ke Arah A (terang), tetapi contoh pertama ditolak karena masih datar, terutama kepala tabel dan kotak cari.
Belum ada kode produk yang berubah. Contoh dibuat di salinan uji.

**Ukuran di aplikasi sekarang (225 layar, lebar 1536):**
* 184 dari 184 kepala tabel: latar `#FFFFFF`, huruf `#6B6B73` 12 px, sama dengan warna halaman.
* 130 dari 194 baris alat campur: 75 campur tinggi (36 dan 28 px), 115 campur warna garis (`#8A8A8E` dan `#D1D1D6`).
  Paling parah `md-products` dan `product-templates`: tinggi 28, 32, 34, 36 px dan empat ukuran huruf.
* Di Piutang: kartu, tabel, kotak isian, dan tombol tanpa bayangan; `.rt` dan `.kn-toolbar` tanpa warna latar.
* Kepala halaman dan tab memakan 115 px.
* Garis kotak isian sudah setara sistem lain; yang membuat datar adalah latar halaman, kepala tabel, dan bayangan.

**Aturan rancangan (berlaku bila disetujui):**

| Bagian | Nilai |
|---|---|
| Halaman | `#E8EDF5` |
| Kartu | putih, garis `#C9D3E1`, sudut 12 px, bayangan tipis; baris alat, tabel, dan nomor halaman satu kartu |
| Baris alat dan kepala kartu | `#F2F5FA` |
| Kepala tabel | Biru tua `#23385C`, huruf putih 12,5 px tebal, pemisah kolom pendek `#5A7097` (pilihan pemilik 27 Des; contoh awalnya `#DDE6F2`) |
| Kotak isian | 36 px, sudut 9 px, garis `#7C8AA3` (3,5:1), bayangan ke dalam |
| Kotak cari | ikon biru dalam ubin, tanda tombol `/`, keadaan dipakai dan terisi berwarna biru |
| Saringan | tulisan gelap tebal; yang sedang dipakai berlatar biru muda dengan tombol hapus |
| Kepala halaman | satu baris 50 px, tab menempel di bawahnya, total 90 px |
| Batang gulir | satu bentuk tipis |
| Rata | tulisan kiri, angka yang dibandingkan kanan, judul kolom mengikuti isinya |
| Kosong | rangka tabel, papan, antrean, dan langkah tetap tampil |

**Keputusan yang masih milik pemilik:** kepala tabel biru muda (saran) atau biru tua; pilihan Tabel/Kartu di Produk pindah ke
"Saringan lain"; susunan tab Hutang/Piutang.

Layar HP memakai arah yang sama; lihat bagian Pemasangan.

## Pemasangan ke semua layar, jendela, dan HP (27 Des 2026)

Pemilik: "untuk kepala tabel saya memilih biru tua … bagaimana caranya memastikan ini terimplementasi ke semua halaman termasuk ke pop up ?"

**Cara menjaminnya.** Bentuk digambar di satu tempat, bukan di tiap layar:

| Bagian | Tempatnya | Dipakai |
|---|---|---|
| Warna, garis, bayangan | `styles/tokens.css` | semua layar |
| Tabel dan kepalanya | `components/ResponsiveTable.jsx` | 423 berkas |
| Kotak cari | `components/SearchInput.jsx` | 234 berkas |
| Kepala jendela, tombol tutup, badan, kaki | `FormModal`, `DetailModal`, `ConfirmModal`, `DetailPopup`, `DetailDrawer`, `ui/dialog` | semua jendela; isi jendela tidak menggambar judul sendiri |
| Grafik | `components/Grafik.jsx` | 15 layar; satu-satunya yang memakai recharts |
| Kalender | `components/Kalender.jsx` | semua isian tanggal |
| Kepala layar HP | `styles/mobile.css` | semua layar HP |

Dua pemeriksa: `scripts/guardrails/verify_ui_satu_bentuk.py` (INV-UI-18) membaca kode dan merah pada satu pelanggaran saja, ikut
`scripts/gate.sh`; `scripts/ui/ukur_bentuk.js` membuka setiap layar, rincian, dan jendela di peramban lalu mengukur bentuknya.

**Jawaban per catatan**

| No | Hasil |
|---|---|
| U-1, U-2, U-9, U-10 | Latar abu kebiruan, kartu putih bertepi dan berbayangan tipis, kepala bagian berpita |
| U-3 | Kepala halaman satu baris 50 px |
| U-4 | Batang gulir tipis di menu, tabel, dan jendela |
| U-5, U-12 | Bilah cari, tabel, dan nomor halaman jadi satu kartu; semua kendalinya 36 px. Di Produk, pilihan Tabel/Galeri pindah ke "Saringan lain" |
| U-6 | Kepala tabel biru tua |
| U-7, U-8, U-14, U-15 | Saat kosong, kerangka tabel, meja, dan papan tetap ada |
| U-11 | Kotak tulis Tanya KN di bawah percakapan |
| U-13 | Judul kolom selalu searah isinya |
| U-16 | Bulan dan tahun dipilih langsung di kalender |
| U-17 | Hutang dan Piutang kembar: tab, kolom umur, kotak ringkasan. Posisi Keuangan memakai kelompok umur yang sama |
| U-18 | Satu perangkat grafik: angka total di keterangan, kartu angka saat ditunjuk, "Lihat tabel" |
| U-19 | Pusat Export disusun ulang menurut pertanyaan pemakai |
| U-20 | Kartu pelacak memakai lebar penuh |

**Angka yang ikut dibetulkan**

- "Lewat jatuh tempo" di Pelanggan, Penagihan, dan target tagih HP menjumlah seluruh sisa pesanan begitu satu cicilannya telat. Sekarang
  hanya cicilan yang telat (INV-AR-LEWAT-01).
- Umur hutang di Posisi Keuangan melebur tagihan yang belum jatuh tempo ke "0–30 hari". Sekarang dari pintu yang sama dengan Hutang ›
  Tagihan, jadi "Belum jatuh tempo" berdiri sendiri. Jumlah hutangnya tidak berubah.

**Pilihan pelaksana yang bisa diubah pemilik:** kepala layar HP biru tua; letak Tabel/Galeri; nama tab Pusat Export; Hutang dibuka di
Per Pemasok, kembar dengan Piutang yang dibuka di Per Pelanggan.

**Ukuran nyata di peramban (27 Des, akun Admin, data contoh, 1536 px).** 231 layar dan 234 jendela serta rincian dibuka. Latar, kartu,
kepala tabel, kotak cari, tinggi bilah, bilah yang menempel ke tabel, dan jarak nomor halaman: semuanya sesuai. Satu jendela tanya
("Siapkan pindah saldo uang muka pemasok?") sengaja hanya punya tombol Batal, tanpa ×. Jendela yang hanya terbuka lewat langkah lebih
dalam tidak ikut diukur; yang itu dijaga pemeriksa kode.

## HP: versi lama (24 Des), `main` (26 Des), dan Arah A

| Bagian | Lama | `main` 26 Des | Arah A |
|---|---|---|---|
| Kepala layar | Biru muda "Halo, <nama>" | Putih, nama layar, pilihan PT atau gudang, lonceng | Biru tua, isinya sama |
| Latar dan kartu | Abu muda, kartu tanpa garis | Serba putih, garis tipis | Abu kebiruan, kartu putih bertepi |
| Tab Sales | Beranda, Katalog, Keranjang, Pesanan, Lainnya | sama | sama |
| Tab Gudang | Masuk, Keluar, Sample, Pindai, Lainnya | Meja, Masuk, Keluar, Pindai, Lainnya | sama |
| Tab Manajer | Persetujuan, Ringkas, Pintasan, Tanya, Lainnya | Persetujuan, Ringkas, Pesanan, Tanya, Lainnya | sama |
| Tab Finance | Persetujuan, Ringkas, Tanya, Lainnya | Hari ini, Uang masuk, Persetujuan, Tanya, Lainnya | sama |
| Tab Sopir | Pengiriman, Lainnya | Hari ini, Semua, Lainnya | sama |
| QC | belum ada aplikasi HP | Kedatangan, SPK, Pindai, Retur, Lainnya | sama |

Yang ikut dibetulkan di HP saat mengukur: saringan dan tombol di bilah daftar 36 px menjadi 44 px, sama dengan kotak carinya; rentang
tanggal tidak lagi keluar dari kartu; lonceng sama bentuknya di semua layar; alasan status pesanan terbaca utuh; beranda Finance memakai
kartu seperti peran lain.
