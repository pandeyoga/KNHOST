# G5-D — Siap data besar

Status: **selesai dengan catatan**; putaran 2 (A: tinjauan mandiri dan balasannya, B: layar yang masih berat) selesai, menunggu tinjauan ulang. Dasar `f8060689`, cabang `kerja/G5-D`.
Diukur pada salinan `audit_skala`: 35.740 barang, 40.030 pesanan, 62.583 surat jalan, 178.606 jurnal, 100.758 roll.
## Yang berubah bagi pengguna
- **Aplikasi menyala dalam ±28 detik** (52–62 detik saat mesin padat; dulu lebih dari 9 menit). Hanya lot dan jurnal yang berubah yang dihitung ulang; satuan barang tidak lagi ditebak.
- **Dasbor, katalog, dan pemilih barang/pelanggan** mencari di server: semua barang dan pelanggan bisa ditemukan, bukan hanya 500–2.000 pertama.
- **Beranda Admin dan Sales** menampilkan angka utama dulu; stok dan grafik enam bulan menyusul. Angka yang belum datang tidak ditulis nol.
- Papan stok, margin, cocokkan warna, dan daftar harga dibuka per halaman dan bisa diunduh lengkap sebagai Excel atau CSV.
- **Bila isi sebuah layar belum lengkap, layar mengatakannya** lewat pita di atas. Angka laporan tidak lagi berhenti di 1.000–20.000 baris.
- Unduhan Faktur Keluaran hanya berisi faktur; Retur dan Faktur Masukan menjadi unduhan sendiri. Tugas gudang, permintaan beli, dan retur beli tidak lagi kehilangan nama atau satuan untuk barang di luar 2.000 pertama. Peringatan stok menipis memeriksa semua barang.
- **Putaran 2.** Papan stok, stok tidak bergerak, margin, induk barang, dan Cocokkan Warna dicari dengan aturan katalog: kode dan nama seperti yang terlihat pembacanya. Kode barang menurut pemasok hanya untuk yang boleh melihat pemasok, juga di unduhan. Dokumen yang jurnalnya gagal atau bulannya terkunci tampil di Posting Gagal dan dicoba lagi tiap aplikasi menyala. Retur beli yang gagal membaca barang punya tombol Coba lagi; isiannya tidak hilang.
- **Putaran 2, bagian B.** Meja Keuangan, Capaian Insentif, Profitabilitas, Laporan Mutasi, dan arus kas menampilkan isi pertamanya dulu; sisa piutang, estimasi, dan pemeriksaan buku menyusul dengan tulisan "sedang dihitung", bukan nol. Unduhan tetap lengkap. Papan stok untuk sales memuat barang yang sama dengan katalognya; admin, gudang, dan MD tidak berubah. **Simpan pesanan 15 barang ±3 kali lebih cepat**; aturan pembagian barangnya tidak berubah.
- **Putaran 2, balasan tinjauan.** Semua kotak cari dan semua berkas (Excel, CSV, PDF, cetakan) memakai kode dan nama barang seperti terlihat pembacanya, lewat satu pintu masing-masing; unduhan baru ikut dengan sendirinya. Dijaga INV-CARI-01 dan INV-SAMAR-BERKAS-01 (sudah di `scripts/gate.sh`; baris `memory/INVARIANTS.md` diserahkan ke integrator). PDF memakai pintu bersama `services/cetak_pdf.py` (G3-A); penyamarannya dipasang di sana. Unduhan yang berjalan bersamaan tidak lagi saling membuang salinan sementaranya.
## Angka sebelum dan sesudah
Detik diambil di mesin yang dipakai bersama (beban 10–40 pada 4 inti), jadi yang dipegang adalah dokumen dibaca, ukuran jawaban, dan detik prosesor (cpu).

