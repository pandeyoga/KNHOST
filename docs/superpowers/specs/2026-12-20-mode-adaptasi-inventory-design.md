# Rancangan — Mode adaptasi inventory, mutasi & info/ubah roll (ERP + C5)

Tanggal: 20 Des 2026 · Permintaan pemilik (20 Des, malam) · Status: rancangan untuk dieksekusi.

## 1. Maksud

Klien mau **memakai modul persediaan dulu untuk adaptasi**, tanpa transaksi beli/jual di sistem. Yang dicatat hanya
stok fisik dan mutasinya. Kebutuhan:

1. Stok masuk tanpa PO dan stok keluar tanpa SO, sebagai fitur sementara.
2. Mutasi dan **monitoring mutasi**, yaitu barang masuk/keluar: kapan, siapa, dari mana, ke mana.
3. Di C5:
   - **ubah data roll** yang dipilih: qty yard, lot, dan lain-lain;
   - **info roll** beserta dokumen terkait dan riwayat lengkapnya: SO, antar-PT, retur, dan lain-lain.
4. UI/UX cetak label RFID di ERP mudah dipakai staf.

Syarat pemilik: tidak boleh ada duplikasi dan sumber kebenaran tidak boleh salah, jadi jangan asal implementasi.

## 2. Keputusan pemilik (20 Des)

| # | Keputusan |
|---|---|
| A-1 | Stok selama adaptasi **berlanjut** jadi stok resmi saat PO/SO dan keuangan dipakai. **Tanpa jurnal dulu.** Nilai persediaan diisi sekali lewat true-up saldo awal saat keuangan mulai dipakai. |
| A-2 | 46.541 roll asal `acquired.via=initial` di produksi = **data latihan, dibersihkan**. Rencana pembersihan per gudang disiapkan dengan backup. Dijalankan **hanya setelah pemilik menyetujui daftar finalnya** (STOP & ASK). |
| A-3 | Ubah qty roll (dari C5/ERP) dan Barang Keluar tanpa SO **langsung berlaku** bagi staf yang berizin, dengan alasan wajib. Tercatat di riwayat roll dan laporan mutasi. Kontrol 2 orang tetap tersedia sebagai pengaturan, bawaannya 1. |
| A-4 | Barang keluar boleh **roll utuh dan sebagian**. Sebagian memakai mekanisme potong yang sudah ada. Sisa roll tetap di gudang dan labelnya perlu dicetak ulang. |

Keputusan yang tetap berlaku:
- K-75: setiap barang keluar wajib surat jalan yang memuat packing list.
- K-OPN-06: SKU/produk roll tidak pernah diubah.
- K-OPN-05: EPC selalu dibuat sistem. Chip hanya berisi ID.
- K-03: periode tertutup juga mengunci mutasi stok.
- KEPUTUSAN_GATE_RFID §6: logika gate tidak diubah.

## 3. Keadaan sekarang (hasil cek kode, HEAD `4c775fd6`)

- **Sumber kebenaran stok** adalah `inventory_rolls`, satu dokumen per roll. Qty disimpan di `length_remaining`.
  - `inventory_balances` dan total lot adalah turunan, dihitung ulang lewat `roll_service.rebuild_balance`.
  - Status roll hanya berubah lewat `roll_state.transition()`.
  - Buku mutasi hanya satu, `inventory_movements`, dengan qty bertanda (keluar negatif). Tetapi ±40 tempat menulisnya langsung, tanpa penulis bersama.
- **Stok masuk tanpa PO:**
  - `POST /inventory/initial-stock` ("Tambah Stok") hanya satu roll, tanpa tag, tanpa jurnal. Pintu ini **ditutup (410)** untuk gedung yang memakai Pendaftaran awal, termasuk Rancamalang Woven (FIX-3a).
  - Pendaftaran awal dibuat untuk hitung awal (beku zona, 2 persetujuan), bukan penerimaan harian.
  - `roll_service.create_inbound_roll(...)` adalah jalur baku pembuat roll: roll, lot, mutasi, lalu saldo.
- **Stok keluar tanpa SO tidak ada.** Pengiriman selalu lewat SO (`shipment_service`). Ada `roll_service.reserve_specific_rolls(roll_lines, ref)` yang mereservasi roll utuh, atau memotong (split) bila sebagian, dengan `reserved_ref` generik.
- **Mutasi:**
  - Transfer gudang (TRF), Perintah Simpan antar gedung (PA), dan antar-PT sudah ada.
  - Pindah rak memakai `location_service.place_roll`. Belum ada layar untuk roll yang sudah punya rak.
