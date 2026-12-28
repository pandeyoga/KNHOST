# Spesifikasi: pemasok menjadi varian, dan aturan boleh dibeli

> Ditulis 28 Des 2026, dibaca di kode `273c52b9`. Rancangan saja, belum ada kode yang diubah.
> Dasar: U01, U02, U03, U04, U16, U17, U18, U21, U22 (`docs/audit/pintu-2026-12-27/KEPUTUSAN_PEMILIK.md`), T-18 sampai T-32, T-36, T-41 (`docs/gelombang-besar/CATATAN_TAMPILAN_28DES.md`).
> Mengganti: R-9, R-17, P-4 dan §5.2 di `docs/superpowers/specs/2026-12-22-kode-produk-baru-design.md`, serta D-19 (grade wajib dipilih di PO).
> Jalur berkas dimulai dari `backend/`, kecuali yang diawali `frontend/`. "Data contoh" = `pg_dasar`, hanya dibaca.

**Istilah**

| Kata | Arti |
|---|---|
| Artikel | Kainnya, misalnya CERUTY (`product_templates`) |
| Varian | Satu warna, satu mutu, dari satu pemasok (`products`). Rollnya menempel di sini |
| Kelompok jual | Semua varian yang artikel, warna, dan mutunya sama. Bedanya hanya pemasok |
| Versi warna | Sebutan varian untuk sales: "Versi 1", "Versi 2". Tanpa nama pemasok |

## 0. Hasil menguji usulan awal

| Usulan awal | Hasil | Buktinya |
|---|---|---|
| Kode varian lengkap tidak berubah bentuk | **Benar** | Penyusunnya hanya menempelkan `-023-A` di belakang kode artikel (`services/kode_produk_service.py:234-244`). Kode `CT-WV26000004-L-GST-023-A` tetap sah |
| Label, tag, dan dokumen lama tidak berubah | **Benar** untuk artikel yang sudah ada | Nomor tag acak, tidak memuat kode barang (`services/rfid_print_service.py:297-303`). Label mencetak kode varian, bukan kode artikel. Pengecualian: bila dua artikel **digabung** (§1.7), kode varian yang pindah ikut berubah |
| Artikel menjadi `CT-WV26000004-L` | **Diubah: menjadi `CT-WV26000004`** | Lihat §1.1. Asal lokal atau impor adalah sifat pemasoknya, jadi harus ikut pindah |
| Nomor warna 023 berarti warna yang sama di semua pemasok | **Benar hanya bila orang yang mencocokkan** | Nama warna sering hanya nomor pabrik. Di data contoh 56 dari 161 nama warna hanya nomor, dipakai 114 dari 285 barang. "43" milik Gistex bukan "43" milik Suritex. Lihat §1.3 |

Lima jebakan di kode sekarang. Empat yang pertama terjadi tanpa pesan apa pun. Nomor 3 dan 4 sudah berlaku hari ini; yang lain muncul begitu pemasok kedua masuk ke artikel yang sama:

1. **Sales akan menjual campuran tanpa tahu.** Layar sales sudah menggabung varian yang tampak kembar menjadi satu, lalu keranjang memecah jumlahnya ke beberapa kode, stok terbanyak dulu (`frontend/src/utils/variants.js:14-37`, `frontend/src/hooks/useAppActions.js:291-305`). Dicoba dengan Gistex 800 dan Suritex 450: yang tampil satu baris 1.250 yard. Aturan "toko wajib satu lot" tidak menahannya, karena dihitung per kode barang (`services/alokasi_pesanan.py:193-205`).
2. **Roll Gistex yang turun mutu bisa pindah ke varian B milik Suritex.** Pencarian varian mutu lain cukup memakai artikel, nomor warna, dan mutu (`services/grade_variant_service.py:154`).
3. **PO bahan makloon hilang diam-diam bila ditolak.** Galatnya hanya ditulis ke catatan server, dan order makloonnya tetap lahir tanpa PO (`services/makloon_order_service.py:1069-1094`).
4. **Nama pemasok yang diketik bebas melewati semua aturan.** Saat membuat PO boleh (`routers/purchase_orders.py:557-579`, pengaturannya bawaan mati di `config_catalog_core.py:757`), dan saat merevisi PO juga boleh (`services/po_amendment_service.py:79-81`).
5. **Pemasok yang sama di dua PT menjadi dua varian.** Pemasok biasa dikenali dari barisnya, bukan perusahaannya (`services/kode_produk_service.py:502-508`), dan kode singkatnya tidak boleh sama (`:570-578`). Gistex di buku Cipta Sandang dan Gistex di buku Kanda akan berkode berbeda.

## 1. Bentuk data

### 1.1 Kode

| | Sekarang | Menjadi |
|---|---|---|
| Artikel | `CT-WV26000004-L-GST` | `CT-WV26000004` |
| Varian Gistex, warna 023 | `CT-WV26000004-L-GST-023-A` | tidak berubah |
| Varian Suritex, warna yang sama | artikel lain | `CT-WV26000004-L-SRT-023-A` |
| Varian pemasok impor, warna yang sama | artikel lain | `CT-WV26000004-I-GZF-023-A` |

Kenapa `L` ikut pindah:
* Asal dicatat di pemasoknya (`suppliers.origin_type`, dibaca `services/return_policy_service.py:133`). Bila `L` tinggal di artikel, pemasok kedua yang impor akan berkode lokal, atau terpaksa menjadi artikel baru. Itu melanggar U01.
* Nomor urut artikel tidak dibedakan menurut asal. Kuncinya hanya PT, kategori, dan tahun (`services/kode_produk_service.py:182-183`), jadi `CT-WV26000004` sudah pasti satu artikel.
* E-katalog sudah menulis kode artikel dua ruas ke pelanggan (`services/ekatalog_barang.py:309-312`).
* Kode artikel jadi tidak punya bagian rahasia, sehingga tidak perlu disamarkan untuk sales.

### 1.2 Isian

**Varian (`products`)**

| Isian | Isi | Catatan |
|---|---|---|
| `variant_options.supplier` | identitas pemasok | Sumbu sistem. Tidak masuk `axes`, `variant_attrs`, `variant_label`, atau nama barang |
| `supplier_id`, `supplier`, `origin` | sudah ada, diwarisi dari artikel (`services/product_template_service.py:210-218`) | Sekarang varianlah sumbernya |
| `nomor_warna` | sudah ada | Satu nomor untuk satu warna di artikel itu, semua pemasok dan mutu |
| `versi_pemasok` | 1, 2, 3 | Nomor netral, tetap untuk satu pemasok di seluruh artikel |
| `kelompok_jual` | `<id artikel>:<nomor warna>` | Kunci pembaca di sisi penjualan. Berindeks, tidak unik. **Tidak memuat mutu** (diubah saat VP-1 ditinjau, 28 Des): pembaca mengelompokkan dengan kunci ini ditambah mutu yang memang boleh dilihat orangnya, supaya mutu A dan B tidak tercampur |
| `pemasok_campur` | ya/tidak | Barang lama yang rollnya mungkin dari beberapa pemasok (§1.6c) |

**Artikel (`product_templates`)**

