# G1-E — Surat Jalan per muatan (paket SJ-1 + SJ-2) — Rencana Kerja

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Setiap muatan (satu SO × satu gudang × satu truk) punya **satu Surat Jalan bernomor sendiri** yang memuat persis
roll yang naik, dengan packing list sebagai lampiran ("Lampiran x/y"). Tingkat SO mendapat **Rekap Pengiriman** (daftar SJ +
sisa), bukan SJ total. Satu nomor SJ hanya naik satu truk; manifest truk menjadi dokumen resmi. Tiga cetakan SJ HTML lama
(berharga/berkop tertanam) dipensiunkan dan diarahkan ke cetakan baru.

**Architecture:**
- **Satu sumber "muatan"**: modul baru `backend/services/shipment_load_service.py` mengelompokkan dokumen `shipments`
  bernomor sama (kunci `(entity_id, shipment_no → batch_id → id)`, sama dengan rancangan kartu pihak §6), menentukan
  **kepala** (dokumen terawal: `created_at`, lalu `id`) sebagai `source_id` cetak/e-sign, urutan **"Pengiriman ke-n"** per
  SO, status muatan dari status SJ + status logistik, dan baris roll yang diperkaya (no roll, lot, warna, grade, berat).
  Semua pemakai (cetak, Rekap, manifest, daftar belum diangkut, Perjalanan Pesanan, layar) membaca modul ini.
- **Registri cetak** (`pdf_resolvers.DOC_REGISTRY`): jenis baru `shipment` "Surat Jalan" (koleksi `shipments`, kunci =
  jenis jejak kanonik `shipment` sehingga Jejak Dokumen langsung bisa mencetaknya) dan `delivery_manifest` "Manifest
  Kendaraan" (koleksi `logistics_deliveries`). Jenis `delivery_note` (tingkat SO) **berubah menjadi "Rekap Pengiriman"**
  (kunci tetap: tautan, uji, templat, dan tanda tangan lama tidak putus); `packing_list` tingkat SO dicabut (isinya kini
  lampiran SJ dan tabel status roll di Rekap).
- **Lampiran** = blok `appendix` baru di templat induk `pdf_engine` (tiap blok mulai halaman baru, dicetak sesudah tanda
  tangan) — dipakai SJ untuk "Lampiran x/y · Daftar Kemasan".
- **Pusat Dokumen** jenis `shipment`: satu baris per nomor SJ lewat kait registri `list_rows` (dua baris di
  `routers/pdf.py::list_documents`).
- **Logistik**: `create_delivery` menyertakan seluruh baris SJ bernomor sama yang belum diangkut (satu nomor = satu truk);
  `shipment_nos` LG disimpan & ditampilkan unik; daftar "SJ belum diangkut" satu baris per nomor (`shipment_ids`).
- **Layar**: daftar SJ per muatan (cetak per SJ) di rincian pesanan & panel Ambil & Kirim; Ambil & Kirim menawarkan
  "Kirim satu muatan" sebagai aksi utama; pembuat pengiriman memilih per nomor SJ; manifest dicetak sebagai dokumen resmi.

**Tech Stack:** FastAPI + Motor, Jinja2/WeasyPrint (`pdf_engine`), pytest `backend/tests_mem` (mongomock); React 18,
Jest + RTL.

**Spec:** `docs/audit/permintaan-pemilik-2026-11-29/16_dokumen_pengiriman_sj_packing.md` (§4 logika, §5 gap G1–G17, §6.1
paket SJ-1/SJ-2). Keputusan pemilik §O13 (`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md`, semua usul
disetujui): T1 satu SJ = SO × truk; T2 dua gudang = dua SJ; T3 opsi A (nomor mandiri + "Pengiriman ke-n · SO"); T4 packing
list = lampiran, kolom no roll/lot/warna/grade/panjang/berat bila ada; T8 Rekap Pengiriman per SO; T11 cetakan HTML lama
berharga dipensiunkan. Program induk: `docs/superpowers/plans/2026-11-29-program-induk.md` (G1 jalur E).