- **Monitoring:** toggle "Mutasi" di Operasi Gudang › Stok (`LedgerTable.jsx`) masih lemah:
  - maksimal 60 baris, tanpa filter tanggal;
  - tanpa saldo awal/akhir, tanpa pelaku, tanpa asal → tujuan;
  - banyak jenis mutasi tanpa label.

  Label jenis mutasi tersebar di dua tempat: `inventoryConstants.jsx` dan 7 label di `roll_timeline_service`. Nomor dokumen yang layak dibaca sudah diurus `movement_label_service.attach_source_labels` dan `doc_refs_service.number_of`.
- **Riwayat roll:** `roll_timeline_service` (`GET /inventory/rolls/{id}/journey-timeline`).
  - Hanya menampilkan SO yang aktif.
  - Tidak ada nomor surat jalan, transfer, antar-PT, atau retur; tidak ada potong induk/anak; `status_history` tidak tampil.
- **C5:** belum ada layar info roll maupun ubah data. `/api/handheld/lookup` hanya memberi data ringkas.
- **Ubah qty** hari ini hanya lewat opname per roll (`stock_count_roll_service`: roll-finalize), yang berjurnal (Dr 5-9500 / Cr 1-1300 atau Dr 1-1300 / Cr 4-9000).
  - Grade lewat `grade_service` (grade-override).
  - Lot tidak bisa diubah sama sekali.
  - Sesudah data berubah, label menjadi `label_outdated`. Cetak ulang manual lewat `POST /rfid/rolls/{id}/reprint-label`, dengan EPC tetap.
- **Cetak label:** dialog konfirmasi dari dokumen sudah ada (`PrintRfidDialog`/`PrintRfidButton`, Paket A/B). Daftar "Cetak & Verifikasi" (`RfidPrintVerifyPanel`) belum punya pencarian, filter, atau pengelompokan per dokumen.
- **Jebakan A-1:**
  - True-up hanya diblokir bila PT sudah punya jurnal persediaan selain saldo awal, dengan setelan `inventory.trueup_hanya_saldo_awal` yang bawaannya `True`.
  - Di produksi, ketiga PT **sudah** punya jurnal latihan (goods_receipt, shipment_cogs, vendor_bill, dan lain-lain).
  - Akibatnya true-up saat mulai resmi perlu jurnal latihan itu dibersihkan dulu, atau keputusan lain. Ini dicatat sebagai keputusan pemilik **saat mulai resmi**, bukan sekarang (§9).

## 4. Sasaran, bukan sasaran, anti-sasaran

**Sasaran:**
- Staf bisa mencatat barang datang dan barang keluar tanpa PO/SO, mencetak labelnya, memantau semua mutasi per periode, serta melihat dan mengoreksi data roll dari C5.
- Semua angka tetap bersumber dari roll.

**Bukan sasaran:**
- Jurnal untuk dokumen adaptasi.
- Perubahan logika gate U300.
- Impor stok dari Excel (lihat §9).
- Mengganti alur PO/SO yang sudah ada.

**Anti-sasaran** (gagal walaupun "jalan"):
- Membuat tabel/saldo stok kedua.
- Mengubah `length_remaining`, `status`, atau rak tanpa mutasi.
- Rumus penyesuaian qty kedua yang berbeda dari opname.
- Daftar label jenis mutasi ketiga.
- Laporan yang menampilkan saldo salah tanpa tanda.

## 5. Aturan sumber kebenaran (wajib untuk semua paket)

1. **Stok = roll.**
   - Masuk memakai `create_inbound_roll` (dipanjangkan bila perlu).
   - Keluar memakai `reserve_specific_rolls`, lalu `roll_state.transition` ke status terminal.
   - Ubah qty memakai **satu fungsi inti penyesuaian qty roll**. Fungsi ini dipisahkan dari `stock_count_roll_service`, dan opname per roll ikut memakainya.
   - Pindah rak memakai `place_roll`. Grade memakai `grade_service`.
   - Setiap perubahan diakhiri `rebuild_balance`.