| Isian | Isi |
|---|---|
| `sku_prefix` | kode pendek; yang panjang masuk `kode_lama[]` |
| `kode_baru` | penanda untuk indeks unik kode artikel. Hari ini yang unik hanya id artikel (`services/product_variant_service.py:45-49`) |
| `pemasok[]` | `{identitas, supplier_id, kode, asal, nomor, sejak}`; `nomor` = `versi_pemasok` |

**Pemasok (`suppliers`)**: `identitas_bersama`, supaya satu perusahaan di buku beberapa PT memakai satu identitas dan satu kode singkat. Ini memperluas cara yang sudah dipakai pemasok grup (`services/kode_produk_service.py:506-508`). Ditawarkan saat nama atau NPWP-nya sudah ada di PT lain.

Nama dan kode warna versi pemasok tetap di Barang Pemasok (`supplier_items.supplier_color`, `supplier_color_code`). Tidak dibuatkan tempat baru.

**Kunci unik**
* `uniq_sku` tetap (`services/product_variant_service.py:46`).
* `catalog_combination_v2` (artikel, `variant_key`) tetap (`:48-49`), tetapi `variant_key` ikut menghitung pemasok. Tanpa itu dua pemasok berwarna sama mendapat kunci yang sama dan ditolak; sudah dicoba.
* Baru: `uq_kode_artikel` atas `sku_prefix` yang bertanda `kode_baru`.

### 1.3 Nomor warna

* Pemasok kedua tidak pernah dicocokkan otomatis dari nama warnanya. Layar menyarankan, orang memilih: **"Sama dengan warna ..."** atau **"Warna baru"**.
* Bila sama: nomor warnanya sama, nama versi pabriknya masuk Barang Pemasok.
* Bila baru dan namanya sudah dipakai (dua "43"): form meminta nama lain, karena satu artikel tidak boleh punya dua warna bernama sama (`services/catalog_rules.py:48-49`).
* Batas 50 warna per artikel (`services/catalog_rules.py:15`) dinaikkan ke 300. Impor sekarang menyuruh "buat induk baru" bila lewat (`services/bmm_import_service.py:753-754`), dan itu memecah artikel.

### 1.4 Penyamaran untuk sales

| Tempat | Keadaan | Yang dikerjakan |
|---|---|---|
| Nama barang dan `variant_label` | Dirakit dari semua pilihan sumbu (`services/product_template_service.py:707`, `services/catalog_rules.py:93`) | Pemasok tidak dimasukkan ke sana. Kalau dimasukkan, nama pemasok bocor ke nama barang |
| `variant_options.supplier`, `supplier`, `supplier_id` | Sudah dibuang di data barang (`services/field_visibility.py:27-32`, `:169`) | Tambah kunci baru: `pemasok`, `identitas_bersama`, `pemasok_campur` |
| Kode varian | Sudah disamarkan (`services/kode_produk_service.py:319-323`) | Tetap |
| Nomor versi | "Pemasok 1" dihitung ulang per warna, jadi nomornya bisa bertukar antar warna (`services/field_visibility.py:261-277`) | Pakai `versi_pemasok` yang tetap |
| Kartu warna pelanggan | Mencetak nama pemasok bila pencetaknya boleh melihatnya (`services/color_card_pdf.py:55`, `:68-69`) | Versi pelanggan tanpa nama pemasok (C40) |

Yang boleh melihat pemasok (Admin Sales, MD, Pembelian, Gudang) melihat namanya, bukan "Versi 1".

### 1.5 Riwayat

Dokumen lama tidak ditulis ulang: PO, pesanan, faktur, surat jalan, jurnal, dan cetakannya. `product_id` tidak pernah berganti, jadi semua tautan, stok, harga pokok, dan mutasi tetap. Kode artikel lama tetap bisa dicari lewat `kode_lama[]` (`services/kode_produk_service.py:391-404`).

### 1.6 Artikel yang sudah ada

| | Keadaan | Perlakuan |
|---|---|---|
| a | Kode baru, satu pemasok. Ini bentuk barang Cipta Sandang dari opname 22 Des (`scripts/opname_awal/README_BARANG_BARU_CST.md`) | Langkah A dan B di §1.8. Kode varian, label, dan stok tidak berubah |
| b | Kain yang sama tercatat sebagai dua artikel karena dua pemasok | Digabung lewat alat §1.7, satu per satu, atas pilihan orang. Nama mirip bukan bukti: CERUTY (Gistex), CERUTY ULTRAFINE L (Suritex), dan CERUTY UL (Budi Agung) bisa jadi tiga kain berbeda |
| c | Satu barang pernah dibeli dari beberapa pemasok. Di data contoh 7 dari 45 barang yang pernah di-PO, atau 9 dari 17 artikel | Rollnya **tidak dipecah**, karena asalnya tidak tercatat: hanya 51 dari 46.590 roll punya jejak PO. Varian lama tetap milik pemasok yang tertulis, bertanda `pemasok_campur`. Pembelian berikutnya masuk ke varian pemasoknya sendiri |
| d | Kode format lama (semua 39 artikel data contoh) | Tidak disentuh sampai kodenya diganti. Alat ganti kode menulis bentuk baru, dan kolom pemasoknya pindah ke baris varian. Stok yang pemasoknya memang tidak diketahui memakai kode cadangan `000`, yang tidak bisa dipakai membeli |
| e | Barang khusus `MTO-` dan `BSK-` | Tanpa sumbu pemasok, seperti sekarang (`services/kode_produk_service.py:54-59`) |

Isi data produksi belum saya baca. Jumlah tiap golongan baru pasti sesudah rencana (§1.8 langkah 0) dijalankan di sana.

### 1.7 Menggabung artikel kembar

Alat dan layar "Gabung artikel", dipakai MD:
1. Pilih artikel yang dipertahankan dan yang dilebur. Jenis kain, tahap, dan satuan wajib sama (`services/product_variant_service.py:93-96`); lini dan kepemilikan sales juga (`:99-109`).
2. Cocokkan warnanya satu per satu: sama dengan warna yang mana, atau warna baru.
3. Pratinjau, lalu terapkan. Varian yang pindah mendapat kode `CT-WV26000004-L-SRT-0xx-A`; kode lamanya tetap bisa dicari dan dipindai. Label fisik tidak wajib dicetak ulang, pilihannya disediakan.
4. Yang menempel di artikel ikut dipindah atau ditanyakan: rute, tarif insentif, harga sample, spesifikasi R&D, kain dasar artikel lain, aturan rak, dan padanan warna bernomor (`services/warna_varian.py:46-49` memakai id artikel).

Kode varian harus ikut berubah. Bila dibiarkan, setiap penyimpanan barang itu ditolak karena awalan kodenya bukan kode artikelnya (`services/product_variant_service.py:170-173`), dan nomor warnanya tidak lagi berarti warna yang sama. Mesinnya memakai alat ganti kode yang sudah ada, termasuk daftar salinan kode dan pembatalannya (`services/kode_migrasi_service.py:94`, `:1257`, `:1423`).

### 1.8 Langkah migrasi

