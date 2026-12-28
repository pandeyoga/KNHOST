# Kartu pekerjaan: Susunan gudang, Perkiraan Hasil Jadi, dan sisa kerapian gudang

> Permintaan pemilik 28 Des 2026, catatan T-37, T-38, T-40 (`docs/gelombang-besar/CATATAN_TAMPILAN_28DES.md`): "ini seperti belum selesai", "tidak rapih",
> "uinya masih buruk", "masih flat". T-39 (Produksi Sendiri) dijawab U04. Pemeriksa: INV-UI-13/14/17/18/19, INV-GUDANG-MENU-01, INV-RAK-01.

## 1. Pekerjaannya
id: `gudang.susun` dan `penempatan_rak.tetapkan` (sudah ada). Tidak ada pekerjaan baru: layarnya disusun ulang.
Kejadian usahanya: orang gudang ingin tahu apa yang ada di rak mana, menaruh atau memindah roll, dan menambah rak. Bagian pembelian ingin tahu berapa kain yang
akan kembali dari mitra dan berapa bahan yang harus disiapkan.

## 2. Sudah ada?
Perintah yang dijalankan: `python scripts/guardrails/verify_pintu_pekerjaan.py --cari rak`, `--cari makloon`; pencarian `bin_id`, `place_roll`, `label rak`, `faktor`.
Yang ditemukan dan mengapa bukan pekerjaan yang sama: pintunya sama dan dipakai apa adanya.
- Menaruh roll: `POST /inventory/putaway` (`location_service.putaway_roll`). Menyusun rak: `PUT /warehouses/{id}/structure`.
- Isi bin: `GET /inventory/rolls` dengan `bin_id`. Letak satu barang: `GET /inventory/roll-groups`, ditambah satu tingkat `address` (jumlah per alamat).
- Label rak belum ada (GD-113). Yang dipakai pencetak label roll di peramban (`utils/rollLabels.js`): QR berisi kode kotak, kode yang sudah dibaca HP dan alat pindai.
- Hitungan makloon: `makloon_order_service.step_forward_estimate` (mesin SPK, memakai `makloon_hasil_service`) dan posisi di mitra `makloon_wip_service`. Tidak ada rumus baru.

## 3. Pintu resminya
Fungsi di server: `services/location_service.py` (`putaway_roll`, `save_warehouse_structure`, `warehouse_locations`); `services/makloon_perkiraan_service.py`
(`berjalan`, `kebutuhan`, `dari_bahan`, `perkiraan_jadi`).
Layar yang mengisi formulirnya: Gudang & Logistik › Lokasi Rak; Pembelian › Pengadaan › Perkiraan Hasil Jadi.

### Susunan layar Lokasi Rak
Istilah di layar (28 Des): **Zona, Rak, Tingkat, Kotak**. Di data: `zones` › `racks` › `levels` › `bins`; susunan lama menyimpan `bins` langsung di rak (satu tingkat).
```
 tab  : Susunan gudang | Stok per rak | Simpan antar gedung | Antrean potong          gudangnya dipilih di bilah atas saja
 +- cari roll, barang, atau kotak   [Semua PT]                                                     [Tambah rak] --+
 +- kiri: zona dan raknya -----+- kanan: yang dipilih ----------------------------------------------------------+
 | Belum punya rak   1.962     | ZONA   = semua raknya sebagai gambar kecil, tiap titik satu kotak                 |
 | Alamat tak terdaftar (bila  | RAK    = tampak depan: baris = tingkat dari bawah ke atas, kotak dengan jumlah    |
 |   ada)                      |          roll dan sisa tempatnya                                                  |
 | Zona W            7.876     | KOTAK  = di bawah gambarnya: daftar roll, PT pemilik, Pindah, Taruh roll di sini   |
 |   Rak W01  880  ######      | CARI   = di kotak mana saja barangnya; kotak yang cocok ditandai di gambar        |
 | Seluruh rak  175 dari 221   |                                                                                   |
 +-----------------------------+-----------------------------------------------------------------------------------+
```
Tidak ada kartu angka: tiap angka sekali saja, di daftar zona. Tiga keadaan kosong dibedakan: gudangnya belum berisi roll, semua roll sudah punya rak, rak belum dibuat.
HP: daftar zona dan rak dulu, lalu yang dipilih menggantikannya. Pindai kode kotak lalu Enter membuka kotaknya; di Taruh roll di sini rollnya dipindai berturut-turut.

