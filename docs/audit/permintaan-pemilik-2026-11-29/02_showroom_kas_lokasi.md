# Telusur: showroom / outlet, kas kasir, kas kecil, beli tunai per lokasi

Dasar: HEAD `9430461` (read-only). Semua path relatif ke `/home/user/KNHOST`.
Kata kunci `showroom`, `outlet`, `gerai`, `is_showroom`, `location_type` tipe-outlet: **tidak ada di kode produksi** (backend maupun frontend non-uji).
Satu-satunya `location_type` adalah nilai `"warehouse_bin"` pada roll (`backend/services/roll_service.py:517`), bukan jenis lokasi.
`Soreang` hanya muncul sebagai data/contoh: `backend/services/warehouse_profile_service.py:297,314`, `backend/config_catalog_bank.py:172`.

## 1. Konsep lokasi yang ada hari ini

* **Lokasi (site)** = koleksi `warehouse_sites` (Rancamalang, Soreang, Jakarta), "koleksi kecil SHARED":
  `backend/services/warehouse_profile_service.py:4`, seed `:296-300`. Field hanya `id, name, city`, alamat/provinsi, `location_status`
  (`:259-268`, `:280-290`). **Tidak ada field jenis (gudang/showroom), tidak ada field PT.**
* **Gedung/gudang** = koleksi `warehouses`, tertaut ke lokasi lewat `site_id` (`warehouse_profile_service.py:347`).
  Atribut: `roles` (`transit, storage, return, staging, central_inbound, inspection, material`, `:26-31`), `gate_config`, `stock_mode`,
  `storage_form`, `zones`. Tidak ada peran `showroom`/`outlet`/`kasir`.
* **Hubungan lokasi ↔ PT**: tidak ada di lokasi. PT terhubung lewat gudang: `warehouses.sharing_mode` (`shared`/`dedicated`) + `entity_ids`
  (`backend/services/warehouse_scope_service.py:7-11`, filter `:87`). Selain itu `business_entities.default_site_id`
  (`backend/services/site_receiving_service.py:74-82`; `backend/services/special_order_phase2.py:713`). Jadi satu lokasi bisa dipakai banyak PT
  dan "milik PT" hanya tercermin lewat gudang dedicated.
* **Model pemilik P9-K1 (24 Okt)**: "lokasi bergudang tunggal (Soreang, Jakarta) — gudangnya merangkap transit+simpan"
  (`site_receiving_service.py:1-14`). Jadi pola "Soreang = lokasi sekaligus gudang" sudah diakui; yang belum ada hanya sisi **jual/kas**.
* **Lokasi kerja pengguna**: `users.location_site_ids` + `location_warehouse_ids` (`backend/services/location_scope.py:3-6`);
  pagar keras hanya untuk kategori kerja `gudang` (`:30-32`). Daftar bidang yang dipagar (`:35-52`) berisi stok, transfer, putaway, RFID, opname stok
  — **tidak memuat `cash_transactions`, `bank_accounts`, `ar_receipts`, `sales_orders`.**
  Bilah "Lokasi: Soreang" di UI: `frontend/src/components/LocationScopeBar.jsx:33`.
* **Toko/POS**: tidak ada entitas "toko". POS = katalog di `SalesPortal` dengan pilihan **lokasi gudang**
  (`frontend/src/features/pos/PosStartGate.jsx:43-46`: "Pilih lokasi gudang & pelanggan"). Label "Toko KSC" di tangkapan layar hanyalah **nama rekening**
  (`docs/superpowers/plans/2026-11-28-kas-bank-3-hasil.md:12`).

## 2. Penjualan tunai hari ini (POS / Portal Sales / HP)

