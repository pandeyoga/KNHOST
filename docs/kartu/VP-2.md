# Kartu pekerjaan: memindahkan artikel yang sudah ada ke bentuk "satu artikel, beberapa pemasok"

> Paket VP-2 dari `docs/gelombang-besar/SPEK_VARIAN_PEMASOK.md` §1.6 sampai §1.8 (U01, V3). Alat saja; **belum dijalankan di data nyata**.

## 1. Pekerjaannya
id: `artikel.pindah_ke_kode_pendek` (alat, bukan tombol) dan `pemasok.samakan_antar_pt`
Kejadian usahanya: artikel yang sudah ada (CERUTY Gistex `CT-WV26000004-L-GST`) disiapkan supaya pemasok kedua bisa masuk tanpa mengubah kode varian, label, atau stoknya.

## 2. Sudah ada?
Perintah yang dijalankan: `python scripts/guardrails/verify_pintu_pekerjaan.py --cari kode`
Yang ditemukan dan mengapa bukan pekerjaan yang sama: `ganti_kode_produk.py` mengganti kode format LAMA dan mengubah kode variannya. Alat ini memendekkan kode artikel format baru
dan tidak mengubah kode varian. Mesin salinan kodenya dipakai bersama (`kode_migrasi_service._salinan_induk`, potret sebelum, pemulihan).

## 3. Pintu resminya
Fungsi di server: `services/varian_pemasok_migrasi.py` (`susun_rencana`, `terapkan`, `pindahkan`, `balikkan`, `hitungan`); pemasok antar-PT `services/kode_produk_service.py:satukan_identitas`.
Layar yang mengisi formulirnya: tidak ada untuk pemindahan (skrip `backend/scripts/varian_pemasok.py`); untuk pemasok baru, form Pemasok menawarkannya (`features/purchasing/PemasokSama.jsx`).

## 4. Siapa lagi yang memanggil
Alat ganti kode lama (`kode_migrasi_service.terapkan`): di PT yang sakelarnya menyala, artikel yang baru diganti kodenya langsung dipindahkan ke bentuk ini. Penyapu pekerjaan terhenti:
meneruskan artikel yang prosesnya mati. Komputer, HP, alat pindai, Pusat Persetujuan, lonceng, Tanya KN, impor: tidak ada.

## 5. Yang ikut berubah
Kode artikel (`sku_prefix`), dan salinannya di kain dasar artikel dan barang lain serta tarif insentif tingkat artikel: ikut berubah, ikut kembali saat dibalik.
Isian pemasok di varian: ditambah. Kode varian, nama, harga, roll, saldo, tag, label, antrean cetak, nomor dokumen, PO, jurnal: tidak disentuh (dihitung sebelum dan sesudah, INV-VP-02).
Cetakan dan dokumen lama tetap menulis kode varian yang sama. Kode artikel lama tetap bisa dicari (`kode_lama`).

## 6. Cara membatalkannya
Lewat: `varian_pemasok.py --batalkan ID --backup-ok`, satu per satu dalam urutan apa pun, atau `--batalkan-semua --backup-ok`.
Yang dikembalikan: isian artikel dan variannya seperti semula, termasuk waktu ubahnya, dan salinan kodenya di kain dasar, kain pengganti, spesifikasi R&D, dan tarif insentif. Yang **sudah diganti orang** sesudah
pemindahan (misalnya kain dasar diarahkan ke artikel lain) dibiarkan, dan alatnya menyebut apa saja. Varian baru dari pemasok yang sama disesuaikan ke bentuk lama. Ditolak bila sudah ada varian dari pemasok
kedua. Dua pemasok yang disamakan bisa dilepas selama belum ada barangnya.
Pembandingnya satu fungsi bersama alat ganti kode lama (`kode_migrasi_service.keadaan_salinan_induk`).

## 7. Cara lama yang ditutup di perubahan yang sama
Tidak ada cara lama. Artikel berkode format lama (`KNKNT0008`) tidak disentuh sampai kodenya diganti.

## 8. Angka yang terpengaruh
Tidak ada. Pembandingnya INV-VP-02 di alatnya sendiri: roll dan panjangnya per barang, PT, gudang, dan status; nilai roll per PT; saldo semua akun buku besar; isi mutasi, lot, tag, saldo stok; kode, nama, dan harga barang;
nomor semua dokumen bernomor.

