# Kartu pekerjaan: layar Produk & Varian dibangun ulang menurut contoh yang disetujui

> Dasar: T-11 sampai T-17 (`docs/gelombang-besar/CATATAN_TAMPILAN_28DES.md`), jawaban pemilik U12, `POLA_TAMPILAN_KOSONG.md` (pola 4 dan urutan nomor 6). Pemeriksa: INV-UI-13/14/17/18/19/20, INV-PRODUK-01.

## 1. Pekerjaannya
id: `barang.periksa` (tampilan), memanggil pintu yang sudah ada: `artikel.buat`, `artikel.ubah`, `varian.buat`, `varian.ubah`, foto varian, rute, desain artikel, `permintaan_internal.buat`.
Kejadian usahanya: orang membuka satu artikel untuk melihat warna mana yang ada, milik PT mana, berapa harganya, lalu membetulkan atau menambahnya di tempat.

## 2. Sudah ada?
Perintah yang dijalankan: `python scripts/guardrails/verify_pintu_pekerjaan.py --cari varian` dan `--cari artikel`.
Yang ditemukan dan mengapa bukan pekerjaan yang sama: pekerjaannya sama, pintunya sama. Yang diganti rupa dan susunannya. Satu alamat **baca** baru: `GET /api/customer-prices/pelanggan`.

## 3. Pintu resminya
Fungsi di server: tidak ada pintu simpan baru. `product_template_service` (artikel, buat kombinasi), `product_variant_service.save_product` (varian), `product_media`, `product_route_service`.
Layar yang mengisi formulirnya: jendela yang sama (`FamilyForm`, `GenerateVariants`, `VariantEditor`, `LinkExistingVariant`, `RouteForm`), dibuka dari kartu kepala dan rincian varian.

### Daftar tindakan layar lama, dicentang satu per satu
| Tindakan di layar lama | Letaknya sekarang | |
|---|---|---|
| Cari, saring (tahap, lini, status, jenis kain, pemasok, warna), hapus saringan, halaman, unduh CSV | bilah dan kaki kartu daftar | ✓ |
| Tampilan tabel atau galeri foto (diingat) | Saringan lain | ✓ |
| Tambah produk | bilah daftar | ✓ |
| Alat data master: Data SKU & impor (impor, unduh, Ubah, Nonaktifkan), Tata kelola, Lembar perbaikan (ganti nama, gabung), Sumber restock, Rantai artikel | tombol Alat data; halamannya sama | ✓ |
| Kembali ke daftar | tautan di kartu kepala; di HP panah kepala layar dan tombol Kembali | ✓ |
| Ubah induk, Tambah varian | kartu kepala | ✓ |
| Tambah satu kombinasi, Tautkan SKU lama, Kebijakan produk baru, Arsipkan induk kosong | Lainnya di kartu kepala (arsip mati dengan alasannya bila masih ada varian) | ✓ |
| Memilih varian | daftar di kiri | ✓ |
| Ubah SKU (nama, harga, status, HPP perkiraan, sorotan, pajak, keterangan), Hapus permanen SKU, "Dipakai di" | rincian varian | ✓ |
| Rincian stok (per lokasi, per PT, akan datang) | "Lihat … roll" di bagian Stok | ✓ |
| Warna internal, pemasok, pelanggan; versi pemasok; pemenang R&D; eksklusif pelanggan | Harga dan keterangan, hanya yang ada isinya | ✓ |
| Unggah foto, detail bahan, mockup, artwork; setujui, tarik, utama, geser, hapus, perbesar, muat ulang | bagian Foto (tombol unggah, titik tiga, titik tiga per foto) | ✓ |
| Buat mockup (AI), Ambil dari desain R&D | bagian Foto, di jendela | ✓ |
| Pilih, ganti, lepas desain artikel | Informasi produk, kolom Asal, di jendela | ✓ |
| Informasi: spesifikasi, HPP, kain dasar dan pengganti, atribut, eksklusivitas | satu kartu tiga kolom | ✓ |
| Rute: usulkan, buat, ubah, jadikan utama, nonaktifkan | tab Rute | ✓ |
| R&D: buka spesifikasi, buat spesifikasi, jumlah sample, artwork | tab R&D; variannya dipilih di kepala kartu | ✓ |
| Riwayat perubahan varian | tab Riwayat; ditambah riwayat artikelnya sendiri | ✓ |
| Dibuka dari layar lain (`kn-open-catalog`: R&D, HPP perkiraan yang kosong), alamat lama `product-templates` | sama | ✓ |
| Cetak label dan ganti kode | tidak ada di layar lama: label di Pusat Dokumen, ganti kode di Lembar perbaikan. Tetap di sana | ✓ |