* Pesanan membawa lokasi: `SalesOrderCreate.fulfillment_site_id` (`backend/schemas.py:561`), diisi dari pilihan POS
  (`frontend/src/features/sales/SalesPortal.jsx:70,194`; `frontend/src/features/sales/mobile/MobileSalesApp.jsx:106`;
  `frontend/src/hooks/useAppActions.js:390`). Bila kosong: lokasi akun → lokasi bawaan PT
  (`backend/routers/sales_orders.py:90-95`, tersimpan `:762`). Dipakai untuk stok dan pemilihan gudang roll
  (`backend/services/roll_service.py:1053-1059`, `backend/services/restock_service.py:277`).
  Stok POS per lokasi: `GET /api/pos/site-stock` (`backend/routers/pos.py:18-31`).
* Pelanggan tunai = "pelanggan umum (walk-in)", `shared_walk_in`, satu per PT dan dipakai semua sales
  (`backend/services/customer_service.py:333-336`; `PosStartGate.jsx:61-65`).
* Pesanan membawa **cara bayar + rekening penerima** (`payment_method_code`, `receiving_account_id`), diselesaikan oleh `payment_code_service.resolve_destination`
  (`sales_orders.py:253-258`). Rekening ini dipilih per **PT**, bukan per lokasi pesanan.
* **Uang tunai masuk lewat kwitansi** (`ar_receipt_service`), bukan lewat pesanan. Pemilihan rekening
  (`backend/services/ar_receipt_service.py:140-175`): tunai → jenis `kas_kecil`, tetapi bila PT punya kas kasir aktif penerima → `kas_kasir`
  (`:163-170`, `_ada_kasir_penerima` `:196-205`).
  * Kasir **tunggal** per PT menjadi bawaan otomatis (`backend/services/bank_service.py:111-139`, ketetapan R4).
  * Dua kasir atau lebih → tanpa bawaan, "kasir memilih rekening", 409 bila tidak memilih (`ar_receipt_service.py:166-169`).
  * Tidak ada pencocokan rekening dengan `fulfillment_site_id` pesanan (grep `location_id`/`site` di `ar_receipt_service.py`, `bank_account_*`: nol hasil;
    pemakai `location_id` di backend hanya `bank_service.py` dan `petty_float_service.py`).
* Akun GL Kas Kasir: `1-1105` (`backend/services/gl_service.py:62,161`), sub-akun per rekening (`backend/services/cash_account_mode.py:32`).
  Jadi jurnal per rekening ada; per lokasi hanya bila rekeningnya dibedakan.

## 3. Kas kecil, panjar, opname, kas keluar, beli tunai

Semua bekerja pada **rekening (`account_id`)**, bukan pada lokasi. Dokumen kas (`cash_transactions`) **tidak punya field lokasi**
(dokumen dibangun di `backend/services/cash_ledger.py:262-275`; field yang ada: `entity_id`, `account_id`, `account_code`, `cash_type`).
Lokasi hanya bisa dilihat dengan menengok rekeningnya.

* **Dana tetap + lokasi** = bidang rekening: `bank_accounts.dana_tetap` dan `bank_accounts.location_id`
  (menunjuk `warehouse_sites.id`). Divalidasi di `backend/services/bank_service.py:456-496` (`periksa_bidang_kas`):
  * `JENIS_BERLOKASI = ("kas_kasir","kas_kecil")` (`:32`); jenis lain dengan lokasi → ditolak (`:482-483`).
  * `dana_tetap > 0` hanya untuk `kas_kecil` (`:477-478`).
  * **Satu kas kecil aktif per lokasi per PT** (`:486-495`). **Kas kasir boleh banyak per lokasi**
    (`docs/superpowers/plans/2026-11-28-kas-bank-3-hasil.md:112-113`).
  * Disimpan saat buat rekening (`:646-651`) dan saat ubah (`:722-730`); layar menampilkan `location_name` (`:415-425`),
    form `frontend/src/features/finance/BankAccountForm.jsx:245-246` (`LokasiKasField`), kartu `RekeningKasParts.jsx:34`.
  * Sumber nilai lokasi = daftar `warehouse_sites` (`bank_service.py:484`), yaitu lokasi **gudang**.