2. **Satu penulis mutasi untuk kode baru:** `services/movement_service.record_movement(...)`, dengan field baku di §6.1. Penulis lama tidak wajib dipindah sekarang. Laporan menormalkan field lama saat dibaca, misalnya pelaku diambil dari `by`, `created_by`, atau `actor_name`.
3. **Satu katalog jenis mutasi:** `services/movement_catalog.py`, isinya jenis → label, arah, dan fisik/bukan. Katalog ini dipakai laporan, riwayat roll, dan frontend lewat `GET /inventory/movement-types`. Daftar di `inventoryConstants.jsx` dan label di `roll_timeline_service` **diganti** oleh katalog ini, bukan ditambah.
4. **Satu sumber nomor dokumen:** `movement_label_service` dan `doc_refs_service.number_of`. Untuk dokumen baru (BMM, BKM, koreksi), dipanjangkan, bukan dibuat ulang.
5. **Satu sumber riwayat roll:** `roll_timeline_service`, dipanjangkan. ERP dan C5 memakai fungsi yang sama.
6. **Mode adaptasi tidak berjurnal.** Dokumen BMM/BKM dan koreksi roll yang terjadi saat mode adaptasi PT aktif tidak memanggil `gl_service`, dan mutasinya diberi `adaptasi: true`. Koreksi saat mode **tidak** aktif berjurnal persis seperti opname per roll, lewat fungsi inti yang sama.
7. **Izin, bukan peran. Nilai aturan = pengaturan** (`docs/blueprint/02_STANDAR.md` §2–§3).

## 6. Rancangan

### 6.1 Fondasi (P0): katalog jenis mutasi dan penulis mutasi

- **`services/movement_catalog.py`:**
  - `MOVEMENT_TYPES: Dict[str, {label, arah: "masuk"|"keluar"|"pindah"|"non_fisik", fisik: bool}]`. Isinya **semua** jenis yang ditulis kode, ditemukan dengan grep `movement_type`, ditambah jenis baru: `manual_receipt`, `manual_issue`, `roll_correction` (pindah rak = `putaway` yang ada, B-7).
  - `reservation`/`release_reservation` = `non_fisik`.
  - Jenis tak dikenal tampil sebagai "Mutasi lain (<kode>)" dan dihitung **di bawah** arah menurut tanda qty, ditambah peringatan.
- **`GET /inventory/movement-types`** (izin `inventory.view`) mengembalikan katalog. Uji menjamin setiap `movement_type` literal di `backend/` ada di katalog.
- **`services/movement_service.record_movement(**f)`** menulis satu baris ke `inventory_movements` dengan field baku:
  - `id`, `movement_type`, `quantity` (bertanda, satuan dasar), `unit`, `product_id`, `warehouse_id`, `owner_entity_id`, `roll_id`, `qty_rolls`, `lot`, `lot_id`, `batch`;
  - `source_document` (nomor manusia), `source_doc_type`, `source_doc_id`;
  - `actor_id`, `actor_name`;
  - `from_warehouse_id`, `to_warehouse_id`, `from_bin_id`, `to_bin_id`, `from_bin_code`, `to_bin_code`, `from_lot`, `to_lot`;
  - `reason`, `adaptasi`;
  - `timestamp` dan tanggal buku menurut aturan PK-37 yang sudah ada (`services/book_date`).
- **Frontend** memakai katalog dari API: `LedgerTable` lama, filter jenis, dan riwayat roll.

### 6.2 P1: mode adaptasi, Barang Masuk Manual, Barang Keluar Manual (ERP)

**Pengaturan dan izin**
- `inventory.mode_adaptasi`: bool, cakupan PT, bawaan `False`, ada di Pusat Pengaturan. Dari tempat yang sama dipasang **juga** `inventory.tujuan_keluar_manual`, yaitu daftar tujuan keluar beserta status akhirnya. Bawaannya:

  | Tujuan | Status akhir |
  |---|---|
  | Dijual di luar sistem | `delivered` |
  | Sampel ke pelanggan | `delivered` |
  | Pemakaian internal | `consumed` |
  | Rusak/dibuang | `consumed` |
  | Lainnya | `delivered`, keterangan wajib |

- Izin baru: `inventory.manual_in` dan `inventory.manual_out`. Kontrol 2 orang `kontrol.barang_keluar_manual` bawaannya "1", lewat mekanisme `kontrol_aksi` yang ada.
- Mode mati untuk PT itu → endpoint tulis BMM/BKM menolak (403, "Mode adaptasi tidak aktif untuk PT ini"). Dokumen lama tetap bisa dibaca.

