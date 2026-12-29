# Rancangan paket "Barang masuk" (catatan pemilik 1, 2, 3, 4, 5, 10, 13)

> Disetujui pemilik 29 Desember 2026: "Setuju keduanya". Keputusannya W10 sampai W19 di `docs/audit/pintu-2026-12-27/KEPUTUSAN_PEMILIK.md`; bila berbeda, keputusan itu yang berlaku.

29 Des 2026. Kode dibaca di `5bcc757f`. Belum ada yang dibangun. Gambarnya di folder ini (`a` sampai `e`).
**Intinya:** petugas Transit memfoto surat jalan, isi per roll terisi sendiri, lalu ia hanya menekan Sesuai atau membetulkan yang beda. Label dicetak
dari kedatangan itu juga, MD Quality mengecek tanpa SPK, dan barangnya jalan ke gudang jenisnya. Cara menerima yang lama ditutup di penggabungan yang sama.

> **Penting supaya tidak dikerjakan dua kali.** Isi rancangan ini sama dengan tiga paket audit yang belum dimulai: **PP-04** (barang datang, A01, C14, C15),
> **PP-38** (mutu per roll di SPK, A22), dan bagian label dari **PP-20** dan **PP-65**. Usul: temuan paket-paket itu dikerjakan di sini, bukan sebagai paket tersendiri.

## 1. Alur per peran (gambar `a`, `b1`, `b2`)

| Peran | Langkah | Yang berubah dari sekarang |
|---|---|---|
| Petugas Transit | Foto surat jalan. Pemasok, PO, barang, dan isi per roll terisi | Pengirim dan PO tidak dipilih dulu; keduanya diusulkan dari foto |
| Petugas Transit | Tiap roll: **Sesuai** atau **Beda**. Ada **Sisanya sesuai** | Sekarang semua roll diketik, angka surat jalannya disembunyikan, dan baru bisa mulai sesudah Admin Gudang memeriksa bacaan |
| Petugas Transit | Cetak dan tempel label | Sekarang Kedatangan tidak punya tombol cetak sama sekali |
| Admin Gudang | Memutus roll yang beda, lalu menutup | Tetap (C14, C15). Yang semuanya sesuai: pertanyaan 2 |
| MD Quality | Cek warna dan handfeel, 1 roll per lot, lalu Lolos, Tolak, atau Minta inspeksi | Tanpa SPK dan tanpa penugasan. Putusannya per lot, tidak menunggu lot lain |
| Operator QC gudang | Inspeksi 4 poin dengan SPK di Gedung Inspeksi | Hanya bila diminta (W4). Mesinnya tetap |
| Admin Gudang, lalu petugas gudang simpan | Terbitkan draf perintah simpan, bawa, taruh di rak | Tetap. Drafnya sudah lahir sendiri menurut jenis kain |
| MD | Unggah packing list barang impor sebelum barang tiba | Baru (gambar `e`) |

Soreang dan Jakarta: langkah yang sama di gudangnya sendiri, tanpa Transit, lalu langsung ke rak. Hasil makloon memakai layar yang sama.

## 2. Enam bagian: dipakai, diubah, ditutup

### 2.1 Kedatangan (catatan 1)
* **Dipakai:** `goods_receipts` dan seluruh pintunya, pembaca foto (`goods_receipt_ocr_service`), daftar roll dari surat jalan (`lines[].expected_rolls`), pembanding
  tertulis dengan diterima (`roll_check`), selisih dan penutupnya, pagar gudang (`placement_rules`), draf perintah simpan (`putaway_draft_service`).
* **Diubah:** satu baris langkah dan satu tabel roll (sekarang langkah dan daftar roll masing-masing tampil dua kali). Keterangan mesin pembaca pindah ke Pengaturan. Kotak kedua menjadi tombol
  Tambah roll. `start_count` cukup izin menghitung. Satu rute baru `…/lines/{n}/rolls/sesuai` (daftar nomor urut) yang memanggil `add_counted_roll`, bukan penulis baru.
