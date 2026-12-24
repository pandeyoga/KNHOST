# G2-C — Satu sumber angka, keputusan sekali jadi, ganti sandi sendiri, pemeriksa data yang jujur

Status: **selesai**, menunggu tinjauan. Dasar `057939d5`, cabang `kerja/G2-C`.

## Yang berubah bagi pengguna
1. **Setujui, tolak, batal, kirim yang ditekan dua orang bersamaan hanya berhasil sekali** (SKM-15); yang kalah diberi tahu "sudah diubah
   orang lain". Berlaku di harga, biaya masuk, RFQ, tagihan pemasok, pesanan khusus, bayar sample, PR, lembur, kontrak, desain, R&D, retur,
   denda, aturan bank, PPN antar-PT, dan lain-lain, lewat `pintu_status.tulis/ambil(hanya_dari=…)`; penjaga baru `verify_keputusan_sekali.py`.
2. **Pajak** (SSOT-13): PPh manual = jumlah yang tercatat, tidak berubah saat tarif diganti. Masa yang sudah ditandai dilaporkan memakai
   rekap PPh yang dibekukan saat itu; bila hitungan sekarang berbeda (gaji menyusul), layar menyebut selisihnya, angkanya tetap.
   SSOT-12 dan SSOT-19 menunggu keputusan pajak pemilik: angkanya **tidak diubah**, layar menulis dari mana angkanya.
3. **Ganti kata sandi sendiri** (D9): Profil Saya di komputer, tab Lainnya dan Absen dan profil di HP. Sandi lama wajib (salah berturut-turut
   dikunci dengan aturan halaman masuk), perangkat lain keluar, perangkat ini tetap masuk, kejadiannya tercatat tanpa isi sandinya.
   Panjang paling sedikit = pengaturan `keamanan.panjang_sandi_min` (8), dipakai juga saat Admin membuat akun, menyunting, dan menyetel ulang.
4. **Barang kembali dari pemasok** (SSOT-15): grade berubah hanya lewat pintu grade (riwayat, varian, dan nilai barang ikut benar).
5. **Pesanan batal, kedaluwarsa, atau ditutup sisanya** ikut menutup SPK QC dan sesi cek muatnya (SKM-16).
6. **Satu sumber**: konsolidasi kedua membawa angka laporan resmi (SSOT-17), jumlah karyawan digaji dihitung per orang (SSOT-18), grade di HP
   gudang dari master (SSOT-16; nama PT sudah beres oleh G3-A), faktor yard dan daftar pilihan di satu tempat (SSOT-20).
7. **Kotak cari** menerima tanda kurung, bintang, garis miring (SEK-12); **status data master** hanya nilai yang dikenal, data lama tetap
   terbaca (SEK-11). Angka "Pesanan aktif" di beranda tidak lagi menghitung sample, jadi sama dengan daftarnya.
8. **Pemeriksa data** (SKM-17/18): tuduhan usang dibuang, 84.447 mutasi dihitung semua (dulu sebagian), merah bila batas bacanya tercapai,
   kode dibaca dari pohonnya sendiri (bukan `/app`). Pemeriksaan baru: kerja gudang milik pesanan mati.

## Bukti uji
* **Dua permintaan bersamaan di MongoDB asli**, 11 pintu: sebelum 69 dari 88 putaran berhasil dua kali; sesudah **0 dari 132**.
  Dua penawaran RFQ bersamaan: 12 dari 12 pasang tersimpan lengkap.
* **Masa terkunci** di MongoDB asli: semua tarif dinaikkan sesudah masa dilaporkan, rekap PPh sama persis; mencatat PPh di masa itu ditolak.
* **Ganti sandi** di peramban 1366 dan 390 px (isian salah, berhasil, perangkat lain keluar, perangkat ini tetap masuk) dan di MongoDB asli
  (dua permintaan bersamaan: satu berhasil). Layar pajak, setoran, dan barang kembali dilihat di dua ukuran; geser samping 0.
* **Uji backend** terarah 471 lulus dan **uji layar** 23 berkas lulus. Suite penuh dan gerbang tidak dijalankan (bagian integrator).
* **Pemeriksa data** di salinan data uji: sebelum 254 lulus/23 merah, sesudah 266 lulus/13 merah.

## Dampak ke fitur lain
* `GET /gl/consolidation` tetap berbentuk sama, bertambah `gross`, `elimination`, `consolidated`. `POST/GET /auth/password` baru.
* Jadwal bayar yang dibuat otomatis kini menunjuk pesanannya; jadwal lama menyusul saat disinkron, tidak dimigrasi.
* Kategori di formulir produk hanya dari Master Kategori (daftar cadangan 7 nama dibuang). Tiga notifikasi berjenis "berhasil" jadi "info".

## Keputusan saya
* Sandi: paling pendek yang boleh diatur 8 (tidak bisa lebih longgar dari hari ini), paling panjang 72, tidak boleh diawali/diakhiri spasi.
* Aturan pencocokan bank boleh berpindah bolak-balik, jadi layar ikut mengirim status yang tampil (`dari`); sudah diubah orang = ditolak.
* Uji lama PK40-U14 mengharap rekap masa yang sudah dilaporkan berubah; kini memeriksa angkanya tetap, membuka masa, lalu angka semula.
* Masa yang ditandai dilaporkan sebelum perubahan ini tidak punya rekap beku; tetap dihitung dari rekamannya yang sudah terkunci.

## Sudah beres sebelumnya / bukan bagian ini
SKM-12 (nama gudang di Meja Admin Gudang). SEK-15 dikerjakan G2-D (butir D16); `verify_auth_coverage` masih merah 7 di cabang ini.

## Belum
* 34 tulisan lama di 22 berkas jadi garis dasar penjaga. Yang saya buka sudah bersyarat lewat pembantu lain atau langkah susulan; tidak semuanya
  saya buka. Yang memang belum bersyarat: permintaan kunci warna, ubah status lot, jadwal ulang unggahan pemasaran.
* SKM-19 (daftar saja, tanpa indeks unik), 40 jenis nomor: surat jalan, amandemen, masukan pelanggan, permintaan internal, invoice, kontrak
  pemasok, kiriman makloon, faktur masukan, laporan/rencana/selisih bayar, denda, kasus keuangan, aset, kas dinas dan pertanggungjawabannya,
  biaya kampanye, pengajuan kredit, titipan, setoran, transfer gudang, inspeksi, opname, lot, perbaikan, pengiriman, kendaraan, hitung RFID,
  putaway (2), cetak label, hapus BS, permintaan desain, sample dan spek R&D, cuti, lembur, proses gaji, slip, setoran wajib.
* Pemeriksa data masih merah 13 di salinan data uji audit; sebabnya tidak saya telusuri satu per satu. Penjaga yang merahnya bukan dari sini:
  `verify_auth_coverage` (G2-D), `verify_ui_standard`, `verify_ref_unlink`, `verify_numeric_bounds`, `verify_no_secrets`.
* Berubah sesudah bangun terakhir, jadi belum dilihat di peramban: kalimat "dihitung lagi" di masa beku, lebar pilihan grade, status aturan bank.

## Untuk integrator
* `memory/INVARIANTS.md`: INV-PUTUS-01, INV-TURUN-01, INV-BATAS-01. `scripts/gate.sh` sudah memanggil penjaga INV-PUTUS-01.
* Rawan bentrok: `pintu_status.py`, `purchase_requisition_service.py` (G2-D), `verify_data_integrity.py`, `EmployeeSelfService.jsx`, `MobileAccountMenu.jsx`.