**Barang Masuk Manual (BMM, nomor `BMM-YYMM-####` lewat penomoran dokumen yang ada)**
- Kepala dokumen: PT, gudang, tanggal, asal (nama pemasok teks bebas atau pemasok master, opsional), no. surat jalan pemasok (opsional), dan catatan.
- Baris: produk (master), lot (teks persis seperti di Excel/kain, mis. "LOT 7"; B-2), grade, HPP (opsional; B-5), rak (opsional), dan **daftar panjang per roll** dalam satuan input (yard). Ada input cepat "N roll × L yd". Konversi satuan memakai mesin satuan yang sama dengan `initial-stock`.
- Status: `draft` → `posted` (stok masuk). `draft` bisa diubah atau dibatalkan. `posted` tidak bisa dibatalkan; salah ketik dikoreksi lewat Ubah data roll (P4) atau BKM.
- Posting membuat satu roll per panjang lewat `create_inbound_roll`:
  - parameter: `acquired_via="manual_receipt"`, `ref_id=<id BMM>`;
  - mutasi `manual_receipt` lewat `record_movement`;
  - lalu `rebuild_balance`.
  - Posting bersifat idempoten, jadi klik ganda tidak menggandakan roll. Gagal di tengah → kompensasi seperti `initial-stock`.
- Validasi:
  - gudang boleh dipakai PT (`warehouse_scope_service.assert_usable`);
  - zona beku pendaftaran ditolak (`registration_freeze.assert_movable`);
  - periode buku terbuka.
- BMM **tidak** tertutup oleh FIX-3a. Alasannya, FIX-3a mencegah stok awal ketikan yang menggandakan rak yang sedang didaftarkan, sedangkan BMM adalah barang **datang baru** dan tetap ditolak di zona beku.
- Sesudah posting, layar langsung menawarkan **"Cetak N label RFID"**:
  - `PrintRfidButton` dengan `source="manual_receipt:<id>"`;
  - sumber ini didaftarkan di `rfid_print_plan` / `print-candidates` dalam urutan dokumen;
  - `source_label` = nomor BMM.

**Barang Keluar Manual (BKM, `BKL-YYMM-####` (awalan BKL: "BKM-" sudah dipakai Bukti Kas Masuk))**
- Kepala dokumen: PT, gudang, tanggal, penerima (teks atau pelanggan master, opsional), tujuan (dari pengaturan), keterangan, kendaraan/sopir (opsional, untuk surat jalan).
- Baris: roll + qty keluar (kosong = utuh). Roll dipilih dengan pindai QR/barcode nomor roll (pemindai USB di PC) atau ketik, atau dari daftar roll tersedia (filter produk/lot/rak).
- Status: `draft` → `posted` (keluar) / `cancelled`. Draft **tidak** mereservasi; layar draft memberi tanda bila roll sudah tidak tersedia.
- Posting, atomik per dokumen dengan rollback:
  1. `reserve_specific_rolls(lines, ref={type:"manual_issue", id, number})`. Sebagian = potong (anak keluar, induk tetap).
  2. Transisi roll yang keluar ke status akhir tujuan.
  3. Mutasi `manual_issue` (qty negatif) lewat `record_movement`.
  4. Tag RFID roll yang keluar diperlakukan seperti pengiriman/terpakai yang ada.
  5. `rebuild_balance`.

  Roll yang dicadangkan dokumen lain (SO/TRF/dll.) ditolak dengan pesan jelas. Roll induk yang terpotong ditandai label perlu cetak ulang, dan layar menawarkan "Cetak ulang label sisa".
- **Surat jalan + packing list** (K-75) dicetak dari BKM yang `posted`, memakai templat/penyaji surat jalan yang sudah dipakai pengiriman, bukan templat baru.
- Gate U300 tidak diubah. Catatan di layar BKM dan runbook: bila gate keluar aktif, keluarnya roll BKM perlu keputusan gate (§9).

**Menu** — Gudang & Logistik › Operasi Gudang › Stok, Transfer & Opname: tab "Barang Masuk Manual" dan "Barang Keluar Manual". Tampil hanya bila mode adaptasi aktif untuk PT konteks dan pengguna punya izin. Pola layar `docs/blueprint/04_POLA_UI.md`.

### 6.3 P2: Laporan Mutasi & Kartu Stok (ERP)

Toggle "Mutasi" yang ada **ditingkatkan** menjadi Laporan Mutasi, bukan layar kedua. Panel riwayat produk (`/history/{product_id}`) ditingkatkan menjadi Kartu Stok.