| Jalur | Sebelum | Sesudah |
|---|---|---|
| Nyala ulang | dihentikan sesudah 25 menit (audit: 9–10 menit) | pertama 69 dtk, berikutnya 15 dtk + ±20 dtk muat program; diukur ujung ke ujung 28 dtk |
| Dasbor admin Kanda; sales Sukacita | 82.902 KB, 43 dtk; 80.305 KB, 44,7 dtk | 375 KB, 2,1 dtk; 419 KB, 1,7 dtk |
| Beranda Admin; Sales | 1.537 kueri, 362.093 dok, 1,7 GB memori; 1.210 kueri, 157.586 dok | bagian utama 278 kueri, 23.935 dok, cpu 1,7 (4,9 dtk); 230 kueri, 46.813 dok, cpu 1,6 |
| Kartu Capaian & Insentif Saya | 244 kueri, 36.386 dok, cpu 3,5 | 186 kueri, 8.613 dok, cpu 0,65 |
| Menara Keuangan | 18 penjumlahan jurnal, 139 kueri, 29,9 dtk | 7 penjumlahan, 8.992 dok, cpu 0,5 (8,6–14,5 dtk karena mengantre prosesor) |
| Lencana jurnal gagal + pita HPP + kebijakan R&D (tiap layar) | 17,9 + 19,2 + 5,4 dtk | 0,53 + 0,93 + 0,92 dtk |
| Papan stok | 37.235 KB, 91.390 dok, 23,9 dtk | halaman pertama 29 KB, 328 dok, 0,23 dtk; hitungan tab 4,7 dtk lalu tersimpan 60 dtk |
| Daftar pelanggan (500); induk barang | 9.015 kueri, 84,5 dtk; 8.818 kueri, 83 dtk | 51 kueri, 2,3 dtk; 17 kueri, 2,9 dtk |
| Umur piutang Kanda | 5.257 kueri, 68,5 dtk | 88 kueri, 4,0 dtk |
| B: Meja Keuangan Kanda / Sukacita | 13,9 / 21,3 dtk; 121.911 / 91.734 dok | 2,6 / 3,5 dtk; 14.635 / 25.727 dok; semua PT 4,7 dtk |
| B: Capaian per sales Kanda | 42,3 dtk, cpu 5,7, 135.371 dok | tabel 0,9 dtk, cpu 0,1; sisa piutang menyusul 10,8 dtk |
| B: Profitabilitas Kanda setahun | awalnya proses mati; lalu 59,6 dtk, 6.223 KB | isi pertama 7,9 dtk (cpu 0,85), 134 KB; Sukacita 3,3 dtk |
| B: Laporan Mutasi Kanda | 19,5 dtk, 10.539 KB | 1,6 dtk, 9 KB; pemeriksaan buku menyusul 7–8 dtk |
| B: Simpan pesanan 1 / 5 / 15 barang, 2.000 pesanan menunggu | 3,6 / 7,1–8,5 / 14,6–16,1 dtk; 252 / 636 / 1.595 kueri | 2,2 / 2,2–4,0 / 3,8–5,3 dtk; 146 / 266 / 582 kueri; cpu 0,3–1,4 (beban 23, sesudah gabung G5-B putaran 5) |
| B: Saldo di layar Stok Kanda | 2.719 KB | 840 KB |
| B: Arus kas tanpa periode; kesehatan pengaturan | 9,7 dtk, cpu 1,26; 29,1 dtk, cpu 8,8 | 3,0 dtk, cpu 0,04; 6,0 dtk, cpu 1,9 (pertama kali) |
| **Angka yang dulu salah** | | |
| Buku bank BCA Kanda / belum cocok | 214,8 M / 20.000 | 271,65 M / 25.401 (sama dengan hitungan audit) |
| Hutang PO Kanda / Sukacita | 6,12 M / 7,74 M | 9,90 M / 11,37 M (sama persis dengan database) |
| Uang masuk bulan ini, Beranda Admin Kanda | 0 | Rp 4.748.480.684 |
| Stok tidak bergerak Kanda; saran pesan ulang; harga khusus; papan PO | 830; 526; 752; 2.000 | 7.191; 11.275; 22.271; 3.001 |

