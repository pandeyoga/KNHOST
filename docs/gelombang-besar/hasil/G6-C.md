# G6-C — Retur ringkas satu alur, komputer dan HP

Dasar `274c1ef3`, cabang `kerja/G6-C`. Form yang sama (`features/sales/retur/AjukanRetur.jsx`) dipakai di Retur › Retur Pelanggan,
jendela pesanan, HP › Lainnya › Retur Penjualan, dan kartu pesanan HP. Form lama dan layar pemeriksaan awal HP dihapus.

## Yang berubah untuk pengguna
1. **Satu form, satu kali kirim**: pesanan, barang dan jumlah, alasan, foto, permintaan toko, cara barang kembali. Pesanan dicari lewat
   nomor, nama toko, atau nomor roll. Dari jendela atau kartu pesanan, pesanannya sudah terpilih.
2. **Alasan dan foto ditanya satu kali**; alasan bisa dibedakan per barang. Kondisi, nilai, dan nasib barang tidak ditanyakan ke sales.
3. **Cara barang kembali** (dijemput, dikirim toko, diantar sales) beserta tanggal dan alamat jemput dipilih saat mengajukan.
4. **HP tanpa sinyal**: retur berikut fotonya tersimpan di HP, terkirim sendiri saat sinyal kembali, dan langsung muncul di daftar.

## Jumlah isian (contoh: 2 roll dari satu barang, warna tidak sesuai)
| | Sebelum | Sesudah |
|---|---|---|
| Isian yang ditampilkan | 22 | 14 |
| Alasan · bukti ditanya | 4 kali · 3 kali | 1 kali · 1 kali |
| Yang harus diisi | 6, lalu cara kembali di layar lain | 7, termasuk permintaan toko dan cara kembali (10 roll sekaligus: 6) |

## Putaran 2 (sesudah tinjauan)
1. **Rincian retur** menuntun menurut keadaan barang, bukan status uang. Rencana cara kembali dari form ditampilkan, tidak ditanya lagi.
   Tombol jalur lama tidak muncul di retur dua tahap.
2. **Komisi** dipotong menurut putusan per roll. Permintaan "Ganti barang" yang diputus Refund atau Store Credit kini memotong komisi.
3. **Barang belum kembali**: antrean di Meja Admin Sales dan Meja Saya, kartu di beranda HP sales, dan tanda "Barang belum kembali" di daftar
   retur. Terlambat dihitung dari tanggal rencana atau persetujuan, mana yang lebih akhir (`returns.barang_kembali_terlambat_hari`, 7 hari, per PT).
4. **Pesanan pengganti**: antrean dan server memakai syarat yang sama, yaitu masih ada roll Tukar Barang yang menunggu.
5. **Perbaikan** tidak ditawarkan lagi; retur lama yang memakainya tetap terbaca.
6. **Lewat batas**: alasan ditulis di dialog Setujui dan pengecualiannya tercatat saat itu juga. Yang tidak berizin diberi tahu siapa yang bisa.
7. **Angka biaya** di dokumen retur mengikuti izin harga pokok di semua pintu baca, dijaga uji yang gagal bila ada nama biaya baru.
8. **Barang tanpa nomor roll** diajukan lewat form yang sama dengan mengisi jumlah; uangnya sesudah QC. Alasan satu roll bisa dibedakan lewat
   tautan, isiannya tidak tampil dari awal. Roll yang sudah punya retur aktif diberi peringatan, tetap boleh lanjut.
9. **Hangtag dan label** satu tanda per roll ("Hangtag atau label hilang/rusak"), menonjol di dialog Setujui dan wajib dicentang sudah diperiksa.
10. Kiriman HP yang kalah bentrok dicoba lagi sendiri. Dialog Setujui menyebut sebab tombolnya belum bisa ditekan.

## Aturan yang ditegakkan
* Satu kiriman = satu retur utuh yang langsung menunggu persetujuan. Isian salah tidak menyimpan apa pun; kiriman ulang tidak menggandakan.
* Pesanan sales lain ditolak tanpa menyebut nama tokonya. Alasan "Lain-lain" wajib disertai catatan. Foto minimal ikut pengaturan.
* Retur baru memakai alur ringkas (`returns.alur_dua_tahap` bawaan nyala, tetap bisa dimatikan per PT). Retur yang sudah ada tidak pindah alur.
* Data untuk linimasa: `return_plan {cara, cara_label, date, address_id, address, set_by, set_at}` dan `customer_wish` di dokumen retur.

## Bukti uji
* Backend: 21 uji baru dijalankan pada kode lama (19 gagal) lalu pada kode ini (lulus). Sesudah digabung dengan cabang kerja: 659 lulus, 5 gagal;
  lima uji yang sama juga gagal di cabang kerja tanpa unit ini (`G1-E_perbaikan_tinjauan` 2, `G2B_linimasa` 1, `KFT1` 2).
* Layar (jest): 54 berkas yang memakai layar terkait: 405 lulus, 1 gagal (`phase4R4`, susunan kolom `catalog/etalase/BagianForm.jsx`, bukan unit ini). Uji layar
  baru tidak dijalankan pada kode lama. Kalimat sebab di dialog Setujui dan label status di rincian baris meja belum difoto.
* `test_core_rantai_retur_poc.py` diperbaiki (SPK penerimaan, grade, barang tiba sebelum diperiksa, pesanan milik sales): 46 lulus, 0 gagal, dengan
  `POC_CUST_A` karena pelanggan bawaannya punya tagihan telat di data salinan.
* MongoDB asli dan peramban (1366 dan 390 px): uang diproses lalu returnya muncul di dua meja dan beranda HP; lewat batas disetujui satu langkah;
  barang tanpa nomor roll diajukan dengan jumlah. Penjaga layar, status, dan pengaturan tidak bertambah; `gate.sh` dan uji penuh tidak dijalankan.

## Dampak ke fitur lain
* Logika form di `return_ringkas_service.py` dan `routers/sales_returns_form.py`; `POST /sales-returns` dan `/sales-returns-precheck*` tetap ada untuk
  aplikasi HP versi lama. Uji alur lama dan `seed_uat_retur_keputusan_kn.py` memilih alur lama secara tegas; skrip datanya belum dijalankan.

## Keputusan yang diambil
* **Perlu diketahui pemilik**: dengan alur ringkas sebagai bawaan, uang retur baru di semua PT diproses Finance sebelum QC Rancamalang.
* Satu retur untuk satu pesanan; bila memuat barang tanpa nomor roll, seluruhnya memakai alur lama. Retur lewat batas butuh minimal satu foto. Alasan campur: penanggung ongkir mengikuti alasan yang ditanggung KN lebih dulu.

## Belum dikerjakan
* Materi pelatihan retur (`docs/pelatihan/2026-12-17_sales`, `2026-11-18_keuangan`) masih bergambar form lama; skrip fotonya perlu disesuaikan.
