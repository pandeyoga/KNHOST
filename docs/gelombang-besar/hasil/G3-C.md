# G3-C — Aplikasi HP untuk QC, inspeksi, dan MD Quality

Dasar `a02c6cf1`, putaran 2 dari `f2df0cfc`, cabang `kerja/G3-C`. Status: `implemented_pending_review`. Pemeriksa mutu tidak lagi memakai layar komputer yang disempitkan: masuk dari HP langsung ke aplikasinya.

## Yang berubah untuk pengguna
1. **Tab bawah menurut izin**: Kedatangan, SPK, Pindai, Retur, Lainnya. MD Quality tidak memegang menu QC kedatangan, jadi tabnya mulai dari SPK.
2. **Kedatangan**: satu kartu per kedatangan dengan dua tahapnya (cacat 4 poin, lalu warna dan handfeel). "Periksa" langsung membuka roll pertama.
3. **Periksa roll**: tombol tambah dan kurang 56 px per poin, totalnya dihitung server, foto cacat dari kamera, grade usulan server ditandai dan petugas
   yang mengetuknya. "Simpan, lanjut roll berikutnya" menyimpan per roll.
4. **Sinyal putus**: hasil dan fotonya tersimpan di HP, roll berikutnya tetap bisa dikerjakan, dan terkirim sendiri. Bila server sempat mencatat tetapi
   jawabannya hilang, kiriman ulangnya dikenali dan tidak dihitung dua kali. Aplikasi yang tertutup di tengah isian membuka isian itu lagi.
5. **Warna dan handfeel** (MD Quality): foto contoh yang disetujui berdampingan dengan kain yang datang; bila akan ditahan, diberi tahu sebelum disimpan.
6. **Keputusan SPK**: hasil per roll, lalu Terima atau Tahan. Semua roll tidak lolos = hanya Tahan. Tahanan dilepas atau ditolak dari HP oleh yang berizin.
7. **Periksa acak stok**: pindai roll di tangan, langsung mulai. Bila belum bisa, sebabnya disebut ("sedang ditahan"). **Retur**: kartu per retur dengan
   tombol Periksa; usulan nasib barang diisi per roll seperti di komputer.
8. **SPK**: "Tugas saya" lebih dulu; belum ditugaskan, ditahan, dan selesai lewat saringan. **Lainnya**: Tugas saya, lalu Absen dan profil, paling atas.
9. **Komputer**: foto cacat dan foto kain tampil di baris SPK; jumlah roll wajib tidak lagi tertulis "••••".

## Keputusan yang diambil
* **Untuk pemilik**: pengaturan baru `qc.petugas_ambil_sendiri` ("Petugas boleh mengambil SPK sendiri"), bawaan **hidup** sejak
  digabung (integrator, sejalan dengan aturan yang lebih longgar dulu); bisa dimatikan per PT. Alasannya: di data latihan 19 SPK terbuka belum ditugaskan, dan petugas di HP tidak bisa memulainya sebelum ada yang menugaskan.
* Izin tidak dilonggarkan. QC menahan lewat hasil periksa, keputusan SPK, atau periksa acak; tombol Tahan dan Lepas di kartu roll tetap izin gudang.
* Grade tetap hanya lewat `grade_service`; dua tahap QC lalu MD Quality tidak digabung.
* Jumlah roll wajib dikirim juga sebagai `required_rolls`. Nama lamanya `required` sama dengan uang muka pesanan sehingga ikut ditutup; daftar penutup
  harga tidak diubah.

## Dampak ke fitur lain
* Bagian aplikasi HP gudang pindah ke `mobile/bersama/` (ekspor lama tetap ada); `MobileWarehouseApp.jsx` tinggal rancangannya. Layar gudang tidak berubah.
* `utils/offlineQueue.js`: foto dititip terpisah (`titip`), dan butir yang masuk antrean dicoba lagi sendiri sesudah 5 detik. Berlaku untuk semua pemakai antrean.
* `public/sw.js` naik ke v4. Foto SPK memakai pintu simpan yang ada, awalan path baru `kn7/inspections/`. Tidak ada kolom dihapus atau data diubah.

