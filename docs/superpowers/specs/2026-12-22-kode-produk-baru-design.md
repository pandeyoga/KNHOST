# Rancangan — Kode produk baru (proyek 1 dari 3)

Tanggal: 22 Des 2026 · Permintaan & keputusan pemilik 22 Des · Proyek berikutnya: (2) etalase lintas pemasok, (3) e-katalog.

## 1. Maksud
Kode produk sementara/lama (`TMP-…`, `KNWVN0012-L-NVYX-XA-XX-XX`) diganti format yang dipahami staf:
**`KF-WV26000001-L-ABC-002`** = PT · kategori + tahun + nomor urut · asal · pemasok · warna. Barang yang sama dari
pemasok berbeda menjadi artikel berbeda (fondasi proyek 2: satu etalase di POS, rincian pemasok untuk admin sales).

## 2. Keputusan pemilik (22 Des)
| # | Keputusan |
|---|---|
| P-1 | Kode PT: **KF** Kanda Fabric, **ST** Sukacita, **CS** Cipta Sandang Textile. |
| P-2 | Kategori ikut kategori yang ada (akan ditambah), kode **2 huruf**. |
| P-3 | Asal **L** lokal, **I** impor. |
| P-4 | Pemasok dicatat di master produk; pilihan pemasok tampil untuk **admin sales, bukan sales**. Barang sama pemasok berbeda **tidak disamakan** (artikel berbeda). |
| P-5 | Produk lama **diganti** ke format baru. |
| P-6 | Usulan disetujui ("ya setuju"): akhiran warna urut per artikel; grade tidak di kode artikel; kode tidak berubah sesudah dibuat. |

### 2.1 Keputusan pemilik lanjutan (22 Des, sesudah rancangan)
| # | Keputusan | Penerapan |
|---|---|---|
| P-7 | Harga grade B/BS berbeda dari A → R-1 (grade A tanpa akhiran, grade lain berakhiran) **dikonfirmasi**. *(Bagian "grade A tanpa akhiran" diganti P-14, 24 Des.)* | Tetap (Task 0–1). |
| P-8 | R-10 dikonfirmasi — label roll kode lengkap; dokumen pelanggan (penawaran/SO/SJ/faktur) kode tersamar seperti tampilan sales. | Tetap (Task 2). |
| P-9 | Produk demo/uji di produksi (`DMO-…`, "test1" `RND-SPEC-00001`) boleh dihapus — dikerjakan saat jalan produksi dengan daftar pasti dan backup; cara: arsip/nonaktif (bukan hapus permanen). Alat ganti kode harus MELEWATI induk/produk yang sudah diarsip/nonaktif. | R-16 (Task 6). Pengarsipan data demo sendiri = langkah jalan produksi (STOP & ASK, daftar pasti + backup). |
| P-10 | Salinan pemasok perusahaan grup memakai SATU kode singkat bersama. | R-15 (Task 6). |
| P-11 | Barang hasil makloon: segmen pemasok kode artikel = **mitra makloon langkah terakhir** rantai (bukan PT sendiri). "Untuk makloon ya kode makloon terakhir saja." | R-7 diperbarui, R-17 (diterapkan, opsi B — Task 6). |
| P-12 | Di tag/label grade hanya lewat akhiran kode, tanpa tulisan "Grade" terpisah. | Task 7. |
| P-13 | Ganti grade roll = roll pindah ke varian grade itu (dibuat bila belum ada), harga ikut varian, label dicetak ulang. | Task 7. |