* **DITUTUP:** Terima per PO di komputer dan HP (pindai label, ketik jumlah), kendala cara lama untuk barang masuk, tab dan pengaturan "Cara mencatat barang datang".
  Tugas yang sudah setengah jalan diselesaikan dengan cara lama (penandanya sudah ada, `legacy_in_flight`).

**Akibat berhenti "hitung tanpa melihat angka".** Petugas bisa menekan Sesuai tanpa mengecek, jadi pemasok yang mengirim kurang bisa lolos. Penjaganya: aplikasi memilih 1 roll per lot untuk
sungguh diukur; tiap roll menyimpan caranya (diukur, atau dicocokkan); laporan Selisih pemasok dihitung dari roll yang diukur saja supaya tidak terlihat lebih bagus dari kenyataan.

| Pengaturan | Sekarang | Nanti |
|---|---|---|
| `receiving.blind_count` | Hidup | **Mati**. Pilihannya tetap ada per PT |
| `receiving.mode` | Cara lama | **Per kedatangan**, lalu pengaturannya dihapus sesudah tugas lama habis |
| `receiving.ukur_contoh_per_lot` (baru) | - | 1. Boleh nol |
| `receiving.ocr_enabled` | Mati | Tetap mati sampai dinyalakan per PT. **Tanpa ini isinya tidak terisi sendiri**; petugas mengetik atau memindai label |

Surat jalan yang hanya menulis jumlah total tidak dibagi rata: rollnya muncul tanpa panjang dan harus diukur (aturan lama, tetap).

### 2.2 Kamus pemasok (catatan 2, gambar `c`)
* **Dipakai:** menu Barang Pemasok (`supplier_items`), pencocok baris (`dn_rules.match_line`), kartu lot (`inventory_lots.supplier_lot`), dan nama lot versi kita yang sudah ada (`internal_alias`).
* **Diubah:** `supplier_items` menjadi satu-satunya kamus: nama + warna + kode (kode boleh kosong), berlaku untuk semua PT. Diajari saat baris surat jalan dikonfirmasi ("Ingat", bawaan tercentang).
  Nama lot "Lot 1, Lot 2" terisi menurut urutan per barang per kedatangan; `lot.alias_unique_scope` mendapat pilihan "per kedatangan" sebagai bawaan.
* **DITUTUP:** peta barang di profil surat jalan (`supplier_dn_profiles.item_map`, isinya dipindah sekali), tombol "Simpan ke katalog pemasok", dan pembacaan langsung `products.supplier_colors`.
  Tempat menyimpan **3 menjadi 1**. Profil surat jalan tetap untuk format angka dan nama lain pemasok. Warna di data barang tetap untuk kartu warna R&D.

**Uji kecil (dijalankan, lalu dibuang dari pohon; salinan dan hasilnya di `bukti/`):**
1. *Lot pemasok pertama dipakai semua lot:* **TERBUKTI.** Tiga roll, lot 72315 dan 72316, lewat pintu Kedatangan: kedua kartu lot tercatat 72315. Rollnya sendiri benar. Sumbernya
   `inbound_complete_service.py` (`_supplier_lot`, satu nilai untuk semua lot).
2. *Ditemukan sambil jalan:* kode sama dengan dua warna, kamus hasil belajar hanya mengingat warna terakhir. Surat jalan RED dikenali sebagai barang biru dan ditandai "pasti cocok". **TERBUKTI** (`dn_rules.desc_key`).

Keduanya salah di kode sekarang, jadi bagian M0 sebaiknya masuk paling dulu. Kartu lot yang sudah terlanjur salah bisa dibetulkan dari rollnya, sesudah dilihat dulu dan disetujui.

### 2.3 LAK (catatan 3)
Kolom `lak` di `goods_receipts` dan `inventory_lots`, kosong. Kedatangan menurunkannya ke lot saat ditutup, jadi nanti cukup diisi di satu tempat. Roll membacanya lewat lotnya, tidak disimpan ulang.
Satu surat jalan beberapa PT = satu LAK. Tidak ada layar, label, cetakan, unduhan, atau pengaturan yang menampilkannya; satu pemeriksa memastikan itu. **Tidak ada pintu baru.**