**Laporan Mutasi**
- Filter: periode (dari–sampai, WIB; bawaan bulan berjalan), PT, gudang, produk, lot, arah (masuk/keluar/pindah/semua), jenis, cari (nomor roll / dokumen).
- **Ringkasan** per produk (opsional per gudang/lot): saldo awal, masuk, keluar, saldo akhir, dalam qty dan jumlah roll.
- **Rincian** berhalaman: waktu, jenis (label katalog), dokumen (nomor + tautan), roll, lot, qty ±, asal → tujuan, pelaku.
- Unduh Excel lewat Pusat Export, dengan dataset yang memakai sumber yang sama.

**Kartu Stok** — satu produk (+ gudang/lot opsional), periode: saldo awal, baris mutasi dengan saldo berjalan, saldo akhir.

**Aturan saldo**
- Saldo awal = jumlah mutasi fisik sebelum periode. Saldo akhir = saldo awal + mutasi periode.
- **Pemeriksaan diri:** saldo akhir hari ini menurut mutasi dibandingkan dengan jumlah `length_remaining` roll berstatus fisik. Bila beda, tampil peringatan "Buku mutasi tidak lengkap untuk produk ini: selisih X" beserta jumlahnya, dan angka tidak disembunyikan.
- Status yang dihitung fisik mengikuti `roll_state` (kind `physical` + `transit`; ditetapkan di katalog dan diuji).
- Mutasi `non_fisik` tidak masuk saldo.

**Kinerja** — memakai indeks `inventory_movements` yang ada. Indeks baru ditambahkan lewat `indexes.py` (`_ensure_named_indexes`). Batas baris dan halaman dari server.

### 6.4 P3: Info roll satu sumber (ERP + C5)

**`roll_timeline_service` dipanjangkan.** Hasilnya `{roll, documents[], events[]}`.
- `documents[]` adalah dokumen terkait tanpa duplikat, masing-masing `{type, id, number, label, status, link}`:
  - PO/GRN, BMM, registrasi/opname;
  - **semua** SO yang pernah memakai roll (dari mutasi + reservasi lama), surat jalan/pengiriman, BKM;
  - TRF/PA, antar-PT, retur (RQC/retur jual/retur beli), makloon, koreksi roll, job cetak label;
  - induk/anak potong.
- `events[]` berurut waktu, masing-masing `{at, kind, title, doc, qty_delta, from, to, actor, note}`. Sumbernya:
  - mutasi (label katalog + nomor dokumen);
  - `status_history`;
  - grade/QC;
  - cetak/tag;
  - gate dan scan (tetap dibatasi seperti sekarang);
  - koreksi.
- Cakupan akses: PT **dan** gudang pengguna.

**ERP** — popup "perjalanan roll" yang ada memakai bentuk baru: tab Riwayat dan tab Dokumen. Ada tombol Ubah data (P4) dan Cetak ulang label.

**Handheld** — `GET /api/handheld/rolls/{roll_id}/info`:
- otentikasi perangkat + login; izin `wms.view`; cakupan gudang perangkat ∩ lokasi kerja;
- **tidak mencatat scan**;
- isinya sama dengan fungsi di atas, ditambah `label_outdated` dan `can_correct` (punya izin `inventory.correct_roll`).
- Pencarian dari tag memakai `/api/handheld/lookup` yang ada.

### 6.5 P4: Ubah data roll + cetak ulang label (ERP + C5)

**Endpoint** — `POST /inventory/rolls/{id}/correct` (ERP) dan `POST /api/handheld/rolls/{id}/correct` (C5, dengan `Idempotency-Key`).
- Body: `{changes:{qty?, unit?, lot?, grade?, bin_id?, note?}, reason (≥5 karakter), expected:{length_remaining, lot, grade, bin_id}}`.
- `expected` dipakai compare-and-set. Bila roll sudah berubah orang lain → 409 dengan data terbaru.
- Izin baru `inventory.correct_roll`. Tanpa kontrol 2 orang (A-3, B-3).

**Aturan per field**
- **qty** — fungsi inti penyesuaian qty yang **sama** dengan opname per roll:
  - CAS `length_remaining`, mutasi `roll_correction` ±, `rebuild_balance`;
  - qty 0 → `consumed` + tag dipensiunkan;
  - jurnal hanya bila mode adaptasi PT **tidak** aktif, akun sama dengan opname.
