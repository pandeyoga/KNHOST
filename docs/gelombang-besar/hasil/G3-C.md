# G3-C — Aplikasi HP untuk QC, inspeksi, dan MD Quality

Dasar `a02c6cf1`, cabang `kerja/G3-C`. Pemeriksa mutu tidak lagi memakai layar komputer yang disempitkan: masuk dari HP langsung ke aplikasinya.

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

## Bukti uji
* Peramban 390 px, data latihan, server cabang ini: kedatangan sampai keputusan 23 dari 23 cek (3 roll berfoto; roll 1 jawabannya sengaja dihilangkan,
  roll 2 dan 3 tanpa sinyal, roll 3 diperbaiki sebelum terkirim; di data tiap roll tercatat sekali). Retur 3 roll dan periksa acak 18 dari 18. MD Quality
  8 dari 8, lepas tahanan dan tutup SPK, isian dibuka lagi: lolos. Tanpa geser samping, tombol minimal 44 px, huruf minimal 12 px.
* Layar dibangun dua kali (jatah unit). Dua perbaikan terakhir (tombol Putuskan, kirim ulang saat sinyal lemah) dicoba dengan menempelkan baris yang sama ke
  hasil bangunan kedua; **perlu dilihat sekali lagi di bangunan integrasi**.
* Halaman SPK menurut saringan, Lainnya, Tugas, Absen, dan dokumen difoto di bangunan pertama; di antaranya hanya lebar chip yang berubah sesudahnya.
* Uji server pada kode akhir: 36 lulus (3 berkas, 13 di antaranya uji unit ini) dan 80 lulus (5 berkas lama yang menyentuh SPK inspeksi), 0 gagal. Lima belas
  berkas lama lain 227 lulus sebelum dua perubahan kecil terakhir di server. Uji layar: 132 lulus (15 berkas) pada kode akhir, 158 lulus (15 berkas) sebelumnya.
* Cacat yang ditemukan saat bukti lalu diuji gagal dulu: tombol Putuskan dan kirim ulang saat sinyal lemah (uji layar). Uji server unit ini ditulis lebih dulu,
  tetapi keadaan gagalnya tidak terekam.
* 38 penjaga: tidak ada pelanggaran baru. Yang merah sudah merah di dasar dengan butir yang sama: `auth_coverage` (7), `entity_label`, `no_secrets`,
  `numeric_bounds`, `to_list_bound`, `ui_standard`. `verify_state_machine` dilewati. Tidak dijalankan: `gate.sh`, `tests_mem` penuh, jest penuh.

## Belum
* Kode cacat dan posisinya (meter ke berapa) hanya bisa diisi di komputer; yang sudah terisi tidak hilang saat roll dibuka di HP.
* Kamera HP sungguhan dan iPhone belum dicoba; foto uji berupa berkas. "Dokumen dan jejak dokumen" memakai layar yang sama dengan gudang.
* Halaman dokumen itu punya tab setinggi 39 px (layar bersama, di luar unit ini).
