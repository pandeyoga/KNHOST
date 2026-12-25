# P1-C — Simpanan orang lain tidak tertimpa diam-diam

## Yang berubah untuk pengguna
* **Dua orang mengubah data yang sama:** yang kedua diberi tahu isian mana yang sudah diubah, siapa, dan kapan. Simpanannya belum masuk, ketikannya tidak hilang; ia memilih "Pakai nilai terbaru" atau "Tetap isian saya". Isian yang tidak ia sentuh tidak pernah ikut tersimpan.
* **Berlaku di:** revisi PO, pemasok (kain, bahan, non-produk), harga dan barang pemasok, mitra makloon, kontrak, induk artikel dan SKU, daftar harga PT dan pelanggan, harga sample, rekening bank, rekening karyawan, data pengiriman, dan semua kartu Pengaturan.
* **Harga pelanggan:** baris impor yang sama persis dengan pengajuan yang masih menunggu dilewati dan disebut jumlahnya. Pengajuan lama tidak bisa disetujui bila harganya sudah berubah sesudah diajukan; pesannya menyebut harga lama dan baru.
* **Revisi PO:** isian orang lain digabung ke formulir; hanya isian yang sama-sama diubah yang ditanyakan. Jejak satuan ikut jumlah baru (INV-UOM-02).
* Tidak ada layar atau menu baru.

## Cara kerjanya
Satu pintu `services/simpan_usang.py` + `hooks/useSimpanUsang.js` (pemberitahuan di `FormModal`). Layar mengirim isian yang berubah dan nilai yang dilihat; server membandingkan, lalu menulis bersyarat. Harga, rekening, dan termin wajib membawa nilai yang dilihat; isian lain dari layar lama tetap diterima.
Nilai yang dilihat dipasang sekali saat formulir dibuka, jadi daftar yang segar sendiri di belakangnya tidak menggesernya.
Pemeriksa baru `verify_simpan_usang.py` (INV-USANG-01, di `gate.sh`): rute ubah berisian uang memakai pintu atau terdaftar beralasan; daftarnya hanya boleh berkurang.

## Bukti uji
* **Uji baru, merah dulu:** server 5 berkas 76 lulus; layar `useSimpanUsang` 6, `p1cPengaturanUsang`, `gabungRevisi`. Tetangga layar sesudah gabung P1-A/B/D: 36 + 25 berkas lulus. Tetangga server sebelum gabung: lebih dari 20 berkas lulus; sesudahnya armada, tujuan, dan muat P1-B (33).
* **Merah sejak dasar, bukan dari unit ini:** 12 uji `test_PMT2_instruksi_bayar` (stok tidak cukup; 12 yang sama merah di `a96a887f`), `verify_ui_standard` 110, `verify_numeric_bounds` 5.
* **Dua orang bersamaan, MongoDB asli, 6 putaran per titik:** satu masuk dan satu diberi tahu, tidak ada yang tertimpa: data induk, rekening, Pengaturan, revisi PO, pengiriman (sesudah gabung), impor dan persetujuan harga pelanggan. **Mati di tengah:** ubah rekening 9 titik lulus; data induk lain satu tulisan per simpan.
* **Peramban, sebelum digabung:** revisi PO dan Pengaturan di komputer dan HP, pemasok di HP: pemberitahuan tampil, ketikan tetap, simpan kedua masuk.
* Uji lama yang kirimannya berubah disesuaikan (28 berkas, ditambah satu milik P1-D). Uji langsung lama `backend/tests/*` yang mengubah harga tanpa nilai yang dilihat akan ditolak 409; tidak diubah.

## Keputusan (bawaan aman, bisa diubah)
* Ongkir pengiriman tanpa nilai yang dilihat tetap diterima (layar P1-B sudah mengirimnya). Penetapan harga baru juga: riwayatnya tidak hilang.
* PO yang sudah pernah direvisi: ubah harga/diskon tanpa nomor revisi ditolak. Harga dan diskon baris yang tidak dikirim tetap seperti di PO (dulu diganti daftar harga). Satuan tanpa aturan konversi ditolak, kecuali sama dengan satuan barisnya.
* Harga pelanggan yang dibandingkan hanya harga pelanggan itu, bukan harga PT. Harga yang habis masanya sendiri bukan perubahan. Pengajuan usang tidak menghalangi pengajuan baru.
* Pengaturan: semua butir diperiksa sebelum satu pun ditulis; perubahan yang dijadwalkan ke depan tidak dibandingkan.
* Saldo awal rekening yang prosesnya mati dirampungkan dulu; yang mengulang diberi tahu, ulangannya masuk.
* Gaji tidak lewat pintu ini: sudah lewat usulan bertanggal dengan persetujuan. Provinsi dan kode pos mitra makloon kini ikut tersimpan.

## Ditampung
* 21 rute sejenis belum dipasangi, tertulis BELUM di pemeriksa: anggaran, master PT, aset tetap, setelan SDM/gaji, komponen gaji, saldo pajak awal, target dan tarif insentif, kampanye, rencana bayar, resep proses, BOM, transaksi berulang (2), biaya manifes retur, kebijakan retur, spesifikasi R&D, ongkir retur, termin, catatan kendaraan.
* PO lama yang jejak satuannya terlanjur salah baru benar saat direvisi lagi; data lama tidak diubah.
* Harga khusus biasa (bukan harga pelanggan) masih bisa disetujui dari pengajuan usang. Server yang mati tepat antara disetujui dan berlaku meninggalkan harga "menunggu" (celah lama).
* Simpanan yang benar-benar bersamaan kadang menyebut "orang lain", karena catatan perubahannya belum tertulis.
* Untuk integrator: catat INV-USANG-01 di `memory/INVARIANTS.md` dan `simpan_usang.py` di `CODEBASE_MAP.md`.

## Belum diuji
* Peramban sesudah digabung dengan P1-B dan P1-D. Kontrak, makloon, rekening bank, karyawan, pemasok non-produk, harga sample, dan impor harga pelanggan hanya lewat uji otomatis; pemasok di komputer tidak tuntas karena data ujinya.
* Seluruh gate dan seluruh uji (tugas integrator).
