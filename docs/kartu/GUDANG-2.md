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
Alamat rak (pemilik, 28 Des): **baris dan nomor rak**, mis. A-01. Di data: `zones` = baris, `racks` = rak. Tingkat (`levels`) dan kotak (`bins`) pilihan: hanya tampil di
rak yang memang dibagi. Rak biasa punya satu `bin` di dalamnya, dan itulah yang dicatat di roll. Data lama yang bertingkat atau memakai susunan lama tetap terbaca.
```
 tab  : Denah gudang | Stok per rak | Simpan antar gedung | Antrean potong              gudangnya dipilih di bilah atas saja
 +- cari roll, barang, atau rak   [Semua PT]                                                       [Tambah rak] --+
 +- kiri: denah ------------------------------------+- kanan: yang ditekan -------------------------------------+
 | Gudang Woven   17 dari 22 rak terisi [Atur denah]| Belum punya rak: kedatangan (GRN, PO, jumlah roll), lalu   |
 | Belum punya rak                         31 roll >|   rollnya. Menekan satu kedatangan memilih semua rollnya.   |
 | Baris A                                          | Rak A-03: 22 dari 30 roll. [Cetak label][Ubah rak]          |
 |  [A-01 96%][A-02 60%][A-03 73%][A-04 30%] ...    |   [Taruh roll di sini], daftar roll dengan centang          |
 | Baris B                                          | Rak bertingkat: tampak depannya dulu, lalu isi satu kotak   |
 |  [B-01 10%][B-02 0]...        [Pintu masuk]      | Nama baris: semua raknya, Ubah baris, Batas isi             |
 | Kosong . Kurang dari separuh . Separuh lebih ... | Cari: di rak mana saja; raknya dilingkari di denah          |
 +--------------------------------------------------+-------------------------------------------------------------+
```
- Letak rak disimpan di `racks[].pos` { x, y } dan tanda (pintu, area muat) di `warehouses.denah_tanda`, lewat pintu susunan yang sama. Yang belum digeser diatur
  otomatis menurut nomornya. Pengirim lama yang tidak mengenal letak tidak menghapusnya.
- Atur denah (Admin Gudang, di komputer): geser satu rak, satu baris lewat namanya, atau tanda; juga dengan tombol panah. Dijatuhkan di atas rak lain = bertukar tempat.
- Mengganti kode rak yang berisi ikut mengganti kode yang tercatat di rollnya (juga di opname yang belum disetujui, pendaftaran awal, dan draf barang masuk). Letaknya
  tidak berubah. Saat versi ini pertama kali menyala, kode di roll lama disamakan sekali, di latar, sesudah aplikasi bisa dipakai.
- Setiap penggantian berjejak sebelum ditulis, di `location_migrations` (`jenis` "kode_rak"): gudang, rak, kode lama, kode baru, jumlah, roll yang mana, waktu, dan siapa
  ("penyalaan pertama" untuk yang dilakukan sistem saat pertama menyala). Mengembalikannya: `location_service.kembalikan_kode_rak(jalan, oleh)`, boleh satu gudang saja;
  nomor `jalan` tertulis di log dan di jejaknya. Rak yang dikembalikan tidak ditimpa lagi sampai kodenya diganti di Ubah rak.
- Rak yang di susunannya tanpa kode tidak menghapus kode di rollnya; jumlah roll yang dilewati ditulis di log.
- Warna hanya dari batas isi. Tanpa batas: jumlah rollnya saja, tidak pernah berwarna penuh. Batas diisi sekaligus untuk satu rak, satu baris, atau seluruh gudang.
- Satu angka satu tempat: tidak ada kartu angka. Tiga keadaan kosong dibedakan: gudang belum berisi roll, semua roll sudah punya rak, rak belum dibuat.
- HP: denah dulu, lalu rincian menggantikannya. Pindai kode rak lalu Enter membuka raknya; di Taruh roll di sini rollnya dipindai berturut-turut. Petugas gudang punya
  layar pindai sendiri, dengan tombol Lihat denah gudang.
- Banyak roll ke beberapa rak: dibagi rata sebatas tempat kosongnya, bisa diubah, dan tiap rak menyebut roll mana saja (menurut nomornya) yang masuk ke sana.

**LAK**: roll nanti membawa LAK, tingkat di atas lot, satu per pengiriman. Isi rak dan pencarian di denah disiapkan untuk menampilkannya di samping lot; kolomnya belum ada
sekarang. **Pindah antar gudang dari satu kedatangan** (dokumen keluar dan masuk) dirancang terpisah dan tidak ada di sini.