## Cek ulang temuan di HEAD `e404d13`

| Gap | Keadaan di HEAD | Sikap |
|---|---|---|
| G1 cetak SJ per SO, semua roll pick, nomor SJ pertama | Masih (`pdf_resolvers.py:932-971`, `_wms_scan_rows` tanpa saring SJ) | Dikerjakan (T2, T3) |
| G2 Daftar Kemasan per SO tanpa roll | Masih (`pdf_resolvers.py:895-929`) | Dikerjakan (T2 lampiran, T3 cabut) |
| G3 tiga jalur SJ HTML lama | Masih (`outbound_picking_extra.py:29-318`; `inventory_service.render_order_html` `surat_jalan`) | Dipensiunkan (T5) |
| G4 tanda tangan SJ terikat SO | Masih | Ikut T2 (tanda tangan per kepala nomor SJ) |
| G5 Ambil & Kirim memecah satu truk | Kirim per baris = nomor sendiri; tombol "1 Surat Jalan" hanya tombol kedua | T6 |
| G8 satu nomor SJ terbelah ke dua truk; nomor ganda | Masih (`logistics_service.py:163-176,225`; `DriverTodayPanel.jsx:66`) | T4, T7 |
| G9 manifest cetak layar | Masih (`ManifestPanel.jsx:27`) | T4, T7 |
| G13 Meja Gudang per dokumen | **Sudah per nomor** (`work_desk_service.py:1221-1231`, Trial 22 Okt A2) | **tidak berlaku — bukti** uji T4 `U14` |
| G13 Pelacak SO (Perjalanan Pesanan) per dokumen | Masih (`order_journey_service.py:67-72`) | T4 |
| G6/G7 cek muat & gate RFID | Titik henti H7 | Tidak disentuh (SJ-3) |
| G10–G12, G14, G15 | Paket SJ-4/SJ-5 | Di luar lingkup |

## Global Constraints

- **Bahasa:** UI, komentar, commit dalam Bahasa Indonesia; LF; tanpa nama model/alat di repo.
- **Tanpa harga:** SJ, lampiran, Rekap, manifest, dan pintu baca `GET /shipments/loads` tidak memuat harga, biaya roll
  (`unit_cost`/`extended_cost`), maupun Rupiah. Uji `U3` memeriksa "Rp" tidak ada di HTML.
- **Izin:** tidak ada izin baru. Cetak = `document.print` (pintu `/api/pdf/render` yang ada); daftar muatan = `wms.view`
  (sama dengan `GET /shipments`); pembuatan pengiriman = `logistics.manage`; cetak di layar dipagari `can(...)` yang sama.
- **Pengaturan:** tidak ada kunci baru. Aturan "satu nomor SJ = satu truk" dan "dua gudang = dua SJ" adalah keputusan
  pemilik O13-1/O13-2 (bukan aturan bawaan §4.1). Jumlah baris per lembar lampiran (`LAMPIRAN_BARIS = 30`, diukur — semula direncanakan 40) adalah tata
  letak cetak (setara ukuran huruf templat), bukan aturan bisnis `02_STANDAR.md` §2.
- **Jurnal/tagihan/kode bayar/faktur pajak:** tidak diubah; dokumen `shipments` tidak diubah bentuknya (hanya dibaca).
- **Wilayah:** jangan sentuh `loading_check_service`, `gate_*`, `rfid_*`, `middleware/`, `makloon_*` (SJM-), `deploy/`,
  `desk_*`/`work_desk_service.py` (jalur C). `routers/pdf.py` hanya kait `list_rows` di `list_documents`.
- **Uji hemat:** uji terarah per tugas; berkas tetangga dekat; tanpa suite penuh/gate (dijalankan lead).

## Review Focus

1. **Kepala nomor SJ stabil** — `source_id` cetak & e-sign = dokumen terawal bernomor itu; SJ ke-1 yang sudah ditandatangani
   tidak menjadi "versi baru" saat SJ ke-2 terbit (penyebab G4). Uji `U5`.