### 2.2 Keputusan pemilik 24 Des 2026
| # | Keputusan | Penerapan |
|---|---|---|
| P-14 | **Grade A juga masuk kode.** Setiap kode varian BARU berakhiran grade, termasuk A: `KF-WV26000001-L-ABC-002-A`, `…-002-B`, `…-002-BS`. Kode artikel (induk) tidak berubah (`KF-WV26000001-L-ABC`). Kode varian lama tanpa akhiran yang masih tersimpan (`kode_lama`, label fisik lama, dokumen historis) tetap sah dan **dibaca grade A** — aturan "tanpa akhiran = A" tetap berlaku saat MEMBACA kode, tetapi kode baru selalu berakhiran grade. **Menggantikan** bagian "grade A tanpa akhiran" di P-7, R-1, R-14, dan §5.3 (teks lama di bawah dibiarkan sebagai arsip). | KODE-GRADE-A: penyusun `kode_produk_service.kode_varian` (grade kosong/A → `-A`), pratinjau layar (`kodeProduk.js`), kode perkiraan impor BMM, usulan alat ganti kode; varian A lama dikenali `calon_kode_varian`/`kode_setara` (ganti grade B→A kembali ke varian A yang sama, label `…-002` setara `…-002-A`). Varian lama diberi akhiran di tempat dengan `backend/scripts/kode_grade_a_akhiran.py` (uji coba bawaan; `--terapkan` atas perintah pemilik sesudah backup; label fisik tidak ditandai cetak ulang). |
| P-15 | **29 Des 2026 — label & nomor roll.** (a) Singkatan PT di depan kode tidak dicetak lagi untuk kode format baru (kode sudah membawa PT): `CST · CT-WV26000006-L-MHG-001-A` → `CT-WV26000006-L-MHG-001-A`. Kode format lama tetap `PT · kode lama · SKU`. (b) Nomor roll dimulai lagi dari `RL-00001` untuk roll yang belum punya label; roll berlabel tetap memakai nomor lamanya. | `rfid_label_template.label_content` (templat v8), `rfid_print_service.qr_label_lines`; `backend/scripts/nomor_roll_dari_1.py`; `roll_service.next_roll_no` melompati nomor yang masih dipakai label lama. |

## 3. Keadaan sekarang (cek kode HEAD `b35c9997` + data produksi 22 Des, baca saja)
- Produksi: 45 induk (`product_templates`), 295 produk (`products`), 18 produk punya roll. 30 induk dari impor master
  berformat `KN{WVN|KNT|PRT}NNNN` dengan sumbu varian **origin, color, grade, customer, lot**
  (SKU `ARTIKEL-ASAL-WARNA-GRADE-CUSTOMER-LOT`); sisanya demo/sistem (`DMO`, `OD`, `MTO`, `BSK`, `TMP`…).
  Master kategori = `product_categories` (field `code` seperti "WOVEN"; di-seed otomatis bila kosong; produk menautkan
  kategori lewat NAMA). 17 pemasok (kode `SUP-NNNNN`, tanpa kode singkat). Semua 30 induk impor ber-pemasok teks "Internal".
- Katalog bersama lintas PT (`entity_scope.py:57-58`); antar-PT memindah kepemilikan roll tanpa ganti `product_id`.
- `sku` unik (indeks `uniq_sku`); `sku_prefix` induk diketik/`next_article_code` (tidak atomik); varian = prefix + kode opsi.
- **SKU tidak boleh diubah** (aturan pemilik 8 Nov; `routers/products.py:201-202`). Alat GANTI_KODE yang ada membuat
  produk BARU dan **tidak memindah stok** — tidak cocok untuk P-5.
- Harga per produk; **tidak ada aturan harga per grade** — grade saat ini sumbu varian (tiap grade SKU & harga sendiri).
- Warna dari master: kode warna teks bebas ("10", "8A", "BASIL 8A"), ±separuh kosong.
- Salinan SKU (basi bila kode diganti): `rfid_tags.sku`, snapshot label job cetak (label fisik mencetak SKU → cetak ulang),
  `inventory_lots.sku`, `entity_prices`, `customer_prices`, `supplier_items`, `supplier_price_lists`,
  `base_fabric_sku_prefix`, `commission target_code`, `special_orders.linked_product_sku`, `md_specs.product_sku`,
  cache offline C5. Roll & mutasi memakai `product_id` (aman). Dokumen (SO/PO/SJ/faktur/jurnal) = teks historis, tidak diubah.