### 2.4 MD Quality dan inspeksi (catatan 4, gambar `a`)
* **Dipakai:** dokumen pemeriksaan yang sudah lahir sendiri tiap barang datang (`ensure_for_qc_task`, `md_only`), tahanan warna, SPK 4 poin, penanda "minta inspeksi", `choose_destination`.
* **Diubah:** untuk MD Quality dokumen itu tidak lagi disebut SPK, tidak ditugaskan, dan hilang dari daftar SPK; yang mengisi tercatat sebagai pemeriksanya. Ini mengganti keputusan 21 Okt (Q-06b: MD Quality mengisi sesudah SPK
  ditugaskan). `qc.md_sampling_min` (1) dihitung per lot. `_release_quarantine` bisa melepas per lot; sekarang satu putusan untuk semuanya. Barang Masuk Manual ikut dicek.
* **DITUTUP:** jendela 4 poin tanpa SPK (`POST /inbound/rolls/{id}/inspect`, `RollInspectionModal`), jendela putusan lama (`…/qc-decision`), isian contoh di antrean lama (`…/qc/tasks/{id}/plan`).

Jalan dari Transit: lolos MD → tersedia dan bisa dijual → draf perintah simpan lahir → diterbitkan → tiba → rak. Diminta inspeksi → draf ke Gedung Inspeksi → SPK 4 poin → draf ke gudang jenisnya.

### 2.5 Label dan tag (catatan 5, gambar `d`)
Sekarang **55 tombol, 4 cara cetak**, 13 di antaranya tidak tercatat. Nanti **12 tombol, 1 jendela**.

| Layar | Peramban | Antrean QR | RFID | Cetak ulang | Nanti |
|---|---|---|---|---|---|
| Terima cara lama (komputer dan HP) | 4 | 2 | 3 | 6 | Ikut ditutup. Gantinya 2 di Kedatangan |
| Potong kain dan sample | 8 | 0 | 3 | 1 | 2 (komputer, HP) |
| Barang BS | 2 | 3 | 0 | 0 | 1 |
| Rincian lot | 2 | 1 | 1 | 1 | **Ditutup**, tinggal keterangan |
| Rincian PO | 1 | 1 | 1 | 1 | **Ditutup**, tinggal keterangan |
| Satu roll (kartu roll, Tag RFID, pindai HP) | 1 | 0 | 1 | 2 | 2 (komputer, HP) |
| Menu Label dan Tag | 0 | 1 | 3 | 0 | 2 (Cetak label, Ganti tag) |
| Barang Masuk Manual; Pendaftaran awal | 0 | 0 | 2 | 2 | 1 dan 1 |
| Muat di HP; Opname | 0 | 0 | 1 | 1 | 1; Opname **ditutup** |

* **Dipakai:** `PrintRfidDialog`, dan aturan "jenis label mengikuti printer" yang sudah ada di Cetak ulang. "Printer di komputer ini" menjadi pilihan printer dan ikut tercatat lewat `…/label-prints`.
* **Diubah:** `PrintRfidDialog` menjadi satu jendela Cetak label. Berkas `rfid_*` di server tidak perlu diubah untuk ini.
* **DITUTUP:** cetakan peramban di `utils/rollLabels.js` yang dipanggil langsung, `RollLabelActions`, `KirimLabelQr`, `CetakUlangDialog` (menjadi satu pilihan di jendela itu). Label rak dan label barang tidak termasuk.
* **Berhenti dan tanya:** "roll baru dihitung bertag sesudah labelnya keluar" di layar bisa dibaca dari data yang ada. Mengubah aturan tag yang dipakai **gerbang** tidak termasuk rancangan ini.

