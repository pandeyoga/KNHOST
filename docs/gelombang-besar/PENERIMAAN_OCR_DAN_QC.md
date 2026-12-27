# Penerimaan dengan foto, QC, dan QC yang diminta sales

> **Ditampung, 27 Des 2026.** Peta dan usul; belum ada kode yang diubah. Dijalankan di salinan data contoh dengan akun
> petugas gudang, Admin Gudang, QC, MD Quality, sales, dan Admin Sales. Pembacaan fotonya memakai jawaban tiruan
> (mode uji yang sudah ada), jadi yang terbukti di sini alurnya, bukan ketepatan bacanya.

## 1. Penerimaan dengan foto surat jalan

Urutan: petugas foto → aplikasi membaca → Admin Gudang memeriksa bacaan → petugas menghitung fisik → Admin Gudang
mencocokkan dan menutup → stok masuk karantina.

| Yang sudah benar | Bukti |
|---|---|
| Bacaan hanya usulan, setiap baris menunggu dicek orang | dua baris terbaca `verified: False` |
| Nama yang meragukan tidak ditebak | "SUMMER COTTON HALUS" punya dua calon barang → dibiarkan kosong untuk dipilih |
| Petugas hitung tidak melihat angka surat jalan | rincian untuk petugas tidak memuat jumlah tercetak |
| Kurang kirim tertangkap | surat jalan 3 roll, dihitung 2 → dua selisih, wajib diputuskan sebelum ditutup |
| Gagal baca tidak menghentikan kerja | bisa dibaca ulang atau diisi manual |

| Celah | Bukti |
|---|---|
| O1. Baca foto mati bawaannya | `receiving.ocr_enabled` = mati; butuh kunci OpenAI. 10 kedatangan contoh semuanya diketik manual |
| O2. Empat serah terima tanpa kabar dan tanpa tugas | GRN-00011: sesudah difoto, saat siap dihitung, dan sesudah dihitung tidak ada kabar; tidak muncul di Kotak Kerja atau Meja Gudang |
| O3. Petugas tidak bisa mulai menghitung sebelum Admin Gudang memeriksa | `start-count` oleh petugas → 403 |
| O4. Pengirim dan PO dipilih manual sebelum foto dibaca | HP "Kedatangan baru": tombol simpan mati sampai keduanya dipilih, padahal keduanya tertulis di foto |
| O5. Dua cara menerima hidup bersama | `receiving.mode` bawaan "cara lama" (per PO), layar kedatangan tetap bisa dipakai |
| O6. Ketepatan baca foto asli belum diukur | target yang tertulis: nomor 98%, jumlah dan satuan 95%, dari ≥100 foto; belum pernah dijalankan |

Usul: satu cara menerima (per kedatangan); foto dulu, pengirim dan PO diusulkan dari bacaan; petugas langsung boleh
menghitung sambil Admin Gudang memeriksa teksnya; tiap serah terima menjadi tugas di Kotak Kerja dengan kabar; foto
asli dikumpulkan lewat layar "Uji ketepatan baca" sebelum dinyalakan untuk semua PT.

## 2. QC dan inspeksi barang datang

Barang datang masuk karantina. Ada dua pemeriksaan oleh orang yang berbeda: **warna dan handfeel** (MD Quality) dan
**cacat 4 poin** (QC). Keputusan akhir oleh Admin Gudang atau Manajer.

| Celah | Bukti |
|---|---|
| Q1. Cacat 4 poin tidak wajib | INS-00073: 3 roll, satu roll dicek warnanya, diputus "terima" → ketiganya langsung bisa dijual tanpa cek cacat dan tanpa peringatan |
| Q2. Pemeriksaan 4 poin harus dibuatkan orang | SPK kedatangan lahir sendiri untuk MD Quality; SPK 4 poin dari tombol. Data contoh: 34 SPK kedatangan dan makloon diputus, 1 SPK 4 poin |
| Q3. SPK baru lahir tanpa petugas dan tanpa kabar | INS-00073/74: QC dan MD Quality tidak dikabari; Kotak Kerja keduanya 0 |

