# G6-A — Pesanan khusus: form pendek, warna bebas, perkiraan selesai

Status: putaran 4 (perbaikan sesudah tinjauan ulang kedua), menunggu tinjauan.

## Yang berubah untuk pengguna
- **Satu form** di komputer dan HP: Barang · Warna & motif · Kebutuhan, satu kolom gulir. Isian mengikuti yang diminta (labdip: satu warna;
  motif: pilihan motif). Jenis kain, gramasi, dan lebar diisi per barang. Judul dan sumber barang disusun sendiri dari isian.
- **Warna bebas:** pemilih warna, satu kotak untuk nama atau kode Pantone, Pustaka, atau foto. Draf tersimpan otomatis di perangkat (tanpa foto).
- **Perkiraan selesai:** tiap tahap punya target dan perkiraan. Pesanan mengikuti jalur paling lambat dan dihitung ulang saat dokumennya
  berubah serta tiap pagi. Mundur → sales pemegang tokonya (dan pembuat pesanannya) menerima tanggal baru dan sebab umumnya, sekali per kejadian.
- **Divisi mengisi perkiraannya** lewat satu baris di permintaan desain, sample, dan PO (komputer & HP). Memundurkan tanggal wajib memilih
  sebab dari daftar; itulah yang dibaca sales. Catatan bebasnya hanya terbaca pemegang izin menilai, memutus, atau mengelola sample.
- **Sample** disaring satu tempat untuk semua jawaban, baca dan tulis: catatan divisi, harga pemenang dan biaya, serta nama pemasok masing-
  masing mengikuti izin pembacanya, di mana pun sample itu tampil. Riwayatnya tetap menampilkan tanggal dan sebab umum.
- **Pemasok yang namanya disembunyikan** tampil sebagai "Pemasok A", "Pemasok B" di satu sample dan "Pemasok 1", "Pemasok 2" di satu warna:
  tiap ronde di bawah pemasoknya, "Cetak untuk Pemasok B" mencetak surat pemasok itu. Kartu warna pelanggan mengikuti hak pencetaknya.
- **Layar lacak** = rincian pesanan: kapan selesai, sedang di siapa, lalu isi, foto, dan tahap tiap barang, tanpa pemasok dan harga beli.
- **Daftar** memakai komponen baku yang sama di komputer & HP: kartu Terlambat, saringan, halaman, unduhan Excel dengan perkiraan. Pesanan
  lama dihitung saat daftar dibuka; yang belum sempat ditulis "Belum dihitung". Pesanan penjualannya memakai tanggal perkiraan sebagai tanggal kirim.
- **Labdip ke pemasok** wajib punya acuan warna (Pustaka, Pantone, kode warna, atau foto), tidak lagi wajib Pantone.
  Bila acuannya hanya foto, fotonya ikut di surat. Kode Pantone tanpa akhiran ditawari akhirannya (TCX, TPG, C, U, …).
- **Arahan untuk pembuat** tampil di desain, R&D, sample, dan PO, dan tercetak di surat pemasok. Catatan internal diisi lewat "Tambah catatan
  internal" dan tidak pernah tercetak; catatan pesanan lama dianggap internal.
- **Kain dasar:** jenis, gramasi, dan lebar diambil dari data induknya sampai ke spesifikasi dan surat. Yang kosong di induk bisa diisi di form.
- **Ubah motif** membawa foto dan kain dasar pesanan asal; kategori desain yang tidak dipilih dibiarkan kosong untuk diisi tim desain.
- **PO dari Permintaan Pembelian**, PO gabungan, dan RFQ tercatat di pesanan khususnya; PO gabungan beberapa pesanan tercatat di semuanya.
- **PO dikurangi, ditutup kurang, atau batal:** pesanan dan permintaannya mencatat jumlah yang berlaku; sisanya bisa dibeli lagi dari halaman
  permintaan atau tombol "Beli sisa …". Berlaku juga untuk PO dari RFQ dan PO yang diubah selagi pembelian lain dari permintaan itu terhenti.