Angka yang dulu benar dibandingkan pada data yang sama dan **tidak berubah** (Menara, Meja, Beranda Admin, peringkat sales, saldo piutang; papan stok lewat sidik seluruh barang). Bagian B per baris: meja semua antrean, arus kas 7 jalur, mutasi 11 kombinasi saringan, profitabilitas 294.817 nilai di lima pengelompokan, capaian, dan umur piutang 4 tanggal untuk dua PT dan gabungannya.
Saldo pelanggan: 150 pasangan toko dan PT sama persis. Pintu status + catatan kejadian (tidak diubah): 8,9 ms per tulisan pada 0 kejadian, 15,1 ms pada 855 ribu.
## Bukti uji
- Putaran 1: uji server 338 lulus, 3 gagal (`test_GB_G1-I_harga_nol.py`, merah juga di cabang utama tanpa perubahan unit ini); uji layar 266 lulus. Sebelum gabungan terakhirnya 384 lulus (G5-B, G6-A, G7-T, insentif, unduhan, makloon).
- Putaran 2, sesudah semua perubahan: uji server **2.036 lulus, 0 gagal** (jalur pesanan, kredit, pengaturan, lot dan kota, makloon, BS, transaksi terhenti, dan uji unit ini), ditambah 487 lulus untuk pencarian, unduhan, cetakan, dan mutasi; pada pohon gabungan terakhir 188 lulus, 0 gagal (semua uji unit ini, pintu PDF, tulis-balik isian, dan pintu janji roll). Uji layar 35 lulus (stok dan data seketika). Batas kueri simpan pesanan merah di kode sebelumnya, hijau sesudahnya.
- Uji unduhan, cetakan, kotak cari layar, dan unduhan bersamaan: 13 dari 14 merah di kode sebelum perbaikan, semuanya hijau sesudahnya.
- Uji acak pembagian barang G5-B sesudah percepatan simpan pesanan: 7 benih (139 putaran aksi bersamaan), 0 temuan; tiga benih terakhir sesudah gabung G5-B putaran 5. Pada barang dan beban yang sama, G5-B putaran 5 tidak menambah kueri simpan pesanan (selisih 0–1).
- Penjaga: `verify_to_list_bound` 5 pelanggaran → 0, `verify_pintu_cari` dan `verify_samar_berkas` (baru) lulus, `verify_ui_standard` tanpa pelanggaran baru dari unit ini, `verify_qty_dual` 7 → 7.
- Peramban, admin, komputer dan HP: Meja, Capaian, Profitabilitas, dan mutasi terbuka tanpa galat dan tanpa geser samping, diambil sebelum gabungan terakhir.
## Keputusan yang diambil
- Saat menyala, jurnal otomatis untuk dokumen sejak pemeriksaan terakhir (mundur 7 hari) ditambah 50 dokumen gagal per jenis, bergiliran; tidak untuk pesanan lama tanpa surat jalan. Tombol Sinkron tetap penuh.
- Bentuk lama jalur baca dipertahankan; tanpa halaman tetap paling banyak 500 (harga 1.000) dan ditandai. Hitungan tab papan stok dan margin disimpan 60 detik.
- Tidak ada indeks unik baru, tidak ada migrasi data nyata. Kolom `products` di jawaban dasbor kini kosong; tiga uji lama disesuaikan supaya aturan izin dan tanda harga PT-nya diperiksa di katalog.
## Belum
- Syarat "layar awal ≤ 3 detik" **belum terbukti** untuk Beranda Admin, Sales, Manajer, dan Menara Keuangan, dan nyala ulang < 30 detik hanya tercapai di mesin longgar. Di peramban pada beban 20–28 angka utama muncul 20,3 / 4,6 / 13,4 dtk (admin/sales/manajer); kerja prosesornya 0,5–2,6 dtk.
- Bagian B yang belum ≤ 3 detik pada beban 20–33: isi pertama Profitabilitas Kanda setahun, kesehatan pengaturan yang pertama kali dibuka, dan simpan pesanan 15 barang. Cari teks di daftar pesanan 0,7–1,1 dtk pada beban 18, tetapi 6,9–12,5 dtk pada beban 31.
- Membatalkan pesanan yang rollnya langsung dibagikan ke banyak Pending bisa lama: 5 barang dengan sampai 50 Pending terisi 12–30 detik, sama sebelum dan sesudah G5-B putaran 5. Pembagiannya berjalan sebelum layar menjawab.
- Layar Stok tetap memuat paling banyak 2.000 baris saldo dan menandainya. Lembar pembersihan master tetap 20.000 baris dan harga lewat jalur lama 5.000 baris; keduanya ditandai.