2. **Roll tidak bertumpang** — dua muatan SO yang sama → dua cetakan, himpunan roll saling lepas, Σ = Rekap terkirim. `U1`.
3. **Satu nomor = satu truk** — memilih satu baris SJ ikut membawa seluruh baris bernomor sama yang belum diangkut; sisa
   SJ lama yang sudah terbelah tetap bisa diangkut. `U9`, `U10`.
4. **Redaksi atribut** — grade/lot lampiran ikut disamarkan untuk peran tanpa hak lihat (`field_visibility.redact`). `U4`.
5. **Pensiun jalur lama tanpa putus** — tautan lama mengalihkan (307) ke cetakan baru; `surat_jalan` mesin lama → 410
   berpenjelasan. `U12`.

## Peta dampak

| Fitur | Membaca/menulis | Dampak & tindakan | Uji |
|---|---|---|---|
| Tagihan & jatuh tempo per SJ (`billing_schedule_service`) | baris per **nomor** SJ dari jurnal | Tidak berubah (dokumen `shipments` tidak diubah); nomor SJ cetak = nomor baris tagihan | `test_CRT2_jadwal_saldo.py` tetangga |
| Kode bayar F1 (`payment_code_service`) | per baris tagihan SJ | Tidak berubah; SJ tidak memuat instruksi bayar | — |
| Faktur pajak per SJ (`tax_invoice_service.draft_for_shipment`) | nomor SJ | Tidak berubah | `test_TXT2_pemicu_faktur.py` tetangga |
| Faktur Komersial (tabel tagihan per SJ) | `report_basis.baris_tagihan` | Tidak berubah; daftar SJ di faktur = SJ-5 | `test_LATIH_dokumen_cetak.py` faktur |
| Gate otomatis per dokumen SJ (`gate_txn_service`) | `shipments.rolls` per dokumen | Baca saja; dokumen & roll tidak berubah → sesi gate sama | — (H7, tidak disentuh) |
| Cek muat handheld (`loading_check_service`) | roll SO × gudang | Tidak disentuh (SJ-3, H7); "Kirim satu muatan" memakai pagar `dispatch_guard` yang sama | — |
| SJ makloon `SJM-` (`makloon_sj`) | `makloon_shipments` | Tidak disentuh | — |
| Jejak Dokumen / blok Referensi | jenis jejak `shipment` | Kunci cetak = `shipment` → kartu jejak SJ kini "bisa dicetak" (`pdf_type_of`) | `U13` |
| Pusat Dokumen | `DOC_REGISTRY` + `list_documents` | Jenis baru Surat Jalan (satu baris per nomor), Manifest Kendaraan; "Surat Jalan Pengiriman" → "Rekap Pengiriman"; "Daftar Kemasan" SO dicabut | `U11` |
| Desainer PDF (templat per jenis) | `pdf_templates` | Jenis baru otomatis tampil (dari registri); templat lama `packing_list` yatim (tidak dipakai); templat `delivery_note` berlaku untuk Rekap | — (catat di laporan) |
| E-sign & verifikasi publik | `document_signatures` (doc_type, source_id) | SJ per kepala nomor; tanda tangan lama `delivery_note` menjadi "versi baru" (isi berubah jadi Rekap) | `U5` |
| Redaksi atribut cetak (L01) | `field_visibility.redact` | Lampiran memakai kunci `grade`/`lot` → tersamar otomatis | `U4`; `backend/tests/test_l01_grade_visibility.py` dialihkan ke jenis `shipment` |
| Portal pelanggan / DocLink | `docPreviewRegistry` | Belum ada jenis pratinjau `shipment` (SJ-5); tidak diubah | — |
| Kartu pelanggan (G4-A) | kelompok SJ (PT, nomor) | Kunci kelompok sama dengan modul muatan | — |
| Meja Gudang "SJ belum diangkut" | `work_desk_service` | Sudah satu baris per nomor (bukti) | `U14` |
| Perjalanan Pesanan (Pelacak SO) | `order_journey_service._shipments` | Satu baris per nomor + "Pengiriman ke-n"; langkah "Dikirim" menyebut nomor unik | `U15` |
| Dasbor Pengiriman & Buat Pengiriman | `logistics_service.unassigned_shipments` | Satu baris per nomor (`shipment_ids`); KPI "SJ menunggu" = jumlah nomor | `U9` |
| Layar sopir, tabel pengiriman, riwayat, rincian LG | `shipment_nos` | Unik (server + layar) | `U10`; jest |
| Meja Admin Sales "Siap cetak" (`OrderPrintModal`) | `ORDER_PRINT_DOCS` | Daftar SO: Surat Pengambilan · Rekap Pengiriman · Faktur Komersial | jest `mejaCetakSpk` diperbarui |
| Tautan relasi `document_relations_service` | `/shipments/{id}/surat-jalan` | Tetap; rute lama mengalihkan ke SJ baru | `U12` |
| Templat mesin lama (`document_templates` `surat_jalan`) | `render_order_html` | `surat_jalan` → 410; penjaga kop KP-T6 U12 dialihkan ke `invoice` | `test_KPT6_cetak_per_pt.py` |
| Materi pelatihan (`docs/pelatihan/2026-11-18_keuangan/src/dokumen_cetak.json`) | — | Perlu diperbarui (dicatat, tidak diubah — arsip pelatihan) | — |