### Peta gudang (pemilik, 28 Des: "mapping dari gudang visualnya dengan rak raknya beserta level levennya") — menunggu bentuknya disetujui
Pusat layarnya nanti denah: zona, rak di tempatnya, dan tampak depan rak yang ditekan. **Belum dikerjakan**; yang sudah ada baru tampak depan rak.
Data yang ada: zona, rak, tingkat, kotak, dan kotak tiap roll. Data yang belum ada:
- letak (x, y), arah hadap, dan ukuran rak; ukuran ruang, pintu, dan lorong. Tidak ada kolomnya di mana pun;
- batas isi: di data contoh hanya 10 dari 705 kotak bertingkat yang punya. Tanpa batas, penuh dan sebagian tidak bisa dibedakan;
- tingkat: 9 dari 12 gudang di data contoh masih memakai susunan lama tanpa tingkat.
Usul mengisi letaknya: denah dibuat otomatis (tiap zona satu blok, rak berderet menurut nomornya), lalu Admin Gudang menggeser yang tidak cocok. Yang belum digeser tetap
otomatis, jadi tidak ada denah kosong. Perlu kolom letak baru per rak.
Kotak tanpa batas isi tidak pernah diberi warna penuh; yang tampil jumlah rollnya. Batasnya diisi sekaligus untuk satu rak atau satu zona lewat "Isi batasnya".
**LAK**: roll nanti membawa LAK, tingkat di atas lot, satu per pengiriman. Isi kotak dan pencarian di peta disiapkan untuk menampilkannya; kolomnya belum ada sekarang.

### Susunan layar Perkiraan Hasil Jadi
```
 angka: Order berjalan | Masih di mitra | Lewat janji | Hasilnya kurang                         (ditekan = saringan)
 +- Order makloon yang sedang berjalan --------------------------+ +- Hitung bahan ------------------+
 | cari                                                          | | [Butuh bahan berapa][Jadinya berapa]|
 | Order, mitra | Hasilnya | Dikirim | Perkiraan | Kembali, sisa | | barang, jumlah + satuannya    |
 | ...                                                           | | barang jadi 1.000 yard           |
 +---------------------------------------------------------------+ |   Celup, susut 5%                |
   layar di bawah 1280: Hitung bahan di atas, daftarnya di bawah   | greige 1.053 yard, ada 500       |
                                                                   | benang 239,8 kg, kurang 120      |
                                                                   +----------------------------------+
 sesudah satu barang dihitung: rincian sumber bahannya (stok, di mitra, PO) dan langkahnya, seperti sebelumnya.
```

### Dibandingkan dengan tiga layar yang sudah rapi
| Yang dilihat | Produk & Varian | Meja Gudang | Harga Pokok Stok | Dipakai di sini |
|---|---|---|---|---|
| Pindah isi halaman | tab di bilah putih | sama | sama | sama; tab kedua menempel di kepala kartu |
| Daftar dan rincian | kiri daftar, kanan rincian menempel | kiri antrean 296 px, kanan isinya | satu tabel | kiri zona dan rak 280 px, kanan gambarnya |
| Baris terpilih | latar biru muda, garis biru di kiri | sama | sama | sama |
| Tombol utama | satu, di bilah | satu, di kaki rincian | satu, di bilah | satu per kartu |
| Kosong | satu bentuk dengan tombol | sama | sama | sama |
| Warna keadaan | lencana | lencana | lencana | warna lencana yang sama untuk kotak rak, selalu disertai tulisannya |

