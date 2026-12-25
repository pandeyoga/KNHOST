# P1-C — Simpanan orang lain tidak tertimpa diam-diam

## Yang berubah untuk pengguna
* **Dua orang mengubah data yang sama:** yang kedua diberi tahu isian mana yang sudah diubah, siapa, dan kapan. Simpanannya belum masuk, ketikannya tidak hilang; ia memilih "Pakai nilai terbaru" atau "Tetap isian saya". Isian yang tidak ia sentuh tidak pernah ikut tersimpan.
* **Berlaku di:** revisi PO, pemasok (kain, bahan, non-produk), harga dan barang pemasok, mitra makloon, kontrak, induk artikel dan SKU, daftar harga PT dan pelanggan, harga sample, rekening bank, rekening karyawan, data pengiriman, dan semua kartu Pengaturan.
* **Revisi PO:** isian orang lain digabung ke formulir; hanya isian yang sama-sama diubah yang ditanyakan. Jejak satuan ikut jumlah baru (INV-UOM-02).
* Tidak ada layar atau menu baru.

## Cara kerjanya
Satu pintu `services/simpan_usang.py` + `hooks/useSimpanUsang.js` (pemberitahuan di `FormModal`). Layar mengirim isian yang berubah dan nilai yang dilihat; server membandingkan, lalu menulis bersyarat. Harga, rekening, dan termin wajib membawa nilai yang dilihat; isian lain dari layar lama tetap diterima.
Pemeriksa baru `verify_simpan_usang.py` (INV-USANG-01, di `gate.sh`): rute ubah berisian uang memakai pintu atau terdaftar beralasan; daftarnya hanya boleh berkurang.

## Bukti uji
@@BUKTI@@

## Keputusan (bawaan aman, bisa diubah)
* Ongkir pengiriman tanpa nilai yang dilihat tetap diterima (layarnya milik P1-B). Penetapan harga baru dan impor harga juga: riwayatnya tidak hilang.
* PO yang sudah pernah direvisi: ubah harga/diskon tanpa nomor revisi ditolak. Harga dan diskon baris yang tidak dikirim tetap seperti di PO (dulu diganti daftar harga). Satuan tanpa aturan konversi ditolak, kecuali sama dengan satuan barisnya.
* Pengaturan: semua butir diperiksa sebelum satu pun ditulis; perubahan yang dijadwalkan ke depan tidak dibandingkan.
* Saldo awal rekening yang prosesnya mati dirampungkan dulu; yang mengulang diberi tahu, ulangannya masuk.
* Gaji tidak lewat pintu ini: sudah lewat usulan bertanggal dengan persetujuan. Provinsi dan kode pos mitra makloon kini ikut tersimpan.

## Ditampung
* 21 rute sejenis belum dipasangi, tertulis BELUM di pemeriksa: anggaran, master PT, aset tetap, setelan SDM/gaji, komponen gaji, saldo pajak awal, target dan tarif insentif, kampanye, rencana bayar, resep proses, BOM, transaksi berulang (2), biaya manifes retur, kebijakan retur, spesifikasi R&D, ongkir retur, termin, catatan kendaraan.
* PO lama yang jejak satuannya terlanjur salah baru benar saat direvisi lagi; data lama tidak diubah.
* Simpanan yang benar-benar bersamaan kadang menyebut "orang lain", karena catatan perubahannya belum tertulis.
* Untuk integrator: catat INV-USANG-01 di `memory/INVARIANTS.md` dan `simpan_usang.py` di `CODEBASE_MAP.md`.

## Belum diuji
@@BELUM@@
