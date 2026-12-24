# G6-C — Retur ringkas satu alur, komputer dan HP

Dasar `274c1ef3`, cabang `kerja/G6-C`. Form yang sama (`features/sales/retur/AjukanRetur.jsx`) dipakai di Retur › Retur Pelanggan,
jendela pesanan, HP › Lainnya › Retur Penjualan, dan kartu pesanan HP. Form lama dan layar pemeriksaan awal HP dihapus.

## Yang berubah untuk pengguna
1. **Satu form, satu kali kirim**: pesanan, barang dan jumlah, alasan, foto, permintaan toko, cara barang kembali. Pesanan dicari lewat
   nomor, nama toko, atau nomor roll. Dari jendela atau kartu pesanan, pesanannya sudah terpilih.
2. **Alasan dan foto ditanya satu kali**; alasan bisa dibedakan per barang. Kondisi, nilai, dan nasib barang tidak ditanyakan ke sales.
3. **Cara barang kembali** (dijemput, dikirim toko, diantar sales) beserta tanggal dan alamat jemput dipilih saat mengajukan.
4. **HP tanpa sinyal**: retur berikut fotonya tersimpan di HP, terkirim sendiri saat sinyal kembali, dan langsung muncul di daftar.

Contoh 2 roll dari satu barang: isian yang tampil 22 → 14; alasan ditanya 4 → 1 kali, bukti 3 → 1 kali; yang harus diisi 7.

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

## Putaran 3 (uang retur)
1. **Dua retur dari satu pesanan** diproses bergiliran (`kunci_uang_retur.py`, memakai `kunci_pesanan`): proses uang, Lengkapi, pembalikan,
   dan retur gaya lama. Sisa tagihan dibaca dan pembagiannya dihitung ulang di dalam giliran itu.
2. **Nota retur tidak memotong lebih sedikit diam-diam.** Bila sisa tagihan sudah berkurang, kelebihannya masuk ke tunai atau saldo sesuai
   putusan. "Lengkapi" menilai ulang yang belum tertulis, dan meminta rekening bila kini ada uang tunai yang harus keluar.
3. **Membatalkan pesanan pengganti** (juga kedaluwarsa) mengembalikan saldo retur lebih dulu, lalu pesanannya batal dan retur bisa dibuatkan
   pengganti lagi. Bila saldonya gagal kembali, pesanannya tidak jadi batal. Uang lain di pesanan itu tetap menjadi titipan.
4. **Server mati di tengah**: proses uang, "Selesaikan" gaya lama, dan pembalikannya menyimpan niat (`services/niat.py`) dan diteruskan sendiri
   sesudah 10 menit, atau langsung lewat "Lengkapi" atau tombol yang sama. Pembagiannya dinilai ulang; barang, nota, dan uang tidak kembar.
5. **Penerimaan roll yang terputus** tampil di Posting Gagal sesudah 10 menit dengan sebabnya; "Lanjutkan" menuntaskannya dari langkah terakhir.
6. Retur gaya lama yang nota atau saldonya gagal tercatat tidak lagi berstatus selesai. Tolak menunggu proses uang yang belum tuntas.

## Aturan yang ditegakkan
* Satu kiriman = satu retur utuh yang langsung menunggu persetujuan. Isian salah tidak menyimpan apa pun; kiriman ulang tidak menggandakan.
* Pesanan sales lain ditolak tanpa menyebut nama tokonya. Alasan "Lain-lain" wajib disertai catatan. Foto minimal ikut pengaturan.
* Retur baru memakai alur ringkas (`returns.alur_dua_tahap` bawaan nyala, tetap bisa dimatikan per PT). Retur yang sudah ada tidak pindah alur.
* Data untuk linimasa: `return_plan {cara, cara_label, date, address_id, address, set_by, set_at}` dan `customer_wish` di dokumen retur.

## Bukti uji
* Putaran 2: backend 659 lulus, 5 gagal (juga gagal di cabang kerja tanpa unit ini); layar 54 berkas, 405 lulus, 1 gagal (`phase4R4`, bukan
  unit ini). Kalimat sebab di dialog Setujui dan label status di rincian baris meja belum difoto.
@@P3@@
* `test_core_rantai_retur_poc.py` diperbaiki (SPK penerimaan, grade, barang tiba sebelum diperiksa, pesanan milik sales): 46 lulus, 0 gagal, dengan
  `POC_CUST_A` karena pelanggan bawaannya punya tagihan telat di data salinan.
* MongoDB asli dan peramban (1366 dan 390 px, putaran 2): uang diproses lalu returnya muncul di dua meja dan beranda HP; lewat batas disetujui satu
  langkah; barang tanpa nomor roll diajukan dengan jumlah. `gate.sh` dan uji penuh tidak dijalankan.

## Dampak ke fitur lain
* `POST /sales-returns` dan `/sales-returns-precheck*` tetap ada untuk aplikasi HP versi lama. `seed_uat_retur_keputusan_kn.py` memilih alur lama
  secara tegas; belum dijalankan.
* Putaran 3 menyentuh `so_cancel_service`, `inventory_service` (kedaluwarsa), `credit_note_service` (hanya nota retur), `store_credit_service`
  (kunci saldo tinggalan server mati bisa diteruskan), `posting_registry`, dan `niat`.

## Keputusan yang diambil
* **Perlu diketahui pemilik**: dengan alur ringkas sebagai bawaan, uang retur baru di semua PT diproses Finance sebelum QC Rancamalang.
* Satu retur untuk satu pesanan; bila memuat barang tanpa nomor roll, seluruhnya memakai alur lama. Retur lewat batas butuh minimal satu foto. Alasan campur: penanggung ongkir mengikuti alasan yang ditanggung KN lebih dulu.

## Belum dikerjakan
* Angka retur yang terlanjur salah sebelum putaran 3 tidak dibetulkan otomatis; perlu diperiksa Finance.
* Materi pelatihan retur (`docs/pelatihan/2026-12-17_sales`, `2026-11-18_keuangan`) masih bergambar form lama; skrip fotonya perlu disesuaikan.
