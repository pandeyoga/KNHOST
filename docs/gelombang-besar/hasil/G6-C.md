# G6-C — Retur ringkas satu alur, komputer dan HP

Dasar `274c1ef3`, cabang `kerja/G6-C`. Form yang sama (`features/sales/retur/AjukanRetur.jsx`) dipakai di Retur › Retur Pelanggan,
jendela pesanan, HP › Lainnya › Retur Penjualan, dan kartu pesanan HP. Form lama dan layar pemeriksaan awal HP dihapus.

## Yang berubah untuk pengguna
1. **Satu form, satu kali kirim**. Pesanan dicari lewat nomor, nama toko, atau nomor roll; dari kartu pesanan sudah terpilih.
2. **Alasan dan foto ditanya satu kali**. Cara barang kembali, tanggal, dan alamat jemput dipilih saat mengajukan.
3. **HP tanpa sinyal**: retur berikut fotonya tersimpan di HP, terkirim sendiri saat sinyal kembali, dan langsung muncul di daftar.

## Putaran 2 (sesudah tinjauan)
1. **Rincian retur** menuntun menurut keadaan barang, bukan status uang. Tombol jalur lama tidak muncul di retur dua tahap.
2. **Komisi** dipotong menurut putusan per roll. Permintaan "Ganti barang" yang diputus Refund atau Saldo pelanggan kini memotong komisi.
3. **Barang belum kembali**: antrean di Meja Admin Sales dan Meja Saya, kartu di beranda HP sales, dan tanda "Barang belum kembali" di daftar
   retur. Terlambat dihitung dari tanggal rencana atau persetujuan, mana yang lebih akhir (`returns.barang_kembali_terlambat_hari`, 7 hari, per PT).
4. **Pesanan pengganti** hanya untuk roll Tukar Barang yang masih menunggu. **Perbaikan** tidak ditawarkan lagi; data lamanya tetap terbaca.
5. **Lewat batas**: alasan ditulis di dialog Setujui dan tercatat saat itu juga. **Angka biaya** mengikuti izin harga pokok, dijaga uji.
6. **Barang tanpa nomor roll** diajukan lewat form yang sama dengan mengisi jumlah; uangnya sesudah QC.
7. **Hangtag dan label** satu tanda per roll ("Hangtag atau label hilang/rusak"), menonjol di dialog Setujui dan wajib dicentang sudah diperiksa.

## Putaran 3 (uang retur)
1. **Dua retur dari satu pesanan** diproses bergiliran (`kunci_uang_retur.py`, memakai `kunci_pesanan`): proses uang, Lengkapi, pembalikan,
   dan retur gaya lama. Sisa tagihan dibaca dan pembagiannya dihitung ulang di dalam giliran itu.
2. **Nota retur tidak memotong lebih sedikit diam-diam.** Bila sisa tagihan sudah berkurang, kelebihannya masuk ke tunai atau saldo sesuai
   putusan. "Lengkapi" menilai ulang yang belum tertulis, dan meminta rekening bila kini ada uang tunai yang harus keluar.
3. **Membatalkan pesanan pengganti** (juga kedaluwarsa) mengembalikan saldo retur lebih dulu, lalu pesanannya batal dan retur bisa dibuatkan
   pengganti lagi. Bila saldonya gagal kembali, pesanannya tidak jadi batal. Uang lain di pesanan itu tetap menjadi titipan.
4. **Server mati di tengah**: proses uang, "Selesaikan" gaya lama, dan pembalikannya menyimpan niat (`services/niat.py`) dan diteruskan sendiri
   sesudah 10 menit, atau langsung lewat "Lengkapi" atau tombol yang sama. Pembagiannya dinilai ulang; barang, nota, dan uang tidak kembar.
5. **Penerimaan roll yang terputus** tampil di Posting Gagal sesudah 10 menit dengan sebabnya; "Lanjutkan" menuntaskannya. Tahap barang ikut tulisan pindainya.
6. Retur gaya lama yang nota atau saldonya gagal tercatat tidak lagi berstatus selesai. Tolak menunggu proses uang yang belum tuntas.
7. Istilah "Store Credit" di layar retur, meja Finance, HP, status, dan cetakan menjadi **"Saldo pelanggan"**; nama akun tetap.

## Aturan yang ditegakkan
* Satu kiriman = satu retur utuh yang langsung menunggu persetujuan. Isian salah tidak menyimpan apa pun; kiriman ulang tidak menggandakan.
* Retur baru memakai alur ringkas (`returns.alur_dua_tahap` bawaan nyala, tetap bisa dimatikan per PT). Retur yang sudah ada tidak pindah alur.

## Bukti uji
* Putaran 3 pada pohon akhir, tanpa gagal: uji G6-C dan catatan kejadian 134 lulus; retur, nota, dan koreksi 362 lulus; layar 17 berkas,
  118 lulus. Pada kode sebelumnya: uang bersamaan 10 gagal, batal pengganti 4 gagal, penerimaan terputus 2 gagal.
* MongoDB asli: dua retur bersamaan 16 kali (jeda 0/100/200/400 ms) 0 salah; kode lama 4 dari 4 salah. Batal pengganti lewat HTTP: buku persis kembali.
* MongoDB asli, server dimatikan sebelum tiap tulisan (`scripts/uji_mati/retur.py`, 8 jalur) lalu diteruskan: lulus. Ulangannya menemukan tahap
  barang yang tertinggal (kini ditulis bersama pindainya) dan pemeriksa saldo gudang di skrip yang keliru kolom (dibetulkan, lalu diulang di pohon akhir).
* Penjaga pintu status, klaim atomik, dan cakupan posting: 0 pelanggaran. `gate.sh` dan uji penuh tidak dijalankan.
* Peramban 1366 dan 390 px: istilah baru tampil di daftar dan rincian retur. Isian rekening saat "Lengkapi" hanya lewat uji layar.

## Dampak ke fitur lain
* `POST /sales-returns` dan `/sales-returns-precheck*` tetap ada untuk aplikasi HP versi lama.
* Putaran 3 menyentuh `so_cancel_service`, `inventory_service` (kedaluwarsa), `credit_note_service` (hanya nota retur), `store_credit_service`
  (kunci saldo tinggalan server mati bisa diteruskan), `posting_registry`, dan `niat`.

## Keputusan yang diambil
* **Perlu diketahui pemilik**: dengan alur ringkas sebagai bawaan, uang retur baru di semua PT diproses Finance sebelum QC Rancamalang.
* Satu retur untuk satu pesanan; bila memuat barang tanpa nomor roll, seluruhnya memakai alur lama.
* Diskon "kurangi tagihan" yang tidak lagi muat di tagihan menjadi saldo pelanggan.

## Belum dikerjakan
* Angka retur yang terlanjur salah sebelum putaran 3 tidak dibetulkan otomatis; perlu diperiksa Finance.
* Halaman Titipan di Finance masih menulis "Saldo kredit", dan pop-upnya "Store Credit" (`StoreCreditModals.jsx`).
* Materi pelatihan retur (`docs/pelatihan/2026-12-17_sales`, `2026-11-18_keuangan`) masih bergambar form lama; skrip fotonya perlu disesuaikan.