- **lot** — pindah ke lot lain milik produk/PT/gudang yang sama, lewat `lot_service.resolve_or_create` dan hitung ulang kedua lot. Mutasi `roll_correction` qty 0 dengan `from_lot`/`to_lot`.
- **grade** — memakai `grade_service` yang ada (riwayat grade). Penurunan ke BS mengikuti aturan nilai yang ada.
- **bin_id** — `location_service.place_roll`, mutasi `putaway` qty 0 dengan asal → tujuan rak terstruktur (B-7). Ini sekaligus menutup celah "pindah rak roll yang sudah di rak".
- **note** — catatan roll.
- **Produk/SKU tidak bisa diubah** (K-OPN-06).

**Ditolak bila:**
- roll dicadangkan/dialokasikan (SO, TRF, BKM, dll.), dengan pesan "lepas dulu dari <dokumen>";
- status bukan fisik di gudang;
- zona beku;
- periode tertutup.

**Respons** memuat `label_outdated`. Tombol "Cetak ulang label" (ERP dan C5, endpoint handheld `POST /api/handheld/rolls/{id}/reprint-label`) membungkus reprint yang ada:
- izin `wms.print`, EPC tetap, ke printer RFID gudang roll;
- mengembalikan nomor job + status printer.

### 6.6 P5: UX cetak label RFID (ERP)

**Daftar "Cetak & Verifikasi"** (`RfidPrintVerifyPanel`) mendapat:
- kotak cari (nomor roll / produk / lot);
- filter produk, lot, dan dokumen asal;
- **kelompok per dokumen asal** dengan "pilih semua di dokumen ini";
- ringkasan pilihan (N roll · total yd);
- urutan stabil.

"Pilih semua" bekerja pada hasil filter, bukan seluruh gudang.

**Uji pakai** — sesudah P1/P3/P4 bergabung, jalankan jalur staf di dev dengan peramban, lalu perbaiki temuan:
1. BMM → cetak.
2. Koreksi qty di C5 → cetak ulang.
3. BKM sebagian → cetak ulang sisa.

Bukti berupa tangkapan layar di laporan.

### 6.7 P6: pembersihan data latihan (A-2)

**Skrip `backend/scripts/bersihkan_stok_latihan.py`**
- `--cek` (bawaan) menghasilkan laporan per gudang/PT/produk:
  - roll `acquired.via="initial"` beserta mutasi, saldo, lot, dan tag-nya;
  - roll yang **dirujuk dokumen** (SO, PO/GRN, TRF, antar-PT, makloon, retur, BS, cetak, registrasi), dipisah dengan rinciannya;
  - 48 roll LILYSA (`initial_registration`) dan semua roll non-`initial` **selalu dijaga**.
- `--terapkan` hanya dengan daftar gudang/roll yang disetujui pemilik, sesudah `deploy/backup.sh`. Setelah itu `rebuild_balance` untuk segmen yang tersentuh.
- Master produk tidak disentuh.

**Langkah:**
1. Jalankan `--cek` pada salinan produksi.
2. Kirim laporan ke pemilik.
3. **STOP & ASK** daftar final.
4. `--terapkan` di produksi hanya atas perintah pemilik.

## 6.8 Keputusan pelaksana dari builder check (20 Des) — mengalahkan teks di atas bila bertentangan