### 2.6 Impor (catatan 13, gambar `e`)
* **Dipakai:** `goods_receipts` yang sama (lahir sebagai draf dari PO), nomor packing list mengisi tempat nomor surat jalan, pembaca PDF yang sama, tab Akan datang, kamus, layar cocokkan roll.
* **Diubah:** Excel dibaca di server sendiri; pembaca kolom dan panjang per roll diangkat dari `bmm_import_service` menjadi satu modul bersama. Izin baru `goods_receipt.packing_list` untuk MD: mengunggah dan memasangkan barang,
  tidak bisa menghitung atau menutup. Batas PDF (`receiving.ocr_max_pages`, 5) dinaikkan menjadi 20.
* **DITUTUP:** tidak ada pintu lama; sekarang barang impor tidak punya jalan. Ini satu-satunya pintu yang bertambah.

## 3. Hitungan pintu (menurut buku pintu resmi, `pekerjaan.json`)

| Pekerjaan | Sekarang | Nanti | | Pekerjaan | Sekarang | Nanti |
|---|---|---|---|---|---|---|
| Barang pemasok masuk stok | 7 | 3 | | Membuat pemeriksaan | 10 | 9 |
| Menghitung roll datang | 7 | 3 | | Memeriksa mutu satu roll | 3 | 2 |
| Memutus yang tidak sesuai | 5 | 2 | | Memutus karantina | 2 | 1 |
| Menolak di pintu gudang | 3 | 2 | | Menentukan jumlah contoh | 2 | 1 |
| Mencatat kedatangan | 4 | 4 (kurang 1, tambah 1) | | Mencetak label roll | 3 | 1 |
| Mengisi surat jalan | 4 | 4 (kurang 1, tambah 1) | | Mencetak ulang label | 4 | 3 |
| Mendaftarkan barang pemasok | 5 | 5 (tempat simpannya 3 menjadi 1) | | Memberi tag | 6 | 5 |
| | | | | **Jumlah** | **65** | **45** |

Dibuktikan `verify_satu_pintu.py` di penggabungan yang sama. Yang "tambah 1" adalah unggahan packing list MD. Pemeriksa baru: **INV-DATANG-01** roll barang datang hanya lahir dari Kedatangan; **INV-KAMUS-01** nama
pemasok hanya dicocokkan lewat kamus; **INV-LABEL-01** label roll hanya dicetak lewat jendela Cetak label; dan lot pemasok di kartu lot harus sama dengan rollnya.

## 4. Kejadian yang tidak lancar

| Kejadian | Jadinya |
|---|---|
| Foto buram, atau pembaca mati | Kedatangan tetap jalan: isi diketik atau label dipindai. Foto bisa menyusul |
| Satu angka tidak terbaca | Rollnya muncul tanpa panjang, tidak masuk "Sisanya sesuai", harus diukur |
| Surat jalan hanya jumlah total, kiloan, atau meter | Total: diukur per roll. Kilo: kolomnya kilo. Meter: diubah ke satuan PO, dua-duanya ditulis |
| Roll di truk tidak ada di surat jalan | Tambah roll; masuk daftar selisih |
| Roll di surat jalan tidak ada di truk | "Tidak ada di truk", selalu dilaporkan. Sisa PO tetap menunggu |
| Barang tidak dikenal, atau tidak ada di PO | Dipilih dari barang PO dan diingat. Tidak ada di PO: baris ditolak atau PO direvisi |
| Salah mengajari kamus | Diganti di Barang Pemasok, siapa dan kapan tercatat. Stok yang sudah masuk tidak ikut berubah, layar menyebut kedatangan yang memakainya |
| Satu surat jalan untuk beberapa PO atau PT | Dipecah per PT seperti sekarang; petugas mencocokkan sekali |
| Dua petugas menekan Sesuai untuk roll yang sama | Satu saja yang tercatat. Perlu pengunci (kedatangan + baris + nomor urut); sekarang hanya diperiksa sebelum ditulis, celahnya **belum diuji** |
| Server mati saat "Sisanya sesuai" atau saat menutup | Roll yang sudah tertulis tetap, ditekan lagi melanjutkan sisanya. Tutup memakai pelanjut yang sudah ada |
| HP tanpa sinyal | Masih butuh sinyal seperti sekarang. Antrean HP dikerjakan PP-29 |
| Label gagal keluar | Rollnya tetap "belum dicetak"; perintah simpan bisa disiapkan tetapi tidak diterbitkan sebelum labelnya siap (aturan lama) |
| Gudang tujuan menolak jenis kainnya | Ditolak dengan sebabnya sebelum dihitung (ATURAN-GUDANG) |
| MD Quality belum datang | Barang tertahan di Transit. Umurnya tampil; lebih dari 1 hari diingatkan |
| MD menolak satu lot | Lot itu tinggal di Transit dan masuk Retur ke Supplier. Lot lain tetap jalan |
| Diminta inspeksi sesudah barang di rak | Bisa. SPK dibuat dari kartu roll, rollnya dibawa ke Gedung Inspeksi |
| Panjang ketahuan salah sesudah ditutup | Ubah data roll (A06). Kedatangan yang sudah ditutup tidak dibuka lagi |
| Bulan sudah ditutup | Ditolak saat menutup, sebelum apa pun ditulis (sudah ada) |
| Packing list direvisi, atau impor datang bertahap | Diganti selama belum dihitung. Sisanya tetap di Akan datang |
| Impor tiba sebelum packing list ada | Gudang mencatat dan menghitung dulu, MD menyusulkan |

