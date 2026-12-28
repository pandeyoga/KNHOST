# Kartu pekerjaan: satu artikel untuk satu kain, pemasok berbeda menjadi varian berbeda

> Paket VP-1 dari `docs/gelombang-besar/SPEK_VARIAN_PEMASOK.md` (U01, V1 sampai V3, D1 sampai D7). Sakelar `katalog.pemasok_kedua` per PT, bawaannya **mati**.

## 1. Pekerjaannya
id: `artikel.buat` dan `varian.buat`
Kejadian usahanya: kain yang sama dibeli dari pemasok kedua, dan barangnya tetap satu artikel dengan warna bernomor sama.

## 2. Sudah ada?
Perintah yang dijalankan: `python scripts/guardrails/verify_pintu_pekerjaan.py --cari varian`
Yang ditemukan dan mengapa bukan pekerjaan yang sama: pekerjaannya sama. Pembuat varian yang ada (`generate_variants`, `save_product`) tetap dipakai; yang baru hanya siapa
pemasok variannya. Tidak ada alamat simpan baru; dua isian baru (`supplier_id`, `asal`) di `POST /product-templates/{id}/generate-variants` dan `POST /products`.

## 3. Pintu resminya
Fungsi di server: `services/varian_pemasok_service.py` (memilih, mendaftarkan, dan memastikan varian pemasok), di atas penyusun kode `services/kode_produk_service.py`.
Layar yang mengisi formulirnya: Induk & Varian: `FamilyForm.jsx` (artikel), `GenerateVariants.jsx` dan `VariantEditor.jsx` (varian), pemasoknya `PemasokVarian.jsx`.

## 4. Siapa lagi yang memanggil
Komputer dan HP: layar yang sama. Impor master CSV dan impor Barang Masuk Manual: pembuat yang sama, dengan pemasok dari berkasnya. Ganti mutu roll: membuat varian mutu lain milik
pemasok yang sama. ACC spesifikasi R&D: memakai satu-satunya pemasok artikel. Alat ganti kode lama: tidak berubah. Alat pindai, lonceng, Pusat Persetujuan, Tanya KN, tugas
otomatis: tidak ada yang membuat varian.

## 5. Yang ikut berubah
Kode artikel baru menjadi pendek bila sakelarnya menyala: ikut berubah. Kode varian, label, tag, dokumen, stok, harga pokok, jurnal: tidak disentuh.
Nama barang dan label varian: tidak pernah memuat pemasok. Jawaban untuk yang tidak boleh melihat pemasok: daftar pemasok dibuang, kode varian tetap disamarkan.

## 6. Cara membatalkannya
Lewat: menonaktifkan variannya (Data SKU), seperti sekarang. Varian yang belum pernah dipakai boleh dihapus permanen.
Yang dikembalikan: tidak ada stok atau uang. Nomor warna dan nomor versi pemasok tidak dipakai ulang.

## 7. Cara lama yang ditutup di perubahan yang sama
Pola kode yang ditulis sendiri di `grade_variant_service.py`, `bmm_import_service.py`, `rfid_label_template.py`, `kode_migrasi_service.py`, dan `rollLabels.js` diarahkan ke satu
penyusun. "Kode artikel baru = pemasok baru" tetap jalan selama sakelarnya mati, karena VP-3 sampai VP-5 harus menyala bersamaan.

## 8. Angka yang terpengaruh
Tidak ada. Stok, penjualan, dan harga pokok tetap dihitung per kode barang.

## 9. Jalur tidak lancar
Dibatalkan, ditolak: penolakan (pemasok tanpa kode singkat, pemasok kedua belum dibuka, nama warna sudah dipakai) terjadi sebelum nomor dan pemasok tercatat (`test_VP1_varian_pemasok.py`).
Baru sebagian: pemasok kedua boleh punya sebagian warna saja.
Diubah belakangan: pemasok dan asal varian tidak bisa diganti (409); formulir yang tidak mengirimnya tidak menghapusnya.
Dua orang bersamaan: `tests/test_bp_VP1_varian_pemasok_serentak.py` di MongoDB asli. Delapan pembuat → satu varian; tiga pemasok serentak → nomor versi 1, 2, 3 dan nomor warna sama.
Mati di tengah: pemasok tercatat di artikel sesaat sebelum variannya ditulis. Bila mati di antaranya, pemasok tanpa varian tidak dihitung sebagai pemasok kedua dan dipakai lagi saat diulang.
Kunci artikelnya tertinggal seperti pembuatan varian selama ini, dan dilepas di Pengaturan › Kunci Saga. Kunci saat menambah warna baru dilepas sendiri oleh penyapu.
Data lama: artikel yang kodenya memuat pemasok berperilaku seperti sebelumnya sampai dipindahkan (VP-2).
Bulan sudah ditutup: tidak ada jurnal.