Usul: satu kedatangan menampilkan dua pemeriksaan yang lahir bersama; "terima" memberi peringatan bila cacat 4 poin
belum ada; jumlah roll yang wajib dicek menjadi pengaturan (`qc.sampling_*`, `qc.md_sampling_*` sudah ada), usul awal
20% dan paling sedikit 2 roll; SPK baru masuk Kotak Kerja semua petugas QC.

## 3. QC yang diminta sales

Sales memilih "Tanpa QC", "QC seluruh roll", atau "QC sampling" saat checkout. Kirim ditahan sampai QC lulus; tahanannya
terbukti bekerja. Data contoh: 129 pesanan, belum satu pun memintanya. Diuji dengan KSC/SO-00109 dan SO-00110.

| Celah | Bukti |
|---|---|
| **S1. Roll cacat bisa lolos pada QC sampling** | RL-14025 ditolak dua kali. SPK ketiga mengacak contoh lagi, mengambil dua roll lain, lulus → status "Lulus QC", RL-14025 tetap di pesanan |
| S2. QC disuruh membuat SPK tetapi tidak berizin | kabar "Buat SPK QC pesanan" ke QC dan petugas gudang; QC membuatnya → 403 |
| S3. Ditolak, tidak ada yang tahu | 0 kabar ke sales, Admin Sales, Admin Gudang, petugas. Daftar pesanan sales tetap "Siap diambil"; lencana "Ditolak QC" hanya di rincian, tanpa alasan |
| S4. Roll yang ditolak tidak keluar dari pesanan | tetap dipesan; tombol Ganti roll → 409 karena rollnya tidak ditahan |
| S5. Gudang tidak tahu pesanan ini minta QC | daftar ambil dan cek muat tidak menyebutnya; barang diambil dan dikemas penuh, baru ditolak saat kirim |
| S6. Tidak bisa ditambah atau dibatalkan sesudah pesanan jadi | permintaan hanya ada di checkout |

Usul alur: pesanan disahkan → SPK lahir sendiri dan masuk antrean QC → gudang mengambil barang → **QC sebelum dikemas**,
keputusan **per roll** → roll lulus dikemas; roll ditolak ditahan, keluar dari pesanan, dan diganti (jalurnya sudah ada
untuk roll yang ditolak MD Quality, `roll_ditolak_pesanan`), penggantinya ikut diperiksa → sales dikabari hasil dan
alasannya. Sampling yang gagal naik menjadi periksa seluruh roll. Sales boleh menambah atau membatalkan permintaan
sampai barang mulai dikemas.

## Yang perlu diputuskan pemilik

1. Roll ditolak QC pesanan: langsung diganti gudang atau menunggu sales? Usul: lot sama langsung diganti, lot beda
   menunggu sales karena warnanya bisa berbeda.
2. Siapa memutuskan hasil QC pesanan? Usul: petugas QC per roll; Admin Gudang hanya untuk pengecualian.
3. Cacat 4 poin untuk barang datang: wajib sebagian atau tetap pilihan?

## Pola yang sama dengan catatan sebelumnya

Serah terima antar orang tidak menjadi tugas dan tidak dikabarkan (juga ditemukan di `TUGAS_DAN_AKTIVITAS_GUDANG.md`);
dan aturan yang sama ditulis dua kali: roll yang ditolak MD Quality diurus lengkap, roll yang ditolak QC pesanan tidak.

## Urutan kerja bila disetujui

1. S1 dan S4 (barang cacat bisa terkirim) · 2. S2, S3, S5 (SPK otomatis, kabar, tanda di gudang) · 3. Q1–Q3 ·
4. O2–O5 · 5. O6, lalu nyalakan baca foto per PT · 6. S6.
