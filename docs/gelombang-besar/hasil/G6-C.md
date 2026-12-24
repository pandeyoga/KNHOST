# G6-C — Retur ringkas satu alur, komputer dan HP

Dasar `274c1ef3`, cabang `kerja/G6-C`. Form yang sama (`features/sales/retur/AjukanRetur.jsx`) dipakai di Retur › Retur Pelanggan,
jendela pesanan, HP › Lainnya › Retur Penjualan, dan kartu pesanan HP. Form lama dan layar pemeriksaan awal HP dihapus.

## Yang berubah untuk pengguna
1. **Satu form, satu kali kirim**: pesanan, barang dan jumlah, alasan, foto, permintaan toko, cara barang kembali. Pesanan dicari lewat
   nomor, nama toko, atau nomor roll. Dari jendela atau kartu pesanan, pesanannya sudah terpilih.
2. **Alasan dan foto ditanya satu kali.** Barang lebih dari satu: "Alasan sama untuk semua barang", bisa dimatikan untuk mengisi per barang.
3. **Cara barang kembali** (dijemput, dikirim toko, diantar sales) beserta tanggal dan alamat jemput dipilih saat mengajukan.
4. **Penyetuju** melihat alasan, permintaan toko, cara barang kembali, dan foto dalam satu dialog. Kondisi, nilai, dan nasib barang tidak
   lagi ditanyakan ke sales.
5. **HP tanpa sinyal**: retur berikut fotonya tersimpan di HP, terkirim sendiri saat sinyal kembali, dan langsung muncul di daftar.

## Jumlah isian (contoh: 2 roll dari satu barang, warna tidak sesuai)
| | Sebelum | Sesudah |
|---|---|---|
| Isian yang ditampilkan | 22 | 14 |
| Alasan ditanya | 4 kali (tipe, kondisi, alasan per roll, sebab keluhan) | 1 kali |
| Bukti ditanya | 3 kali (foto per roll, foto umum, "ada bukti pengganti") | 1 kali |
| Yang harus diisi | 6, lalu cara kembali diisi di layar lain | 7, sudah termasuk permintaan toko dan cara kembali |
| Yang harus diisi bila seluruh 10 roll satu barang kembali | 22 | 6 (centang semua sekali, alasan sekali) |

Sesudah: pesanan 1, per roll 3 (centang, jumlah, label hilang), alasan, foto, permintaan toko, cara kembali, alamat, tanggal, catatan.
Jumlah, alamat, dan tanggal sudah terisi; label hilang dan catatan boleh dilewati.

## Aturan yang ditegakkan
* Satu kiriman = satu retur utuh yang langsung menunggu persetujuan. Isian salah tidak menyimpan apa pun; kiriman ulang tidak menggandakan.
* Pesanan sales lain ditolak tanpa menyebut nama tokonya. Alasan "Lain-lain" wajib disertai catatan. Foto minimal ikut pengaturan.
* Retur baru memakai alur ringkas (`returns.alur_dua_tahap` bawaan nyala, tetap bisa dimatikan per PT). Retur yang sudah ada tidak pindah alur.
* Data untuk linimasa: `return_plan {cara, cara_label, date, address_id, address, set_by, set_at}` dan `customer_wish` di dokumen retur.

## Bukti uji
* Backend: `test_GB_G6-C_retur_ringkas.py` 11 uji ditulis lebih dulu, lalu lulus. Aturan catatan untuk "Lain-lain" ditambahkan belakangan
  bersama ujinya. Uji terkait (RQC1–RQC10, izin pengaturan, transaksi, ongkir, klaim, sapuan izin) lulus.
* Layar (jest): `ajukanRetur` 14 uji dan delapan berkas retur lulus (59 uji). Delapan belas berkas lain yang memakai layar terkait: 163 lulus,
  1 gagal (`phase4R4`, susunan kolom `hr/HrAnalyticsView.jsx`, sudah ada di dasar). Uji layar ditulis sesudah komponennya.
* MongoDB asli dan peramban (1366 dan 390 px): ajukan dari daftar, jendela pesanan, dan kartu pesanan HP; HP tanpa sinyal lalu terkirim satu
  kali; kirim ulang kunci sama tetap satu retur; penyetujuan dengan tanda label hilang; ambil barang; retur alur lama sampai nota kredit terbit.
* Penjaga layar, pengaturan, izin, dan uang yang dijalankan satu per satu tidak menambah pelanggaran. `gate.sh` dan uji penuh tidak
  dijalankan (bagian penggabung).

## Dampak ke fitur lain
* `return_service.py` berubah satu baris; logika baru di `return_ringkas_service.py` dan `routers/sales_returns_form.py`.
* Tiga berkas uji alur lama, `test_core_rantai_retur_poc.py`, dan `seed_uat_retur_keputusan_kn.py` kini memilih alur lama secara tegas karena bawaannya
  berubah; aturan yang diuji tetap. POC-nya berhenti di langkah 1 (isian grade penerimaan, bukan retur), jadi bagian returnya
  belum terbukti; skrip datanya belum dijalankan.
* `POST /sales-returns` dan `/sales-returns-precheck*` dipertahankan untuk aplikasi HP versi lama.
* `styles/components.css`: kelas `chips-isian` untuk pilihan yang menjadi isian form (di HP seluas jari).

## Keputusan yang diambil
* **Perlu diketahui pemilik**: dengan alur ringkas sebagai bawaan, uang retur baru di semua PT diproses Finance sebelum QC Rancamalang.
* Satu retur untuk satu pesanan. Foto berlaku untuk seluruh barang di retur itu. Batas retur yang lewat hanya diberi tahu.
* Permintaan toko menentukan jenis retur: ganti barang, nota kredit, perbaikan (garansi). Jenis lama tetap terbaca.
* Alasan campur: penanggung ongkir mengikuti alasan yang ditanggung KN lebih dulu; penyetuju bisa mengubahnya.

## Belum dikerjakan
* Barang lama yang dikirim tanpa roll tidak bisa diajukan lewat form ini, karena alur ringkas bekerja per roll.
* Pilihan "diperiksa di gudang terdekat" dari layar HP lama tidak dibawa; barang tiba dicatat di rincian retur.
* Materi pelatihan retur (`docs/pelatihan/2026-12-17_sales`, `2026-11-18_keuangan`) masih bergambar form lama; skrip fotonya perlu disesuaikan.