| Langkah | Isi | Bisa diulang | Bisa dibalik |
|---|---|---|---|
| 0. Rencana | Hanya membaca. Excel: artikel, varian, pemasok kembar antar-PT, barang campur, calon artikel kembar, masalah | ya | tidak menulis |
| A. Isian pemasok | Per artikel, di dalam kunci artikel: `variant_options.supplier`, `variant_key` baru, `versi_pemasok`, `kelompok_jual`, `pemasok[]` | ya, artikel yang sudah selesai dilewati | ya, nilai sebelumnya disimpan di `sebelum` |
| B. Kode artikel pendek | `sku_prefix` dipendekkan; salinannya ikut: kain dasar, tarif insentif tingkat artikel (`services/kode_migrasi_service.py:1104`) | ya | ya, selama belum ada pemasok kedua di artikel itu |
| C. Gabung artikel kembar | §1.7, hanya pasangan yang dipilih orang | ya | ya, selama belum ada kejadian sesudahnya |

* A wajib tuntas per artikel sebelum artikelnya boleh diubah lagi. Selagi setengah jalan, varian lama belum memuat pemasok dan pemeriksa kembar tidak mengenalinya.
* Server mati di tengah: artikel itu tetap terkunci, dijalankan ulang, dan dilanjutkan.
* **Bukti tidak mengubah stok dan nilai.** Dihitung sebelum dan sesudah, wajib sama persis: jumlah roll dan panjangnya per barang, PT, dan gudang; nilai roll per PT; saldo akun persediaan; jumlah tag, label, dan mutasi. Beda satu saja: berhenti dan balikkan.
* Menjalankan A, B, atau C di produksi = titik henti, atas perintah pemilik, sesudah cadangan (C02).

## 2. Yang dilihat sales

**Rekomendasi: satu warna tampil sekali, dengan keterangan "2 versi warna". Satu baris pesanan memakai satu versi. Campur hanya bila tokonya setuju, dan persetujuannya tercatat.**

Kenapa bukan yang lain:
* Digabung diam-diam (yang terjadi bila tidak dikerjakan apa-apa): toko menerima dua celupan untuk satu pesanan.
* Dua baris terpisah: CERUTY 29 warna menjadi 58 baris bernama sama. Akun yang boleh melihat mutu malah mendapat dua baris kembar tanpa keterangan, karena penggabungannya hanya jalan bila mutu disembunyikan (`frontend/src/utils/variants.js:17`; sudah dicoba).

| Hal | Aturan |
|---|---|
| Kartu warna | Satu. Di bawahnya: "2 versi warna: 800 yard dan 450 yard. Warnanya bisa sedikit beda." Versi tanpa stok dan tanpa barang datang tidak ditampilkan |
| Versi yang dipilih otomatis | Yang terakhir dikirim ke toko itu untuk warna yang sama. Bila belum pernah atau tidak cukup: yang cukup sendirian, stok terlama dulu. Sales bisa mengganti |
| Tidak ada satu versi yang cukup | Tiga pilihan yang sudah dikenal sales dari aturan lot (`services/alokasi_pesanan.py:51-55`): bagi kiriman, toko setuju campur (tulis namanya), atau tunggu |
| Campur disetujui | Dua baris pesanan, masing-masing satu versi. Toko "wajib satu lot" tetap mendapat pertanyaannya |
| Beli per roll | Daftar roll dikelompokkan per versi. Memilih dari dua versi = pertanyaan campur yang sama |
| Harga jual | Sama untuk semua versi. Bila orang sengaja membedakannya, kartu menulis rentang dan versi terpilih menulis harganya |
| Plafon dan cara bayar | Tidak berubah. Dihitung dari nilai pesanan |
| Potong | Satu baris potong = satu versi, karena rollnya dicari per kode barang (`services/alokasi_pesanan.py:307`). Tidak pernah menyambung dua versi |
| Sample | Mencatat versi yang dipotong. Pesanan sesudahnya menawarkan versi itu lebih dulu |
| Menunggu stok | Baris menunggu versinya sendiri. Versi lain datang: sales dikabari dengan tombol "Tawarkan versi 2" |
| Ganti versi sesudah pesanan jadi | Lewat Ubah pesanan, pilihan ganti barang (`services/permintaan_perubahan_service.py:243-271`), dengan catatan persetujuan toko |
| Cetakan pelanggan | Kode tersamar kedua versi tampak sama (`services/pdf_resolvers.py:2344`). Bila satu dokumen memuat dua versi warna yang sama, namanya ditambah "(versi 1)" dan "(versi 2)" |
| E-katalog | Satu warna, "Tersedia". Sudah menggabung menurut nama warna (`services/ekatalog_barang.py:133-139`); diganti memakai `kelompok_jual`, tanpa menyebut versi |

Keputusan memilih versi dilakukan di server. Layar hanya menampilkan. Penggabungan di `variants.js` dan pemecahan di `useAppActions.js` dihapus untuk kasus beda pemasok.

## 3. Boleh dibeli dari pemasok ini

### 3.1 Aturannya

Diperiksa berurutan untuk tiap barang, pemasok, dan PT:

| No | Keadaan | Hasil |
|---|---|---|
| 1 | Pemasoknya diketik, tidak dipilih dari daftar | Ditolak. Pengaturan `purchasing.require_supplier_master` dihapus, selalu wajib |
| 2 | Variannya milik pemasok lain | Ditolak, dengan jalan pintas ke varian pemasok ini bila sudah ada |
| 3 | Ada kontrak beli yang berlaku untuk artikel atau warnanya, atau kontrak berjumlah (blanket) yang masih bersisa | Boleh, harga kontrak |
| 4 | Tidak ada kontrak, tetapi artikelnya pernah dibeli dari pemasok itu | Boleh, harga terakhir, bertanda **"tanpa kontrak"** |
| 5 | Pernah datang lewat Barang Masuk Manual, tanpa PO | Boleh, harga diketik, bertanda "harga pertama", disetujui Manajer (menunggu jawaban P2) |
| 6 | Selain itu | Ditolak |

* **Kontrak berlaku** = `contract_service.berlaku` (`services/contract_service.py:412-416`): aktif dan tanggalnya mencakup hari ini. Kontrak pemasok tanpa barang tidak memberi hak. Kontrak bisa ditulis per artikel (`template_id`), tidak lagi satu kontrak per warna.
* **Pernah dibeli** = PO yang disetujui, tidak batal dan tidak ditolak, dari identitas pemasok yang sama. PO lama untuk varian pemasok lain di artikel yang sama tetap dihitung, karena begitulah dulu dicatat.
* **Harga terakhir** = baris PO terakhir yang isinya berlaku, beserta diskonnya. Memakai pembaca yang sudah ada (`services/hpp_perkiraan.py:42-55`), ditambah saringan pemasok. Bukan `last_price` di Barang Pemasok dan bukan harga jual.
* **Terdaftar di Barang Pemasok bukan dasar membeli.** Hari ini masih dianggap dasar (`routers/purchase_requisitions.py:126-128`).

### 3.2 Satu fungsi

`services/boleh_beli.py`