## 10. Yang belum pasti
Keputusan yang diambil dan bisa diubah pemilik:
1. **Tanda artikel "pemasok di varian" adalah daftar `pemasok` di artikelnya**, bukan bentuk kodenya. Alasannya: di antara langkah A dan B pemindahan, kodenya masih panjang tetapi variannya sudah
   memuat pemasok.
2. **`kelompok_jual` memakai id artikel**, bukan kodenya (`ptpl_x:023`), supaya kuncinya tidak berubah saat kode artikel dipendekkan. Satu kunci untuk satu warna.
3. **Batas 300 warna hanya untuk artikel yang pemasoknya di varian.** Artikel lama tetap 50, karena selama sakelar mati kelakuannya harus sama persis. (Spesifikasi §1.3 menaikkannya untuk semua.)
4. **Asal pemasok baru diisi dari data pemasoknya** dan masih bisa diganti saat memilih. Sesudah tercatat di artikel, tetap.
5. **Nama warna tidak boleh memuat nama atau kode pemasok** ("43 Suritex"). Nama warna dibaca sales dan pelanggan; tanpa aturan ini penyamarannya bocor lewat ketikan. Tidak ada di spesifikasi.
6. **Kode artikel lama tetap bisa dicari** hanya untuk artikel yang dipindahkan, supaya pencarian artikel lain tidak berubah.

Yang keliru atau kurang di spesifikasi, dan yang dikerjakan:
* §1.2 menyebut `kode_baru` di semua artikel kode baru. Ditulis hanya di artikel berkode pendek, karena kode panjang sudah unik lewat pemasoknya dan menambahnya mengubah jawaban server.
* §1.2 menyisakan `supplier_id`, `supplier`, dan `origin` di artikel. Di artikel berkode pendek ketiganya tidak ada, supaya tidak mungkin dibaca untuk membeli.
* §0 nomor 2 (roll Gistex pindah ke B milik Suritex) juga terjadi lewat pembuat varian mutu: varian B yang baru mewarisi pemasok ARTIKEL, bukan pemasok varian asalnya. Ikut dibetulkan.
* Peringatan "beda pemasok" di PO dan penerimaan, dan peringatan mitra makloon, membaca pemasok artikel. Sekarang membaca pemasok variannya (`kode_produk_service.pemasok_barang`).
* Impor Barang Masuk Manual mencari artikel lewat pemasok artikel. Tanpa perubahan di sini, artikel yang sudah dipindahkan tidak ditemukan dan impor membuat artikel kembar.

Belum dikerjakan di sini: `color_library.supplier_variants` belum mencatat `versi_pemasok`, jadi "Pemasok 1" di Pustaka Warna masih dihitung per warna untuk baris tanpa nomor itu (VP-8 yang menulisnya).

## 11. Untuk paket berikutnya
Semua di `services/varian_pemasok_service.py` kecuali disebut lain. "Artikel bersumbu pemasok" = `catalog_rules.pemasok_di_varian(artikel)`.