### Jendela yang tertutup tabel (disetujui pemilik, 28 Des: "ya ini perbaiki")
Jendela Tahan roll dibuka dari kolom Aksi yang menempel, digambar di dalam sel itu, dan tertutup kepala tabelnya. Dibetulkan di sumbernya untuk semua jendela: digambar di
luar isi halaman lewat `components/JendelaPortal.jsx`. Klik di dalamnya tidak membuka rincian baris; Esc, Kembali di HP, fokus, dan "Buang isian?" tetap. Uji lama membaca
layar lewat wadahnya sendiri, jadi di uji jendela digambar di tempatnya (`src/setupTests.js`); letak aslinya diuji di dua berkas dan di peramban (`scripts/ui/uji_lapisan.js`).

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
| Daftar dan rincian | kiri daftar, kanan rincian menempel | kiri antrean 296 px, kanan isinya | satu tabel | kiri denah, kanan isi rak yang ditekan |
| Baris terpilih | latar biru muda, garis biru di kiri | sama | sama | sama; di denah dilingkari |
| Tombol utama | satu, di bilah | satu, di kaki rincian | satu, di bilah | satu per kartu |
| Kosong | satu bentuk dengan tombol | sama | sama | sama |
| Warna keadaan | lencana | lencana | lencana | lencana di daftar; di denah isi rak, selalu disertai angkanya |

### Yang ada di layar lama dan letaknya sekarang
| Di layar lama | Sekarang |
|---|---|
| Pemilih gudang di layar | bilah atas saja; selama bilah atas menampilkan beberapa gudang, layarnya menampilkan daftar gudang beserta isinya, dan menekannya = memilihnya di bilah atas |
| Empat kartu angka | kepala dan baris di atas denah, sekali saja |
| Belum ditempatkan: antrean, halaman, unduh, saran, pengecualian kapasitas | Denah gudang › Belum punya rak; beberapa roll atau satu kedatangan sekaligus, ke satu atau beberapa rak |
| Stok per alamat (per satuan, per keadaan, per PT, dalam perjalanan) | Stok per rak |
| Isi bin: cari, saring terisi/kosong/penuh, terpakai, jumlah kain, aturan | Stok per rak, saringan keadaan rak; dan denahnya |
| Tambah, ganti nama, hapus zona, rak, tingkat, bin | Tambah rak (sekaligus banyak) dan Ubah di baris, rak, atau kotak |
| Kapasitas per bin | Ubah rak, Ubah kotak, atau Isi batasnya untuk satu rak, baris, atau gudang |
| Aturan isi di tiap tingkat (fungsi, bentuk simpan, kategori, grade, jenis kain, artikel, PT, satu barang/lot) | jendela Ubah masing-masing |
| Pindah bin ke tingkat lain, dengan alasan bila berisi | Ubah kotak |
| Alamat tak terdaftar | Denah gudang, baris di atas denah (hanya bila ada) |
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
| Dua orang mengubah susunan | dipasang di susunan terbaru; bagian yang sama tidak ditimpa sejak jendelanya dibuka, juga bila Simpan ditekan lagi atau layarnya memuat ulang sendiri | R4, `gudang2SusunanGudang`, `uji_denah_bersamaan.js` |
| Dua Admin mengatur denah | hanya rak dan tanda yang digeser sendiri yang dikirim; rak yang digeser keduanya memakai letak yang lebih dulu dan namanya disebut | `gudang2SusunanGudang`, `uji_denah_bersamaan.js` |
| Kode rak yang berisi diganti | kode di roll, opname, pendaftaran awal, dan draf barang masuk yang masih berjalan ikut diganti; mati di tengah diteruskan saat server menyala dan tiap 10 menit | R14, `test_bp_GUDANG2_mongo` |
| Jendela ditutup selama menaruh | ditahan sampai selesai; bila layarnya hilang karena sebab lain, yang belum ditaruh tampil di jendela sendiri | `gudang2SusunanGudang`, `lapisanSatuPengatur` |
| Roll sedang dipindah gudang atau sudah dikirim | ditolak dengan nomor perpindahannya | R2 |
| Menaruh banyak roll, sebagian gagal | yang berhasil tidak dikirim ulang; yang gagal tetap di jendela dengan sebabnya | `gudang2SusunanGudang` |
| Roll dipindah orang lain sejak layarnya dibuka | tidak terseret; Tetap taruh ada untuk satu maupun banyak roll | `seen_bin_id`, `gudang2SusunanGudang` |
| Barang tanpa rute | mengikuti urutan order terakhirnya, atau bahannya dipilih sendiri | K3 sampai K5 |

## 10. Yang belum pasti
- Apakah tingkat masih perlu dicatat: menunggu pemilik. Sekarang pilihan per rak, dan tidak tampil bila tidak dipakai.
- Aturan isi (fungsi, jenis kain, PT) kini menempel di baris, karena baris menggantikan zona.
- "Penuh" berarti tidak ada tempat lagi (100%). Rak yang 96% masih berwarna Separuh lebih, dengan persennya.
- Denah dimulai dari satu gudang: yang lain tampil otomatis sampai Admin Gudang mengaturnya.
- Rak yang bertingkat: aplikasi HP petugas tetap menulis "Rak W01-L4-01" untuk satu kotaknya.
- Antrean potong tetap di sini; pindahnya ke Cutting (A29) bukan bagian paket ini.
- Kebutuhan bahan yang "kurang" dihitung per bahan: butuh dikurangi stok tersedia. Yang sedang di mitra dan yang sudah dipesan tampil di rinciannya, tidak ikut dikurangkan.