```text
periksa(supplier_id, product_ids, entity_id)   -> {barang: {boleh, dasar, tanda, harga, satuan, diskon, rujukan, pesan, jalan[]}}
wajib(supplier_id, product_ids, entity_id, di) -> lempar 409 BELUM_BOLEH_DIBELI bila ada yang tidak boleh
katalog(supplier_id, entity_id, cari, halaman) -> artikel dan warna yang boleh, untuk pemilih barang (T-20)
pemasok_untuk(product_ids, entity_id)          -> pemasok yang boleh, untuk Saran Beli, pesanan, uji ulang, Tanya KN
```

* `dasar` disimpan di baris PO (`dasar_beli`: jenis, nomor kontrak atau PO, harga, tanggal), supaya bisa diperiksa belakangan.
* `jalan[]` selalu berisi jalan keluar: buat kontrak, minta penawaran, pilih pemasok lain. Tidak ada tombol lewati.
* Pesan contoh: "CERUTY MAUVE belum pernah dibeli dari Suritex dan belum ada kontraknya. Buat kontrak, atau pilih pemasok lain." Bila pelakunya tidak boleh melihat pemasok lain, namanya tidak disebut.

Tujuh tempat yang sekarang menjawab hal yang sama dengan aturan berbeda, semuanya diganti memanggil fungsi ini:

| Tempat | Aturannya sekarang |
|---|---|
| `routers/purchase_requisitions.py:115` | Kontrak aktif atau terdaftar di Barang Pemasok. Riwayat beli tidak dihitung |
| `services/rnd_flow_service.py:252-275` | Kontrak **apa pun selain** batal, habis, nonaktif, jadi draf dan yang dihentikan (`terminated`) ikut lolos (`services/contract_service.py:41`) |
| `services/kode_produk_service.py:729-771` | Beda pemasok hanya diperingatkan |
| `services/purchase_requisition_service.py:577`, `:600` | Pemasok Saran Beli dicari dari kesamaan nama |
| `services/ai_forecast.py:28-46` | Tanya KN memakai baris Barang Pemasok yang pertama ketemu |
| `services/special_order_beli.py:103-114` | Bukan pemenang sample boleh, asal ada alasan |
| `services/contract_service.py:432-468` | Kontrak umum pemasok ikut terpilih untuk barang apa pun |

### 3.3 Pintu yang wajib memanggilnya

| No | Pintu | Tempat | Yang dilakukan |
|---|---|---|---|
| 1 | Permintaan pembelian dari form, HP, dan Saran Beli | `services/purchase_requisition_service.py:176` | `wajib`. Pemasok tidak boleh kosong untuk baris beli (sekarang boleh, `:213-215`) |
| 2 | Mengajukan draf permintaan lama | `services/purchase_requisition_service.py:354` | `periksa` ulang |
| 3 | Permintaan dari pesanan (pesan ulang) | `services/restock_service.py:165`, `:229` | Pemasok = pemasok varian di pesanan. Sekarang dikosongkan |
| 4 | Permintaan dari wizard pemenuhan | `services/fulfillment_wizard_service.py:149` | Sama dengan 3 |
| 5 | Permintaan dari pesanan khusus | `services/special_order_fulfillment.py:583`, `services/special_order_permintaan.py:341`, `:349` | `wajib` dengan pemasok pemenang |
| 6 | Permintaan menjadi PO, satu, gabungan, dan dari pesanan khusus | `services/pr_sourcing_service.py:499` | `wajib` sebelum permintaannya dikunci |
| 7 | PO diketik | `routers/purchase_orders.py:504` | `wajib` |
| 8 | PO dari kontrak berjumlah (call-off) | `routers/purchase_orders_extra.py:54` | `wajib`; dasarnya kontrak itu |
| 9 | Revisi PO: ganti pemasok, tambah barang | `services/po_amendment_service.py:62`, `:133` | `wajib` untuk baris baru dan semua baris bila pemasoknya ganti. Baris lama yang tidak berubah tidak diperiksa |
| 10 | Pemenang penawaran menjadi PO | `services/rfq_service.py:183` | Kontrak harga dibuat dulu dari penawarannya, lalu `wajib` |
| 11 | PO bahan makloon, juga yang lahir sesudah order disetujui | `services/makloon_order_service.py:914-917`, `:1069` | `wajib` sebelum order lahir, dan sekali lagi sebelum PO. Gagal = tampil di order, bukan catatan server |
| 12 | Kartu Tanya KN | `services/ai_actions.py:55`, `:267` | `periksa` saat kartu disusun; saat dijalankan kena pintu 7 |

Pintu yang **memberi** hak, jadi harus benar dan tercatat:

| Pintu | Tempat | Aturan |
|---|---|---|
| Kontrak pemasok | `services/contract_service.py:219` | Memilih artikel dan warna. Varian pemasok itu dibuat bila belum ada. Kontrak yang bukan dari sample atau penawaran mengabari Manajer, supaya kontrak tidak menjadi jalan pintas |
| Kontrak berjumlah | `services/blanket_po_service.py:58` | Sama. Harga kosong tidak lagi diisi harga jual (`:105`) |
| Pemenang sample | `services/rnd_sample_service.py:1460` | §4.3 |
| Barang Masuk Manual | `services/manual_receipt_service.py:98-105` | Pemasok wajib dari daftar; barangnya harus varian pemasok itu |

Yang mencatat tetapi tidak memberi hak: Barang Pemasok, daftar harga pemasok, dan impor data klien. Barang di sana juga harus varian pemasoknya. Beli antar-PT tidak lewat sini: barang pindah pemilik tanpa ganti varian, dan pemasok grup sudah ditolak di PO.

### 3.4 Dokumen yang sedang berjalan

| Dokumen | Yang terjadi saat aturan menyala |
|---|---|
| PO menunggu persetujuan, disetujui, atau datang sebagian | Jalan terus sampai selesai. Penerimaan tidak pernah ditolak oleh aturan ini |
| PO yang barangnya varian pemasok lain | Jalan terus dan masuk ke barang yang tertulis di PO. Masuk daftar "perlu dipindah variannya" untuk MD |
| Permintaan yang belum jadi PO (data contoh: 7 disetujui, 2 tanpa pemasok) | Diperiksa saat dijadikan PO. Bila tidak boleh, layar menawarkan ganti ke varian pemasok ini atau buat kontrak |
| Permintaan yang lahir dari pesanan, lalu pemasoknya diganti | Pesanannya menunggu versi lama. Layar menyebut pesanannya, lalu sales diminta bertanya ke toko (§2, ganti versi). Bila toko menolak, belinya untuk stok |
| Penawaran yang sudah dikirim | Boleh dilanjutkan ke pemasok mana pun. Bertanya harga bukan membeli |
| Kontrak yang berjalan | Tetap berlaku. Yang belum menunjuk barang atau artikel diminta dilengkapi sebelum dipakai |
| Order makloon yang berjalan | Tidak diubah. Aturan §4.4 berlaku saat mitranya diganti dan untuk order baru |
| Kontrak habis di tengah | PO yang sudah lahir tetap. PO berikutnya memakai harga terakhir dan bertanda |