* **Isi ulang dana tetap**: `backend/services/petty_float_service.py` — usulan = dana tetap − saldo − sisa panjar; jawabannya hanya
  mengembalikan `location_id` apa adanya (`:331`); tidak ada saringan/ pengelompokan per lokasi. Sumber isi ulang: bank/kas besar PT yang sama
  (`:23-24`, pesan `:56`).
* **Opname kas**: `backend/services/cash_count_service.py` dibatasi per rekening (`rekening_tunai` `:260-267`, saringan `account_id` `:234-235`);
  jarak opname per **jenis kas** (`kas.opname_kasir_hari`, `kas.opname_kas_kecil_hari`, `bank_service.py:500`), bukan per lokasi.
* **Panjar (PD)**: `backend/services/cash_advance_service.py` — rekening sumber `account_id` diperiksa `periksa_rekening` (`:410-412`);
  tidak ada lokasi di dokumen panjar atau pemegang.
* **Kas keluar manual / pengajuan kas keluar**: `backend/services/cash_out_request_service.py` (docstring `:1-32`), melalui `cash_ledger.create_cash`
  (`cash_ledger.py:218`). Tanpa lokasi.
* **Beli tunai (cara pencatatan hari ini)**:
  * Kategori kas manual "Pembelian" dan "Gaji" **ditutup** sejak Kas & Bank 2: pesan "pembelian barang lewat PO/tagihan pemasok"
    (`cash_ledger.py:58-75`). Akun lawan kategori itu = persediaan 1-1300 (`gl_service.py:219`).
  * Jalur sah = PO → penerimaan (GR) → tagihan pemasok → **bayar hutang** dari rekening kas/bank apa pun milik PT dokumen,
    termasuk kas kecil/kasir (`backend/services/ap_payment_service.py:91-107` daftar rekening, `:174-176` dokumen kas keluar kategori "pembelian").
  * Barang masuk ke lokasi dari **`ship_to_site_id` PO** → gudang penerimaan lokasi itu (`site_receiving_service.resolve_destination`,
    `site_receiving_service.py:101-110`). Tidak ada tautan antara rekening pembayar dan lokasi penerima barang; keduanya bebas.
  * Belanja kecil tanpa PO: hanya kategori "Operasional" (beban, bukan stok) (`cash_ledger.py:64-65`).
  * Tidak ada alur "beli tunai langsung di toko lalu masuk stok" (pembelian cash-and-carry) yang menggabungkan kas keluar + penerimaan barang.

## 4. Rekening kas dan lokasi (ringkas)

* Ya: `bank_accounts.location_id` sudah ada (hanya `kas_kasir`, `kas_kecil`), satu PT boleh punya banyak rekening
  (mis. "Kas Kasir Showroom Soreang" dan "Kas Kecil Gudang Soreang" **di lokasi sama**: kasir banyak boleh, kas kecil satu per lokasi per PT).
  Pelajaran: secara data, dua rekening di lokasi Soreang sudah mungkin **tanpa perubahan skema**.
* Namun lokasi pada rekening bersifat **informasi + batas kas kecil**. Tidak ada kebijakan: kwitansi/pesanan di lokasi X otomatis ke kasir lokasi X;
  pengguna di lokasi X hanya boleh memakai kas lokasi X; laporan per lokasi.
* Lokasi rekening **tidak ikut disalin** ke dokumen kas, kwitansi, opname, panjar. Bila rekening dipindah lokasi (ubah rekening, `bank_service.py:722-730`),
  riwayat otomatis "ikut pindah" karena hanya dibaca lewat rekening.

## 5. Laporan / meja per lokasi

* Tidak ditemukan laporan atau saringan kas, kasir, piutang tunai, atau penjualan yang disaring lokasi. `routers/cash.py`, `bank.py`,
  `petty_float.py`, `cash_counts.py`, `cash_advances.py`: nol hasil `location`/`site`.
