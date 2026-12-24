# G8-A — E-katalog: tautan dan PDF pilihan kain untuk pelanggan

Dasar `be94acc4`, cabang `kerja/G8-A`.

## Yang berubah untuk pengguna
1. **Pelanggan › E-katalog** (komputer) dan **Lainnya › E-katalog** (HP): daftar katalog, buat, rincian, perbarui isi, cabut, PDF,
   bagikan lewat WhatsApp, unduh Excel/CSV. Di etalase komputer dan HP ada satu tombol "Bagikan katalog"; pelanggan yang sedang
   dilayani langsung terisi.
2. **Menyusun**: sorotan (produk unggulan, paling laris), kategori, dan barang/warna satu per satu, boleh digabung. Judul, catatan,
   pelanggan tujuan, dan harga dipilih setiap kali. Dengan harga = harga yang berlaku untuk pelanggan itu, jadi pelanggan wajib
   dipilih; harga khusus berjumlah minimum ditulis bersama syaratnya.
3. **Halaman pelanggan**: tanpa akun, dibuat untuk HP, berisi foto, warna, lebar, gramasi, "Tersedia" atau "Perkiraan datang
   <bulan>", pencarian, dan tombol "Tanya/pesan" ke WhatsApp sales beserta daftar pilihannya.
4. **Jejak dibuka**: berapa kali, oleh berapa orang, kapan, barang yang dilihat dan dipilih. Sales yang membuka tautannya sendiri
   sambil masuk aplikasi tidak dihitung.
5. **Pengaturan › Penjualan & harga › E-katalog**: masa berlaku (30 hari), artikel terbanyak (60), batas buka per menit (60).

## Aturan yang ditegakkan
* Halaman, PDF, dan foto hanya membaca potret katalog yang isinya dibatasi daftar isian yang boleh keluar. Pemasok, harga modal,
  kode asli, jumlah stok, dan data pelanggan lain tidak pernah masuk ke potret itu.
* Tautan acak, bisa dicabut, kedaluwarsa, berbatas laju per pengunjung dan per katalog, tidak diindeks mesin pencari. Tautan
  salah, dicabut, dan lewat masa berlaku dijawab sama.
* Izin baru `ekatalog.view/create/update`. Bawaan: Admin, Manajer, Finance, Admin Sales, Sales. Cakupan milik sendiri/tim/semua
  sama untuk daftar, rincian, dan unduhan. Katalog berharga tidak memberi tautan dan PDF ke akun tanpa izin harga jual.

## Bukti uji
* Backend: tiga berkas baru `test_GB_G8A_*` (41 uji) lulus. Uji terkait (izin, pengaturan, indeks, nominal, ekspor, sinyal
  langsung) lulus. Tiga uji hitungan/indeks kunci pengaturan sempat merah karena tiga kunci baru; indeks layar dibangkitkan
  ulang dan suku hitungannya ditambah, lalu lulus.
* Layar (jest): 7 uji baru lulus; 13 berkas lain (menu, izin, peran, pengaturan, HP) lulus.
* Aplikasi hidup, 40 artikel/263 warna dengan harga: jawaban server dicocokkan dengan isi database; 0 dari 285 kode asli, 285 id
  produk, 47 nama pelanggan, dan harga modal ditemukan. Nama pemasok yang cocok hanya nama PT penjual sendiri.
* Peramban komputer dan HP 390 px: buat dari etalase, buka sebagai pengunjung, jejak tercatat, PDF, unduh Excel bersaring, cabut.
  Tanpa galat. Tiga cacat ditemukan di sini dan diperbaiki: dialog bergeser 12 px, foto terlalu tinggi di HP, angka tanpa keterangan.
* Penjaga: tidak ada pelanggaran dari berkas unit ini. Delapan penjaga merah, dan kedelapannya juga merah di dasar tanpa unit
  ini: `auth_coverage`, `entity_label`, `line_scope`, `numeric_bounds`, `qty_dual`, `to_list_bound`, `ui_baku`, `ui_standard`.
  `gate.sh` dan uji penuh tidak dijalankan (bagian penggabung).

## Dampak ke fitur lain
* `config/hubTabs.js`: menu Pelanggan bertambah satu tab. `SalesPortal.jsx` dan `MobileCatalog.jsx`: satu baris tombol (+ impor).
* Pusat unduhan: dataset `ekatalog`, tanpa tautan/token.
* G5-B: bagian sorotan baru cukup ditambah di `services/ekatalog_barang.py` (`BAGIAN` dan `sumber_bagian`).

## Keputusan yang diambil
* Tidak ada stok dan tidak ada perkiraan datang → "Tanya ketersediaan".
* Yang ditawarkan hanya mutu A; BS, pesanan khusus, barang yang sudah diganti, dan eksklusif milik pihak lain tidak ikut.
* "Perbarui isi" memakai tautan yang sama dan memulai lagi masa berlakunya.
* PT PKP: katalog berharga menulis harga sudah/belum termasuk PPN menurut pengaturan pajak PT itu.

## Belum dikerjakan
* Batas laju dihitung per proses server; bila nanti server memakai beberapa proses, batasnya berlaku per proses.
* Perkiraan datang belum terlihat pada data uji (tidak ada PO yang cocok); perilakunya dibuktikan lewat uji otomatis.