Diputar ulang di data contoh menurut waktu: dari 79 baris PO, hanya 17 yang barangnya, dan 33 yang artikelnya, sudah pernah dibeli dari pemasok yang sama, dan tidak satu pun kontrak beli menunjuk barang. Artinya hampir semua data contoh dan sekitar 156 berkas uji dan skrip yang membuat permintaan atau PO perlu kontrak lebih dulu. Di produksi, kontrak dan Barang Masuk Manual yang ada harus dihitung sebelum aturan dinyalakan.

### 3.5 Grade (T-30)

* Sebelum barang datang, server selalu mengisi `expected_grade = "A"`, `expected_grade_source = "aturan"`. Isian lain diabaikan. Yang diganti: `services/grade_service.py:184-227`, `routers/purchase_orders.py:680`, `services/pr_sourcing_service.py:758`, `services/rfq_service.py:265`, `services/blanket_po_service.py:166`, `services/makloon_order_service.py:1076`.
* Penerimaan sudah memakai A bila kosong (`services/receiving_roll_service.py:247`), jadi perbandingan "dipesan A, datang B" tetap jalan.
* Isian grade dihapus dari form PO, Barang Pemasok, spesifikasi R&D, dan sample. Pemilih pembelian hanya menampilkan varian A.
* Varian B dan BS tetap lahir dari hasil pemeriksaan, dan mewarisi pemasok varian asalnya (`services/grade_variant_service.py:296-300`).

## 4. Peta dampak

### 4.1 Per modul

| Modul | Yang membaca atau menulis hal yang sama | Yang berubah | Cetakan, unduhan, laporan |
|---|---|---|---|
| Kode barang | `services/kode_produk_service.py:38`, `:174-218`, `:234`, `:274-289`, `:303` | Tiga bentuk dikenali: artikel pendek, artikel lama, varian. Kode varian menerima asal dan pemasok | Kode artikel lama tetap terbaca di dokumen lama |
| Artikel dan pembuat varian | `services/product_template_service.py:61`, `:78`, `:157`, `:321`, `:620-655`; `frontend/src/features/catalog/FamilyForm.jsx`, `GenerateVariants.jsx` | Artikel dibuat tanpa pemasok dan asal. Pembuat varian menanyakan satu pemasok. Tanpa perubahan ini varian yang sudah ada dianggap belum ada (`services/product_template_service.py:655`, `:693`) | Riwayat perubahan |
| Pemeriksa sumbu | `services/catalog_rules.py:19`, `:85-87` | `supplier` diterima sebagai sumbu sistem. Sekarang ditolak sebagai "atribut di luar definisi induk"; sudah dicoba | - |
| Layar kode | `frontend/src/features/catalog/kodeProduk.js:15`, `:21`; `frontend/src/utils/rollLabels.js:51` | Mengenali kode pendek. Bila tidak, artikel dianggap format lama dan orang diminta mengetik kodenya | Label roll web |
| Mutu | `services/grade_variant_service.py:132`, `:145-160` | Saudara mutu wajib satu pemasok | Label ulang seperti sekarang |
| Pustaka dan padanan warna | `services/warna_varian.py:46-49`; `services/color_service.py:383-434` | Warna bernomor dicocokkan per artikel dan pemasok | Kartu Warna dua macam (C40) |
| Harga PT, harga pelanggan, harga khusus | per kode barang: `services/customer_price_service.py:24` | Pintu harga menulis ke seluruh kelompok jual sekaligus. Varian baru mewarisi harga saudaranya dan ditandai "periksa harga" | Daftar harga dan unduhannya satu baris per warna |
| Insentif | `services/commission_rate_service.py:216` | Tarif per artikel tetap berlaku. Pengecualian per varian ikut kelompok jual | Rincian insentif tetap per kode |
| Etalase dan sorotan | `services/etalase_service.py:4`; `services/pos_recommendation_service.py:112-154` | Isi dan peringkat per kelompok jual | - |
| Stok, ATP, papan stok | `services/fulfillment_service.py:40`; `services/papan_stok.py`; `services/katalog_service.py:25` | Tersimpan per varian, dijumlah per warna, dirinci per versi atau pemasok | Unduhan stok mendapat kolom Pemasok, tersembunyi dari sales |
| Titik pesan dan Saran Beli | `services/purchase_requisition_service.py:508-690`; `services/titik_pesan.py` | Titik pesan dan proyeksi dihitung per kelompok jual, lalu memilih pemasoknya. Bila per varian, warna yang stoknya penuh di Gistex tetap disarankan beli dari Suritex | Saran Beli dan Tanya KN menjawab sama |
| Pesanan, kekurangan, janji kedatangan | `services/alokasi_pesanan.py:575`, `:595` | Tetap per varian. Kedatangan versi lain hanya menjadi tawaran | Pesanan, faktur, surat jalan: §2 |
| Harga pokok | per kode barang | Tidak ada rumus yang berubah. Harga pokok terpisah per pemasok, itu yang benar | Laba per barang bisa dijumlah per artikel |
| Kontrak, PO, penawaran, permintaan | §3 | §3 | PO dan permintaan mencetak dasar beli dan nomor kontraknya |
| Kedatangan Barang | `services/goods_receipt_service.py:120-123`, `:280` | Peringatan beda pemasok dihapus, karena PO-nya sudah benar | Bukti terima tetap |
| Barang Masuk Manual dan impornya | `services/manual_receipt_service.py:98-105`; `services/bmm_import_service.py:479-492`, `:746-763` | Artikel dicari dari nama dan PT, tanpa pemasok, lalu variannya dibuat. Sekarang pemasok kedua selalu menjadi artikel baru. Warna bernama sama dari pemasok lain ditanyakan | Hasil impor menulis artikel, pemasok, warna |
| Opname dan pendaftaran awal | per kode barang | Petugas memilih varian dengan nama pemasoknya, atau `000` bila tidak tahu | Lembar hitung menulis pemasok |
| Label dan RFID | `services/rfid_label_template.py:324`, `:344` | Tidak berubah. Label tetap kode lengkap dan "Warna 023 ..." | Aplikasi alat pindai tidak ada di repo ini; pastikan tidak memecah kode sendiri |
| Rak | `services/placement_rules.py:131` | Aturan per artikel sekarang menampung semua pemasok | - |
| Retur pelanggan dan pemasok | `services/return_policy_service.py:229-240` | Asal tetap dari jejak PO roll; bila tidak ada, dari varian. Pengganti memakai versi yang sama | Nota retur tetap |
| Makloon | §4.4 | §4.4 | SPK menulis pemasok bahan |
| R&D | §4.3 | §4.3 | - |
| Pesanan khusus | `services/special_order_beli.py` | Pemasok lain = varian lain, jadi barang di pesanannya ikut diganti | Isi pesanan ke PO |
| Tanya KN | `services/ai_forecast.py:28`, `services/ai_actions.py:55` | Pemasok dari `pemasok_untuk`. Sales mendapat "versi", bukan nama | Laporan per pemasok baru bisa dijawab |
| Impor data klien, tata kelola master | `services/client_dataset_service.py:292`; `services/master_cleanup_validate.py:202` | Pemasok tidak lagi terkunci di artikel | Templat Excel |
| Pusat Export | `services/export_registry.py:46`, `:264` | Kolom artikel, pemasok, versi | Laporan terjadwal lama tetap jalan |