## Bukti
- Putaran 1: uji server 328, layar 390 lulus; `tests/test_uat24_f3.py` 1 dari 15 gagal (klaim desain, bukan dari unit ini).
- Putaran 2: 46 dari 61 uji baru gagal di kode lama; sesudahnya uji server 854, layar 43 lulus. Merah tanpa putaran 2 juga:
  `test_G6C2_nama_field_biaya_dikenal_saringan`, 7 dari 25 uji HTTP `test_l03_ln033_*` + `test_fe01_od_cancel_item`.
- Putaran 3: sapuan semua rute baca oleh tiga pembaca dan dua uji sisa beli gagal di kode lama; sesudahnya uji server 303, layar 71 lulus.
- Putaran 4: 20 dari 44 uji server dan 3 dari 8 uji layar gagal di kode lama; sesudahnya uji server 675 lulus, juga di
  pohon gabungan dengan G1-H (75) dan dengan cabang bersama `35a5019a` (60). Sapuan baca dan tulis bersih juga di MongoDB asli.
- Foto dilihat: form (1366, 1920, 390), daftar, rincian sales (1366, 390), panel "Beli sisa 40 yard", pilihan sebab, surat labdip berfoto,
  sample dua pemasok sebagai sales (1366, 390): ronde tidak dobel, tiap tombol cetak mengirim pemasoknya sendiri.
- Belum dijalankan: `tests_mem` penuh, jest penuh, gate (bagian integrator).

## Dampak ke fitur lain
- Target sample dan tenggat desain dari pesanan khusus = lama tahapnya, bukan lagi tanggal yang dibutuhkan pelanggan.
- Kolom unduhan "Perkiraan kirim" berganti nama "Tanggal dibutuhkan", ditambah "Perkiraan selesai" dan "Terlambat".
- Data baru: `perkiraan`, `rencana_tahap`, `arahan` di pesanan khusus; `perkiraan_selesai`, `perkiraan_sebab`, `perkiraan_alasan` di desain,
  sample, PO; `special_order_ids` di PO; `pr_line_no` di baris RFQ. Data lama tidak diubah.
- Permintaan Pembelian yang PO-nya berkurang kembali "disetujui" dengan sisa jumlahnya; Meja Kerja dan saran titik pesan memakai sisa itu.
- 8 pengaturan baru `sales.special_order_lama_*` dan tugas harian "Perkiraan Selesai Pesanan Khusus" 07.10.
- Rute baru yang mengirim sample tidak perlu memanggil apa-apa: `services/penyaji_sample.py` dipanggil `redaksi_respons`.
- Uji lama diubah karena aturannya berganti: `masukan16NovOD` (M10–M13), `pesananKhususSebagian`, `uat24F3` (layar & server);
  `test_GB_G1A_isi_pesanan_khusus` (judul "Catatan pesanan" menjadi "Catatan internal", ada baris arahan).

## Keputusan yang diambil
1. Perkiraan PO terpisah dari tanggal resminya (tetap lewat amandemen); sebabnya masuk riwayat dokumen yang ada, bukan catatan baru.
2. Lama bawaan (hari): desain 7, sample 7, labdip 7, ACC & harga 3, bahan 21, makloon 14, QC 2, kirim 2.
3. Gudang (hanya menyetor hasil sample) tidak membaca catatan divisi; catatan hasil ronde dan alasan batal tetap terbaca semua pembaca.

## Belum / temuan di luar unit
- Nama pemasok sebagai rekanan dokumen (surat perintah kerja sample, kontrak di jejak dokumen) ditutup G2-D begitu kedua unit tergabung.
- Titik warna bersama (G5-B): pasang di `WarnaDiminta.jsx`, `components/OrderBrief.jsx` (`WantedColors`), dan `ColorChip` di `PantoneFinder.jsx`.
- Daftar pesanan khusus tetap terbuka untuk semua sales di PT itu (`pemilik_dokumen.py:80`, menunggu keputusan pemilik).