## 5. Berkas dan tabrakan

* **Server:** `goods_receipt_service`, `goods_receipt_close_service`, `goods_receipt_ocr_service`, `dn_rules`, `supplier_dn_profile_service`, `supplier_item_service`, `receiving_roll_service`, `inbound_complete_service`, `lot_service`,
  `inspection_service`, `qc_service`, `putaway_draft_service`, `manual_receipt_service`, `bmm_import_service`, `config_catalog_ops`, `permissions_config`, `indexes`. Rute: `goods_receipts`, `inbound_*`, `inspections`, `qc_inspection`, `supplier_items`.
* **Layar:** `wms/grn/`, `wms/inbound/`, `InboundScanInterface`, `QCInspection`, `RollInspectionModal`, `inspections/`, `mobile/gudang/` (Masuk, Terima, SuratJalan, SuratJalanRinci, Potong, Pindai, Muat), `mobile/mutu/`, `rfid/`, `supplier-items/`,
  `PODetailPanel`, `LotDetailPanel`, `inventory/bs/`, `wms/cutting/`.

| Tabrakan | Cara |
|---|---|
| ALUR-KIRIM (sedang dibangun): `mobile/gudang/Muat.jsx`, `Masuk.jsx`, buku pintu, `permissions_config` | M4 (label) sesudah ALUR-KIRIM masuk. Yang lain boleh bersamaan |
| PP-04, PP-38, PP-20, PP-65 | Temuannya dibawa ke sini, jangan dimulai terpisah |
| Potong kain (hanger, katalog, standar; catatan 11) | M4 menyentuh tombol cetaknya saja |

## 6. Bagian kerja

| Bagian | Isi | Bisa digabung sendiri karena | Taksiran |
|---|---|---|---|
| M0 | Dua kesalahan yang terbukti: lot pemasok per lot, kamus kode + warna | Kecil, tidak mengubah layar | 1 jam |
| M1 | Kedatangan satu layar (komputer, HP), Sesuai dan Beda, cetak label dari situ, kolom LAK, **tutup Terima per PO** | Pintu baru dan yang lama sekaligus | 6 sampai 9 jam |
| M2 | Satu kamus, isinya dipindah, nama Lot 1 dan 2 | Sesudah M1 (layar yang sama) | 3 sampai 4 jam |
| M3 | MD Quality tanpa SPK, putusan per lot, **tutup dua jendela mutu lama** | Boleh bersamaan dengan M1 | 4 sampai 6 jam |
| M4 | Satu jendela Cetak label, **tutup 43 tombol** | Sesudah M1 dan ALUR-KIRIM | 3 sampai 4 jam |
| M5 | Packing list impor | Sesudah M2 | 3 sampai 4 jam |
| | Tinjauan sekali di akhir dan perbaikannya | | 2 sampai 3 jam |