- Penyamaran untuk sales (`field_visibility._mask_sku`) terikat format lama (menyamarkan asal/grade/lot).

## 4. Sasaran / bukan sasaran / anti-sasaran
**Sasaran:** kode baru dibuat otomatis & atomik untuk artikel/varian baru; master kode singkat PT/kategori/pemasok;
pemasok tertaut di induk; alat ganti kode sekali-jalan (rencana → tinjau → terapkan) yang mempertahankan `product_id`
dan stok; pencarian kode lama; sales tidak melihat pemasok/asal.
**Bukan sasaran:** etalase (proyek 2), e-katalog (proyek 3), aturan harga per grade, ganti kode di dokumen historis.
**Anti-sasaran:** produk baru/ganda karena ganti kode (stok tertinggal); nomor urut ganda; kode berubah diam-diam
sesudah dipakai; kode pemasok terlihat sales.

## 5. Rancangan

### 5.1 Master kode singkat
- **PT:** field baru `kode_produk` di `business_entities` (2 huruf A–Z, unik), isi awal KF/ST/CS (Kanda Fabric/Sukacita/
  Cipta Sandang). Bisa diubah admin selama belum dipakai kode artikel; terkunci sesudahnya.
- **Kategori:** `product_categories.kode2` (2 huruf A–Z, unik, indeks; field `code` lama tidak diubah). Isi awal dibuat dari nama kategori produk yang ada:
  WOVEN→**WV**, KNITTING→**KN**, PRINTING→**PR** (kategori lain diusulkan dari 2 huruf awal, admin wajib meninjau).
  Bisa diubah selama belum dipakai; terkunci sesudahnya. Kategori baru wajib punya `kode2`.
- **Pemasok:** `suppliers.kode_singkat` (3 karakter A–Z0–9, unik, indeks), diisi admin (usulan otomatis dari nama).
  Terkunci sesudah dipakai kode artikel.
- Izin: ubah kode singkat = izin master masing-masing yang sudah ada (bukan nama peran).

### 5.2 Kode artikel (induk)
`{PT}-{KAT}{YY}{NNNNNN}-{ASAL}-{SUP}` — contoh `KF-WV26000001-L-ABC`.
- `PT` = PT **pendaftar** artikel (field induk `pt_pendaftar`); artikel tetap bisa distok/dijual PT lain.
- `YY` = 2 digit tahun pendaftaran (WIB). `NNNNNN` = urut per (PT, kategori, tahun), atomik di `number_sequences`
  (`entity_id`=PT, `doc_type`=`ARTIKEL:{KAT}{YY}`), mulai 000001; benih = nomor terbesar kode format-baru yang ada
  (bukan digit ekor SKU lain).
- `ASAL` = L/I (wajib; "belum diketahui" tidak boleh untuk kode baru). `SUP` = `kode_singkat` pemasok induk (wajib).
- Induk mendapat `supplier_id` (tautan master) — teks `supplier` lama dipertahankan untuk tampilan lama.
- Kode dibuat **saat induk disimpan pertama kali** dan **tidak pernah berubah** (pemasok/asal berubah kemudian → kode tetap).

### 5.3 Kode varian (produk)
`{kode artikel}-{WWW}[-{GRADE}]` — contoh `KF-WV26000001-L-ABC-002`, varian grade B `…-002-B`.
> **24 Des 2026 (P-14):** sejak keputusan ini bentuknya `{kode artikel}-{WWW}-{GRADE}` — akhiran grade selalu ada,
> termasuk A (`KF-WV26000001-L-ABC-002-A`). Kode lama tanpa akhiran tetap dibaca grade A. Teks di bawah = arsip 22 Des.
- `WWW` = nomor warna **urut per artikel** (001, 002, …) menurut urutan dibuat; kode warna master (mis. "8A") tetap di
  `color_code` dan tetap tercetak di label ("Warna 8A HITAM").