## 4. Siapa lagi yang memanggil
Komputer dan HP: layar yang sama; di HP daftar varian dulu, lalu rinciannya menggantikan (`components/DaftarRincian.jsx`). R&D dan layar yang tertahan harga pokoknya membuka artikelnya di sini. HP MD memakai `VariantEditor` yang sama.
Harga per PT membuka Koreksi Harga. Rincian varian membuka Pustaka Warna › Cocokkan warna dan formulir permintaan barang antar-PT yang sudah ada. Impor Barang Masuk Manual menulis catatannya ke `catatan_kerja`. Lonceng, Pusat Persetujuan, Tanya KN, tugas otomatis: tidak ada.

## 5. Yang ikut berubah
Dokumen, stok, uang, jurnal, cetakan: tidak ada. Harga dan foto disimpan lewat pintu yang sama.
**Catatan kerja pendaftaran** (nama berkas, batch, pemasok, "PERKIRAAN") tidak dikirim sebagai keterangan produk di jawaban mana pun: artikel, varian, daftar barang, kasir, pemilih barang, dan rincian stok lewat satu fungsi (`services/catatan_artikel.untuk_layar`), dan jaring di jawaban menahan pintu yang lupa. Yang boleh mengubah produk membacanya di Ubah induk dan di Riwayat Perubahan. Datanya tidak diubah saat dibaca; catatannya dipindah ke isiannya sendiri begitu orang menulis keterangan, dan tulisan orang di depan atau di belakang kalimat otomatis tetap keterangan (INV-PRODUK-01).
**Produk & Harga tujuh tab:** Koreksi Harga dibuka dari Harga per PT (tombol "Koreksi harga").

| Peran | Koreksi Harga sebelum | Sesudah |
|---|---|---|
| Admin, Manajer, Finance | tab sendiri | tombol di Harga per PT; alamat, pencarian menu, dan menu HP tetap |
| Peran kustom: izin produk tanpa daftar harga | tab sendiri | tab sendiri |
| Lainnya | tidak ada | tidak ada |

**Atribut pembeda varian** di artikel mengikuti hak lihat yang sama dengan variannya (`catalog_access.susun_induk`); yang mengubah produk tetap menerima semuanya karena pilihannya disimpan ulang.

## 6. Cara membatalkannya
Lewat: tidak perlu; susunan layar tidak menulis data. Setiap simpanan dibatalkan lewat pintunya sendiri.
Yang dikembalikan: tidak ada. Keterangan yang ditulis orang tetap, catatan pendaftarannya ada di tab Riwayat Perubahan.

## 7. Cara lama yang ditutup di perubahan yang sama
`catalog.css`, kartu varian berderet, kepala artikel yang melayang, menu dan cangkang jendela buatan sendiri (`CatalogMenu`, `CatalogDialog`), isian mockup dan desain yang terbuka di tengah halaman. Alamat: tidak ada yang ditutup.
Layar "Pilih pelanggan dulu" di Harga per Pelanggan. Penjaga baru: berkas gaya di `features/` = merah (INV-UI-18, sisa satu: Tanya KN); batas tujuh tab tanpa pengecualian (INV-UI-13).

## 8. Angka yang terpengaruh
Stok: `stock_figures` (semua PT, dan milik PT sendiri di SEMUA gudangnya = `own`), pemilik dan yang dipesan dari `GET /stock/figures/{id}`. Angka kota kerja sales disebut terpisah beserta nama kotanya; ajakan meminta barang dan saringan "Ada di PT" memakai milik PT (INV-PRODUK-02). Daftar artikel menampilkan stok semua PT dari satu bacaan saldo per halaman: 24 artikel 180 ms (tanpa stok 183 ms), 500 artikel 1,3 detik (0,5 detik), diukur dengan 1.000 artikel, 10.000 varian, 30.000 saldo. Layar tidak menghitung stok sendiri selain `sumFigures`. Jumlah harga per pelanggan memakai aturan yang sama dengan kartunya (`test_PRODUK1_katalog.py`).

