# Kode Produk Baru — Rencana Implementasi

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Produk biasa mendapat kode otomatis `KF-WV26000001-L-ABC-002`, master kode singkat PT/kategori/pemasok
tersedia, sales tidak melihat asal/pemasok, dan produk lama bisa diganti kodenya di tempat (rencana → tinjau → terapkan).

**Architecture:** Satu layanan `kode_produk_service` (master kode singkat, nomor urut atomik di `number_sequences`,
penyusun & pengurai kode, penyamaran) dipakai semua pembuat produk. Ganti kode lama lewat skrip dua-mode yang
mempertahankan `product_id` dan memperbarui salinan operasional SKU.

**Tech Stack:** FastAPI + Motor/MongoDB, React 19 + jest, pytest (`backend/tests_mem` mongomock; `backend/tests/test_bp_*` Mongo asli).

**Spec:** `docs/superpowers/specs/2026-12-22-kode-produk-baru-design.md` (P-1..P-6 pemilik; R-1..R-14 pelaksana, §6.2 mengalahkan teks lain).

## Global Constraints
- Format artikel `{PT}-{KAT}{YY}{NNNNNN}-{ASAL}-{SUP}`; varian `{artikel}-{WWW}[-{GRADE}]`; contoh `KF-WV26000001-L-ABC-002`, `…-002-B`.
- Regex kode baru: `^(?P<pt>[A-Z]{2})-(?P<kat>[A-Z]{2})(?P<yy>\d{2})(?P<urut>\d{6})-(?P<asal>[LI])-(?P<sup>[A-Z0-9]{3})(?:-(?P<warna>\d{3})(?:-(?P<grade>[A-Z0-9]{1,3}))?)?$`.
- Kode PT: KF Kanda Fabric, ST Sukacita, CS Cipta Sandang; kategori `kode2` 2 huruf A–Z; pemasok `kode_singkat` 3 karakter A–Z0–9; asal `lokal`→L, `impor`→I.
- YY = tahun tanggal buku WIB saat induk pertama disimpan; urut per (PT, kategori, YY) di `number_sequences` (`entity_id`=PT, `doc_type`=`ARTIKEL:{KAT}{YY}`), mulai 000001, benih = urut terbesar kode format-baru yang ada.
- Kode tidak berubah sesudah dibuat; kode singkat PT/kategori/pemasok terkunci sesudah dipakai satu kode.
- Grade "A" tanpa akhiran; grade lain = labelnya (`-A1`, `-B`, `-BS`). Induk baru hanya sumbu `color` dan `grade` (R-14).
- Produk khusus tetap awalan sendiri: `MTO-`, `BSK-` (R-6). `RND-` tidak dipakai lagi untuk produk biasa (R-12).
- Kunci visibilitas baru `supplier` (bawaan terlihat semua peran kecuali `sales`); tampilan tersamar: asal `•`, pemasok `•••`, grade selalu `-••` (R-11).
- Izin, bukan nama peran; nilai aturan = pengaturan; Bahasa Indonesia; LF; jangan commit rahasia; commit `[KODE]` + `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; `git commit -- <path>` saja.
- Ganti kode di produksi & deploy hanya atas perintah pemilik (STOP & ASK). Uji hemat (`docs/blueprint/03_LINGKUNGAN_UJI.md` §6); jest `--maxWorkers=2`; pytest `-n 0`.

## Review Focus
1. Dua admin menyimpan induk baru di PT+kategori sama bersamaan → nomor urut beda, tanpa lompat ganda (Task 0, Mongo asli).
2. Batas tahun WIB: induk disimpan 31 Des 23.30 WIB → `26`; 1 Jan 00.10 WIB → `27`, urut mulai `000001` (Task 0).
3. Kode singkat PT/kategori/pemasok diubah sesudah dipakai → ditolak 409 dengan pesan jelas (Task 0).
4. Ganti kode dijalankan dua kali / berhenti di tengah → idempoten, tanpa SKU ganda, `kode_lama` tidak dobel (Task 4).
5. Sales membuka daftar produk, SO, dan PDF pelanggan → tidak pernah melihat kode pemasok/asal; admin sales melihat (Task 2).

---

### Task 0: Fondasi — master kode singkat, nomor urut, penyusun & penyamaran kode

**Files:**
- Create: `backend/services/kode_produk_service.py`
- Modify: `backend/routers/categories.py` (field `kode2`), `backend/routers/suppliers.py` (`kode_singkat`), router/layanan PT yang menyimpan `business_entities` (field `kode_produk`), `backend/services/field_visibility.py` (kunci `supplier`, penyamaran format baru), `backend/indexes.py` (indeks unik parsial `kode2`, `kode_singkat`, `kode_produk`), migrasi start di `backend/bootstrap.py` (id `kode_produk_master_2026_12_22`: isi KF/ST/CS menurut nama PT yang memuat "Kanda"/"Sukacita"/"Cipta Sandang"; kategori WOVEN→WV, KNITTING→KN, PRINTING→PR; lainnya dibiarkan kosong)
- Test: `backend/tests_mem/test_KODE0_fondasi.py`, `backend/tests/test_bp_KODE0_urut_serentak.py`

**Interfaces — Produces:**
- `async def kode_pt(entity_id: str) -> str` — `business_entities.kode_produk`; kosong → `KodeBelumLengkap("Kode produk PT … belum diisi")`.
- `async def kode_kategori(nama: str) -> str` — `product_categories.kode2` dicari per NAMA (tak peka huruf besar); kosong → `KodeBelumLengkap`.
- `async def kode_pemasok(supplier_id: str) -> str` — `suppliers.kode_singkat`; kosong → `KodeBelumLengkap`.
- `def kode_asal(asal: str) -> str` — `lokal`→`L`, `impor`→`I`; lainnya → `ValueError("Asal wajib Lokal atau Impor")`.
- `async def kode_artikel_baru(*, entity_id: str, kategori: str, asal: str, supplier_id: str, tanggal: Any = None) -> str` — atomik (`find_one_and_update` `$inc` di `number_sequences`); benih sekali dari kode format-baru yang ada.
- `async def pratinjau_kode_artikel(...) -> str` — sama tanpa mengonsumsi nomor.
- `def kode_varian(kode_artikel: str, nomor_warna: int, grade: str = "A") -> str`.
- `async def nomor_warna_berikut(template_id: str) -> int` — 1 + nomor warna terbesar varian induk itu.
- `def urai_kode(sku: str) -> Optional[Dict[str, str]]` — kelompok regex; None bila bukan format baru.
- `def samarkan_kode(sku: str, hidden: Set[str]) -> str` — format baru: `origin`→asal `•`, `supplier`→`•••`, `grade`→ segmen grade selalu `-••` (ada/tidak); format lama tetap lewat `_mask_sku` lama.
- `async def kunci_bila_dipakai(jenis: str, id_: str) -> None` — dipanggil router master sebelum mengubah kode singkat; dipakai → HTTP 409 `KODE_SUDAH_DIPAKAI`.
- `class KodeBelumLengkap(ValueError)`.

- [ ] **Step 1: Tulis uji gagal** (`test_KODE0_fondasi.py`):
  - `test_artikel_pertama`: KF, kategori "WOVEN", lokal, pemasok `kode_singkat="ABC"`, tanggal `2026-12-22` → `"KF-WV26000001-L-ABC"`; berikutnya `…000002…`.
  - `test_urut_per_pt_kategori_tahun`: ST/WV mulai `000001`; KF/KN mulai `000001`.
  - `test_batas_tahun_wib`: `2026-12-31T16:30:00Z` → `26`; `2026-12-31T17:10:00Z` → `27` dan `000001`.
  - `test_benih_dari_kode_baru_yang_ada`: produk `KF-WV26000041-L-ABC-001` sudah ada → berikutnya `000042` (digit warna tidak dipakai).
  - `test_kode_varian`: `("KF-WV26000001-L-ABC", 2, "A")`→`"KF-WV26000001-L-ABC-002"`; grade `B`→`…-002-B`; `A1`→`…-002-A1`.
  - `test_urai_dan_samarkan`: `urai_kode("KF-WV26000001-L-ABC-002-B")["sup"]=="ABC"`; `samarkan_kode("KF-WV26000001-L-ABC-002", {"origin","supplier","grade"})=="KF-WV26000001-•-•••-002-••"`; dengan grade B hasilnya sama.
  - `test_kode_belum_lengkap`: pemasok tanpa `kode_singkat` → `KodeBelumLengkap`; asal "" → `ValueError`.
  - `test_kunci_sesudah_dipakai`: PATCH `kode2` kategori yang dipakai → 409 `KODE_SUDAH_DIPAKAI`; belum dipakai → 200. Sama untuk pemasok & PT.
  - `test_validasi_format_master`: `kode2="W1"` → 400; `kode_singkat="AB"` → 400; duplikat → 409.
  - `test_migrasi_isi_awal`: PT "Kanda Fabric"→KF, "Sukacita"→ST, "Cipta Sandang"→CS; kategori WOVEN→WV, KNITTING→KN, PRINTING→PR; kategori lain kosong; idempoten.
  - `test_visibilitas_supplier`: sales tidak menerima `supplier`/`supplier_id` di respons produk; `sales_admin` menerima.

  Mongo asli `test_bp_KODE0_urut_serentak.py::test_sepuluh_serentak`: 10 panggilan serentak → 10 kode unik `000001..000010`.
- [ ] **Step 2: Jalankan → gagal.**
- [ ] **Step 3: Implementasi** sesuai Interfaces (indeks unik parsial: `kode2`/`kode_singkat`/`kode_produk` hanya bila string tak kosong).
- [ ] **Step 4: Jalankan → lulus** + uji `field_visibility`, kategori, pemasok, PT yang ada.
- [ ] **Step 5: Commit** `[KODE] Fondasi: master kode singkat, nomor urut artikel, penyusun & penyamaran kode`.

### Task 1: Satu pintu pembuat produk (induk, varian, POST /products, impor CSV)

**Files:**
- Modify: `backend/services/product_template_service.py` (simpan induk & generate varian), `backend/routers/products.py` (POST), `backend/routers/admin.py` (impor CSV master), `backend/services/catalog_rules.py` (sumbu induk baru), schemas terkait (`pt_pendaftar`, `asal`, `supplier_id` di induk)
- Test: `backend/tests_mem/test_KODE1_pintu.py`

**Interfaces:**
- Consumes: Task 0 (semua fungsi `kode_produk_service`).
- Produces:
  - Induk baru WAJIB `pt_pendaftar`, `category` (nama di `product_categories`), `asal` (`lokal`/`impor`), `supplier_id`. `sku_prefix` = `kode_artikel_baru(...)`; isian `sku_prefix` dari klien diabaikan untuk induk baru (400 bila dikirim berbeda). Teks `supplier` diisi nama pemasok (kompatibel).
  - Induk format lama (sudah ada) tetap jalan seperti sekarang sampai diganti kodenya (Task 4); induk baru tidak boleh sumbu selain `color`/`grade` (400 `SUMBU_TIDAK_DIDUKUNG`).
  - Varian induk baru: `sku = kode_varian(sku_prefix, nomor_warna, grade)`; `nomor_warna` disimpan di varian (`nomor_warna: int`) dan stabil.
  - `GET /api/product-templates/kode-pratinjau?pt=&kategori=&asal=&supplier_id=` → `{kode, lengkap: bool, kurang: [..]}` (tanpa mengonsumsi nomor), izin sama dengan membuat induk.
  - `POST /products` tanpa `template_id`: produk biasa → 400 "Buat induk artikel dulu" (kecuali jalur khusus MTO/BSK internal yang tidak lewat endpoint ini); dengan `template_id` → kode dibuat.
  - Impor CSV master: baris baru → kode dibuat dari kolom PT/kategori/asal/pemasok; baris yang menyebut SKU lama/`kode_lama` → memperbarui produk itu.
- [ ] **Step 1: Tulis uji gagal:** `test_induk_baru_dapat_kode`, `test_sku_prefix_klien_ditolak`, `test_varian_warna_urut` (3 warna → `-001/-002/-003`, hapus warna 2 lalu tambah → `-004`), `test_varian_grade_b_akhiran`, `test_sumbu_lain_ditolak` (lebar → 400), `test_induk_lama_tetap_jalan` (generate varian induk `KNWVN0012` tetap format lama), `test_kurang_kode_pemasok_400` (pesan menyebut pemasok), `test_pratinjau_tidak_mengonsumsi` (2× pratinjau lalu simpan → `000001`), `test_post_products_tanpa_induk_400`, `test_impor_csv_baris_baru_dapat_kode`.
- [ ] **Step 2–4:** jalankan gagal → implementasi → lulus + uji katalog/produk yang ada (`grep -l "product_template\|generate-variants\|import-products" backend/tests_mem -r`).
- [ ] **Step 5: Commit** `[KODE] Satu pintu pembuat kode: induk, varian, POST produk, impor CSV`.

### Task 2: R&D, pembelian, dokumen pelanggan, pencarian kode lama

**Files:**
- Modify: `backend/services/rnd_spec_service.py` (persetujuan wajib induk — R-12), router/layanan PO & GRN (peringatan pemasok beda — R-9), penyaji PDF dokumen pelanggan (`services/pdf_resolvers.py`: penawaran/SO/SJ/faktur memakai `samarkan_kode` dengan set tersembunyi untuk pelanggan = `{"origin","supplier","grade"}` — R-10), pencarian produk (`routers/products.py` pencarian, pemilih produk, lookup roll `routers/inventory.py`, lookup handheld `services/handheld_tags.py`) mengenali `kode_lama`.
- Test: `backend/tests_mem/test_KODE2_tepi.py`

**Interfaces:**
- Consumes: Task 0 `samarkan_kode`, `kode_varian`; Task 1 induk baru; field `kode_lama: List[str]` di `products` (diisi Task 4; di sini hanya dibaca).
- Produces:
  - Persetujuan R&D tanpa `template_id` → 400 `INDUK_WAJIB` (pesan: pilih/buat induk artikel); dengan induk → varian berkode baru.
  - PO/GRN: baris produk yang induknya ber-`supplier_id` beda dari pemasok dokumen → respons memuat `peringatan: [{kode: "PEMASOK_BEDA", produk, pemasok_artikel}]` (tidak memblokir).
  - PDF pelanggan: kode produk tampil tersamar; dokumen internal (PO, label roll) lengkap.
  - Pencarian/lookup: `q` cocok persis dengan salah satu `kode_lama` → produk itu, dengan `ditemukan_lewat: "kode_lama"`.
- [ ] **Step 1: Tulis uji gagal:** `test_rnd_tanpa_induk_400`, `test_rnd_dengan_induk_kode_baru`, `test_po_pemasok_beda_peringatan`, `test_pdf_so_kode_tersamar` (HTML SO berisi `KF-WV26000001-•-•••-002` bukan `ABC`), `test_label_roll_kode_lengkap`, `test_cari_kode_lama`, `test_sales_tidak_lihat_pemasok_di_daftar_dan_rincian`.
- [ ] **Step 2–4:** gagal → implementasi → lulus + uji R&D/PO/PDF yang ada.
- [ ] **Step 5: Commit** `[KODE] R&D wajib induk, peringatan pemasok beda, PDF pelanggan tersamar, cari kode lama`.

### Task 3: Layar — master kode singkat & formulir induk

**Files:**
- Modify: layar master PT (pengaturan entitas), master kategori produk, master pemasok (isian kode singkat + tanda "terkunci, sudah dipakai"); formulir induk (`frontend/src/features/catalog/FamilyForm.jsx` dkk.: PT pendaftar, kategori, asal L/I, pemasok — pemasok hanya untuk pemegang visibilitas `supplier`; pratinjau kode dari `kode-pratinjau`; `sku_prefix` tidak bisa diketik untuk induk baru); generator varian (`GenerateVariants.jsx`: pratinjau kode baru `-001…`); pemilih produk menampilkan "ditemukan lewat kode lama".
- Test: jest di folder fitur masing-masing (`__tests__/KodeProduk*.test.jsx`)

**Interfaces:** Consumes Task 0–2 endpoint & field. Produces layar saja.
- [ ] **Step 1: Tulis uji gagal:** formulir induk menampilkan pratinjau `KF-WV26000001-L-ABC`; isian kurang → daftar `kurang` tampil; sales tidak melihat pilihan pemasok; master kategori menolak `kode2` 3 huruf; kode terkunci tampil non-aktif dengan alasan; generator varian menampilkan `…-001/-002`.
- [ ] **Step 2–4:** `CI=true yarn test --watchAll=false --maxWorkers=2 <path>` gagal → implementasi → lulus.
- [ ] **Step 5: Commit** `[KODE] Layar master kode singkat & formulir induk berkode baru`.

### Task 4: Ganti kode produk lama (rencana → tinjau → terapkan)

**Files:**
- Create: `backend/services/kode_migrasi_service.py`, `backend/scripts/ganti_kode_produk.py`
- Test: `backend/tests_mem/test_KODE4_ganti_kode.py`

**Interfaces:**
- Consumes: Task 0 (`kode_artikel_baru`, `kode_varian`, master), Task 1 (field induk).
- Produces:
  - `python backend/scripts/ganti_kode_produk.py --rencana --keluaran DIR` → `rencana.xlsx` + `rencana.json`: satu baris per induk & varian: `id`, kode lama, kode usulan, PT, kategori, asal, pemasok (id + kode singkat), tahun (`YY` = tahun induk dibuat), nomor warna, jumlah roll, dokumen terbuka (info), kolom `masalah` (`PEMASOK_BELUM` utk "Internal", `KODE_PEMASOK_BELUM`, `KODE_KATEGORI_BELUM`, `PT_RAGU`, `ASAL_X`, `BENTROK_CUSTOMER_LOT`, `SUMBU_LAIN`). Kolom PT/pemasok/asal bisa diedit di Excel; rencana tidak menulis apa pun.
  - `--terapkan --rencana FILE --backup-ok` → hanya baris tanpa masalah: nomor urut dipesan atomik; `sku_prefix`/`sku` diganti di tempat; kode lama ditambahkan ke `kode_lama[]` (unik); salinan diperbarui: `rfid_tags.sku`, `inventory_lots.sku`, `entity_prices`, `customer_prices`, `supplier_items`, `supplier_price_lists`, `base_fabric_sku_prefix`, `special_orders.linked_product_sku`, `md_specs.product_sku`; label roll produk itu ditandai perlu cetak ulang (masuk daftar Cetak & Verifikasi); satu audit per produk; idempoten (baris yang sudah berkode baru dilewati); induk diberi `supplier_id`, `pt_pendaftar`, `asal`.
  - Aturan "SKU tidak diubah" (8 Nov) dikecualikan hanya untuk jalur ini (P-5).
- [ ] **Step 1: Tulis uji gagal:** `test_rencana_tidak_menulis`, `test_rencana_masalah_internal_dan_bentrok`, `test_terapkan_di_tempat_product_id_tetap` (roll tetap tertaut, saldo tetap), `test_salinan_diperbarui` (tag, lot, harga, supplier_items), `test_kode_lama_bisa_dicari`, `test_label_ditandai_cetak_ulang`, `test_terapkan_dua_kali_aman`, `test_baris_bermasalah_dilewati`, `test_tanpa_backup_ok_ditolak`.
- [ ] **Step 2–4:** gagal → implementasi → lulus. Lalu `--rencana` pada salinan produksi (pulihkan backup terbaru ke DB lokal `kn_salin_kode`), simpan `rencana.xlsx` di folder sdd rencana (tidak di-commit), hapus DB salinan.
- [ ] **Step 5: Commit** `[KODE] Alat ganti kode produk lama: rencana Excel & terapkan di tempat`. **STOP & ASK:** rencana ke pemilik; `--terapkan` produksi hanya atas perintahnya.

### Task 5: Integrasi, gate, tinjauan akhir
- [ ] Gabung cabang tugas ke satu pohon; buat ulang `CODEBASE_MAP.md` & berkas turunan; `ENTITY_REGISTRY.md` memuat field baru.
- [ ] Uji terarah semua `test_KODE*` + uji yang menyentuh berkas berubah; Mongo asli `test_bp_KODE*`; jest berkas berubah (`--maxWorkers=2`).
- [ ] `bash scripts/gate.sh --quick` → tidak ada pelanggaran baru (pulihkan `memory/GATE_RECEIPT.md`).
- [ ] Tinjauan akhir seluruh cabang; satu gelombang perbaikan; laporkan ke pemilik (rencana ganti kode + keputusan R-1/R-10 untuk dikonfirmasi). Deploy hanya atas perintah pemilik.