- Grade: varian grade **A tanpa akhiran**; grade lain yang memang dijadikan varian (harga sendiri, perilaku sekarang)
  mendapat akhiran `-B`/`-BS`/`-C` (ruling R-1).
- Sumbu `customer` dan `lot` **tidak dipakai** di induk baru (lot milik roll; eksklusivitas pelanggan = field induk).

### 5.4 Satu pintu pembuat kode
- Fungsi pusat `kode_produk_service.kode_artikel_baru(...)` dan `kode_varian(...)`; dipanggil dari SEMUA pembuat produk
  biasa: layar Induk & Varian (`product_template_service` save/generate-variants), `POST /products`, impor CSV master,
  persetujuan R&D (`rnd_spec_service`). SKU tidak lagi diketik bebas untuk produk biasa.
- Produk khusus sistem tetap ber-awalan sendiri: `MTO-` (pesanan khusus), `BSK-` (BS kiloan), `RND-` draf sebelum
  disetujui. Ditandai `kode_khusus: true`.

### 5.5 Penyamaran untuk sales
- Peran tanpa izin lihat asal/pemasok (pola `field_visibility` yang ada: sales tidak melihat asal/grade/lot) melihat kode
  dengan segmen asal & pemasok disamarkan: `KF-WV26000001-•-•••-002`. Field `supplier`/`supplier_id` disembunyikan.
- Admin sales melihat lengkap (P-4).

### 5.6 Ganti kode produk lama (sekali jalan)
Skrip/alat `ganti_kode_produk` dua mode, pola pembersihan P6:
1. **Rencana** (`--rencana`, hanya baca) → Excel/CSV per induk & varian: kode lama → kode usulan, PT, kategori, asal,
   pemasok, tahun, nomor warna; kolom **masalah** (kode singkat pemasok/kategori belum ada, PT ragu, asal X,
   varian bentrok karena hanya beda customer/lot/grade). Bisa diedit admin/pemilik (kolom kode singkat/pemasok/PT).
2. **Terapkan** (`--terapkan --rencana FILE --backup-ok`) hanya baris tanpa masalah:
   - ubah `sku`/`sku_prefix` **di tempat** (product_id & stok tetap), kode lama masuk `kode_lama[]` (bisa dicari);
   - perbarui salinan operasional (daftar §3) dalam satu langkah per produk, idempoten, tercatat audit;
   - label RFID roll produk itu ditandai perlu cetak ulang (masuk daftar Cetak & Verifikasi);
   - dokumen historis tidak diubah.
   Mengesampingkan aturan 8 Nov "SKU tidak diubah" **sekali ini** atas perintah P-5; setelahnya aturan berlaku lagi.
Varian bentrok (hanya beda customer/lot) **tidak** digabung otomatis → STOP & ASK dengan rinciannya.

### 5.7 Pencarian kode lama
Pemilih produk, pencarian roll/stok, lookup C5, dan impor berbasis SKU mengenali `kode_lama` (cocok persis) dan
menampilkan kode baru.

## 6. Keputusan pelaksana (ruling, perlu dikonfirmasi pemilik bila tidak setuju)
| # | Ruling | Alasan |
|---|---|---|
| R-1 | Grade **A tanpa akhiran**, grade lain yang dijadikan varian ber-akhiran. *(Diganti P-14, 24 Des: grade A berakhiran `-A`.)* | Harga sekarang per SKU-grade; menghapus grade dari produk butuh aturan harga per grade (belum ada) — pertanyaan pemilik "harga grade B/BS beda?" belum dijawab. |
| R-2 | Nomor warna **urut per artikel**, bukan kode warna master. | Kode warna master teks bebas & ±separuh kosong. |
| R-3 | PT di kode = PT **pendaftar**; artikel tetap lintas PT. | Katalog bersama lintas PT; antar-PT tidak ganti produk. |
| R-4 | Sumbu customer & lot tidak dipakai lagi; varian lama yang hanya beda customer/lot → keputusan pemilik saat ganti kode. | Lot milik roll; menggabung varian memindah stok & harga. |
| R-5 | Ganti kode di tempat (product_id tetap) menggantikan alat GANTI_KODE untuk migrasi ini. | GANTI_KODE meninggalkan stok di produk lama. |
| R-6 | Produk khusus (MTO-, BSK-, RND- draf) tetap awalan sendiri. | Bukan artikel pemasok. |