| Untuk | Fungsi | Isinya |
|---|---|---|
| Semua | `dibuka(entity_id)` | Sakelar per PT. Satu-satunya pembaca `katalog.pemasok_kedua` |
| Semua | `kelompok_jual(barang)` | Kunci kelompok satu warna, selalu terisi, boleh dikirim ke layar mana pun. Barang di artikel lama menjadi kelompoknya sendiri (`satu:<id>`), jadi tidak perlu cabang. Layar yang menampilkan mutu mengelompokkan menurut kunci ini **ditambah** mutunya |
| VP-3 | `saudara_versi(barang, proj)` | Di server: semua versi satu warna dan mutu, urut `versi_pemasok`. `products.kelompok_jual` berindeks (`ix_kelompok_jual`) |
| VP-3 | `products.versi_pemasok` | 1, 2, 3: tetap untuk satu pemasok di seluruh artikel, dan boleh dikirim ke sales ("Versi 2") |
| VP-3 | Layar: `sebutanPemasok(artikel, varian)` di `features/catalog/kodeProduk.js` | Nama pemasok, atau "Versi 2" bagi yang tidak boleh melihatnya |
| VP-4 | `kode_produk_service.pemasok_barang(barang, artikel, pemasok)` | Pemasok satu barang beserta identitasnya; satu-satunya tempat yang memilih antara varian dan artikel lama |
| VP-4 | `identitas_varian(barang)`, `kode_produk_service.identitas_pemasok(baris)` | Dibandingkan identitasnya, bukan id barisnya |
| VP-4, VP-5, VP-8 | `pastikan(artikel_id, warna, mutu, pemasok_id, actor=, entity_id=, asal=)` | `{produk, dibuat}`. `warna` = kode pilihan ("sama dengan warna …") atau `{label: …}` untuk warna baru; tidak pernah dicocokkan dari namanya. Aman dipanggil bersamaan |
| VP-5 | `artikel_dari_pemasok(identitas)` | Saringan artikel yang punya varian dari pemasok ini, artikel lama dan baru |
| VP-5 | `cari(artikel_id, kode_warna, mutu, identitas)` | Varian yang sudah ada, atau kosong |
| Semua | `artikel.pemasok[].awalan` | Kode varian pemasok itu sebelum nomor warna (`CT-WV26000004-L-GST`); dipakai kotak cari (`kode_produk_service.cabang_kode_artikel`, `untuk_dicari`) |
| VP-4, VP-5 | `kode_produk_service.pemasok_kembar`, `satukan_identitas` (VP-2) | Perusahaan yang sama di buku PT lain: satu identitas, satu kode, satu varian |

Yang perlu diketahui pemakainya:
* **VP-3**: `variants.js` masih menggabung varian menurut isi labelnya, dan label dua pemasok memang sama. Penggabungan itu harus diganti `kelompok_jual` sebelum sakelarnya menyala.
* **VP-4**: varian mutu B dan BS mewarisi pemasok varian asalnya. Barang khusus `MTO-`/`BSK-` tidak punya sumbu pemasok.
* **VP-5**: impor Barang Masuk Manual sudah menemukan artikel berkode pendek milik pemasok yang **sudah** tercatat. Pemasok kedua masih menjadi artikel baru; mengubahnya cukup di `_cari_induk`. Warna
  bernama sama dari pemasok lain belum ditanyakan di sana (`_opsi_warna` mencocokkan nama).
* Kunci varian (`variant_key`) hanya dikirim kepada yang berhak melihat semua atribut barang. Layar mengenali barang dari `id`, dan kelompoknya dari `kelompok_jual`.
* Pesan galatnya: `PEMASOK_WAJIB`, `PEMASOK_KEDUA_BELUM_DIBUKA`, `ARTIKEL_KODE_PANJANG`, `NAMA_WARNA_DIPAKAI` (memuat `warna` = kode pilihan yang kembar), `NAMA_WARNA_MEMUAT_PEMASOK`, `ASAL_WAJIB`.

## 12. Bukti selama sakelar mati tidak ada yang berubah
Kode lama (`89663977`) dan kode ini dijalankan bergantian di basis data yang sama: data contoh ditambah tiruan opname 22 Des (CERUTY Gistex `CT-WV26000004-L-GST`, 29 warna, 213
roll, tanpa harga beli; Suritex; Budi Agung; Jae Hyun).

| Yang dibandingkan | Hasil |
|---|---|
| 1.595 jawaban baca (655 alamat sebagai admin, 188 alamat yang memuat barang sebagai sales dua PT, MD, admin gudang, admin PT lain), termasuk pencarian dengan kode lengkap, sebagian, dan kode pemasok, berkas Excel dan PDF, label, RFID, dan POS | Sama. Yang beda hanya 8 alamat yang juga beda antara dua jalan kode LAMA (umur dalam menit, jam cetak) |
| 31 langkah tulis: artikel baru, ganti isian, buat kombinasi, SKU ganda, harga, impor CSV, impor Barang Masuk Manual sampai jadi draf, dua kali turun mutu, label | Jawaban sama; semua dokumen yang lahir atau berubah di 15 koleksi sama isinya |
| 21 layar katalog di komputer dan HP, admin dan sales: daftar, artikel, informasi, Buat kombinasi, SKU baru, form artikel | Teksnya sama (layar pembandingnya sedikit lebih tua, jadi lebar tertulis "1.48" bukan "1,48"). Dua layar sales tidak sempat dibandingkan karena layar lamanya habis waktu |

Yang sengaja tidak sama: satu kunci baru di Pusat Pengaturan (sakelarnya sendiri).
