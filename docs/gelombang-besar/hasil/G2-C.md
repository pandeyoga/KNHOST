# G2-C — Satu sumber angka, keputusan sekali jadi, ganti sandi sendiri, pemeriksa data yang jujur

Status: putaran 1 **layak dan tergabung**; putaran 2 **selesai**, menunggu tinjauan. Cabang `kerja/G2-C`.

## Putaran 2: putusan yang tersimpan di dalam dokumen
1. **"Setujui pesanan" tidak lagi menimpa penolakan.** Semua putusan atas satu pesanan (setujui, ACC/tolak per permintaan, bukti, lanjut harga
   normal, bayar sample) memegang kunci yang sama: `kunci_pesanan`, lalu `claim_terbaca`. Yang kedua diberi tahu siapa yang sudah memutus apa.
   Pesanan yang sudah disetujui tetap dijawab berhasil (T-11).
2. **Klaim makloon** (ditemukan saat menyisir): dua persetujuan bersamaan memotong tagihan jasa **dua kali** (8 dari 8). Kini satu putusan, satu
   potongan. **Klaim kepemilikan desain** sama: tercatat ditolak tetapi desainnya sudah berpindah pemilik.
3. **24 tulisan lama dibuka satu per satu**: 14 diperbaiki, 8 ternyata sudah bersyarat lewat fungsi pembantu (penjaga kini mengenalinya), 2 aman.
   Izin warna, status lot, dan jadwal unggahan juga diperbaiki. Garis dasar penjaga kini **0**; 6 yang memang aman beralasan di tempatnya
   (`# putus-ok:`). Penjaga juga melihat daftar persetujuan yang ditulis utuh: di kode lama ia menemukan 31 tulisan. Uji dirinya 29.
4. **Kecil**: sample yang sudah batal tidak bisa dibatalkan lagi; status kontrak, status lot, dan jadwal unggahan ditolak bila layarnya sudah
   ketinggalan (`dari`); setor pajak dan bayar sample tercatat sekali; denda lama tanpa kolom terbayar bisa dibayar; tarif insentif dan induk
   produk berstatus lama yang asing bisa disimpan.
5. **Bukti**: di MongoDB asli, setujui vs tolak sebelum 8 dari 8 sama-sama berhasil, sesudah **0 dari 96**; 10 pintu lain sebelum 35 dari 80,
   sesudah **0 dari 240**; 11 pintu putaran 1: 69 dari 88 menjadi 0 dari 132. @UJI@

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

## Bukti uji putaran 1
* **Masa terkunci** di MongoDB asli: tarif dinaikkan sesudah masa dilaporkan, rekap PPh sama persis.
* **Ganti sandi** di peramban 1366 dan 390 px dan di MongoDB asli (dua permintaan bersamaan: satu berhasil).
* **Uji backend** terarah 471 lulus dan **uji layar** 23 berkas lulus. Suite penuh dan gerbang tidak dijalankan (bagian integrator).
* **Pemeriksa data** di salinan data uji: 23 merah menjadi 13 merah.

## Dampak ke fitur lain
* `GET /gl/consolidation` tetap berbentuk sama, bertambah `gross`, `elimination`, `consolidated`. `POST/GET /auth/password` baru.
* Jadwal bayar yang dibuat otomatis kini menunjuk pesanannya; jadwal lama menyusul saat disinkron, tidak dimigrasi.

## Keputusan saya
* Sandi: paling pendek yang boleh diatur 8 (tidak bisa lebih longgar dari hari ini), paling panjang 72, tidak boleh diawali/diakhiri spasi.
* Aturan pencocokan bank boleh berpindah bolak-balik, jadi layar ikut mengirim status yang tampil (`dari`); sudah diubah orang = ditolak.
* Uji lama PK40-U14 mengharap rekap masa yang sudah dilaporkan berubah; kini memeriksa angkanya tetap, membuka masa, lalu angka semula.

## Belum
* SKM-19 (daftar saja, tanpa indeks unik): 40 jenis nomor, rinciannya di riwayat berkas ini (`6bc215fb`).
* Pemeriksa data masih merah 13 di salinan data uji audit; sebabnya tidak saya telusuri satu per satu. Penjaga yang merahnya bukan dari sini:
  `verify_approval_queues`, `verify_line_scope`, `verify_ui_standard`, `verify_ref_unlink`, `verify_numeric_bounds`, `verify_no_secrets`.

## Untuk integrator
* `memory/INVARIANTS.md`: INV-PUTUS-01, INV-TURUN-01, INV-BATAS-01.
* Penulis `pending_approvals` baru wajib memegang pesanannya dan menyebut kuncinya: `_persist_pending(id, daftar, kunci)`,
  `_recompute_so_totals(..., kunci)`. Rawan bentrok: `so_approvals.py`, `sales_orders_extra.py`, `makloon_claim_service.py`, `rnd_sample_service.py`.