Jumlah **22 sampai 31 jam kerja**, sekitar 13 sampai 18 jam di jam dinding (M3 di samping M1). Dasarnya jam yang tercatat, bukan rasa: ATURAN-GUDANG 49 menit untuk satu pemeriksa di banyak pintu; 18 pekerja sejak 28 Des
memakai 39 jam aktif, yang terlama 9,6 jam, dan 25% dari jam itu menunggu uji; PP-03 yang sebesar M1 dan mengubah alur sudah lewat 14 jam sebelum dijeda. M1 yang paling mungkin meleset.

**Uji** (selama membangun hanya yang tersentuh; uji luas dan gate sekali di akhir): satu berkas per kejadian di bagian 4. Dua orang bersamaan dan server mati di tengah hanya untuk "Sisanya sesuai", tutup kedatangan, dan putusan MD per lot. Selesai
berarti contoh ini berjalan di layar: PO berisi woven dan knitting, 2 lot, tiba di Transit sampai rak masing-masing, dengan empat akun berbeda; PO yang sama di Soreang; satu impor dari Excel.

## 7. Diputuskan sendiri, bisa diubah

1. Roll yang tertulis 50 dan terukur 48,5 masuk stok 48,5. Batas "beda" memakai toleransi yang sudah ada.
2. Petugas boleh mengajari kamus, tetapi pilihannya hanya barang di PO itu.
3. "Lot 1" hanya nama pendek per barang per kedatangan. Nomor lot aplikasi tetap unik dan nomor pemasok tetap disimpan, jadi Lot 1 di dua kiriman tidak tercampur.
4. Barang Masuk Manual yang diketik ikut dicek MD Quality. Stok lama yang diunggah dari Excel dan Pendaftaran awal tidak.
5. Rincian PO, rincian lot, dan opname tidak mencetak lagi; keterangannya membuka menu Label dan Tag dengan roll sudah terpilih.
6. LAK belum punya pengaturan. Pengaturannya dibuat saat Anda mau memakainya.

## 8. Yang hanya bisa dijawab pemilik

1. Petugas tinggal menekan Sesuai. Tetap ada roll yang wajib diukur? **Usul: 1 roll per lot, dipilih aplikasi.** Tanpa itu, kekurangan kecil dari pemasok tidak akan ketahuan.
2. Kalau semua roll sesuai, barang boleh langsung masuk stok tanpa menunggu Admin Gudang menutup? **Usul: ya, hanya bila tidak ada satu pun yang beda**, dan bisa dimatikan per gudang. Ini melonggarkan jawaban A01.
3. Nomor lot pemasok yang sama datang lagi di kiriman lain. Lot lama, atau lot baru? **Usul: lot baru**, sesuai penjelasan Anda soal LAK, dan layar menyebut "nomor ini pernah datang 12 Des".
4. Hitungan barang impor beda dengan packing list. Siapa yang memutus? **Usul: MD**, karena MD yang berhubungan dengan pemasoknya. Admin Gudang hanya mencatat yang ada.
5. Packing list PDF dibaca layanan AI yang sama dengan foto surat jalan, jadi isinya keluar dari server kita. Boleh? **Usul: boleh untuk packing list tanpa harga.** Yang Excel dibaca di server sendiri.

## 9. Risiko terbesar

1. **"Sisanya sesuai" ditekan tanpa mengecek.** Penjaganya roll contoh, dan laporan yang memisahkan roll diukur dari roll yang hanya dicocokkan.
2. **Pembaca foto tidak dinyalakan atau sering salah.** Ketepatannya pada foto asli belum pernah diukur. Tanpa pembaca, layar baru tetap rapi tetapi petugas masih mengetik.
3. **Menutup Terima per PO sebelum semua gudang terbiasa.** Tugas yang setengah jalan dibiarkan selesai, dan sebelum ditutup dihitung dulu PT mana yang masih memakainya.