## 9. Jalur tidak lancar
Dibatalkan: bagian 6. Ditolak: artikel bermasalah dilewati dan disebut sebabnya (`MASALAH`), tidak ada yang ditulis. Baru sebagian: artikel dikerjakan satu per satu, yang selesai tetap berlaku.
Diubah belakangan: harga atau warna yang diubah sesudah pemindahan tetap bertahan saat dibalik (`test_dibalik_sesudah_ada_varian_baru_dari_pemasok_yang_sama`).
Dua orang bersamaan: `test_dua_jalan_bersamaan`; penyimpanan barang di artikel yang sedang dipindahkan ditolak sebentar oleh kuncinya.
Mati di tengah: `test_mati_di_setiap_tulisan_lalu_dilanjutkan` mematikan prosesnya sebelum setiap tulisan, maju dan mundur, lalu menjalankannya lagi; hasilnya sama dengan yang tidak pernah mati. Bisa juga langsung
dibatalkan dengan `--batalkan ID --ambil-alih` (`test_mati_di_tengah_bisa_langsung_dibatalkan`). Tanpa dijalankan ulang, penyapu meneruskannya. Kuncinya tidak bisa dilepas dari layar Kunci Saga selagi setengah jalan,
dan pembatalan yang ditolak pun tidak melepasnya (`test_yang_setengah_jalan_tidak_pernah_terlepas`).
Artikel tidak rapi (kode berspasi, mutu beda dengan akhiran kodenya, pilihan warna hilang): disebut di rencana dan dilewati sendiri. Baru ketahuan di tengah: hanya artikel itu yang kembali.
Dua artikel yang akan memendek menjadi kode yang sama: keduanya disebut bentrok dan dilewati (`test_dua_artikel_berkode_pendek_sama_dilewati_utuh`).
Pesanan penjualan tersimpan selagi dipindahkan: pesanannya jadi, artikelnya kembali, dan jalan berikutnya menyelesaikan (`test_pesanan_tersimpan_selagi_artikelnya_dipindahkan`).
Stok berubah di tengah (roll terjual, pesanan masuk): hanya artikel yang sedang dipindahkan saat itu yang kembali; yang lain selesai, dan yang tertinggal didaftar di akhir
(`test_pesanan_masuk_di_tengah_hanya_menahan_artikel_yang_tersentuh`).
Data lama: kode varian tanpa akhiran mutu, varian nonaktif, pemasok grup, PO yang pemasoknya diketik, barang khusus `MTO-`, artikel tanpa varian: ada di datanya. Bulan sudah ditutup: tidak ada jurnal.

## 10. Yang belum pasti
Keputusan yang diambil dan bisa diubah pemilik:
1. **Yang menentukan hitungan artikelnya sendiri.** Beda → artikel itu dikembalikan. Yang berubah di luar artikelnya selagi alat berjalan hanya disebut, karena alat ini tidak menulis stok, uang, atau dokumen.
   Sesudah selesai, jalankan lagi: hanya yang tertinggal yang dikerjakan. Tetap lebih baik saat gudang tidak bekerja, supaya tidak ada yang tertinggal.
2. **Yang dibandingkan lebih banyak dari §1.8**: semua akun buku besar, bukan hanya persediaan, dan semua nomor dokumen.
3. **Barang campur dihitung dari PO yang sah dan Barang Masuk Manual yang terposting.** Pemasok yang diketik dianggap sama bila namanya sama dengan pemasok barangnya.
4. **Dua baris pemasok disamakan oleh orang, satu per satu.** Nama atau NPWP sama hanya menjadi tawaran. Kode yang sudah dipakai barang tidak bisa diganti, jadi baris itu yang harus menjadi yang utama; bila kedua kodenya
   sudah dipakai, keduanya tetap dua pemasok.
5. **Tawaran "perusahaan yang sama" di form Pemasok hanya muncul di PT yang sakelarnya menyala**, dan hanya untuk pemasok baru. Yang sudah ada disamakan lewat alat (`--tautkan`), sebaiknya sebelum sakelarnya dinyalakan.
6. **Nilai sebelum dipindahkan disimpan di koleksi sendiri (`pindah_pemasok`)**, bukan di barang dan artikelnya, supaya tidak ikut terkirim ke layar. Bila koleksi itu dihapus, artikelnya tidak bisa dibalik lagi.
7. **Kotak cari artikel tetap mengenal kode pemasok** ("GST", "-L-") dan kode artikel yang lama. Bagi yang tidak boleh melihat pemasok, keduanya tidak menemukan apa pun, sama seperti sebelumnya.
8. **Sakelarnya ditandai tidak dipakai** sampai VP-3, VP-4, dan VP-5 terpasang; yang membukanya cukup menghapus `status` di `config_catalog_katalog.py`. Sesudah itu masih ditolak selama PT itu punya artikel
   berkode panjang, dan kalimatnya menyebut berapa artikel dan apa yang dijalankan. Artikel berkode format lama tidak menahan.
9. **Stok yang berubah selagi artikel dibatalkan bukan kegagalan**: artikelnya sudah kembali dan alat ini tidak menulis stok. Perubahannya disebut saja.
10. **Artikel mirip**: jenis kain, tahap, dan satuannya sama, lalu nama yang satu termuat di nama yang lain atau kemiripannya 86% ke atas. Daftarnya boleh kepanjangan; yang menentukan MD.

Yang keliru atau kurang di spesifikasi:
* §1.8 langkah A "pemeriksa kembar tidak mengenalinya selagi setengah jalan" benar, tetapi tidak terjadi: semua penyimpan varian memakai kunci artikel yang sama.
* Teks pemasok di satu barang bisa diganti lewat API tanpa mengganti kodenya. Sesudah dipindahkan, teksnya disamakan dengan pemasok artikelnya, dan menggantinya ditolak.