## 9. Jalur tidak lancar
Isian belum disimpan: semua isian di jendela `FormModal` ("Buang isian?"). Tekan dua kali: dikunci seketika di setiap formulir dan di bagian Foto.
Baru sebagian: warna baru tersimpan ke artikel lalu pembuatan variannya gagal: menekan lagi hanya melanjutkan pembuatannya. SKU lahir tetapi sorotannya gagal: menekan Simpan lagi tidak membuat SKU kedua. Unggah beberapa foto: yang gagal disebut namanya.
Artikel diubah orang lain selagi Tambah varian terbuka: isi terbarunya dimuat, warna yang sudah dipilih digabungkan, dan tekanan berikutnya berhasil. SKU yang sudah lahir tetapi langkah sesudahnya gagal: yang dibetulkan orang (harga, nama) disimpan ke SKU itu.
Diubah belakangan, dua orang bersamaan: `simpan_usang` seperti sebelumnya; mengisi keterangan yang tadinya catatan kerja tidak dianggap bentrok.
Jawaban datang terlambat: artikel atau varian yang sudah ditinggalkan tidak menimpa yang sedang dibuka. Mati di tengah: tidak ada tulisan baru. Bulan sudah ditutup: tidak berpengaruh.
Data belum lengkap: "Belum diisi" beserta jalan mengisinya; angka bawaan impor bertanda "perkiraan" sampai nilainya diganti atau orang menyatakan "Sudah diukur".

## 10. Yang belum pasti
Keputusan yang diambil dan bisa diubah pemilik:
1. **Koreksi Harga yang melebur**, bukan Harga Internal: Koreksi Harga dipakai sesekali untuk membetulkan satu harga dan dibuka dari daftar harganya, sedangkan Harga Internal hanya milik Admin dan menggabungkannya tidak mengurangi tab yang dilihat Manajer.
2. **Nama warna di daftar berwarna biru**, di contoh hitam: aturan "baris yang bisa ditekan bertanda" (INV-UI-19) datang sesudah contohnya.
3. **Nama PT pemilik stok hanya bagi yang memutuskan pemenuhan** (`order.override`), sama dengan layar lain; yang lain melihat "PT Anda" dan "Semua PT".
4. **Warna baru di Tambah varian diambil dari Pustaka Warna**, seperti di Ubah induk. Mengetik nama warna bebas belum ditawarkan.
5. **Riwayat Perubahan juga menyediakan riwayat artikelnya**, karena catatan pendaftaran dan perubahan induk tidak pernah tampil di mana pun.
6. **Memilih warna baru pertama di Tambah varian melepas centang warna lama**: menambah satu warna berarti satu warna. Yang dicentang lagi sesudahnya ikut dibuat.
7. **Harga per Pelanggan dibuka di harga khususnya dulu** bila pelanggan itu punya harga khusus; saringannya terlihat dan bisa dilepas.
8. Kode di daftar varian = nomor warnanya; kode lengkap di rincian, di keterangan kursor, dan bisa disalin.

Untuk VP-3: kolom Pemasok ("Versi 1", "Versi 2" tanpa haknya), pengelompokan `kelompok_jual`, dan varian dua pemasok yang tidak pernah digabung sudah ada di `varianBaris.js` dan muncul sendiri begitu satu artikel punya lebih dari satu `versi_pemasok`. Sakelarnya tidak disentuh.
Uji lama yang diubah karena tampilannya diputuskan ulang (U12, T-13, T-15) atau catatannya dipindah: `polaUiProduk.test.js` (baris "Tenun · Kain jadi"; angka pokok di kepala menggantikan "tanpa kartu angka kosong"; peringatan desain di tab Informasi; saringan jenis foto hanya bila jenisnya lebih dari satu; huruf besar "Belum dipakai") dan `test_BMMIMPOR_impor_excel.py` ("PERKIRAAN" di `catatan_kerja`, bukan di keterangan).
Uji baru: `tests_mem/test_PRODUK1_sapuan_catatan.py` (mengetuk semua alamat GET), `verify_catatan_artikel.py`, `catalog/__tests__/rincianArtikel.test.jsx`, `pindahMenuTampilan2.test.js` (tujuh tab per peran), `tests_mem/test_PRODUK1_katalog.py`, `scripts/ui/uji_lapisan.js --hanya produk` (jendela dari rincian yang menempel).

Belum dikerjakan: Tanya KN dari pola 4.