---

### Task 1: Modul muatan + pintu baca daftar SJ per muatan

**Files:**
- Create: `backend/services/shipment_load_service.py`
- Modify: `backend/routers/outbound_picking_extra.py` (rute `GET /shipments/loads`)
- Test: Create `backend/tests_mem/test_G1E_sj_muatan.py`

**Interfaces (Produces):**
- `load_key(doc) -> tuple` · `head_of(docs) -> dict` · `async siblings(doc) -> list` (kepala dulu)
- `summarize(docs, *, seq=None, lg=None) -> dict` → `{id (kepala), head_id, shipment_no, shipment_ids, lines, order_id,
  order_number, entity_id, warehouse_id, warehouse_name, products[{product_id, product_name, sku, qty, unit, rolls}],
  product_name (ringkas), qty, unit, qty_text, qty_rolls, is_partial, status, status_label, logistics_id,
  logistics_number, logistics_status, created_at, created_by, seq}` — tanpa biaya.
- `group_rows(rows) -> list` (urut kepala terbaru dulu); `async loads_for_order(order_id) -> list` (urut ke-1..n)
- `async seq_of(doc) -> int`; `async roll_rows(docs) -> list` (no roll, lot, warna, grade, berat, panjang, satuan)
- Rute `GET /api/shipments/loads?order_id=` (`wms.view`, cakupan PT) → `loads_for_order`.

- [ ] **Step 1: Uji gagal** `U1_dua_muatan_roll_tidak_bertumpang` (alur nyata `dispatch_order_batch` dua kali, roll beda) →
  dua nomor, `seq` 1/2, roll lepas; `U2_pintu_loads_tanpa_biaya` (tanpa `unit_cost`; `wms.view` Tanpa Acuan 200, Manajer
  Kosong 403).
- [ ] **Step 2:** jalankan → FAIL (modul/rute belum ada).
- [ ] **Step 3:** implementasi modul + rute.
- [ ] **Step 4:** uji → PASS. Commit `[G1-E] T1 modul muatan + daftar SJ per muatan`.

### Task 2: Cetakan Surat Jalan per muatan + lampiran Daftar Kemasan

**Files:** Modify `backend/services/pdf_resolvers.py` (`resolve_shipment`, `_shipment_list_rows`, registri),
`backend/services/pdf_engine.py` (blok `appendix`), `backend/routers/pdf.py` (kait `list_rows`),
`scripts/guardrails/verify_qty_dual.py` (`resolve_packing_list` → `resolve_shipment`), test.