| # | Keputusan | Alasan |
|---|---|---|
| B-1 | BMM hanya untuk **barang datang baru**. Stok yang sudah ada di rak masuk lewat **Pendaftaran awal** (K-OPN-01, jalur LILYSA). Teks layar BMM menyatakannya. "Impor BMM dari Excel" dihapus dari rencana. Urutan di produksi: P6 bersih → baru mode adaptasi diaktifkan per PT (runbook). | Mencegah stok rak dobel (alasan FIX-3a) |
| B-2 | **Satu isian "Lot" di BMM**, berupa teks lot persis Excel/kain, disimpan ke `dye_lot`. Nilai yang sama dikirim sebagai kode `lot` ke `create_inbound_roll`, sehingga lot ERP terbentuk/dipakai dari kode itu. Isian dye lot terpisah dan asal LOKAL/IMPOR per baris **tidak ada**; asal ikut produk/templat. Koreksi "lot" (P4) mengubah `dye_lot` **dan** memindah lot ERP ke kode yang sama, lalu label jadi perlu dicetak ulang. | Label mencetak `dye_lot` (`rfid_print_service.roll_lot_text`); lot ERP tidak dicetak |
| B-3 | **Koreksi roll tanpa kontrol 2 orang.** `kontrol.koreksi_roll` tidak dibuat; berlaku langsung bagi pemegang izin (A-3). Kontrol 2 orang hanya untuk BKM (`kontrol.barang_keluar_manual`): pembuat draft ≠ pemosting bila "2". | Satu langkah tidak punya "penyiap"; antrean persetujuan = YAGNI |
| B-4 | BKM hanya mengambil roll **`available`** (`reserve_specific_rolls`). Roll ditahan/rusak/karantina harus dilepas dulu; BS lewat penghapusan BS yang ada. Status akhir: tujuan ke pihak luar → `delivered`, internal/rusak → `consumed`. `delivered` membutuhkan **satu sisi baru `reserved → delivered`** di `roll_state.ROLL_TRANSITIONS`, dengan pemilik/pemicu "posting BKM (keluar tanpa SO)". Sisi ini dicatat di tabel transisi FIX-10 dan pagar uji transisi diperbarui. `reserved → consumed` sudah ada. | Menghindari transit palsu `in_transit_sales` |
| B-5 | HPP roll BMM: isian HPP per baris (opsional); kosong → HPP master (perilaku `create_inbound_roll`); master kosong → `cost_missing`. Layar "lengkapi HPP" (`PATCH …/opening-cost`) diperluas ke `acquired.via ∈ {initial, manual_receipt}`. Untuk PT bermode adaptasi, `inventory_drift_watch` dan butir tutup buku `stok_cocok` menampilkan **info** "Mode adaptasi — persediaan belum dibukukan" sebagai ganti peringatan harian. | True-up nanti = Σ roll × HPP |
| B-6 | **Saldo laporan = stok fisik di gudang**: status `kind == "physical"`, transit tidak termasuk. Pengiriman/transfer menulis mutasi negatif saat berangkat. Pemeriksaan diri membandingkan dengan roll berstatus fisik saja. Barang dalam perjalanan tampil sebagai kolom info terpisah (dari roll transit), bukan bagian saldo. Uji katalog memastikan tiap jenis konsisten dengan aturan ini. | Mencegah "selisih" palsu untuk barang di jalan |
| B-7 | **Tidak ada penulisan ganda.** `create_inbound_roll` mendapat parameter opsional mutasi (`movement_type`, `source_doc_type/id`, nomor dokumen, aktor, `adaptasi`) dengan bawaan perilaku lama, lalu menulis satu mutasi lewat `record_movement`. Pindah rak memakai jenis **`putaway` yang ada** (bukan `bin_move` baru). `location_service.place_roll` menambahkan field asal/tujuan rak terstruktur + aktor + alasan lewat `record_movement`, dengan `source_document` lama tetap diisi demi kompatibilitas. Jenis `bin_move` **dihapus** dari kontrak. | Penulis lama dipakai penerimaan/makloon/opname/putaway |
| B-8 | **Koreksi lot (P4) = satu baris mutasi `roll_correction` qty 0 ber-arah pindah** yang menyimpan panjang yang pindah (`lot_move_qty`) serta lot asal/tujuan: kode lot ERP (`from_lot_code`/`to_lot_code`) dan teks lot (`from_lot`/`to_lot`). Di tingkat **produk/gudang** efeknya 0. Di tingkat **lot** (ringkasan per lot, saringan lot pada rincian & Kartu Stok, jumlah roll, `_roll_sekarang`/selisih buku) baris itu dibelah: −L ke lot asal dan +L ke lot tujuan. Qty dan lot dalam satu permintaan: **lot dulu**, lalu mutasi qty ditulis di lot **baru**. (Keputusan controller, tinjauan akhir Task 10, 21 Des.) | Tanpa ini pindah lot membuat saldo per lot & pemeriksaan diri salah (lot lama tetap bersaldo, lot baru minus) |

## 7. Kontrak antar-paket (dikunci)