### 6.2 Keputusan pelaksana dari builder check (22 Des) — mengalahkan teks di atas bila bertentangan
| # | Ruling | Alasan / biaya bila salah |
|---|---|---|
| R-7 | *(diperbarui 22 Des — P-10, P-11)* Barang buatan sendiri **tanpa makloon** (produksi sendiri/R&D) memakai **salinan pemasok PT pendaftar sendiri** — baris pemasok grup PT itu (mis. "Kanda Fabric"; PT tidak punya baris pemasok untuk dirinya sendiri, jadi salinannya ada di buku PT lain) dengan **kode singkat bersama** (R-15). Barang **hasil makloon** memakai **mitra makloon langkah terakhir** rantai (P-11, R-17). Semua baris migrasi ber-pemasok "Internal" ditandai masalah sampai pemasoknya diisi di Excel rencana. | Data pemasok per artikel memang belum ada; pemilik/admin mengisinya sekali. |
| R-8 | Format berlaku untuk **semua artikel biasa** (semua tahap: benang/greige/jadi); kategori yang membedakan. | Satu aturan; tahap tidak perlu format lain. |
| R-9 | Pembelian: PO/GRN baris yang pemasoknya beda dari pemasok artikel → **peringatan**, bukan blokir. Migrasi: satu pemasok per artikel (roll lama tidak dipecah). | Mode adaptasi belum memakai PO; blokir bisa menyusul. |
| R-10 | **Label roll** mencetak kode lengkap (gudang perlu membedakan pemasok). **Dokumen untuk pelanggan** (penawaran/SO/SJ/faktur PDF) mencetak kode tersamar seperti tampilan sales (asal & pemasok disamarkan). | P-4: pemasok tidak untuk sales/pelanggan. Perlu konfirmasi pemilik. |
| R-11 | Kunci visibilitas baru **`supplier`** (pola `field_visibility`): bawaan terlihat semua peran KECUALI sales (sama dgn `origin`). Tampilan tersamar selalu memakai segmen grade tetap (`-••`) supaya ada/tidaknya grade tidak bocor. | Konsisten dgn keputusan lama (sales tak melihat asal/grade/lot). |
| R-12 | Persetujuan R&D **wajib** memilih/membuat induk (PT, kategori, asal, pemasok) → kode baru; awalan `RND-` tidak dipakai lagi untuk produk biasa. | Satu pintu kode; kode tak berubah sesudah dibuat. |
| R-13 | Ganti kode di tempat **tidak** diblokir dokumen terbuka; rencana menampilkan dokumen terbuka per produk sebagai info (dokumen lama tetap mencetak teks kode lama). | product_id tetap → dokumen tetap tertaut. |
| R-14 | Induk baru hanya boleh sumbu **warna** dan **grade**. Grade "A" tanpa akhiran; grade lain memakai labelnya apa adanya (`-A1`, `-B`, `-BS`). *(Bagian grade A diganti P-14, 24 Des: `-A`.)* | Sumbu lain (lebar, customer, lot) membuat kode varian bentrok. |