## Putaran 2 (perbaikan sesudah tinjauan)
1. **Dua petugas, roll yang sama**: kiriman membawa tanda hasil yang sudah dilihat pengisinya. Bila sementara itu petugas lain menyimpan, server menolak
   dan HP menulis "Perlu diperiksa ulang" dengan kedua hasil berdampingan (grade, cacat, foto, catatan). Petugas memilih; hasil petugas lain yang
   digantikan tersimpan di baris itu (`hasil_lama`, paling banyak 10) berikut fotonya, dan riwayat menyebut namanya. Lembar dan isian di komputer ikut
   aturan yang sama. Taruh rak dari antrean juga: roll yang sudah dipindah orang lain tidak dipindah lagi diam-diam.
2. **Satu kedatangan satu SPK 4 poin**: SPK yang masih terbuka dikembalikan, juga untuk dua permintaan bersamaan (kunci, bukan indeks unik).
3. **Lebar**: impor CSV, induk, varian, produk, dan pesanan khusus membaca lebar lewat `uom_service`; lebar di atas 5 meter ditolak.
4. **HP**: Ambil oleh pemegangnya sendiri tidak ditolak; pengambil harus pemegang izin mengisi; pita antrean berjarak; pemberitahuan di bawah kepala
   layar; total poin dan data simpanan dimuat ulang sendiri begitu tersambung; roll dibuka mulai dari atas; contoh isian "0,25"; kalimat roll BS diganti.
5. **Jenis dan letak cacat** di HP, boleh kosong, lewat tombol sesudah ada cacat. Letaknya yard seperti lembar inspeksi (bukan meter).
* Pemakai antrean lain diperiksa: selain hasil roll dan taruh rak, isinya menambah dokumen atau memindah status yang sudah dijaga. Hitungan opname:
  pindaian pertama menang; kiriman lama bisa mengisi baris yang sedang diminta hitung ulang (tidak diubah, dicatat saja).
* Uji merah dulu: 14 dari 17 uji server baru gagal di `f2df0cfc`; uji layar baru 8 gagal. Sesudahnya: server 724 lulus dan 1 dilewati, layar 176 lulus (16 berkas).
  38 penjaga dibanding `f2df0cfc`: tidak ada pelanggaran baru (merah di keduanya: `auth_coverage`, `entity_label`, `no_secrets`, `numeric_bounds`,
  `ui_standard`, `qty_dual`). Tidak dijalankan: `gate.sh`, `tests_mem` penuh, jest penuh.
* Peramban 390 px, satu bangunan, foto `r2_*`: bentrok dua roll, satu SPK untuk tiga permintaan bersamaan, rincian cacat, sinyal kembali, Ambil ulang,
  kalimat BS. Sesudah bangunan ada lima perbaikan kecil: gulir ke atas, foto dan poin sendiri di pembanding dilihat dengan menempelkan baris
  yang sama ke hasil bangunan itu; urutan rincian cacat dan tepi tautannya belum dilihat. **Lihat kelimanya di bangunan integrasi.**
* Belum: pagar gudang untuk akun QC dan MD Quality yang ditugaskan ke satu gudang masih mengikuti aturan lama; perlu keputusan pemilik.

## Bukti uji putaran 1
* Peramban 390 px, data latihan: kedatangan sampai keputusan 23 dari 23 cek (satu jawaban server sengaja dihilangkan, dua roll tanpa sinyal; di data tiap
  roll tercatat sekali), retur dan periksa acak 18 dari 18, MD Quality 8 dari 8. Tanpa geser samping, tombol minimal 44 px, huruf minimal 12 px.
* Uji server 36 dan 80 lulus, uji layar 132 lulus, 38 penjaga tanpa pelanggaran baru.

## Belum
* Kamera HP sungguhan dan iPhone belum dicoba; foto uji berupa berkas. "Dokumen dan jejak dokumen" memakai layar yang sama dengan gudang.
* Halaman dokumen itu punya tab setinggi 39 px (layar bersama, di luar unit ini).