| Kontrak | Nilai |
|---|---|
| Jenis mutasi baru | `manual_receipt` (+), `manual_issue` (−), `roll_correction` (±/0). Pindah rak = `putaway` (yang ada, B-7) |
| `acquired.via` baru | `manual_receipt` |
| Pengaturan | `inventory.mode_adaptasi` (bool, PT, False) · `inventory.tujuan_keluar_manual` (daftar) · `kontrol.barang_keluar_manual` ("1") |
| Transisi roll baru | `reserved → delivered` (posting BKM, B-4) |
| Izin baru | `inventory.manual_in`, `inventory.manual_out`, `inventory.correct_roll` |
| Sumber cetak | `manual_receipt:<id>`. Label sisa roll induk BKM dicetak ulang per roll lewat `POST /rfid/rolls/{id}/reprint-label` (roll sudah ber-tag; job tag baru melewatinya) |
| API handheld | `GET /api/handheld/rolls/{id}/info` · `POST /api/handheld/rolls/{id}/correct` · `POST /api/handheld/rolls/{id}/reprint-label` |
| Bentuk info | `{roll:{id, roll_no, product_name, sku, lot, dye_lot, grade, length_remaining, unit, status, status_label, warehouse_name, bin_code, owner_name, epc_tail, label_outdated}, documents:[{type,id,number,label,status}], events:[{at,kind,title,doc_number,qty_delta,from,to,actor,note}], can_correct, can_reprint}` |

## 8. C5 (KN Handheld, `middleware/c72-app`, Java)

**Layar Info roll** dibuka dari tiga tempat:
- hasil Cari roll;
- ketuk baris di Pindai per dokumen;
- ubin baru **"Info roll"** di Beranda: pegang pelatuk, baca tag terkuat, lalu `lookup` dan `info`.

Isinya:
- kartu data roll, dengan qty besar;
- tab **Riwayat** (linimasa) dan tab **Dokumen**;
- tombol **Ubah data** dan **Cetak ulang label**.

**Layar Ubah data**
- Isian qty (yd), lot, grade, rak, catatan, dan alasan wajib.
- Konfirmasi "sebelum → sesudah", hanya online (tanpa antrean offline: koreksi stok butuh validasi seketika).
- 409 → tampilkan data terbaru dan minta ulangi.
- Sukses → tawarkan Cetak ulang label.

**Gaya** — mengikuti memori handheld UI:
- app bar biru, kartu putih radius 14, tab bawah;
- bahasa sehari-hari, tanpa EPC/kode teknis;
- sentuh ≥48 dp.

**Versi** `0.5.0-lab`. Uji host (unit) + build APK. Pasang ke C5 lewat adb bila tersambung.

## 9. Di luar cakupan / keputusan nanti

- **Mulai resmi (go-live keuangan):** jurnal latihan di ketiga PT memblokir true-up (`inventory.trueup_hanya_saldo_awal`=True). Perlu keputusan pemilik saat itu: bersihkan transaksi latihan (SO/PO/jurnal) atau cara lain. Laporan P6 menyebut jumlahnya.
- **Gate keluar U300** mengenali BKM: keputusan gate (KEPUTUSAN_GATE_RFID §6).
- Tugas C5 untuk memindai roll ke BKM ("muat" BKM); penulis mutasi lama dipindah ke `record_movement`.

## 10. Pendekatan yang dipertimbangkan

- **Stok masuk:**
  - (a) membuka lagi "Tambah Stok" untuk gedung pendaftaran: ditolak, karena FIX-3a sengaja menutupnya dan "Tambah Stok" hanya untuk satu roll tanpa dokumen;
  - (b) memakai sesi Pendaftaran awal untuk barang datang: ditolak, karena beku zona dan 2 persetujuan tidak cocok untuk harian;
  - (c) **dokumen BMM baru yang memakai `create_inbound_roll`: dipilih.** Jalur roll yang sama, ditambah nomor dokumen untuk laporan dan cetak.
- **Ubah qty:**
  - (a) tulis langsung ke roll: ditolak, karena tanpa mutasi dan jurnal;
  - (b) membuka sesi opname per roll dari C5: terlalu berat;
  - (c) **endpoint koreksi yang memanggil fungsi inti opname per roll: dipilih.**
- **Monitoring:**
  - (a) layar laporan baru di samping toggle lama: ditolak karena duplikat;
  - (b) **meningkatkan toggle Mutasi dan panel riwayat produk: dipilih.**

## 11. Uji & penyerahan

**Uji hemat** (`docs/blueprint/03_LINGKUNGAN_UJI.md` §6):
- uji terarah per paket (tests_mem; HTTP Mongo nyata untuk balapan: posting BKM vs reservasi SO, koreksi CAS, posting BMM ganda);
- jest per layar; uji host C5 + build APK;
- gate `--quick` sekali per gelombang, dibandingkan baseline per pelanggaran;
- tinjauan independen per paket, lalu tinjauan akhir.

**Deploy** ke produksi hanya atas perintah pemilik, dengan gladi di salinan produksi.