**Interfaces:** `DOC_REGISTRY["shipment"] = {label "Surat Jalan", collection "shipments", module "wms", esignable True,
resolver resolve_shipment, list_rows _shipment_list_rows}`. Konteks: `number` = nomor SJ; `date` = tanggal kirim kepala;
`status` = None (isi bertanda tangan tidak berubah saat diterima); meta: "Pengiriman" = "Pengiriman ke-n · SO-…", Gudang,
Kendaraan/Pengangkut (LG bila ada), Lampiran (n lembar · m roll), Dicetak; `items` per barang (kolom Roll);
`totals` Total Roll + Total Kuantitas; `appendix[]` per 30 roll (semula 40; diukur 34 muat) `{title "Lampiran x/y · Daftar Kemasan <SJ>", subtitle
"roll a–b", columns, items}`; kolom Grade/Berat hanya bila ada datanya; tanda tangan Gudang · Pengemudi/Ekspedisi ·
Penerima.

- [ ] **Step 1: Uji gagal** `U3_cetak_sj_per_muatan` (nomor, "Pengiriman ke-2 · SO", roll muatan saja, total, tanpa "Rp",
  "Lampiran 1/1", kendaraan LG); `U4_lampiran_berlembar_dan_kolom_bersyarat` (45 roll → 2 lembar; grade/berat hanya bila
  ada; redaksi grade); `U5_tanda_tangan_sj1_tidak_gugur_oleh_sj2` (hash SJ-1 sama sebelum/sesudah SJ-2);
  `U11_pusat_dokumen_satu_baris_per_nomor`.
- [ ] **Step 2:** FAIL. **Step 3:** implementasi. **Step 4:** PASS + `test_LATIH_dokumen_cetak.py`, `test_KPT6_cetak_per_pt.py`,
  `python scripts/guardrails/verify_qty_dual.py`. Commit `[G1-E] T2 cetakan Surat Jalan per muatan + lampiran`.

### Task 3: Rekap Pengiriman per SO (ganti SJ tingkat SO) + cabut Daftar Kemasan SO

**Files:** Modify `backend/services/pdf_resolvers.py` (`resolve_delivery_note` → Rekap; hapus `resolve_packing_list` +
entri registri), `backend/tests_mem/test_LATIH_dokumen_cetak.py` (jaminan roll-sekali/nomor roll/tanggal/pembuat dipindah
ke SJ per muatan + Rekap), `backend/tests/test_l01_grade_visibility.py` (render `shipment`).

**Interfaces:** `DOC_REGISTRY["delivery_note"]` label "Rekap Pengiriman", esignable False. Konteks: `items` satu baris per SJ
(No. SJ, Pengiriman ke-n, Tanggal, Gudang, Pengangkut, Status, Roll, Jumlah); totals Surat Jalan · Roll terkirim ·
Dipesan · Terkirim · Diterima · Belum dikirim; `extra_tables` "Per barang" (dipesan/terkirim/diterima/sisa) dan "Status per
roll" (roll, barang, lot, panjang, status, SJ — termasuk roll teralokasi belum dikirim).

- [ ] **Step 1: Uji gagal** `U6_rekap_cocok_dengan_sj` (Σ SJ = terkirim; sisa = dipesan − terkirim; roll belum dikirim
  tercantum); `U7_sj_tingkat_so_bukan_sj` (judul "Rekap Pengiriman", `packing_list` tidak dikenal 404).
- [ ] **Step 2–4** seperti di atas. Commit `[G1-E] T3 Rekap Pengiriman per SO`.

### Task 4: Muatan sebagai satuan — LG, manifest resmi, Perjalanan Pesanan

**Files:** Modify `backend/services/logistics_service.py` (minimal: `create_delivery` menyertakan saudara bernomor sama,
`shipment_nos` unik, `unassigned_shipments` per nomor, `_enrich` unik), `backend/services/trip_service.py` (manifest per
nomor), `backend/services/pdf_resolvers.py` (`resolve_delivery_manifest`, registri), `backend/services/order_journey_service.py`
(`_shipments` per nomor). Uji `backend/tests/test_l07_trip_manifest.py` memakai `shipment_ids`.