### 4.2 Per kejadian

| Kejadian | Kode dan varian | Beli | Barang dan stok | Penjualan |
|---|---|---|---|---|
| Dibatalkan | Varian yang belum dipakai dinonaktifkan. Nomor warna tidak dipakai ulang | PO batal tidak lagi menjadi "pernah dibeli". PO lain yang memakainya sebagai dasar tetap | Batal Barang Masuk Manual menghapus dasar "pernah datang" bila tidak ada yang lain | Pesanan batal melepas versinya |
| Ditolak | - | PO ditolak bukan dasar. Pesannya menyebut jalan keluar | Barang ditolak pemeriksa tetap di varian pemasok itu, jadi tagihannya ke pemasok yang benar | Toko menolak campur: sisanya menunggu |
| Sebagian | Pemasok kedua boleh punya sebagian warna saja | PO datang sebagian sudah menjadi dasar | - | Versi 1 dikirim dulu, versi 2 atau sisanya menyusul |
| Diubah belakangan | Pemasok varian tidak bisa diganti. Roll yang salah pemasok dipindah lewat "Betulkan pemasok" | Pemasok PO diganti: semua barisnya diperiksa dan pindah ke varian yang benar. Tidak bisa bila sudah ada yang diterima | Kode singkat pemasok tetap terkunci sesudah dipakai | Ganti versi lewat Ubah pesanan |
| Dua orang bersamaan | Kunci artikel dan indeks unik: varian yang sama hanya lahir sekali, yang kedua memakai yang sudah ada | Kontrak dihentikan saat PO disimpan: diperiksa lagi tepat sebelum PO ditulis | Dua impor untuk pemasok baru: satu menang, satu diminta mengulang | Dua sales mengambil versi yang sama: yang kedua mendapat tiga pilihan lagi |
| Server mati di tengah | Varian lahir dulu, baru kontrak. Varian tanpa dasar tidak bisa dibeli dan tidak tampil ke sales | Pemenang penawaran memakai nomor PO yang sudah ditetapkan (`services/rfq_service.py:183-188`); kontraknya ikut diulang dengan kunci yang sama | "Betulkan pemasok" memakai langkah lanjut milik ganti mutu (`services/grade_variant_service.py:23-31`) | - |
| Data lama | §1.6 | §3.4 | Roll tanpa pemasok tetap bisa dijual | Pesanan lama tidak dirinci versinya |
| Bulan sudah ditutup | Tidak ada jurnal: kode dan identitas bukan nilai | PO tidak menjurnal | "Betulkan pemasok" dicatat hari ini, tanpa jurnal, karena akun persediaan per PT, bukan per barang (`services/grade_variant_service.py:32`). Kartu stok bulan lama tidak berubah | Faktur lama tidak disentuh |

### 4.3 R&D (U20, U21, U22, T-31, T-32)

* Pemenang menentukan pemasok varian. Sekarang varian baru mewarisi pemasok artikelnya, siapa pun pemenangnya (`services/product_template_service.py:210-218`, dipanggil `services/product_variant_service.py:234`).
* Satu pemenang untuk semua warna yang lolos. Yang belum lolos lanjut ke ronde berikutnya.
* Artikel baru: tanpa kode sampai warna pertama disetujui, lalu artikel, kode, dan varian pertamanya lahir bersama. Sekarang ditolak `INDUK_WAJIB` (`services/rnd_spec_service.py:431`). Artikelnya tidak lagi menunggu pemasok, karena kodenya tidak memuat pemasok.
* Warna yang sudah ada dari Gistex, diuji lagi ke Suritex, dan Suritex menang: lahir varian Suritex dengan nomor warna yang sama. Bukan kontrak Suritex untuk varian Gistex.
* Kontrak pemenang langsung menunjuk variannya. Sekarang kontrak lahir dulu tanpa barang (`services/rnd_sample_service.py:1460`), lalu ditautkan (`:1302`).

### 4.4 Makloon (U03, U16, U17, U18)

* Pemasok varian hasil = mitra yang mengerjakan langkah itu, untuk **setiap** langkah. Sekarang hanya langkah terakhir yang diperiksa (`services/kode_produk_service.py:805-808`, `:811`). Jadi celup di dua mitra = dua varian; di data contoh sudah terjadi pada satu barang.
* Mitra wajib tertaut ke pemasok berkode singkat. Di data contoh ketujuh mitra belum. Belum tertaut: form memintanya di tempat, tidak menolak ordernya.
* Mitra diganti sebelum bahannya dikirim: varian hasilnya ikut diganti (`services/makloon_order_service.py:2764`; sekarang tidak). Pesanan yang menunggu hasilnya diperlakukan sebagai ganti versi.
* Bahan setara: BOM menunjuk artikel dan warna bahan, bukan varian pemasok. Resep dan rute sekarang menunjuk satu kode barang (`services/product_route_service.py:428-445`, `services/makloon_order_service.py:584`), sehingga benang dari pemasok lain dianggap bahan lain. Yang dipakai dan dicadangkan tetap satu varian per langkah.
* U03: tahap "sudah dicelup, belum dicetak" ditambah di Master Tahapan Proses. Kain di tahap itu punya artikel sendiri; variannya milik mitra celup, dan hasil akhirnya milik mitra printing.
* U16: satu order beberapa warna = satu tenun, lalu satu varian hasil per warna.
* U17: jasa mitra tanpa kontrak boleh dengan tarif sementara dan alasan. Bahan yang dibeli ikut §3.
* U18: benang dikirim langsung ke penenun tetap lewat PO, jadi aturan §3 berlaku. Yang berubah hanya tempat terimanya.
* U04: menu produksi sendiri disembunyikan lewat pengaturan. Tidak bergantung pada paket lain.

### 4.5 Layar gudang (T-36, T-41)

* Menu gudang menampilkan semua PT dan menyebut pemasoknya, karena petugas harus membedakan dua roll berwarna sama.
* Harga pokok pindah ke Keuangan dan dikelompokkan per artikel, warna, **dan pemasok**. Barang Masuk Manual tidak lagi memuat harga, jadi tidak bisa menjadi sumber "harga terakhir".

## 5. Paket kerja

Sakelar sementara `katalog.pemasok_kedua`, bawaan mati. Selama mati, server menolak membuat varian pemasok kedua di artikel yang sama. Dinyalakan sesudah VP-5, dihapus sesudah semua PT memakainya. VP-1 sampai VP-5 masuk ke versi terpasang bersama-sama: aturan beli tanpa varian pemasok kedua hanya akan menolak, dan varian kedua tanpa VP-3 akan tercampur di pesanan.