* Yang tersaring lokasi hanyalah sisi gudang: daftar `WAREHOUSE_FIELDS` di `location_scope.py:35-52` + papan persetujuan gudang
  (`approval_backlog_service.py:836-848`) dan stok per lokasi di POS (`pos.py:18-31`).
* GL: tidak ditemukan dimensi pusat biaya/lokasi pada jurnal (grep `cost_center|dimension|profit_center` di `gl_service.py`: nol). Laba/rugi per lokasi tidak mungkin tanpa
  menurunkan dari rekening kas atau dokumen sumber.
* Kartu "kas kecil Soreang terakhir dihitung Senin lalu" di katalog pengaturan hanyalah contoh teks (`backend/config_catalog_bank.py:172`).

## 6. Celah dan model usulan

### Celah (fakta)
1. Lokasi tidak punya jenis. Showroom = lokasi yang menjual; sistem tidak dapat membedakan "lokasi penjualan" dari "lokasi gudang saja".
2. Lokasi tidak terikat PT (hanya gudangnya yang bisa dedicated). Pertanyaan "showroom milik PT mana" tidak punya jawaban pada data lokasi.
3. Penjualan tunai (kwitansi) tidak mencari kasir menurut lokasi pesanan; kasir tunggal PT otomatis, banyak kasir = pilih manual.
4. Dokumen kas, kwitansi, opname, panjar tidak menyimpan `location_id`/`site_id` sendiri; analisis per lokasi bergantung pada rekening.
5. Beli tunai tidak punya jalur "cash & carry"; pembayaran dari kas kecil/kasir tidak dicek terhadap lokasi penerimaan barang.
6. Tidak ada pagar/ saringan lokasi untuk pengguna keuangan (kasir Soreang bisa melihat/memakai kas Jakarta bila izin PT sama).
7. Tidak ada laporan kas/penjualan per lokasi.

### Konsep yang dipakai ulang (urut dari paling sedikit perubahan)
* **Lokasi tetap = `warehouse_sites`** (Soreang = lokasi dengan satu gedung penyimpanan sekaligus showroom). Tambahkan atribut pada lokasi, mis. `site_kind`/flag
  `is_selling` ("dapat menjual") dan opsional `entity_ids` PT, tanpa membuat koleksi "outlet" baru. Alasan: POS, PO, pengguna, kas kecil sudah memakai site.
* **Rekening kas → lokasi** sudah ada (`bank_accounts.location_id`); cukup dipakai sebagai aturan: kwitansi tunai dari pesanan berlokasi X → kasir berlokasi X
  (bawaan), kas kecil lokasi X untuk belanja lokasi X. Tambah `site_id` pada `cash_transactions`/kwitansi/opname yang disalin dari rekening saat dibuat
  (potret) agar laporan tidak bergantung pada rekening yang bisa dipindah.
* **Pagar lokasi** untuk peran kasir/keuangan: perluas `location_scope.WAREHOUSE_FIELDS` atau buat pagar serupa untuk `bank_accounts`
  (kategori kerja baru atau izin per lokasi), bukan nama peran (sesuai standar `docs/blueprint/02_STANDAR.md` §2).
* **Beli tunai**: pakai PO/GR/tagihan yang ada dengan cara bayar tunai dan rekening kas kecil lokasi penerima; tambah pemeriksaan lunak "rekening berlokasi = lokasi penerimaan"
  daripada memulihkan kategori "Pembelian" di kas manual (sudah ditutup dengan sengaja, `cash_ledger.py:58-75`).

### Pertanyaan yang hanya pemilik yang dapat menjawab
1. Showroom (Soreang, Jakarta) milik **satu PT** atau bisa dipakai beberapa PT? Bila bersama, kasir dan kas dipisah per PT (ya, rekening sudah per PT) tetapi stok dijual PT mana?
2. Stok yang dijual di showroom diambil dari **gudang di lokasi yang sama** otomatis, atau showroom punya stok pajangan terpisah (gudang/zona tersendiri)?
   Kain dijual per roll/potong; apakah showroom memotong di tempat?