- [ ] **Step 1: Uji gagal** `U8_dua_gudang_dua_sj_satu_truk` (T2); `U9_satu_nomor_satu_truk` (pilih satu baris → semua baris
  bernomor itu ikut; daftar belum diangkut satu baris per nomor; sisa SJ terbelah lama tetap bisa diangkut);
  `U10_nomor_sj_unik_di_lg`; `U13_manifest_resmi` (render `delivery_manifest`: nomor LG, SJ unik + roll, tanda tangan gudang &
  sopir; Jejak `pdf_type_of("shipment")`); `U14_meja_gudang_per_nomor` (bukti tidak berlaku); `U15_perjalanan_per_nomor`.
- [ ] **Step 2–4.** Commit `[G1-E] T4 satu nomor SJ satu truk + manifest resmi`.

### Task 5: Pensiun tiga cetakan SJ HTML lama

**Files:** Modify `backend/routers/outbound_picking_extra.py` (dua rute → 307 ke cetakan baru), `backend/services/inventory_service.py`
(`render_order_html("surat_jalan")` → 410), `backend/tests_mem/test_KPT6_cetak_per_pt.py` (U12 memakai `invoice`).

- [ ] **Step 1: Uji gagal** `U12_jalur_lama_dialihkan` (per dokumen → `/api/pdf/render/shipment/<kepala>`; per SO/gudang →
  Rekap; `/documents/generate` & `/documents/preview` `surat_jalan` → 410; `invoice` tetap 200).
- [ ] **Step 2–4.** Commit `[G1-E] T5 pensiun cetakan SJ HTML lama`.

### Task 6: Layar — rincian pesanan & Ambil & Kirim

**Files:** Create `frontend/src/features/logistics/SuratJalanMuatanList.jsx`; Modify
`frontend/src/features/orders/OrderDetailPanel.jsx` (daftar per muatan + cetak; tombol lama "Surat Jalan" dicabut),
`frontend/src/features/documents/orderPrintDocs.js`, `frontend/src/features/wms/OutboundScanInterface.jsx` ("Kirim satu
muatan" utama; tombol "Surat Jalan" → daftar SJ muatan), `frontend/src/features/__tests__/mejaCetakSpk.test.js`.
Test: Create `frontend/src/features/__tests__/g1eSjMuatan.test.js`.

- [ ] **Step 1: Uji gagal** jest: daftar muatan menampilkan "Pengiriman ke-n" + bar cetak `shipment` per kepala; tanpa
  `wms.view` tidak dimuat; Ambil & Kirim: dua baris siap → tombol "Kirim satu muatan" memanggil `dispatch-batch`.
- [ ] **Step 2–4** + jest tetangga (`lb7RincianPesanan`, `decisionsD4`, `a1AlurPesanan`, `uatV3S2Cbd`, `polaUiGudang`,
  `fix8StandarUi2`), `verify_ui_standard.py`. Commit `[G1-E] T6 layar SJ per muatan`.

### Task 7: Layar Logistik — pilih per nomor SJ, nomor unik, manifest resmi

**Files:** Modify `frontend/src/features/logistics/DeliveryCreateModal.jsx`, `DriverTodayPanel.jsx`, `DeliveryTable.jsx`,
`HistoryPanel.jsx`, `DeliveryDetailModal.jsx`, `ManifestPanel.jsx`, `logisticsApi.js` (`uniqueNos`).

- [ ] **Step 1: Uji gagal** jest: buat pengiriman satu baris per nomor mengirim semua `shipment_ids`; sopir melihat nomor unik;
  manifest memakai bar dokumen `delivery_manifest`.
- [ ] **Step 2–4** + jest tetangga (`mejaG3Gudang`, `mejaG3HurufLogistik`, `fix1Cakupan`, `phase4R3`). Commit
  `[G1-E] T7 layar logistik per nomor SJ`.

### Task 8: Dokumen ikut berubah + laporan

**Files:** `CODEBASE_MAP.md` (modul muatan), `memory/PRD.md` (fitur), laporan scratchpad `e-report.md`.

- [ ] Uji terarah ulang semua berkas tugas; commit `[G1-E] T8 dokumen & peta`.