| Urut | Paket | Besar | Sesudah |
|---|---|---|---|
| 1 | VP-1 Kode pendek dan sumbu pemasok | besar | - |
| 2 | VP-2 Alat migrasi | sedang | VP-1 |
| 3 | VP-3 Penjualan mengenal versi warna | besar | VP-1 |
| 4 | VP-4 Boleh dibeli, satu fungsi dan semua pintu; grade selalu A | besar | VP-1, PP-07 |
| 5 | VP-5 Barang masuk, impor, dan betulkan pemasok | sedang | VP-1, VP-2 |
| - | *Migrasi A dan B di produksi, lalu sakelar dinyalakan* | | VP-1 sampai VP-5 |
| 6 | VP-6 Harga, titik pesan, etalase, insentif per kelompok jual | sedang | VP-3, PP-08 |
| 7 | VP-7 Pemilih pembelian dan kontrak per artikel | sedang | VP-4 |
| 8 | VP-8 R&D: pemenang menjadi varian, artikel baru | sedang | VP-4 |
| 9 | VP-9 Makloon: mitra, bahan setara, celup lalu printing | besar | VP-4, PP-39 |
| 10 | VP-10 Gabung artikel kembar dan laporan | sedang | VP-2, VP-6 |

VP-3 dan VP-4 boleh sejajar. VP-4 tidak boleh sejajar dengan PP-07 karena berkasnya sama.

**VP-1 Kode pendek dan sumbu pemasok**
* Berkas: `services/kode_produk_service.py`, `services/catalog_rules.py`, `services/product_template_service.py`, `services/product_variant_service.py`, `services/grade_variant_service.py`, `services/field_visibility.py`, `services/kode_migrasi_service.py`, `routers/product_templates.py`, `routers/admin.py`, `frontend/.../catalog/kodeProduk.js`, `FamilyForm.jsx`, `GenerateVariants.jsx`, `frontend/src/utils/rollLabels.js`.
* Fungsi baru: `varian_pemasok_service.pastikan(artikel, warna, mutu, pemasok)`, satu-satunya pembuat varian pemasok; `kelompok_jual(...)`.
* Uji yang harus gagal dulu: dua pemasok warna sama di satu artikel; pemasok impor di artikel yang sama; roll Gistex turun ke B tidak masuk B Suritex; nomor warna berikutnya benar di artikel berkode pendek (`services/kode_produk_service.py:283` sekarang mencari `-NNN` tepat sesudah kode artikel); artikel berkode pendek tidak meminta kode diketik; dua orang membuat varian yang sama serentak di MongoDB asli; nama dan label varian tidak memuat nama pemasok.
* Pemeriksa: **INV-VP-01**. Pola kode hanya ada di satu berkas server dan satu berkas layar; pemasok artikel tidak dibaca untuk membeli; di data, ruas pemasok kode = kode singkat identitasnya, dan satu nomor warna = satu warna.

**VP-2 Alat migrasi**
* Berkas: `services/varian_pemasok_migrasi.py`, `scripts/varian_pemasok.py` (`--rencana`, `--terapkan`, `--batalkan`), tautan pemasok antar-PT di `services/kode_produk_service.py` dan `routers/suppliers.py`.
* Uji: dijalankan dua kali hasilnya sama; mati di tengah lalu dilanjutkan; dibalik kembali persis; dibalik ditolak bila sudah ada pemasok kedua; hitungan stok dan nilai sama sebelum dan sesudah, di salinan data contoh.
* Pemeriksa: **INV-VP-02**, hitungan §1.8 dijalankan alatnya sendiri dan menggagalkan bila beda.

**VP-3 Penjualan mengenal versi warna**
* Berkas: `services/versi_warna.py` (pilih versi, tiga pilihan), `services/katalog_service.py`, `services/lot_checkout.py`, `routers/sales_orders.py`, `services/permintaan_perubahan_service.py`, `services/ekatalog_barang.py`, `services/pdf_resolvers.py`, `frontend/src/utils/variants.js`, `useAppActions.js`, `ProductQuickView.jsx`, `MobileQuickView.jsx`, `StokSales.jsx`.
* Uji: 800 dan 450, pesan 1.000, tidak lahir campuran tanpa persetujuan, dari komputer, HP, pesan ulang, dan Tanya KN; toko wajib satu lot; akun yang melihat mutu tidak mendapat dua baris kembar; nama pemasok tidak ada di jawaban, cetakan, dan unduhan untuk sales; dua sales bersamaan.
* Pemeriksa: **INV-VP-03**. Pesanan yang memuat dua varian satu kelompok jual wajib punya catatan persetujuan; kode layar yang menjumlah stok lintas versi tanpa menyebutnya ditolak.

**VP-4 Boleh dibeli**
* Berkas: `services/boleh_beli.py`, semua tempat di §3.3, `services/hpp_perkiraan.py`, `services/grade_service.py`, `config_catalog_core.py`, `POCreateForm.jsx`, `PrCreateModal.jsx`, `MobileMdBeli.jsx`, `SupplierItemFormModal.jsx`, `SpecFormModal.jsx`, `SpecVariantFields.jsx`, bibit data contoh dan uji.
* Uji: satu keadaan yang sama lewat 12 pintu menghasilkan jawaban yang sama; kontrak draf, dihentikan, belum mulai, dan habis kemarin; nama pemasok diketik; PO bahan makloon yang ditolak terlihat di ordernya; PO lama tetap bisa diterima; grade B yang dikirim klien menjadi A.
* Dibuat bersamanya: daftar "barang tanpa dasar beli" per pemasok, supaya kontraknya disiapkan sebelum aturannya menyala.
* Pemeriksa: **INV-VP-04**. Setiap fungsi yang menyimpan PO atau permintaan wajib memanggil `boleh_beli.wajib` (pola `scripts/guardrails/verify_alokasi_pesanan.py`); baris PO baru tanpa `dasar_beli` = merah.

**VP-5 Barang masuk, impor, dan betulkan pemasok**
* Berkas: `services/manual_receipt_service.py`, `services/bmm_import_service.py`, `services/goods_receipt_service.py`, `services/grade_variant_service.py` (mesin pindahnya dijadikan bersama), `services/client_dataset_service.py`, layar pendaftaran awal.
* Uji: impor CERUTY dari pemasok kedua tidak membuat artikel baru; "43" dari pemasok kedua ditanyakan; pindah pemasok untuk roll yang dipesan ditolak; mati di tengah lalu dilanjutkan; jumlah stok tetap.
* Pemeriksa: menambah INV-VP-01: varian barang masuk = varian pemasok dokumennya.

**VP-6 Harga, titik pesan, etalase, insentif**
* Berkas: `services/pricelist_service.py`, `services/customer_price_service.py`, `services/purchase_requisition_service.py` (Saran Beli), `services/titik_pesan.py`, `services/etalase_service.py`, `services/pos_recommendation_service.py`, `services/commission_rate_service.py`, `services/ai_forecast.py`.
* Uji: ganti harga sekali, kedua versi berubah; versi baru tidak lahir berharga nol; Gistex penuh dan Suritex kosong tidak menyarankan beli.
* Pemeriksa: **INV-VP-05**. Harga dalam satu kelompok jual sama, kecuali yang bertanda "harga dipisah".

**VP-7 Pemilih pembelian dan kontrak per artikel**: contoh rancangan T-18 sampai T-20 yang sudah disetujui (U12), dipakai permintaan, PO, penawaran, dan kontrak. Berkas: satu komponen pemilih, `services/contract_service.py`, `routers/supplier_contracts.py`. Uji: pemilih dan server sepakat untuk setiap barang; 40 artikel dan 60 warna. Pemeriksa: pemilih barang lain di form pembelian ditolak.