### 6.3 Keputusan pelaksana sesudah keputusan pemilik lanjutan (22 Des)
| # | Ruling | Alasan / biaya bila salah |
|---|---|---|
| R-15 | **Identitas pemasok** (P-10) = `grp:<id PT mitra>` untuk baris pemasok grup (`partner_kind = entity` / `group_entity_id`; satu baris per PT tuan rumah, `sup_grp_<tuan>_<mitra>`), selain itu id baris pemasok. Kode singkat unik **per identitas**: salinan beridentitas sama berkode sama, identitas lain → 409; keunikan atomik lewat klaim `klaim_kode_pemasok` (`_id` = kode) menggantikan indeks unik per baris `uq_kode_singkat`. Mengisi/mengubah kode di satu salinan → semua salinan ikut; salinan baru dari sinkron pemasok grup mewarisi kodenya; kunci sesudah dipakai berlaku per identitas. Di layar Pemasok, baris grup hanya bisa diubah kode singkatnya. Pembanding pemasok R-9 membandingkan identitas, bukan id baris. Alat ganti kode: kode singkat bersama / nama sama = satu pemasok (wakil: salinan di buku PT pendaftar bila ada, selain itu id terkecil). Pemilih pemasok induk baru (dan tautan mitra makloon): pemasok SEMUA PT yang boleh dibaca akun + salinan pemasok grup PT-PT akun itu sendiri (di buku PT mana pun), satu baris per identitas — barang buatan sendiri KF memilih "Kanda Fabric" dari sesi KF. | Satu PT mitra = satu pemasok bagi kode produk. Biaya bila salah: kecil — kode tetap unik per identitas. |
| R-16 | Alat ganti kode (rencana & terapkan) **melewati** induk yang diarsip, induk yang **semua** variannya nonaktif (induk ber-SKU tidak bisa diarsip), dan varian yang dinonaktifkan/dihapus-lunak (`status` archived/inactive/deleted, `archived`, `active`/`is_active: false`, `deleted_at`); dihitung `nonaktif_dilewati` / `varian_nonaktif_dilewati`. Induk/varian yang sudah disentuh alat (berhenti di tengah) tetap dituntaskan. | P-9. Biaya bila salah: varian nonaktif tetap berkode lama (bisa diganti sesudah diaktifkan lagi). |
| R-17 | *(P-11 — **diterapkan, opsi B**)* Mitra makloon (master `makloons`) **ditautkan ke satu baris pemasok** (`makloons.supplier_id`; diubah pemegang izin ubah master Mitra Makloon, pilihan pemasok semua PT satu baris per identitas, kode singkat pemasok tertaut tampil). Identitas mitra untuk kode produk = identitas pemasok tertautnya (R-15). Order makloon (buat, ganti mitra langkah, rincian, terima hasil langkah terakhir): induk produk hasil langkah terakhir berkode baru dan identitas pemasoknya ≠ identitas pemasok tertaut mitra langkah terakhir → **peringatan** `PEMASOK_MAKLOON_BEDA`; mitra belum tertaut → **peringatan** `MITRA_MAKLOON_BELUM_TERTAUT` (keduanya tidak memblokir, pola R-9, dihitung per jawaban; nama pemasok tersembunyi dari peran tanpa visibilitas `supplier`). Rencana ganti kode: varian yang pernah menjadi hasil langkah terakhir order makloon yang diterima → pemasok usulan = pemasok tertaut mitra langkah terakhir order yang diterima TERAKHIR (wakil identitasnya untuk PT pendaftar; keterangan "usulan dari order makloon MKO-…"); mitra lain di order lain → info; mitra belum tertaut → info "mitra order makloon MKO-… belum tertaut ke pemasok", tanpa usulan. Isian pemilik di Excel tetap menang. | Mitra makloon dan pemasok adalah master terpisah; tautan eksplisit lebih pasti daripada mencocokkan nama/NPWP. Biaya bila salah: admin mengoreksi tautan/usulan. |

## 7. Uji & penyerahan
Uji hemat (`docs/blueprint/03_LINGKUNGAN_UJI.md` §6): tests_mem per bagian; Mongo asli untuk urutan atomik (2 pembuat
serentak → nomor beda); jest layar master; gate sekali. Ganti kode di produksi hanya atas perintah pemilik setelah
melihat rencana (Excel) — STOP & ASK.