3. Siapa memegang uang: kasir tetap per showroom, atau sales yang menjual? Satu kasir per shift atau satu kasir per lokasi? (menentukan banyaknya rekening kas kasir per lokasi).
4. Apakah kas kecil showroom dan kas kecil gudang di Soreang **satu** kas kecil (aturan sekarang: satu per lokasi per PT) atau dua?
   Bila dua, lokasinya harus dibedakan (mis. "Showroom Soreang" ≠ "Gudang Soreang") sehingga satu lokasi fisik dipecah, atau aturan "satu per lokasi" dilonggarkan.
5. Beli tunai: apakah yang dimaksud (a) belanja kecil operasional dari kas kecil, (b) beli barang dagangan tunai di tempat pemasok dengan stok langsung masuk lokasi, atau (c) pelunasan tagihan PO dengan tunai? (a) sudah ada; (b) belum ada jalurnya.
6. Penyetoran: kasir showroom menyetor ke bank (Pindah Dana / setoran) kapan, ke rekening mana, dan siapa yang menghitung (opname)? Batas selisih per lokasi?
7. Apakah laporan per lokasi harus sampai ke laba rugi (butuh dimensi pada jurnal) atau cukup rekap kas dan penjualan?
8. Bagaimana pengguna dipagari: kasir Soreang hanya melihat kas Soreang? Pimpinan melihat semua lokasi?

## Lampiran: cara cek ulang (tanpa menjalankan server)

* Tidak ada kata kunci tipe outlet di kode produksi:
  `grep -rniE "is_showroom|showroom|outlet|gerai" backend --include=*.py | grep -v tests` (hanya komentar/skrip data, tidak ada logika).
* Pemakai `location_id` di layanan kas: `grep -rn "location_id" backend/services/bank_service.py backend/services/petty_float_service.py`
  (tidak ada di `cash_ledger.py`, `cash_count_service.py`, `cash_advance_service.py`, `cash_out_request_service.py`, `ar_receipt_service.py`).
* Aturan satu kas kecil per lokasi: `backend/services/bank_service.py:486-495`; pesan bila lokasi dipakai rekening jenis lain `:482-483`.
* Catatan desain Kas & Bank 3 yang menyebut batas ini: `docs/superpowers/specs/2026-11-28-kas-bank-3-kasir-dana-tetap-opname-design.md:39`
  ("tidak ada ... lokasi di rekening" = kondisi sebelum paket), `:68` (lokasi opsional, satu kas kecil per lokasi), `:129` (lokasi opsional untuk kasir dan kas kecil).
* Keputusan terbuka C2 (dana tetap per PT/lokasi) = "Ya": `docs/keputusan/2026-11-25_DAFTAR_KEPUTUSAN_TERBUKA.md:46`. Tidak ada keputusan tentang showroom.
* Catatan batas: `docs/superpowers/plans/2026-11-28-kas-bank-3-hasil.md:112-113,156` (penegakan satu kas kecil per lokasi tanpa penjaga atomik; kas kasir bebas banyak).

## Alur data penjualan tunai di showroom (kini)

1. Sales memilih **lokasi gudang** di POS → `fulfillment_site_id` pada pesanan (`schemas.py:561`).
2. Pesanan membawa `payment_method_code=cash` dan (opsional) `receiving_account_id` (PT-level).
3. Kwitansi tunai dibuat (`ar_receipt_service.py:140-175`) → rekening jenis `kas_kasir` bila PT punya kasir; lokasi pesanan **tidak** dipakai memilih kasir.
4. Jurnal ke `1-1105` atau sub-akun rekening (`gl_service.py:161`, `cash_account_mode.py:32`).
5. Setoran ke bank: Pindah Dana / setoran titipan (`backend/services/cash_holding_service.py`), tanpa lokasi.
6. Opname kasir: per rekening (`cash_count_service.py:260-267`), jarak hari per jenis kas.
