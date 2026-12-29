# Kartu pekerjaan: penolakan terbaca di jendela tempat tombolnya ditekan

## 1. Pekerjaannya
id: `layar.galat_jendela` (paket GALAT-JENDELA, lanjutan PP-12)
Kejadian usahanya: orang menekan tombol di dalam jendela rincian, server menolak, dan sebabnya harus terbaca sebelum ia menekan lagi.
Bagian B: riwayat dokumen tidak menulis "tidak tercatat siapa" untuk tanggal yang pencatatnya hanya lambat.

## 2. Sudah ada?
Perintah yang dijalankan: `galatDiJendela.test.js` (membaca semua layar), `verify_pintu_status.py`
Yang ditemukan dan mengapa bukan pekerjaan yang sama: tempat galat `DetailPopup` dan penanda `sedang_ditulis` sudah ada; keduanya dipakai, bukan dibuat lagi.

## 3. Pintu resminya
Layar: `error` dan `onDismissError` di `components/DetailPopup.jsx` dan `components/DetailModal.jsx`; aturannya satu di `hooks/useGalatJendela.js` (hanya galat yang datang
selagi jendelanya terbuka, dan menutup jendelanya ikut mengosongkannya).
Server: `services/doc_events.py` (`sedang_ditulis`): tulisan tanggal dan catatannya dalam satu penanda.

## 4. Siapa lagi yang memanggil
Komputer dan HP: layar yang sama. Panel Meja Peran: galatnya pindah ke tempat galat panel. Tugas otomatis dan alat pindai: tidak ada.

## 5. Yang ikut berubah
19 layar dan 2 jendela lain yang baru ketahuan (retur antar-PT, riwayat pesan WhatsApp). Potong semua di Cutting: baris yang gagal dipotong kini tetap disebut;
dulu langsung terhapus oleh muat ulang daftarnya. Uang, stok, dan izin: tidak ada yang berubah.

## 6. Cara membatalkannya
Lewat: tidak ada; hanya tampilan dan urutan mencatat riwayat. Data lama tidak diubah.

## 7. Cara lama yang ditutup di perubahan yang sama
Bilah galat halaman sebagai satu-satunya tempat penolakan selagi jendela terbuka. Pengecualian di penjaganya kosong.

## 8. Angka yang terpengaruh
Tidak ada.

## 9. Jalur tidak lancar
Penolakan yang diulang, jendela ditutup lalu dibuka lagi, galat halaman dari sebelum jendela dibuka: `galatJendelaLayar.test.js`. Pencatat yang lambat dan jaring audit berjalan
bersamaan: `test_GB_G2B_riwayat_pesanan.py::test_jaring_menunggu_pencatat_tanggal_yang_lambat`.

## 10. Yang belum pasti
1. Aturan cek muat di rincian gudang: jendelanya ditutup dulu lalu sebabnya tampil di halaman, karena `WarehouseDetail.jsx` sedang dikerjakan paket lain. Sesudah itu selesai,
   beri `error` seperti yang lain.
2. Gagal memuat ulang rincian sesudah aksinya berhasil (Pengeluaran Kas Kecil, Reimbursement, Karyawan) tetap di halaman: bukan jawaban atas tombolnya.
3. Penjaga membaca kode, jadi galat yang datang dari objek luar (misalnya `potong.error`) tidak dikenalinya; yang di Cutting dibetulkan dengan tangan.
