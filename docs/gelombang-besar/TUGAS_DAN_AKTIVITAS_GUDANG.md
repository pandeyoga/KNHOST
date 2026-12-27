# Tugas dan aktivitas modul gudang (27 Des 2026)

> **Ditampung.** Peta dan usul; kode belum diubah. Diperiksa di data contoh dengan akun petugas Jakarta, petugas Rancamalang, Admin Gudang,
> QC, MD Quality, dan sopir, di komputer dan HP. Alat pindai diperiksa dari daftar jenis tugasnya di kode, tidak dicoba di alatnya.
> Penjadwal mati di aplikasi uji, jadi tugas otomatis dihitung terpisah dari fungsinya.

## Peta pekerjaan
| Kelompok | Pekerjaan | Muncul di Kotak Kerja petugas |
|---|---|---|
| Masuk | Terima dan hitung roll | ya, satu baris per PO |
| Masuk | Kedatangan (surat jalan pemasok) yang belum selesai | tidak |
| Masuk | Periksa mutu (SPK inspeksi) | tidak, juga tidak bagi QC |
| Masuk | Label tertahan di printer | tidak |
| Masuk | Taruh di rak, simpan antar gedung | tidak |
| Dalam | Pindah gudang | tidak |
| Dalam | Opname | tidak |
| Dalam | Potong | hanya sample; potong roll pesanan tidak |
| Dalam | Perbaikan / celup ulang | tidak |
| Dalam | Barang BS | tidak |
| Keluar | Ambil, kemas, muat, surat jalan | ya |
| Keluar | Buat pengiriman dari surat jalan | tidak (Admin Gudang: ringkasan) |
| Keluar | Kirim bahan dan terima hasil makloon | hanya Admin Gudang |
| Retur | Terima dan periksa retur pelanggan | ya |
| Retur | Jemput / kiriman retur | tidak |
| Retur | Kirim retur ke pemasok | ya, lewat giliran |

## Temuan
1. **Daftar pekerjaan tidak lengkap.** Lihat tabel. Pekerjaannya ada di menu masing-masing dan di HP › Lainnya.
2. **Hitungan berbeda untuk hal yang sama.** Potong: Kotak Kerja 1, layar Cutting 2, HP 3. Yang benar 2 (satu sample, satu roll pesanan).
   HP (`hp_gudang.ringkas`) ikut menghitung sample yang sudah dipotong dan melewatkan roll pesanan; Kotak Kerja melewatkan roll pesanan.
3. **Kotak Kerja QC kosong** (`/kerja/kotak` = 0) padahal 8 SPK berjalan atas nama akun itu. Semua SPK: 26 belum selesai, 18 belum ditugaskan.
   `/desks/me` = 404 untuk peran `qc` dan `md_quality`. Tugas otomatis yang akan muncul hanya "Periksa barang retur" (4 di data contoh).
4. **Tugas gudang tidak punya pemilik.** `wms_tasks`, transfer, opname, penempatan, dan perbaikan tidak menyimpan petugas maupun tenggat.
   Yang ada: SPK inspeksi (petugas), tugas otomatis "Ambil barang" (tim, 1 hari), ambil alih oleh supervisor, dan "terakhir diambil oleh" di HP.
5. **Urutan tidak menurut tanggal kirim.** Kotak Kerja mengurutkan umur tugas; tanggal kirim dan tanda terlambat ada di Barang Keluar dan HP.
6. **Aktivitas tercatat, belum ada layarnya.** Siapa dan jam berapa ada di `scan_log`, `status_history`, dan `audit_logs` (446 pindai ambil, 115
   pindai terima, 53 kirim). Tidak ada ringkasan per hari per petugas.
7. **Yang selesai tercampur.** Barang Keluar dan Kedatangan menampilkan yang terkirim, batal, dan ditutup bersama yang harus dikerjakan;
   Cutting sudah benar (awalnya "Belum dipotong").
8. **Penempatan rak bukan ukuran pekerjaan.** 9.328 dari 46.108 roll di gudang belum punya rak. Stok lama tercampur dengan barang baru datang.

## Usul
1. Satu daftar pekerjaan gudang dan satu penghitung untuk komputer, HP, dan alat pindai, berisi semua pekerjaan di tabel, termasuk SPK bagi QC.
2. Setiap pekerjaan bisa diambil satu orang; namanya terlihat rekan. Admin Gudang bisa menunjuk atau memindahkan. (Cara membagi: menunggu pemilik.)
3. Urut menurut tanggal kirim / tanggal datang, yang terlambat di atas.
4. Layar "Aktivitas gudang": per hari, per petugas, per jenis pekerjaan, dari catatan yang sudah ada.
5. Daftar dibuka dengan yang belum selesai; roll lama tanpa rak dipisah dari barang yang baru datang.