**VP-8 R&D**: §4.3. Berkas: `services/rnd_sample_service.py`, `services/rnd_spec_service.py`, `services/rnd_flow_service.py`, layar Buat sample dan Putuskan hasil (U23). Uji: pemenang bukan pemasok artikel; tiga warna, dua lolos; artikel baru yang gagal tidak meninggalkan apa-apa; mati sesudah kontrak lahir. Pemeriksa: pemasok varian hasil sample = pemenangnya.

**VP-9 Makloon**: §4.4. Berkas: `services/makloon_order_service.py`, `services/process_recipe_service.py`, `services/product_route_service.py`, `services/article_chain_service.py`, `services/material_reservation_service.py`. Uji: ganti mitra; benang dari dua pemasok untuk satu BOM; celup lalu printing; satu order tiga warna. Pemeriksa: pemasok varian hasil = mitra langkahnya.

**VP-10 Gabung artikel dan laporan**: §1.7, lalu laporan "stok, beli, dan laba per artikel, dirinci pemasok". Uji: gabung lalu batalkan; artikel dengan rute dan tarif insentif di kedua sisi; kode lama dipindai sesudah digabung.

### 5.1 Bertabrakan dengan paket audit

| Paket audit | Hubungan | Cara |
|---|---|---|
| **PP-07** harga beli satu cara | Berkas yang sama persis dengan VP-4: `purchase_orders.py`, `pr_sourcing_service.py`, `rfq_service.py`, `blanket_po_service.py` | Kerjakan berurutan oleh orang yang sama: PP-07 dulu, lalu VP-4. PP-07 menentukan harganya, VP-4 menentukan bolehnya |
| **PP-30** PO berubah | Sama-sama mengubah `po_amendment_service.py` | Sesudah VP-4; ganti pemasok sudah diatur di sini |
| **PP-08** harga jual | Pintu harga yang sama dengan VP-6 | PP-08 dulu. Beri tahu PP-08 bahwa kunci harganya kelompok jual |
| **PP-17** mutu | `grade_variant_service.py`, `grade_service.py` | VP-1 dulu, karena jebakan nomor 2 harus tertutup sebelum mutu dirapikan |
| **PP-27** ubah pesanan | Ganti versi memakai layanannya | VP-3 menambah satu pilihan; bila PP-27 sedang jalan, tunggu |
| **PP-04** barang datang, **PP-11** nilai masuk | `goods_receipt_service.py`, tidak mengubah hitungannya | Boleh sejajar; VP-5 hanya menyentuh pemilihan barang |
| **PP-06**, **PP-20**, **PP-18** pemegang roll, label, opname | "Betulkan pemasok" memakai aturan pemegang dan label | VP-5 sesudah PP-06 lebih baik, tetapi tidak wajib |
| **PP-09** koreksi harga, **PP-10** cara bayar | Pesanan yang sama, isian lain | Sejajar |
| **PP-16** retur pemasok | Pemasok roll menjadi lebih pasti | Sejajar |
| **PP-19** kamus status | "PO yang sah" harus memakai kamusnya | Pakai kamus bila sudah ada |
| **PP-24** cetakan | Tambahan "(versi 1)" di `pdf_resolvers.py` | VP-3 sesudah PP-24, atau digabung |
| **PP-03**, **PP-05**, **PP-25**, **PP-26**, **PP-28**, **PP-29** | Tidak bertabrakan. Rollnya sudah per kode barang | Sejajar |
| **PP-12** sampai **PP-15**, **PP-21** sampai **PP-23** | Tidak bersinggungan | Sejajar |

Di luar rentang itu: PP-39 (makloon) dengan VP-9, PP-55 sampai PP-57 dengan VP-6 dan VP-7, PP-73 (Tanya KN) dengan VP-6.

### 5.2 Keputusan bawaan yang bisa diubah pemilik

| No | Bawaan | Kalau keliru |
|---|---|---|
| D1 | Asal lokal atau impor pindah ke varian bersama pemasoknya | Pemasok impor tidak bisa masuk artikel yang sama |
| D2 | "Pernah dibeli" dihitung per artikel dan pemasok, bukan per warna. Warna yang belum pernah dibeli memakai harga warna terakhir artikel itu | Warna mahal terisi terlalu murah; harganya masih terlihat dan bisa diubah |
| D3 | Kontrak dan riwayat dihitung per PT | PT lain harus membuat kontraknya sendiri |
| D4 | Harga jual sama untuk semua versi | Bisa dipisah per versi |
| D5 | Mitra makloon berbeda = varian berbeda, sama seperti pemasok | Jumlah varian bertambah bila mitra sering berganti |
| D6 | Pemenang penawaran otomatis menjadi kontrak harga, berlaku sampai tanggal di penawarannya | Tanggal kosong ditanyakan |
| D7 | Tidak ada tombol lewati. Keadaan darurat = buat kontrak singkat | - |

## 6. Pertanyaan untuk pemilik

> **Dijawab 28 Des 2026: "Setuju ketiganya".** P1, P2, dan P3 mengikuti sarannya (V1, V2, V3 di `docs/audit/pintu-2026-12-27/KEPUTUSAN_PEMILIK.md`).

**P1. Warna yang sama dari dua pemasok: bagaimana sales melihatnya?**
Saran: satu warna tampil sekali, dengan tulisan "2 versi warna". Pesanan diambil dari satu versi. Dicampur hanya bila tokonya setuju, dan nama orang tokonya dicatat.
Kalau tidak: sales melihat dua baris bernama sama, atau toko menerima dua celupan tanpa diberi tahu.

**P2. Barang yang masuk lewat Barang Masuk Manual dan opname, tanpa PO: dianggap pernah dibeli dari pemasok itu?**
Menurut catatan opname 22 Des, ini keadaan CERUTY Gistex. Barangnya ada, tetapi harga belinya tidak dicatat, jadi "harga terakhir" belum ada.
Saran: ya. Untuk pembelian pertama harganya diketik dan disetujui Manajer; sesudah itu memakai harga terakhir.
Kalau tidak: semua barang yang ada sekarang harus dibuatkan kontrak dulu sebelum bisa dibeli lagi.

**P3. Adakah kain yang sama tetapi sekarang tercatat sebagai dua artikel?** Contoh yang perlu dilihat: CERUTY (Gistex), CERUTY ULTRAFINE L (Suritex), dan CERUTY UL (Budi Agung).
Saran: sistem menyiapkan daftarnya, MD yang memutuskan satu per satu, dan tidak ada yang digabung otomatis.
Kalau tidak: kain itu tetap dua artikel, dan stok serta penjualannya tidak pernah terlihat utuh.

## 7. Yang belum diperiksa

* Data produksi. Semua angka di sini dari data contoh, yang belum punya satu pun kode format baru dan tidak punya kontrak beli per barang.
* Aplikasi alat pindai C5. Kodenya tidak ada di repo ini.
* Spesifikasi ini belum ditinjau orang lain. VP-3 sampai VP-6 menyentuh harga, stok, dan akses, jadi hasilnya wajib ditinjau oleh yang bukan pembuatnya.
