# G5-D — Siap data besar

Status: **selesai dengan catatan** (menunggu tinjauan). Dasar `f8060689`, sudah digabung dengan cabang kerja utama (`a86c1029`), cabang `kerja/G5-D`.
Diukur pada salinan `audit_skala`: 35.740 barang, 40.030 pesanan, 62.583 surat jalan, 178.606 jurnal, 100.758 roll.
## Yang berubah bagi pengguna
- **Aplikasi menyala dalam ±28 detik** (52–56 detik saat mesin padat; dulu lebih dari 9 menit). Hanya lot dan jurnal yang berubah yang dihitung ulang; satuan barang tidak lagi ditebak.
- **Dasbor, katalog, dan pemilih barang/pelanggan** mencari di server: semua barang dan pelanggan bisa ditemukan, bukan hanya 500–2.000 pertama.
- **Beranda Admin dan Sales** menampilkan angka utama dulu; stok dan grafik enam bulan menyusul. Angka yang belum datang tidak ditulis nol.
- Papan stok, margin, cocokkan warna, dan daftar harga dibuka per halaman dan bisa diunduh lengkap sebagai Excel atau CSV.
- **Bila isi sebuah layar belum lengkap, layar mengatakannya** lewat pita di atas. Angka laporan tidak lagi berhenti di 1.000–20.000 baris.
- Unduhan Faktur Keluaran hanya berisi faktur; Retur dan Faktur Masukan menjadi unduhan sendiri. Tugas gudang, permintaan beli, dan retur beli
  tidak lagi kehilangan nama atau satuan untuk barang di luar 2.000 pertama. Peringatan stok menipis memeriksa semua barang.
## Angka sebelum dan sesudah
Detik diambil di mesin yang dipakai bersama (beban 10–40 pada 4 inti), jadi yang dipegang adalah dokumen dibaca, ukuran jawaban, dan detik prosesor (cpu).

| Jalur | Sebelum | Sesudah |
|---|---|---|
| Nyala ulang | dihentikan sesudah 25 menit (audit: 9–10 menit) | pertama 69 dtk, berikutnya 15 dtk + ±20 dtk muat program; diukur ujung ke ujung 28 dtk |
| Dasbor admin Kanda | 82.902 KB, 196.997 dok, 43 dtk | 375 KB, 31.473 dok, cpu 1,1; 2,1 dtk |
| Dasbor sales Sukacita | 80.305 KB, 44,7 dtk | 419 KB, 1,7 dtk |
| Beranda Admin | 1.537 kueri, 362.093 dok, 1,7 GB memori | bagian utama 278 kueri, 23.935 dok, cpu 1,7 (4,9 dtk); stok cpu 2,1 (4,2 dtk) |
| Beranda Sales | 1.210 kueri, 157.586 dok | bagian utama 230 kueri, 46.813 dok, cpu 1,6; grafik cpu 3,9 |
| Kartu Capaian & Insentif Saya | 244 kueri, 36.386 dok, cpu 3,5 | 186 kueri, 8.613 dok, cpu 0,65 |
| Menara Keuangan | 18 penjumlahan jurnal, 139 kueri, 29,9 dtk | 7 penjumlahan, 8.992 dok, cpu 0,5 (8,6–14,5 dtk karena mengantre prosesor) |
| Meja Keuangan | 98 kueri, 32.363 dok, cpu 3,7 | 85 kueri, 8.763 dok, cpu 0,45; 2,5 dtk |
| Lencana jurnal gagal + pita HPP + kebijakan R&D (tiap layar) | 17,9 + 19,2 + 5,4 dtk | 0,53 + 0,93 + 0,92 dtk |
| Tugas dan mutasi gudang (tiap layar) | 1.050 KB | tidak dimuat; tidak ada layar yang memakainya |
| Papan stok | 37.235 KB, 91.390 dok, 23,9 dtk | halaman pertama 29 KB, 328 dok, 0,23 dtk; hitungan tab 4,7 dtk lalu tersimpan 60 dtk |
| Daftar pelanggan (500) / halaman | 9.015 kueri, 84,5 dtk | 51 kueri, 2,3 dtk / 0,17 dtk |
| Daftar induk barang | 8.818 kueri, 83 dtk | 17 kueri, 2,9 dtk |
| Umur piutang Kanda | 5.257 kueri, 68,5 dtk | 88 kueri, 4,0 dtk |
| Profitabilitas | 3,04 GB, proses dimatikan sistem | memori 0,7 GB; tahun berjalan cpu 12 dtk, 6,2 MB |
| **Angka yang dulu salah** | | |
| Buku bank BCA Kanda / belum cocok | 214,8 M / 20.000 | 271,65 M / 25.401 (sama dengan hitungan audit) |
| Hutang PO Kanda / Sukacita | 6,12 M / 7,74 M | 9,90 M / 11,37 M (sama persis dengan database) |
| Uang masuk bulan ini, Beranda Admin Kanda | 0 | Rp 4.748.480.684 |
| Stok tidak bergerak Kanda / Sukacita | 830 / 776 | 7.191 / 4.521 |
| Saran pesan ulang; harga khusus; papan PO | 526; 752; 2.000 | 11.275; 22.271; 3.001 |

