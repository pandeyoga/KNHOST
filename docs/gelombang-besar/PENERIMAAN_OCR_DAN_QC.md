# Penerimaan dengan foto, QC, dan QC yang diminta sales

> **Ditampung, 27 Des 2026.** Bagian 1 dan 2 peta dan usul; belum ada kodenya. Bagian 3 (QC yang diminta sales) sudah
> diperbaiki di cabang kerja, belum masuk `main` (`hasil/GQ-1.md`). Dijalankan di salinan data contoh dengan akun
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

### Jenis foto: apa yang diterima

Dicoba dengan berkas sungguhan sampai tahap pembacaan (mesin bacanya sendiri tidak dipanggil karena tidak ada kunci di sini).

| Diterima | Ditolak | Lolos tetapi berisiko |
|---|---|---|
| JPG (yang miring ditegakkan sendiri), PNG, WebP, GIF | HEIC (bawaan kamera iPhone) | Struk panjang (800 × 6000) diperkecil sampai tidak terbaca, tanpa peringatan |
| Foto dari WhatsApp, foto kecil (diperbesar), foto 48 MP (diperkecil) | TIFF dan BMP (hasil mesin pindai) | Halaman yang sama difoto dua kali: rollnya terhitung dobel |
| Hitam putih, pindaian CMYK, PDF teks, PDF pindaian | PDF lebih dari 5 halaman | |

### Rincian per roll: apa yang sudah sanggup dan yang belum

Yang dicari: berapa roll, dan berapa yard masing-masing rollnya.

| Keadaan surat jalan | Sekarang |
|---|---|
| Rapi, satu barang satu lot | terbaca per roll |
| Nama di daftar roll beda dengan nama di surat jalan | dicocokkan |
| Satu baris berisi dua lot; tulisan "LOT A1" dan "A1" | terpisah dan dianggap sama dengan benar |
| Jumlah roll kurang dari yang tertulis | ketahuan |
| Hanya ada jumlah total, tanpa rincian roll | tidak dibagi rata; dibiarkan kosong untuk diisi |
| Satu angka tidak terbaca | ditandai, tetapi tidak dibantu, padahal angkanya bisa dihitung dari total |
| Barang ditimbang kg | semua roll ditandai ragu dan jumlahnya 0 |
| Surat jalan meter, PO yard (138,53 m = 151,5 yard) | dianggap selisih |
| Kelompok roll yang tidak cocok dengan barang mana pun | hilang dari layar, petugas hanya disuruh isi manual |
| Baca ulang satu halaman; memperbaiki sesudah ditutup; riwayat perbaikan | belum ada |

### Usul: OCR yang membantu berpikir

Mesin membaca, **aturan aplikasi yang menghitung dan menjelaskan**, orang yang memutuskan. Angka tidak pernah diubah diam-diam.

| Bantuan | Contoh kalimat di layar |
|---|---|
| B1. Mengisi yang hilang dari total | "Roll 7 tidak terbaca. Bila totalnya 151,50, roll ini 49,75 yard." → **Pakai 49,75** · Isi sendiri |
| B2. Menyamakan satuan | "Surat jalan memakai meter. 138,53 m = 151,50 yard, sama dengan PO." → **Pakai yard** |
| B3. Mengenali halaman dobel | "Halaman 2 dan 3 isinya sama. Rollnya dihitung sekali." → **Buang halaman 3** · Memang beda |
| B4. Mencarikan pasangan barang | "6 roll SUMMER COTTON HALUS belum ada pasangannya." → pilih dari barang di PO, lalu diingat untuk pemasok ini |
| B5. Menjelaskan selisih | "Surat jalan 24 roll, hitungan 23. Yang belum ditemukan: roll 11, 50,20 yard, lot A2." |
| B6. Menandai yang janggal | "Roll 4 tertulis 500 yard, roll lain sekitar 50. Mungkin 50,0." |
| B7. Belajar per pemasok | format nomor, singkatan warna, urutan kolom, satuan |

Revisi: setiap baris menyimpan **terbaca → diperbaiki → dihitung**, siapa dan kapan; foto ulang satu halaman saja; sesudah
ditutup, perbaikan lewat "Revisi penerimaan" beralasan yang mengoreksi stok dan mengabari pembelian, dan hanya selama
rollnya belum terjual.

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

### Usul layar QC barang datang

- **Satu kedatangan, satu layar.** Kepala layar menyebut kedatangannya; di bawahnya dua kartu berdampingan: "Warna dan handfeel"
  (MD Quality) dan "Cacat 4 poin" (QC), masing-masing dengan petugas, kemajuan "3 dari 5 roll", dan hasilnya.
- **Daftar roll satu tabel**, dua kolom hasil (warna, cacat), dan kolom putusan. Roll yang wajib dicek diberi tanda dan naik ke atas.
- **Tombol putusan mati selama yang wajib belum lengkap**, dengan kalimat sebabnya: "2 roll contoh belum dicek cacatnya".
- **HP petugas:** pindai roll → isi cacat dengan ketukan besar → "Simpan, lanjut roll berikutnya", sama persis dengan layar QC
  permintaan sales yang sudah jadi, supaya petugas hanya belajar satu layar.
- **Putusan per roll**, bukan satu SPK sekaligus: yang bagus dilepas hari itu, yang bermasalah tinggal.

Usul: satu kedatangan menampilkan dua pemeriksaan yang lahir bersama; "terima" memberi peringatan bila cacat 4 poin
belum ada; jumlah roll yang wajib dicek menjadi pengaturan (`qc.sampling_*`, `qc.md_sampling_*` sudah ada), usul awal
20% dan paling sedikit 2 roll; SPK baru masuk Kotak Kerja semua petugas QC.

## 3. QC yang diminta sales

**Sudah diperbaiki di cabang kerja (27 Des 2026), S1 sampai S6.** Tabel di bawah keadaan sebelumnya. Cara kerja sekarang,
keputusan yang bisa diubah, dan hasil ujinya: `hasil/GQ-1.md`.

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

1. Q1–Q3 (cacat 4 poin, SPK bertugas dan berkabar) · 2. O2–O5 (satu cara menerima, serah terima jadi tugas) · 3. jenis foto,
satuan, dan B1–B6 · 4. revisi penerimaan · 5. O6 (ukur ketepatan dengan ≥100 foto asli), lalu nyalakan per PT · 6. B7.
S1–S6 selesai.