Belum dikerjakan di sini: kode cadangan `000` untuk stok yang pemasoknya tidak diketahui (§1.6d; dipakai opname dan pendaftaran awal, jadi bersama VP-5), dan pemasok berbeda per baris varian di alat ganti kode lama
(sekarang satu pemasok per artikel; varian dari pemasok lain ditambahkan sesudahnya).

## 11. Cara memakainya (atas perintah pemilik)
```bash
bash deploy/backup.sh                                                    # cadangan dulu, saat gudang tidak bekerja
python backend/scripts/varian_pemasok.py --rencana --keluaran /tmp/vp    # baca rencana.xlsx; selesaikan yang bermasalah; serahkan lembar "Artikel mirip" ke MD
python backend/scripts/varian_pemasok.py --tautkan UTAMA SALINAN --backup-ok     # untuk pemasok antar-PT yang memang sama
python backend/scripts/varian_pemasok.py --terapkan --artikel ID --backup-ok     # satu artikel dulu, lihat hasilnya di Induk & Varian
python backend/scripts/varian_pemasok.py --terapkan --backup-ok --keluaran /tmp/vp
python scripts/verify_data_integrity.py --only varian_pemasok
```
Alatnya mati di tengah: artikel itu tetap terkunci. Teruskan dengan `--terapkan --artikel ID --backup-ok --ambil-alih`, atau kembalikan dengan `--batalkan ID --backup-ok --ambil-alih`. Pastikan dulu alatnya memang
sudah mati, bukan masih berjalan di jendela lain.

**Sebelum kembali ke versi aplikasi yang lama:** `python backend/scripts/varian_pemasok.py --batalkan-semua --backup-ok`, dan pasang versi lama hanya bila tertulis "Aman" (sakelarnya juga harus mati di semua PT). Versi lama tidak mengenal artikel berkode
pendek: varian yang dibuatnya lahir tanpa pemasok. Jalankan selagi versi baru masih terpasang, karena alatnya ada di versi itu. Penandanya `migrations` `pindah_pemasok_varian`; server versi baru menulisnya di log setiap
menyala dan di kartu pengaturan sakelarnya.

Sakelarnya baru dinyalakan sesudah VP-3, VP-4, dan VP-5 terpasang. Selama masih mati, artikel yang dibuat sesudah pemindahan lahir berkode panjang; jalankan `--terapkan` sekali lagi sebelum sakelarnya dinyalakan.

## 12. Bukti di salinan data contoh
Data contoh ditambah tiruan opname 22 Des (CERUTY Gistex `CT-WV26000004-L-GST`, 29 warna, 213 roll, tanpa harga beli) dan empat artikel yang dibuat lewat aplikasi: 8 artikel, 46 varian,
243 roll. Tidak ada data nyata yang dibaca atau ditulis.

| Langkah | Hasil |
|---|---|
| `--rencana` | 280 koleksi sama persis, tidak ada yang ditulis |
| `--terapkan` | 8 dipindahkan, 0 gagal; hitungan INV-VP-02 sama persis. Yang berubah hanya `products` (46), `product_templates` (8), catatan audit, `pindah_pemasok` (54), dan penandanya |
| `--terapkan` sekali lagi | 8 dilewati; semua koleksi sama persis |
| `--batalkan` kedelapannya | Semua koleksi sama persis dengan sebelum dipindahkan, kecuali catatan audit |
| Dibatalkan semua sesudah dipakai bekerja (pesanan, barang masuk, turun mutu, harga, warna baru, impor) | Isinya sama dengan bekerja tanpa pernah dipindahkan. Pesanan yang lahir di antaranya tetap menyimpan kode artikel saat itu di potret komisinya |
| `--terapkan` CERUTY selagi 16 pesanan, 15 barang masuk, dan 6 turun mutu tersimpan | Semua dokumen itu jadi. Alatnya melihat stok berubah dan mengembalikan artikelnya; dijalankan lagi saat sepi selesai, dan pesanannya tidak berubah |
| `--terapkan` 404 artikel, satu pesanan masuk di tengah | 404 selesai, tidak ada yang kembali atau tertinggal; pesanannya jadi, dan perubahannya di luar artikel itu disebut di akhir |
| Sakelar masih mati, 31 langkah tulis sesudah pemindahan | Jawaban dan dokumen yang lahir sama, termasuk impor Barang Masuk Manual dan CSV. Yang beda: mengganti teks pemasok satu barang kini ditolak |
| Sakelar masih mati, 1.595 jawaban baca sesudah pemindahan | Yang berubah hanya kode artikelnya yang menjadi pendek, isian pemasoknya, dan contoh pemakaian kode di halaman pemasok. Sepuluh jawaban lain berisi umur dalam menit atau hari, jam cetak, dan jumlah catatan, yang memang berganti tiap jalan |

