# Kartu pekerjaan: lot pemasok, kamus pemasok, dan roll surat jalan yang dicatat dua kali

> Paket BM-1 (29 Des 2026). Membetulkan tiga kesalahan di pintu yang sudah ada. Tidak ada tombol simpan, alamat, layar, atau catatan baru.

## 1. Pekerjaannya
id: `barang_datang.hitung`, `barang_datang.terima`, `surat_jalan_pemasok.catat`
Kejadian usahanya: satu truk pemasok membawa beberapa lot dan beberapa warna, dan bisa dihitung dua petugas sekaligus.

| Dulu | Sekarang |
|---|---|
| Semua kartu lot satu kedatangan memakai nomor lot pemasok yang pertama | Tiap kartu lot memakai nomor lot rollnya sendiri |
| Roll yang lotnya tidak diketik diberi lot baris pertama saat ditutup | Memakai lot di daftar rollnya, lalu lot baris surat jalannya. Kalau memang tidak ada, dibiarkan kosong |
| Kamus hasil belajar mengingat kode pemasok saja, jadi RED dikenali sebagai barang biru dan dianggap pasti | Kode diingat beserta warnanya. Warna baru, warna tidak terbaca, atau catatan lama tanpa warna: perlu dicek, dan barisnya menyebut sebabnya |
| Kode di Barang Pemasok dianggap pasti walau warnanya beda | Warnanya ikut dibandingkan bila warna pemasoknya pernah dicatat |
| Dua petugas mencatat roll surat jalan yang sama: tercatat dua roll | Yang kedua ditolak dan diberi tahu nomor roll yang sudah ada |

## 2. Sudah ada?
Perintah yang dijalankan: `python scripts/guardrails/verify_pintu_pekerjaan.py --cari lot`
Yang ditemukan dan mengapa bukan pekerjaan yang sama: pintunya sudah ada dan dipakai. Kunci rollnya memakai `services/kunci_pesanan.py`, pembuangan roll yang belum sempat tercatat memakai cara yang sama
dengan `attach_roll_to_task`. Tidak ada kunci, kamus, atau koleksi baru.

## 3. Pintu resminya
Fungsi di server: `services/goods_receipt_service.py:add_counted_roll`, `services/inbound_complete_service.py:complete_task`, `services/dn_rules.py:match_line`
Layar yang mengisi formulirnya: Kedatangan di komputer dan HP; Terima per PO ikut benar karena penutupnya sama.

## 4. Siapa lagi yang memanggil
Komputer, HP, dan alat pindai: lewat pintu yang sama. Tanya KN, impor, tugas otomatis, Pusat Persetujuan: tidak ada.
Jalan lain yang mencatat lot, sudah diperiksa: hasil makloon, Barang Masuk Manual, dan Pendaftaran awal membuat satu kartu per nomor lot, jadi tidak tertukar. Nomornya disimpan sebagai dye lot;
kolom lot pemasoknya kosong.

## 5. Yang ikut berubah
Kartu lot, telusur lot, dan klaim ke pemasok menyebut nomor yang benar. Jumlah stok, uang, jurnal, dan cetakan: tidak berubah.
Bila nomor lot pemasok diwajibkan (`lot.enforcement_mode` = tolak), roll tanpa nomor sekarang ditolak sebelum kedatangannya ditutup. Dulu lolos karena diberi nomor lot lain.

## 6. Cara membatalkannya
Lewat: batalkan roll saat menghitung, atau Ubah identitas di rincian lot. Keduanya tetap.
Yang dikembalikan: sama seperti sebelumnya.

## 7. Cara lama yang ditutup di perubahan yang sama
Alamat, tombol, dan layar yang dihapus: tidak ada; tidak ada pintu baru. Yang hilang adalah tebakan nomor lot dari baris pertama.

## 8. Angka yang terpengaruh
Tidak ada.

## 9. Jalur tidak lancar
Dua orang bersamaan dan server mati di tengah (MongoDB asli): `scripts/uji_mati/terima.py sama`. Sebelum diperbaiki 7 dari 9 percobaan melahirkan dua roll, dan 3 dari 6 titik mati juga.
Sesudah servernya mati, roll itu terkunci paling lama 60 detik, lalu bisa ditekan lagi. Baru sebagian, lot kosong, lot wajib, warna baru: `tests_mem/test_BM1_barang_masuk.py`.
Data lama: kartu lot yang terlanjur salah hanya didaftar (`scripts/cek_data_2026_12_29_lot_pemasok.py`), tidak ditulis. Bulan sudah ditutup: tidak berhubungan.

## 10. Yang belum pasti
Keputusan yang diambil dan bisa diubah pemilik:
1. Kamus lama yang tidak menyimpan warna tidak lagi dianggap pasti. Barangnya dipilih sekali lagi, sesudah itu diingat beserta warnanya.
2. Kode atau nama yang berganti barang menjadi pasti lagi sesudah dipastikan dua kali.
3. Kartu lot lama dibetulkan orang lewat Ubah identitas, atau sekaligus lewat skrip bila pemilik menyetujui sesudah melihat daftarnya.
