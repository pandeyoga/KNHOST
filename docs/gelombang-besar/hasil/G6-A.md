# G6-A — Pesanan khusus: form pendek, warna bebas, perkiraan selesai

Status: menunggu tinjauan.

## Yang berubah untuk pengguna
- **Satu form** di komputer dan HP: Barang · Warna & motif · Kebutuhan, satu kolom gulir. Isian mengikuti yang diminta (labdip: satu warna;
  motif: pilihan motif). Jenis kain, gramasi, dan lebar diisi per barang. Judul dan sumber barang disusun sendiri dari isian.
- **Warna bebas:** pemilih warna, satu kotak untuk nama atau kode Pantone, Pustaka, atau foto; foto menempel ke barangnya.
- **Draf tersimpan otomatis** di perangkat dan dilanjutkan saat form dibuka lagi. Foto belum ikut tersimpan.
- **Perkiraan selesai:** tiap tahap punya target dan perkiraan. Pesanan mengikuti jalur paling lambat dan dihitung ulang saat dokumennya
  berubah serta tiap pagi. Mundur → sales pembuatnya diberi tahu tanggal baru dan sebabnya, sekali per kejadian.
- **Divisi mengisi perkiraannya** lewat satu baris di permintaan desain, sample, dan PO (komputer & HP). Memundurkan tanggal wajib beralasan.
- **Layar lacak** = rincian pesanan: kapan selesai, dibutuhkan kapan, sedang di siapa, lalu isi, foto, dan tahap tiap barang. Terlambat = merah.
  Panel yang belum gilirannya tidak tampil. Nama pemasok dan harga beli tidak ada di sini.
- **Daftar** memakai komponen baku yang sama di komputer & HP: kartu Terlambat, saringan, halaman, unduhan Excel dengan perkiraan.
- **Pesanan Penjualan** dari pesanan khusus memakai tanggal perkiraan sebagai tanggal kirim.
- **Labdip ke pemasok** wajib punya acuan warna (Pustaka, Pantone, kode warna, atau foto), tidak lagi wajib Pantone.
- **Ubah motif** membawa foto dan kain dasar pesanan asal.
- **PO dari Permintaan Pembelian**, PO gabungan, dan RFQ tercatat di pesanan khususnya; PO gabungan beberapa pesanan tercatat di semuanya.

## Bukti
- Merah dulu di kode asal (8 dari 10): PO dari tiga pintu tidak tercatat; labdip menagih Pantone; foto ubah motif tidak ikut.
- `tests_mem/test_GB_G6-A_*.py`: 15 lulus. Uji server terkait: 201 (G1-H, G1-A, unduhan, cetakan) dan 112 (R&D, QC, PO, pengaturan) lulus.
- Uji layar: 97 dari 13 berkas yang menyentuh pesanan khusus lulus (11 baru); uji
  layar lain pemakai komponen yang diubah: 293 dari 23 berkas lulus.
- `tests/test_uat24_f3.py` terhadap server uji: 14 lulus, 1 gagal (`test_p1_klaim_diajukan_sales_diputus_manajer`: server menjawab 403, uji
  menunggu 400; kode klaim desain tidak disentuh unit ini).
- Server nyata (salinan data audit): dua barang + foto → disetujui → perkiraan 4 Feb 2027; desain dimundurkan ke 13 Jan → 17 Feb 2027, ditandai
  terlambat, sales mendapat pemberitahuan beserta alasannya. Mundur tanpa alasan ditolak; sales tidak bisa mengisi perkiraan divisi.
- Foto dilihat di 1366, 1920, dan 390 (daftar, form, rincian), serta baris perkiraan di desain dan sample (komputer & HP) dan PO (komputer).
  Belum difoto: baris perkiraan PO di HP. Sesudah foto terakhir ada tiga perubahan kecil: "Dokumen tiap tahap" terlipat sejak awal dan jumlah
  barang aktif/batal (keduanya diuji), serta jarak atas daftar tahap (tidak diuji).
- Penjaga: ui_baku, detail_modal, pemilih_alamat, config_text, config_fallback, status_history, notification_audience lolos. `verify_list_export`
  (2) dan `verify_ui_standard` merah pada berkas yang sudah ada sebelumnya; tidak ada pelanggaran baru dari unit ini.
- Belum dijalankan: `tests_mem` penuh, jest penuh, gate (bagian integrator).

## Dampak ke fitur lain
- Target sample dan tenggat desain dari pesanan khusus = lama tahapnya, bukan lagi tanggal yang dibutuhkan pelanggan.
- Kolom unduhan "Perkiraan kirim" berganti nama "Tanggal dibutuhkan" (isinya memang itu), ditambah "Perkiraan selesai" dan "Terlambat".
- Data baru: `perkiraan`, `rencana_tahap` di pesanan khusus; `perkiraan_selesai`, `perkiraan_alasan` di desain, sample, PO; `special_order_ids` di PO.
  Data lama tidak diubah; pesanan lama mendapat perkiraan pada hitungan pagi pertama.
- 8 pengaturan baru `sales.special_order_lama_*` (Penjualan) dan tugas harian "Perkiraan Selesai Pesanan Khusus" pukul 07.10.
- Perlu masuk peta modul: `services/special_order_perkiraan.py`, `routers/perkiraan_selesai.py`, `components/PerkiraanSelesai.jsx`,
  `sales/{DaftarPesananKhusus,LacakPesanan,WarnaDiminta}.jsx`, `hooks/useDrafOtomatis.js`.
- Uji lama diubah karena layarnya berganti: `masukan16NovOD` (M10–M13), `pesananKhususSebagian`, `uat24F3` (layar & server).

## Keputusan yang diambil
1. Perkiraan PO terpisah dari tanggal resmi PO; tanggal resmi tetap berubah lewat amandemen.
2. Perkiraan dan sebabnya masuk riwayat dokumen yang sudah ada; tidak ada catatan kejadian baru (wilayah G2-B).
3. Lama bawaan (hari): desain 7, sample 7, labdip 7, ACC & harga 3, bahan 21, makloon 14, QC 2, kirim 2.

## Belum / temuan di luar unit
- Titik warna bersama (G5-B): pasang di `WarnaDiminta.jsx`, `components/OrderBrief.jsx` (`WantedColors`), dan `ColorChip` di `PantoneFinder.jsx`.
- Panel harga, pemenuhan, dan keputusan pelanggan di rincian masih memakai gaya lama; hanya teksnya dipendekkan.
- Daftar pesanan khusus tetap terbuka untuk semua sales di PT itu (`pemilik_dokumen.py:80`, menunggu keputusan pemilik).