### Yang ada di layar lama dan letaknya sekarang
| Di layar lama | Sekarang |
|---|---|
| Pemilih gudang di layar | bilah atas saja; selama bilah atas menampilkan beberapa gudang, layarnya menampilkan daftar gudang beserta isinya, dan menekannya = memilihnya di bilah atas |
| Empat kartu angka | daftar zona di Susunan gudang, sekali saja |
| Belum ditempatkan: antrean, halaman, unduh, saran, pengecualian kapasitas | Susunan gudang › Belum punya rak; beberapa roll atau satu kedatangan sekaligus |
| Stok per alamat (per satuan, per keadaan, per PT, dalam perjalanan) | Stok per rak |
| Isi bin: cari, saring terisi/kosong/penuh, terpakai, jumlah kain, aturan | Stok per rak, saringan keadaan kotak; dan gambarnya |
| Tambah, ganti nama, hapus zona, rak, tingkat, bin | Tambah rak (sekaligus banyak) dan Ubah di zona, rak, atau kotak |
| Kapasitas per bin | Ubah kotak, Ubah rak, atau Isi batasnya untuk satu rak atau zona |
| Aturan isi di tiap tingkat (fungsi, bentuk simpan, kategori, grade, jenis kain, artikel, PT, satu barang/lot) | jendela Ubah masing-masing |
| Pindah bin ke tingkat lain, dengan alasan bila berisi | Ubah kotak |
| Alamat tak terdaftar | Susunan gudang, baris di daftar zona (hanya bila ada) |
| Simpan antar gedung, Antrean potong | tabnya tetap |

## 4. Siapa lagi yang memanggil
Aplikasi HP petugas gudang (Rak) dan alat pindai memakai `POST /inventory/putaway` yang sama, jadi penjagaannya ikut. Terima barang, terima pindah gudang, koreksi roll:
`place_roll` yang sama. Data Gudang (`PATCH /warehouses`) menyimpan zona lewat `save_warehouse_structure`. Saran Beli, Tanya KN, dan lonceng: tidak berubah.

## 5. Yang ikut berubah
Menaruh atau memindah roll: letaknya dan satu mutasi berjumlah 0. Stok, uang, jurnal, cetakan: tidak berubah. Label rak: dicetak dari peramban, tidak menulis data.
Perkiraan Hasil Jadi hanya membaca.

## 6. Cara membatalkannya
Lewat: roll dipindah lagi ke bin asalnya; susunan diubah lagi. Bin yang berisi atau dipakai tugas tidak bisa dihapus.
Yang dikembalikan: letaknya saja, dengan mutasi baru.

## 7. Cara lama yang ditutup di perubahan yang sama
`StructureEditor.jsx` (semua zona sebagai isian yang selalu terbuka) dan `PutawayQueue.jsx` (antrean dengan dialog satu per satu). Alamat: tidak ada yang ditutup.

## 8. Angka yang terpengaruh
Jumlah roll per bin, belum punya rak, dan sisa tempat: satu bacaan (`warehouse_locations`), semua PT, karena raknya dipakai bersama. Saringan PT hanya menyorot milik PT
itu di dalamnya. Perkiraan dan kebutuhan bahan: faktor langkah dari mesin SPK.

## 9. Jalur tidak lancar
| Kejadian | Yang terjadi | Uji |
|---|---|---|
| Dua orang menaruh ke tempat terakhir | satu masuk, yang lain diberi tahu penuh | R6 |
| Kotak dihapus tepat saat roll ditaruh | salah satu ditolak; tidak ada roll di alamat yang sudah tidak ada | R5 |
| Dua orang mengubah susunan | dipasang di susunan terbaru; bagian yang sama tidak ditimpa | R4, `gudang2SusunanGudang` |
| Roll sedang dipindah gudang atau sudah dikirim | ditolak dengan nomor perpindahannya | R2 |
| Menaruh banyak roll, sebagian gagal | yang berhasil tidak dikirim ulang; yang gagal tetap di jendela dengan sebabnya | `gudang2SusunanGudang` |
| Roll dipindah orang lain sejak layarnya dibuka | ditanya dulu, tidak terseret | `seen_bin_id` |
| Barang tanpa rute | mengikuti urutan order terakhirnya, atau bahannya dipilih sendiri | K3 sampai K5 |

## 10. Yang belum pasti
- Bentuk peta gudang dan cara mengisi letak raknya (lihat Peta gudang di atas). Menunggu pemilik.
- Aplikasi HP petugas gudang menulis "Rak A-01" untuk satu kotak. Belum diganti supaya kata yang sudah dihafal petugas tidak berubah tanpa ditanya.
- Antrean potong tetap di sini; pindahnya ke Cutting (A29) bukan bagian paket ini.
- Kebutuhan bahan yang "kurang" dihitung per bahan: butuh dikurangi stok tersedia. Yang sedang di mitra dan yang sudah dipesan tampil di rinciannya, tidak ikut dikurangkan.