Angka yang dulu benar dibandingkan pada data yang sama dan **tidak berubah** (Menara, Meja, Beranda Admin, peringkat sales, saldo piutang; papan stok lewat sidik seluruh barang).
Pintu status + catatan kejadian (sudah ada, tidak diubah): 8,9 ms per tulisan pada 0 kejadian dan 15,1 ms pada 855 ribu kejadian, 5,4 dan 7,0 ms tanpa
catatan. Linimasa satu dokumen membaca 17 dari 855 ribu kejadian.
## Bukti uji
- Uji server: 309 lulus pada pohon akhir (12 berkas uji G5-D, lalu G5-B, G7-T, dasbor, insentif, unduhan, makloon) dan 75 lulus untuk G6-A dan meja pembelian.
  Satu merah ditemukan sesudah gabungan: pencarian "transaksi terhenti" membaca 41.754 dokumen di setiap layar; diberi indeks, kini 9, dan ujinya lulus.
- Uji layar: 80 lulus pada pohon akhir; 202 lulus tepat sebelum gabungan terakhir. Satu merah, `decisionsD1.test.js` K-07 "(bruto)": layar dan ujinya
  sama persis dengan cabang utama. Tiga uji `test_GB_G1-I_harga_nol.py` (U9, U10) merah juga di cabang utama tanpa perubahan unit ini.
- Penjaga: `verify_to_list_bound` 5 pelanggaran → 0 (dengan aturan baru: koleksi besar tidak boleh dibaca berbatas tanpa penanda), `verify_list_export`
  dan `verify_po_board` lulus, `verify_ui_standard` 206 → 204 tanpa pelanggaran baru, `verify_qty_dual` 7 → 7.
- Peramban (admin, sales, manajer; komputer dan HP) tanpa galat jaringan dan tanpa geser samping. Diambil sebelum dua gabungan terakhir dan
  tombol Excel; sesudahnya baru lewat uji layar, **belum dilihat lagi di peramban**. Uji unduhan Excel ditulis sesudah kodenya; dibuktikan gagal (2 dari 3) dengan komponen lama terpasang.
## Keputusan yang diambil
- Saat menyala, jurnal otomatis hanya untuk dokumen sejak pemeriksaan terakhir (mundur 7 hari) dan tidak untuk pesanan lama tanpa surat jalan. Tombol Sinkron tetap penuh.
- Bentuk lama jalur baca dipertahankan; tanpa halaman tetap paling banyak 500 (harga 1.000) dan ditandai. Hitungan tab papan stok dan margin disimpan 60 detik.
- Tidak ada indeks unik baru, tidak ada migrasi data nyata. Kolom `products` di jawaban dasbor kini kosong; tiga uji lama disesuaikan supaya aturan izin dan tanda harga PT-nya diperiksa di katalog.
## Belum
- Syarat "layar awal ≤ 3 detik" **belum terbukti** untuk Beranda Admin, Sales, Manajer, dan Menara Keuangan, dan nyala ulang < 30 detik hanya
  tercapai di mesin longgar. Di peramban pada beban 20–28 angka utama muncul 20,3 / 4,6 / 13,4 dtk (admin/sales/manajer); kerja prosesornya 0,5–2,6 dtk.
- Masih berat: Profitabilitas, Capaian Insentif (135 ribu dok), arus kas tanpa periode (semua jurnal), kesehatan pengaturan (8,7–28 dtk pertama), laporan mutasi (10,5 MB).
  Lembar pembersihan master tetap 20.000 baris dan harga lewat jalur lama 5.000 baris; keduanya ditandai.
