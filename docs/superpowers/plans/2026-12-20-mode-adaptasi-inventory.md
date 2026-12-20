# Mode Adaptasi Inventory — Rencana Implementasi

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Staf bisa mencatat barang masuk/keluar tanpa PO/SO, memantau mutasi per periode, serta melihat dan mengoreksi data
roll dari ERP dan C5. Semua angka tetap bersumber dari roll.

**Architecture:**
- **P0 (Task 0):** satu katalog jenis mutasi dan satu penulis mutasi. Penulis roll yang sudah ada dipanjangkan agar memakainya tanpa menulis ganda.
- **Atas fondasi itu:**
  - dokumen BMM/BKM (memakai `create_inbound_roll` / `reserve_specific_rolls`);
  - laporan mutasi yang memeriksa dirinya terhadap roll;
  - satu fungsi riwayat roll (ERP + C5);
  - satu fungsi inti penyesuaian qty yang juga dipakai opname per roll.
- **Gelombang kerja:** Task 0 sendirian. Lalu paralel di worktree terpisah: {1,2,3} · {4} · {5,6} · {9}. Lalu {7, 8}. Terakhir 10.

**Tech Stack:** FastAPI + Motor/MongoDB (backend), React 19 + jest (frontend), Android Java (`middleware/c72-app`), pytest
(`backend/tests_mem` mongomock; `backend/tests/test_bp_*` MongoDB asli).

**Spec:** `docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md`. Keputusan pemilik A-1..A-4 dan keputusan pelaksana B-1..B-7 (§6.8) mengalahkan teks lain di spec. Kontrak ada di §7.

## Global Constraints

- **Bahasa dan commit:**
  - UI, pesan galat, dan commit dalam Bahasa Indonesia.
  - Commit berawalan `[ADAPTASI]` dan diakhiri `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
  - Line ending LF.
- **Aturan repo bersama:**
  - Commit hanya berkas milik tugasmu: `git commit -m … -- <path…>`. Jangan `git add -A`, jangan `git stash`.
  - Jangan pernah commit `.env` atau kunci.
- **Berkas terlarang:**
  - Jangan sentuh `deploy/docker-compose.yml` dan `deploy/Dockerfile.*`.
  - Jangan sentuh logika gate (`gate_evaluator`, `rfid_ingest_service`, `middleware/u300-erp-integration-0.5.0/`).
  - Jangan sentuh `docs/reviews/**`, `docs/pelatihan/**`, `backend/scripts/latih_keuangan/**`, `backend/scripts/seed_demo_transaksi_kn.py`.
- **Jalur stok baku:** setiap perubahan stok mengikuti roll → `movement_service.record_movement` → `roll_service.rebuild_balance`.
  - Status roll hanya lewat `roll_state.transition`.
  - Dilarang `update` langsung `length_remaining`/`status`/`bin_id` tanpa mutasi.
- **Mode adaptasi:** dokumen BMM/BKM dan koreksi roll saat `inventory.mode_adaptasi` PT aktif **tidak memanggil `gl_service`**, dan mutasinya `adaptasi: True`.
- **Standar:**
  - Izin, bukan nama peran.
  - Nilai aturan bisnis = pengaturan (`docs/blueprint/02_STANDAR.md` §2–§3).
  - Pola layar `docs/blueprint/04_POLA_UI.md`.
  - Galat API objek ditampilkan lewat `utils/apiError.apiErrorText`.
- **Kontrak (kunci, persis):**
  - **Jenis mutasi:** `manual_receipt` (+), `manual_issue` (−), `roll_correction` (±/0). Pindah rak = `putaway`.
  - **`acquired.via`:** `manual_receipt`.
  - **Pengaturan:**
    - `inventory.mode_adaptasi` (bool, cakupan PT, bawaan `False`);
    - `inventory.tujuan_keluar_manual` (daftar `{kode,label,status_akhir,keterangan_wajib}`), bawaan:
      - `dijual_luar` "Dijual di luar sistem" → `delivered`
      - `sampel` "Sampel ke pelanggan" → `delivered`
      - `internal` "Pemakaian internal" → `consumed`
      - `rusak` "Rusak/dibuang" → `consumed`
      - `lainnya` "Lainnya" → `delivered`, keterangan wajib
    - aksi kontrol `barang_keluar_manual` bawaan "1".
  - **Izin:** `inventory.manual_in`, `inventory.manual_out`, `inventory.correct_roll`.
  - **Transisi baru:** `reserved → delivered`.
  - **Sumber cetak:** `manual_receipt:<id>`.
  - **API handheld:** `GET /api/handheld/rolls/{id}/info`, `POST /api/handheld/rolls/{id}/correct`, `POST /api/handheld/rolls/{id}/reprint-label`.
  - **Bentuk info:** spec §7.
- **Lingkungan uji:**
  - `docs/blueprint/03_LINGKUNGAN_UJI.md` §6 (uji hemat: terarah selama kerja, suite paket sekali di pohon akhir).
  - Kode di-`docker cp` ke kontainer uji, bukan bind-mount Windows. Salin kedua `.env`.
  - Jangan jalankan `verify_state_machine`, `verify_concurrency`, `dev_restore_demo.sh`, `seed_realistic` pada DB dev.
- **C5:**
  - gaya aplikasi HP ERP: app bar biru, kartu putih radius 14, tab bawah;
  - bahasa sehari-hari, tanpa EPC/kode teknis;
  - target sentuh ≥48 dp, aksi utama 56 dp;
  - versi `0.5.0-lab`.

## Review Focus

1. **Klik ganda / kirim ulang posting BMM atau BKM** (jaringan putus lalu dicoba lagi) tidak boleh menggandakan roll atau mengeluarkan dua kali.
   - Diuji di Task 1: `test_bp_ADP1_posting_ganda`.
   - Diuji di Task 2: `test_bp_ADP2_balapan_keluar::test_posting_ganda`.
2. **Roll di draft BKM keburu dicadangkan SO sebelum diposting.** Posting harus menolak dengan nama dokumen pencadangnya, dan tidak ada baris lain yang keluar setengah jalan.
   - Diuji di Task 2: `test_roll_dicadangkan_ditolak` dan `test_bp_ADP2_balapan_keluar::test_bkm_vs_so`.
3. **Qty keluar sebagian yang aneh** (≥ panjang roll, 0, negatif, teks "52,5"). ≥ panjang diperlakukan utuh; ≤0 ditolak 400; koma desimal diterima di layar.
   - Diuji di Task 2 dan Task 3.
4. **Dua staf mengoreksi roll yang sama hampir bersamaan** (C5 + ERP). Yang kedua menerima 409 beserta data terbaru, tanpa ada perubahan yang hilang.
   - Diuji di Task 6: `test_bp_ADP6_koreksi_balapan`.
5. **Periode tanpa mutasi, produk yang hanya punya mutasi reservasi, atau jenis mutasi lama tak dikenal.** Laporan tetap tampil dengan saldo awal = akhir, reservasi tidak dihitung, jenis asing diberi label dan diperingatkan.
   - Diuji di Task 4.

---

### Task 0: Fondasi — katalog jenis mutasi, penulis mutasi & kontrak mode adaptasi (P0)

> Ruling pra-eksekusi (pindahan dari Task 1): izin, pengaturan, aksi kontrol, `adaptasi_service` dan
> `GET /inventory/adaptasi/status` dipasang di sini karena Task 2/3/6 di worktree paralel memakainya.

**Files:**
- Create: `backend/services/movement_catalog.py`, `backend/services/movement_service.py`, `backend/services/adaptasi_service.py`, `frontend/src/features/wms/inventory/useMovementTypes.js`
- Modify (kontrak mode adaptasi):
  - `backend/permissions_config.py`: izin `inventory.manual_in`, `inventory.manual_out`, `inventory.correct_roll`. Diberikan ke peran yang hari ini memegang `inventory.update`, ditambah admin.
  - Berkas turunan izin yang dijaga skrip repo (`petaEndpointIzin.json`, fixture akses): jalankan generatornya.
  - `backend/config_catalog_core.py` / `config_catalog_ops.py`: `inventory.mode_adaptasi`, `inventory.tujuan_keluar_manual`, dengan nilai bawaan dari Global Constraints.
  - `backend/config_catalog_kontrol.py` / `backend/kontrol_aksi.py`: aksi `barang_keluar_manual`, bawaan "1".
- Modify:
  - `backend/routers/inventory.py` (endpoint katalog);
  - `backend/services/roll_service.py` (`create_inbound_roll`);
  - `backend/services/location_service.py` (`place_roll`);
  - `backend/services/roll_timeline_service.py` (label dari katalog);
  - `frontend/src/features/wms/inventory/inventoryConstants.jsx` (hapus peta label jenis mutasi);
  - `frontend/src/features/wms/inventory/LedgerTable.jsx` + filter jenis di `InventoryStockView.jsx` (label dari hook);
  - `ENTITY_REGISTRY.md` (daftar jenis mutasi → rujuk katalog).
- Test: `backend/tests_mem/test_ADP0_katalog_mutasi.py`, `frontend/src/features/wms/inventory/__tests__/useMovementTypes.test.jsx`

**Interfaces — Produces:**
- `movement_catalog.MOVEMENT_TYPES: Dict[str, Dict]`, berisi `{"label": str, "arah": "masuk"|"keluar"|"pindah"|"non_fisik", "fisik": bool}`, untuk **semua** jenis literal di `backend/`, ditambah tiga jenis baru.
- `movement_catalog.info(code: str) -> Dict`. Jenis tak dikenal → `{"label": f"Mutasi lain ({code})", "arah": None, "fisik": True, "dikenal": False}`. Jenis dikenal juga punya `"dikenal": True`.
- `movement_catalog.arah_dari(mov: Dict) -> str`. Mengembalikan arah katalog. Bila `None`: tanda qty (>0 `masuk`, <0 `keluar`, 0 `pindah`).
- `movement_catalog.status_fisik() -> Tuple[str, ...]`, yaitu status `roll_state` ber-`kind == "physical"` (B-6).
- `GET /api/inventory/movement-types` (izin `inventory.view`) → `{"types": [{"code","label","arah","fisik"}], "status_fisik": [...]}`.
- `movement_service.record_movement(**kw) -> Dict`. Parameter kata kunci saja:
  - wajib: `movement_type, quantity, unit, product_id, warehouse_id, owner_entity_id`;
  - opsional, bawaan kosong: `roll_id, lot, lot_id, batch, source_document, source_doc_type, source_doc_id, from_warehouse_id, to_warehouse_id, from_bin_id, to_bin_id, from_bin_code, to_bin_code, from_lot, to_lot, reason`;
  - opsional lain: `actor: Optional[Dict]=None`, `adaptasi: bool=False`, `tanggal=None`, `extra: Optional[Dict]=None`.

  Perilaku:
  - Menyisipkan ke `inventory_movements` dengan `id=new_id("mov")`, `qty_rolls=1 if roll_id else None`, `actor_id`/`actor_name` dari `actor`, dan `timestamp=now_iso()`.
  - Field tanggal buku memakai nama yang dipakai penulis mutasi PK-37 yang ada (grep `tanggal_buku(` di penulis mutasi). Bila belum ada, `book_date=book_date.tanggal_buku(tanggal)`.
  - Jenis yang tidak ada di katalog → `ValueError`.
- `roll_service.create_inbound_roll(..., movement_type: str = <nilai lama>, movement_meta: Optional[Dict] = None)`.
  - `movement_meta` menerima `source_document, source_doc_type, source_doc_id, actor, reason, adaptasi`.
  - Tetap **satu** mutasi per roll, ditulis lewat `record_movement`.
  - Tanpa parameter baru, hasilnya identik dengan sekarang.
- `location_service.place_roll(..., actor: Optional[Dict] = None, reason: str = "")`.
  - Mutasi `putaway` ditulis lewat `record_movement` dengan `from_bin_id/to_bin_id/from_bin_code/to_bin_code`, aktor, dan alasan.
  - `source_document` lama (`"putaway:{lama}->{baru}"`) tetap diisi.
- Frontend: `useMovementTypes() -> {types: Record<code,{label,arah,fisik}>, label(code) -> string, loading}`. Hasilnya di-cache per modul; galat → label = kode.
- `adaptasi_service.mode_aktif(entity_id: str) -> bool` (async).
- `adaptasi_service.wajib_aktif(entity_id: str) -> None` (async). Mode mati → HTTP 403 `{"code":"MODE_ADAPTASI_MATI","message":"Mode adaptasi tidak aktif untuk PT ini"}`.
- `GET /api/inventory/adaptasi/status` → `{"aktif": bool, "entity_id": str, "izin": {"manual_in": bool, "manual_out": bool, "correct_roll": bool}, "tujuan_keluar": [...]}` (PT konteks).

- [ ] **Step 1: Tulis uji yang gagal** (`test_ADP0_katalog_mutasi.py`):
  - `test_katalog_meliputi_semua_jenis_di_kode`: regex `movement_type"\s*:\s*"([a-z_]+)"` dan `movement_type\s*=\s*"([a-z_]+)"` atas `backend/**/*.py` (kecuali `tests*`). Setiap hasil `in MOVEMENT_TYPES`.
  - `test_jenis_baru_ada`: `manual_receipt` arah `masuk`; `manual_issue` `keluar`; `roll_correction` fisik `True`.
  - `test_reservasi_non_fisik`: `info("reservation")["arah"] == "non_fisik"` dan `fisik is False`; sama untuk `release_reservation`.
  - `test_jenis_tak_dikenal`: `info("zzz") == {"label": "Mutasi lain (zzz)", "arah": None, "fisik": True, "dikenal": False}`, dan `arah_dari({"movement_type":"zzz","quantity":-2}) == "keluar"`.
  - `test_status_fisik`: `"available" in status_fisik()`, `"in_transit_sales" not in`, `"delivered" not in`.
  - `test_record_movement_field_baku`: hasil memuat `actor_name == "Uji"`, `source_doc_id == "bmm_1"`, `adaptasi is False`, `qty_rolls == 1`, dan tersimpan di DB.
  - `test_record_movement_tolak_jenis_asing`: `pytest.raises(ValueError)`.
  - `test_create_inbound_roll_bawaan_tetap`: tanpa parameter baru → tepat 1 mutasi, `movement_type` sama dengan bawaan sebelum perubahan (catat nilainya dari kode sebelum diubah).
  - `test_create_inbound_roll_meta`: `movement_type="manual_receipt"`, `movement_meta={"source_doc_id":"bmm_1","adaptasi":True}` → tepat 1 mutasi `manual_receipt`, `adaptasi is True`.
  - `test_place_roll_asal_tujuan`: pindah rak A → B menghasilkan mutasi `putaway` dengan `from_bin_code=="A"`, `to_bin_code=="B"`, `source_document` lama tetap.
  - `test_endpoint_katalog`: `GET /api/inventory/movement-types` 200, ada kode `manual_receipt` dengan label tidak kosong.
  - `test_status_adaptasi`: bawaan `aktif False`. Sesudah `inventory.mode_adaptasi=True` untuk `ent_kanda` (API pengaturan) → `aktif True`, `tujuan_keluar` berisi 5 kode bawaan.
  - `test_izin_baru_terdaftar`: admin memiliki ketiga izin; peran `sales` tidak.
  - `test_wajib_aktif_403`: mode mati → `HTTPException` 403 `detail.code == "MODE_ADAPTASI_MATI"`.

  Jest `useMovementTypes.test.jsx`: `label("manual_receipt")` = label dari respons tiruan; galat → kode mentah.
- [ ] **Step 2: Jalankan → gagal.** `python -m pytest backend/tests_mem/test_ADP0_katalog_mutasi.py -n 0` → FAIL (modul tidak ada).
- [ ] **Step 3: Implementasi** sesuai Interfaces.
  - Label diambil dari peta di `inventoryConstants.jsx` dan `roll_timeline_service` (lalu peta itu dihapus).
  - Jenis tanpa label diberi label Indonesia yang jelas.
  - `LedgerTable`, filter jenis, dan riwayat roll memakai katalog.
- [ ] **Step 4: Jalankan → lulus**, lalu jalankan juga:
  - uji yang menyentuh berkas yang diubah: `grep -l "create_inbound_roll\|place_roll\|journey-timeline\|LedgerTable" backend/tests_mem frontend/src -r`;
  - uji izin/pengaturan yang ada: `grep -l "permissions_config\|config_catalog\|kontrol_aksi" backend/tests_mem -r`, pilih yang relevan.
- [ ] **Step 5: Commit** `[ADAPTASI] P0 katalog jenis mutasi, penulis mutasi baku, kontrak mode adaptasi` (path saja).

### Task 1: Pengaturan, izin & Barang Masuk Manual — backend (P1a)

**Files:**
- Create: `backend/services/manual_receipt_service.py`, `backend/routers/manual_receipt.py`
- Modify:
  - Registrasi router di `backend/server.py`.
  - Penomoran dokumen (jenis `manual_receipt`, awalan `BMM`, lewat `services/doc_numbering_service` seperti dokumen gudang lain).
  - `backend/services/rfid_print_plan.py` + resolver sumber `print-candidates`/preview (`manual_receipt:<id>`).
  - `backend/routers/inventory.py` (`PATCH …/opening-cost` menerima `acquired.via ∈ {initial, manual_receipt}`).
  - `inventory_drift_watch` + butir tutup buku `stok_cocok` (`closing_checklist.py`) untuk B-5.
  - `backend/indexes.py` (`ix_adp_bmm_*` untuk `manual_receipts`: `{entity_id,status,date}`, `{number}` unik).
  - `ENTITY_REGISTRY.md` (koleksi `manual_receipts`).
- Test: `backend/tests_mem/test_ADP1_barang_masuk_manual.py`, `backend/tests/test_bp_ADP1_posting_ganda.py`

**Interfaces:**
- Consumes: Task 0 (`create_inbound_roll(movement_type, movement_meta)`, `record_movement`, `adaptasi_service.wajib_aktif`, izin `inventory.manual_in`).
- Produces:
  - **BMM:**

    | Endpoint | Izin |
    |---|---|
    | `POST /api/inventory/manual-receipts` (buat draft) | `inventory.manual_in` |
    | `GET /api/inventory/manual-receipts?status&warehouse_id&dari&sampai&skip&limit` | `inventory.view` |
    | `GET /api/inventory/manual-receipts/{id}` | `inventory.view` |
    | `PUT /api/inventory/manual-receipts/{id}` (draft saja) | `inventory.manual_in` |
    | `POST /api/inventory/manual-receipts/{id}/post` | `inventory.manual_in` |
    | `POST /api/inventory/manual-receipts/{id}/cancel` (draft saja) | `inventory.manual_in` |

  - Dokumen BMM: `{id, number, entity_id, warehouse_id, date, supplier_name, supplier_id, supplier_dn_number, note, status ∈ {draft, posting, posted, cancelled}, lines:[{line_id, product_id, lot, grade, unit, unit_cost|null, bin_id|null, lengths:[float]}], roll_ids:[...], total_rolls, total_qty, created_by{id,name}, posted_by, posted_at, adaptasi:true, error|null}`.
  - Sumber cetak `manual_receipt:<id>`: urutan = `roll_ids`, `source_label` = `number`.

- [ ] **Step 1: Tulis uji yang gagal** (`test_ADP1_barang_masuk_manual.py`, PT `ent_kanda`; aktifkan mode lewat API pengaturan):
  - `test_mode_mati_ditolak`: post draft → 403 dengan `detail.code == "MODE_ADAPTASI_MATI"`.
  - `test_izin_manual_in_wajib`: akun tanpa izin → 403.
  - `test_posting_membuat_roll_per_panjang`:
    - Masukan: produk berbasis satuan meter, satu baris `lot="LOT 7"`, `unit="yard"`, `lengths=[55, 52.5]`.
    - Harapan roll: 2 roll `available`, `length_remaining == round(55*0.9144, 4)` dan nilai yang sesuai untuk 52,5, `dye_lot == "LOT 7"`, `acquired.via == "manual_receipt"`, `acquired.ref_id == id`.
    - Harapan mutasi: 2 mutasi `manual_receipt` dengan `adaptasi is True`, `actor_name` terisi, `source_doc_id == id`.
    - Harapan lain: saldo produk naik; jumlah `journal_entries` tidak berubah; `status == "posted"`; `number` berawalan `BMM-`.
  - `test_posting_kedua_409`: post lagi → 409, jumlah roll tetap 2.
  - `test_zona_beku_ditolak`: bin di zona yang dibekukan pendaftaran → 409/400 dengan pesan beku, tanpa roll.
  - `test_gedung_pendaftaran_tetap_boleh`: gudang punya sesi `mode=registration` berstatus approved, bin tidak beku → posting sukses (BMM ≠ "Tambah Stok").
  - `test_hpp_kosong_pakai_master` dan `test_hpp_master_kosong_cost_missing` (`cost_missing is True`). `PATCH /inventory/rolls/{id}/opening-cost` sukses untuk roll BMM.
  - `test_mode_dimatikan_setelah_draft`: draft dibuat → mode dimatikan → post → 403 `MODE_ADAPTASI_MATI`.
  - `test_preview_cetak_sumber_bmm`: `POST /api/rfid/print-jobs/preview {"source": "manual_receipt:<id>"}` → `rows[*].roll_id` sama dengan `roll_ids` (berurutan), `source_label == number`.
  - `test_drift_info_mode_adaptasi`: untuk PT bermode adaptasi, butir `stok_cocok` berstatus info dengan teks "Mode adaptasi — persediaan belum dibukukan".

  HTTP Mongo asli `test_bp_ADP1_posting_ganda.py::test_posting_paralel_sekali`: 5 permintaan `post` serentak → tepat satu 200, sisanya 409, roll tepat = jumlah panjang.
- [ ] **Step 2: Jalankan → gagal.**
- [ ] **Step 3: Implementasi.** Posting:
  1. CAS `find_one_and_update({id, status:"draft"}, {$set:{status:"posting"}})`. Gagal → 409 "Dokumen sedang/sudah diposting".
  2. Validasi:
     - `wajib_aktif`;
     - `warehouse_scope_service.assert_usable`;
     - `registration_freeze.assert_movable` per bin;
     - `book_date.periksa_periode_dokumen_409`;
     - konversi satuan seperti `POST /inventory/initial-stock`.
  3. `create_inbound_roll(acquired_via="manual_receipt", ref_id=id, lot=line.lot, dye_lot=line.lot, unit_cost=…, movement_type="manual_receipt", movement_meta={source_document:number, source_doc_type:"manual_receipt", source_doc_id:id, actor, adaptasi:True})` per panjang, berurutan.
  4. Gagal di tengah → hapus roll + mutasi yang sudah dibuat, `rebuild_balance`, status kembali `draft` dengan `error`.

  Teks B-1 dikembalikan di respons `GET` sebagai `petunjuk`.
- [ ] **Step 4: Jalankan → lulus.**
- [ ] **Step 5: Commit** `[ADAPTASI] P1a Barang Masuk Manual (backend)`.

### Task 2: Barang Keluar Manual — backend (P1b)

**Files:**
- Create: `backend/services/manual_issue_service.py`, `backend/routers/manual_issue.py`
- Modify:
  - `backend/services/roll_state.py`: `"reserved"` mendapat `"delivered"`, dengan komentar pemilik/pemicu "posting BKM (keluar tanpa SO)".
  - Pagar/uji transisi yang memaku tabel, dan tabel transisi FIX-10 di laporan FIX-10 (cari `ROLL_TRANSITIONS` di `docs/`).
  - Penomoran (jenis `manual_issue`, awalan `BKM`).
  - Penyaji PDF (`services/pdf_resolvers.py`/`pdf_service.py`): `doc_type="manual_issue"` memakai tata letak templat surat jalan (`delivery_note`) yang sama + packing list.
  - `backend/server.py`, `backend/indexes.py` (`ix_adp_bkm_*`), `ENTITY_REGISTRY.md` (`manual_issues`).
- Test: `backend/tests_mem/test_ADP2_barang_keluar_manual.py`, `backend/tests/test_bp_ADP2_balapan_keluar.py`

**Interfaces:**
- Consumes:
  - Task 1 (`adaptasi_service.wajib_aktif`, pengaturan `inventory.tujuan_keluar_manual`, izin `inventory.manual_out`, kontrol `barang_keluar_manual`);
  - Task 0 (`record_movement`);
  - `roll_service.reserve_specific_rolls(roll_lines=[{roll_id, take_qty}], ref)` dan `roll_service._release_rolls_by_ref_id`.
- Produces:
  - **BKM:**

    | Endpoint | Izin |
    |---|---|
    | `POST /api/inventory/manual-issues` (buat draft) | `inventory.manual_out` |
    | `GET /api/inventory/manual-issues` (daftar) | `inventory.view` |
    | `GET /api/inventory/manual-issues/{id}` (baris membawa `tersedia: bool`, `alasan_tidak_tersedia`) | `inventory.view` |
    | `PUT /api/inventory/manual-issues/{id}` | `inventory.manual_out` |
    | `POST /api/inventory/manual-issues/{id}/post` | `inventory.manual_out` |
    | `POST /api/inventory/manual-issues/{id}/cancel` | `inventory.manual_out` |
    | `GET /api/inventory/manual-issues/roll-lookup?code=` (nomor roll / isi QR / EPC) | `inventory.view` |

  - Respons `roll-lookup`: `{roll_id, roll_no, product_name, lot, qty, unit, status, tersedia, alasan}`.
  - Dokumen BKM: `{id, number, entity_id, warehouse_id, date, tujuan, recipient_name, customer_id, vehicle, driver, note, status ∈ {draft, posting, posted, cancelled}, lines:[{line_id, roll_id, qty|null}], issued:[{roll_id, roll_no, qty, unit, status_akhir, child_of|null}], parents_needing_label:[roll_id], created_by, posted_by, posted_at, adaptasi:true}`.
  - Surat jalan: `GET /api/pdf/render/manual_issue/{id}?format=html|pdf`.

- [ ] **Step 1: Tulis uji yang gagal** (`test_ADP2_barang_keluar_manual.py`):
  - `test_keluar_utuh_dijual_delivered`: tujuan `dijual_luar` → roll `delivered`; `status_history` memuat `reserved → delivered`; mutasi `manual_issue` `quantity == -length`, `adaptasi True`; saldo turun; jurnal tidak bertambah; nomor berawalan `BKM-`.
  - `test_keluar_internal_consumed`: tujuan `internal` → `consumed`.
  - `test_keluar_sebagian_potong`:
    - roll 50 → `qty=20` → anak 20 `delivered`, induk `length_remaining == 30` dan `available`;
    - ada mutasi `manual_issue` −20;
    - `parents_needing_label == [induk]`.
  - `test_qty_sama_atau_lebih_jadi_utuh`: `qty=50` dan `qty=60` → keluar utuh tanpa anak.
  - `test_qty_nol_negatif_400`.
  - `test_roll_dicadangkan_ditolak`: roll dicadangkan SO → post 409 dengan `detail` memuat nomor SO; roll baris lain di dokumen tetap `available`; status kembali `draft`.
  - `test_roll_bukan_available_ditolak`: roll `hold` → 409, pesan "lepas tahan dulu".
  - `test_lainnya_keterangan_wajib` → 400 tanpa keterangan.
  - `test_kontrol_dua_orang`: aksi `barang_keluar_manual` = "2" → pembuat draft memosting → ditolak (pesan dual control); pengguna lain → 200.
  - `test_tag_rfid_ikut_aturan_kirim`: tag roll yang keluar diperlakukan sama dengan pengiriman SO (cek fungsi yang dipanggil `ship_order_rolls`/`deliver_*` untuk tag, lalu samakan).
  - `test_roll_lookup_qr_dan_nomor`: `roll-lookup` dengan `roll_no` dan dengan EPC → roll sama; roll `delivered` → `tersedia False`.
  - `test_surat_jalan_html`: `GET /api/pdf/render/manual_issue/{id}?format=html` 200, memuat nomor BKM dan semua `roll_no`.
  - `test_mode_mati_ditolak` (403 `MODE_ADAPTASI_MATI`).

  HTTP Mongo asli `test_bp_ADP2_balapan_keluar.py`:
  - `test_bkm_vs_so`: posting BKM dan reservasi SO serentak atas roll yang sama, 10 putaran → tiap putaran tepat satu menang, roll tidak pernah `delivered` sambil tercadang SO.
  - `test_posting_ganda`: 5 post serentak → satu 200.
- [ ] **Step 2: Jalankan → gagal.**
- [ ] **Step 3: Implementasi.** Posting:
  1. CAS draft→posting.
  2. Pemeriksaan: `wajib_aktif`, kontrol 2 orang (`dual_control.tolak_bila_pelaku_sama` bila aksi "2"), periode buku.
  3. `reserve_specific_rolls(lines→take_qty (None→panjang), ref={"type":"manual_issue","id":id,"number":number})`.
  4. Per roll ter-reserve: `roll_state.transition(… → status_akhir tujuan)`, lalu `record_movement("manual_issue", -qty, …, adaptasi=True)`, lalu perlakuan tag.
  5. `rebuild_balance` per segmen.
  6. Galat apa pun → `_release_rolls_by_ref_id(id)` + status `draft` + `error`.
- [ ] **Step 4: Jalankan → lulus**, ditambah uji transisi roll yang ada (`grep -l ROLL_TRANSITIONS backend/tests* -r`).
- [ ] **Step 5: Commit** `[ADAPTASI] P1b Barang Keluar Manual + surat jalan (backend)`.

### Task 3: Layar Barang Masuk/Keluar Manual (P1c)

**Files:**
- Create: `frontend/src/features/wms/manual/` (`useAdaptasi.js`, `ManualReceiptList.jsx`, `ManualReceiptForm.jsx`, `ManualReceiptDetail.jsx`, `ManualIssueList.jsx`, `ManualIssueForm.jsx`, `ManualIssueDetail.jsx`, `parseLengths.js`, `__tests__/`)
- Modify: tab hub "Stok, Transfer & Opname" (`frontend/src/features/wms/OperationsView.jsx` / tempat tab Stok-Transfer-Opname didefinisikan); `frontend/src/config/navStructure.js` bila tab terdaftar di sana.
- Test: `frontend/src/features/wms/manual/__tests__/ManualReceipt.test.jsx`, `ManualIssue.test.jsx`, `parseLengths.test.js`

**Interfaces:**
- Consumes: endpoint Task 1 dan Task 2; `PrintRfidButton` (`features/rfid/PrintRfidDialog.jsx`) dengan `source="manual_receipt:<id>"`; `POST /api/rfid/rolls/{id}/reprint-label`.
- Produces: `parseLengths(text: string) -> {lengths: number[], error: string|null}`.
  - Menerima `"55, 52,5\n48"` → `[55, 52.5, 48]`.
  - Menerima `"3 x 55"` / `"3×55"` → `[55,55,55]`.
  - Menolak `0`/negatif/teks lain dengan pesan Indonesia.

- [ ] **Step 1: Tulis uji yang gagal:**
  - `parseLengths.test.js`: tiga contoh di atas, ditambah `"0"` → error.
  - `ManualReceipt.test.jsx`:
    - tab tidak tampil bila `adaptasi/status.aktif=false`;
    - tampil dengan petunjuk B-1 ("Untuk barang datang baru…Pendaftaran awal");
    - posting menampilkan konfirmasi total roll/qty;
    - sesudah posting tampil tombol `print-rfid` dengan label "Cetak N label RFID".
  - `ManualIssue.test.jsx`:
    - input pindai (autofocus) + Enter memanggil `roll-lookup` dan menambah baris;
    - pindai ganda tidak menambah baris (pesan "Roll sudah ada di daftar");
    - roll `tersedia=false` tidak ditambah dan menampilkan alasan;
    - qty sebagian `"20,5"` → 20.5;
    - galat 409 berbentuk objek tampil sebagai teks;
    - sesudah posting tampil "Cetak surat jalan" dan daftar "Label sisa perlu dicetak ulang" dengan tombol per roll + "Cetak ulang semua".
- [ ] **Step 2: Jalankan → gagal.** `CI=true yarn test --watchAll=false src/features/wms/manual` (di kontainer frontend uji).
- [ ] **Step 3: Implementasi** mengikuti `04_POLA_UI.md`: daftar → formulir → rincian dalam DetailModal. Tujuan dari `adaptasi/status.tujuan_keluar`. Tab hanya untuk izin masing-masing. Rincian BKM memuat catatan kecil "Gate keluar RFID belum mengenali dokumen ini — bila gate aktif, lapor ke admin" (spec §6.2).
- [ ] **Step 4: Jalankan → lulus**, ditambah jest berkas hub yang diubah.
- [ ] **Step 5: Commit** `[ADAPTASI] P1c layar Barang Masuk/Keluar Manual`.

### Task 4: Laporan Mutasi & Kartu Stok (P2)

**Files:**
- Create: `backend/services/movement_report_service.py`, `backend/routers/movement_report.py`, `frontend/src/features/wms/inventory/MovementReport.jsx`, `frontend/src/features/wms/inventory/StockCardPanel.jsx`
- Modify:
  - `backend/server.py`;
  - `backend/services/export_registry.py` (dataset mutasi yang ada: kolom `jenis` berlabel, `dari`, `ke`, `pelaku`, filter tanggal tetap);
  - `backend/indexes.py` (`ix_adp_mov_*` hanya untuk yang belum ada: `{owner_entity_id:1, timestamp:1}`, `{product_id:1, warehouse_id:1, timestamp:1}`);
  - `InventoryStockView.jsx` (toggle "Mutasi" → `MovementReport`; panel riwayat produk → `StockCardPanel`);
  - hapus `LedgerTable.jsx` dan panel riwayat lama bila sudah tidak dipakai, beserta ujinya (tanpa layar ganda).
- Test: `backend/tests_mem/test_ADP4_laporan_mutasi.py`, `frontend/src/features/wms/inventory/__tests__/MovementReport.test.jsx`

**Interfaces:**
- Consumes: Task 0 (`movement_catalog.info/arah_dari/status_fisik`, field baku `record_movement`); `movement_label_service.attach_source_labels`.
- Produces:
  - `GET /api/inventory/movement-report/summary?dari&sampai&warehouse_id&product_id&lot&arah&jenis&cari&per=produk|gudang|lot&format=json|xlsx` →
    `{periode:{dari,sampai}, rows:[{product_id, sku, product_name, warehouse_id?, warehouse_name?, lot?, unit, saldo_awal, masuk, keluar, pindah, saldo_akhir, roll_awal, roll_akhir, dalam_perjalanan, selisih_buku}], peringatan:[{kode, teks, product_id?}]}`.
  - `GET /api/inventory/movement-report/rows?…&skip&limit(≤200)` → `{total, rows:[{timestamp, tanggal, movement_type, label, arah, dokumen, dokumen_link, roll_id, roll_no, lot, quantity, unit, dari, ke, pelaku}]}`.
  - `GET /api/inventory/stock-card?product_id&dari&sampai&warehouse_id&lot` → `{saldo_awal, rows:[…+saldo_berjalan], saldo_akhir, selisih_buku}`.
  - Izin `inventory.view`. Cakupan PT dari konteks entitas (`entity_ctx`).
  - **Aturan:**
    - Saldo awal = Σ mutasi fisik sebelum `dari`. Saldo akhir = saldo awal + Σ periode. Mutasi `non_fisik` dikecualikan.
    - `selisih_buku` = Σ seluruh mutasi fisik segmen − Σ `length_remaining` roll segmen berstatus `status_fisik()`. Bila |selisih| > 0,01 → peringatan `SELISIH_BUKU`.
    - `dalam_perjalanan` = Σ roll segmen berstatus transit (info).
    - `pelaku` = `actor_name` | `by` | `created_by_name` | `created_by`.
    - `dari`/`ke` dari field terstruktur; jatuh ke parse `"putaway:A->B"`.
    - Jenis tak dikenal → peringatan `JENIS_TAK_DIKENAL`.
    - Tanggal = tanggal buku WIB, inklusif.

- [ ] **Step 1: Tulis uji yang gagal.** Data dibangun dengan `create_inbound_roll` + `record_movement` + jalur kirim yang ada.
  - `test_saldo_awal_masuk_keluar_akhir`: masuk 100 (1 Des), keluar 30 (10 Des), periode 5–31 Des → `saldo_awal 100, masuk 0, keluar 30, saldo_akhir 70`.
  - `test_reservasi_tidak_masuk_saldo`.
  - `test_transit_bukan_selisih`: roll dikirim (status `in_transit_sales`) → `selisih_buku == 0`, `dalam_perjalanan == panjang`.
  - `test_selisih_buku_terdeteksi`: ubah `length_remaining` langsung di DB uji → peringatan `SELISIH_BUKU` dengan nilai selisih.
  - `test_periode_kosong`: `saldo_awal == saldo_akhir`, `rows == []`.
  - `test_jenis_tak_dikenal`: mutasi `movement_type="zzz"` qty −5 → dihitung keluar dan ada peringatan `JENIS_TAK_DIKENAL`.
  - `test_kartu_stok_saldo_berjalan`: urutan baris naik waktu dan `saldo_berjalan` kumulatif benar.
  - `test_cakupan_pt`: sesi `ent_kanda` tidak melihat mutasi `ent_ksc`.
  - `test_rows_pelaku_dan_asal_tujuan`: mutasi `putaway` lama (hanya `source_document`) → `dari "A"`, `ke "B"`; mutasi baru → `pelaku` dari `actor_name`.
  - `test_xlsx`: `format=xlsx` → 200, tipe `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`.

  Jest `MovementReport.test.jsx`:
  - filter periode dikirim sebagai `dari`/`sampai`;
  - ringkasan dan rincian tampil;
  - peringatan selisih tampil sebagai pita;
  - "Muat berikutnya" memakai `skip`.
- [ ] **Step 2: Jalankan → gagal.**
- [ ] **Step 3: Implementasi** dengan agregasi Mongo per segmen (`$group`), bukan loop Python atas semua mutasi. Rincian berhalaman di server.
- [ ] **Step 4: Jalankan → lulus**, ditambah jest `InventoryStockView` yang ada.
- [ ] **Step 5: Commit** `[ADAPTASI] P2 Laporan Mutasi & Kartu Stok`.

### Task 5: Info roll satu sumber — ERP + endpoint handheld (P3)

**Files:**
- Modify:
  - `backend/services/roll_timeline_service.py`;
  - `backend/routers/inventory.py` (`journey-timeline` mengembalikan bentuk baru);
  - `backend/routers/handheld.py` + `backend/services/handheld_core.py` (rute info, cakupan);
  - komponen popup perjalanan roll di frontend (`grep -rn "journey-timeline" frontend/src`).
- Test: `backend/tests_mem/test_ADP5_info_roll.py`, jest popup (`__tests__/RollJourney*.test.jsx` atau berkas uji popup yang ada)

**Interfaces:**
- Consumes: Task 0 (label katalog); `movement_label_service`; `doc_refs_service.number_of`.
- Produces:
  - `roll_timeline_service.roll_info(roll_id: str, *, entity_ids: List[str], warehouse_ids: Optional[List[str]] = None) -> Dict` (async). Bentuknya spec §7: `roll` (+`label_outdated`, `epc_tail`, `status_label`), `documents`, `events`. Tidak ditemukan / di luar cakupan → `None`.
  - `documents[]` unik per `(type,id)`, `type` ∈ {`po`, `grn`, `manual_receipt`, `registration`, `cycle_count`, `so`, `delivery_note`, `manual_issue`, `transfer`, `putaway_order`, `interco`, `return`, `subcon`, `roll_correction`, `print_job`, `parent_roll`, `child_roll`}.
  - `GET /api/inventory/rolls/{id}/journey-timeline` → `roll_info(...)` dengan cakupan PT **dan** gudang pengguna.
  - `GET /api/handheld/rolls/{roll_id}/info` → `roll_info(...)` + `can_correct` (izin `inventory.correct_roll`) + `can_reprint` (izin `wms.print`).
    - Cakupan = gudang perangkat ∩ lokasi kerja; di luar cakupan → 404.
    - **Tidak** menulis `roll_scans`/`rfid_reads`.

- [ ] **Step 1: Tulis uji yang gagal** (`test_ADP5_info_roll.py`):
  - `test_dokumen_semua_so`: roll dicadangkan SO-A → dilepas → dicadangkan SO-B → `documents` memuat kedua nomor SO.
  - `test_potong_induk_anak`: anak punya dokumen `parent_roll` (nomor induk); induk punya `child_roll`.
  - `test_transfer_dan_cetak`: roll ikut TRF dan job cetak → `transfer` (nomor TRF) dan `print_job` (nomor PJ) ada.
  - `test_event_status_history_dan_label`: setiap entri `status_history` muncul sebagai event; label mutasi berasal dari katalog (tidak ada "Mutasi: <kode>" untuk jenis dikenal).
  - `test_handheld_info_tanpa_log_scan`: jumlah `roll_scans` dan `rfid_reads` tidak berubah.
  - `test_handheld_info_luar_cakupan_404`.
  - `test_erp_cakupan_gudang`: pengguna tanpa lokasi kerja gudang roll → 404.
- [ ] **Step 2: Jalankan → gagal.**
- [ ] **Step 3: Implementasi.** Kueri per koleksi berkelompok (tanpa N+1). Popup ERP memakai tab Riwayat / Dokumen dan tempat tombol "Ubah data" & "Cetak ulang label" (diisi Task 6).
- [ ] **Step 4: Jalankan → lulus**, ditambah uji timeline/handheld yang ada (`grep -l "journey-timeline\|handheld/lookup" backend/tests_mem -r`).
- [ ] **Step 5: Commit** `[ADAPTASI] P3 info roll satu sumber (ERP + handheld)`.

### Task 6: Ubah data roll + cetak ulang label (P4)

**Files:**
- Create: `backend/services/roll_adjust_service.py`, `backend/services/roll_correction_service.py`, `frontend/src/features/wms/inventory/RollCorrectionDialog.jsx`
- Modify:
  - `backend/services/stock_count_roll_service.py` (roll-finalize memanggil fungsi inti);
  - `backend/routers/inventory.py` (`POST …/correct`);
  - `backend/routers/handheld.py` (correct + reprint-label);
  - popup roll (Task 5) untuk tombol.
- Test: `backend/tests_mem/test_ADP6_koreksi_roll.py`, `backend/tests/test_bp_ADP6_koreksi_balapan.py`, `frontend/.../__tests__/RollCorrectionDialog.test.jsx`

**Interfaces:**
- Consumes:
  - Task 0 (`record_movement`, `place_roll(actor, reason)`);
  - Task 1 (`adaptasi_service.mode_aktif`, izin `inventory.correct_roll`);
  - Task 5 (popup);
  - `lot_service.resolve_or_create`, fungsi grade-override di `grade_service`, reprint di `rfid_print_service` (endpoint `POST /rfid/rolls/{id}/reprint-label`).
- Produces:
  - `roll_adjust_service.adjust_roll_qty(roll: Dict, new_length: float, *, reason: str, actor: Dict, movement_type: str, source: Dict, post_gl: bool, expected_length: float) -> Dict` (async).
    - Melakukan CAS `length_remaining == expected_length` (gagal → `RollChanged`).
    - Mutasi selisih bertanda. Qty ≤ 0 → `consumed` + pensiun tag.
    - `rebuild_balance`. Bila `post_gl` → jurnal akun yang sama dengan opname sekarang.
    - Mengembalikan `{roll, movement, journal_id|None}`.
    - Opname per roll **wajib** memanggil fungsi ini dengan perilaku identik.
  - `roll_correction_service.correct_roll(roll_id: str, *, changes: Dict, reason: str, expected: Dict, actor: Dict, source: str) -> Dict` (async) → `{roll, applied: [field], label_outdated: bool, movement_ids: [...]}`.
    - `changes` ⊆ {`qty`, `unit`, `lot`, `grade`, `bin_id`, `note`}. Kunci lain (mis. `product_id`) → 400.
    - `reason` ≥ 5 karakter.
    - Status yang boleh: `available`, `quarantine`, `hold`, `blocked`, `damaged`, **dan** tanpa `reserved_ref`. Selain itu 409 "Lepas dulu dari <dokumen>".
    - Zona beku / periode tertutup → ditolak.
    - `post_gl = not await mode_aktif(owner)`.
  - Endpoint:
    - `POST /api/inventory/rolls/{id}/correct` body `{changes, reason, expected:{length_remaining, lot, grade, bin_id}}`. 409 → `{code:"ROLL_CHANGED", roll:<terbaru>}`.
    - `POST /api/handheld/rolls/{id}/correct`: sama, dengan header `Idempotency-Key` memakai mekanisme idempotensi `handheld_sync` yang ada.
    - `POST /api/handheld/rolls/{id}/reprint-label` (izin `wms.print`) → `{job_id, job_number, printer_state}`, alasan `data_changed`.

- [ ] **Step 1: Tulis uji yang gagal** (`test_ADP6_koreksi_roll.py`):
  - `test_qty_mode_adaptasi_tanpa_jurnal`: 55 → 50, mutasi `roll_correction` −5 `adaptasi True`, saldo turun 5, jurnal tidak bertambah, `label_outdated True`.
  - `test_qty_mode_mati_berjurnal_sama_opname`: 55 → 50 tanpa mode adaptasi → satu jurnal Dr 5-9500 / Cr 1-1300, nilai = 5 × HPP roll.
  - `test_qty_nol_consumed_tag_pensiun`.
  - `test_expected_basi_409` dengan `detail.roll.length_remaining` terbaru.
  - `test_roll_dicadangkan_ditolak` (pesan memuat nomor dokumen).
  - `test_lot_pindah`: `lot "LOT 7"` → `"LOT 8"`.
    - `dye_lot == "LOT 8"`, `lot_id` berubah.
    - Total kedua lot dihitung ulang.
    - Mutasi qty 0 `from_lot "LOT 7"`, `to_lot "LOT 8"`.
    - `label_outdated True`.
  - `test_grade_lewat_grade_service`: ada baris riwayat grade.
  - `test_bin_putaway_asal_tujuan`.
  - `test_produk_tidak_bisa_diubah` (400).
  - `test_alasan_wajib` (400).
  - `test_handheld_correct_idempoten`: `Idempotency-Key` sama dua kali → satu mutasi, respons sama.
  - `test_handheld_reprint_buat_job`: job tercipta dengan EPC sama.
  - **Regresi:** berkas uji opname per roll yang ada tetap lulus **tanpa diubah**.

  HTTP Mongo asli `test_bp_ADP6_koreksi_balapan.py::test_dua_koreksi_serentak`: dua koreksi serentak dengan `expected` sama → satu 200, satu 409; mutasi tepat satu.

  Jest `RollCorrectionDialog.test.jsx`: tampil sebelum → sesudah; tombol simpan mati tanpa perubahan atau alasan <5; 409 menampilkan data terbaru; sukses → tombol "Cetak ulang label".
- [ ] **Step 2: Jalankan → gagal.**
- [ ] **Step 3: Implementasi** (refaktor ekstraksi dulu, uji opname hijau, baru fitur koreksi).
- [ ] **Step 4: Jalankan → lulus.**
- [ ] **Step 5: Commit** `[ADAPTASI] P4 ubah data roll (ERP + handheld) + cetak ulang label`.

### Task 7: Layar C5 — Info roll, Ubah data, Cetak ulang (C5)

**Files** (di `middleware/c72-app/app/src/main/java/id/kainnusantara/handheld/`):
- Create: `RollInfoActivity.java`, `RollEditActivity.java`, `core/RollInfo.java` (model + pengurai JSON), `core/RollEditForm.java` (validasi)
- Modify:
  - `core/ApiClient.java` (`rollInfo(String rollId)`, `rollCorrect(String rollId, JSONObject body, String idemKey)`, `rollReprint(String rollId)`);
  - `HomeActivity.java` (ubin "Info roll");
  - `LocateActivity.java` dan `ScanActivity.java` (aksi "Info");
  - `AndroidManifest.xml`;
  - `app/build.gradle` (`versionName "0.5.0-lab"`, `versionCode` +1).
- Test: `app/src/test/java/id/kainnusantara/handheld/core/RollInfoTest.java`, `RollEditFormTest.java`

**Interfaces:**
- Consumes: kontrak handheld spec §7 (Task 5, Task 6); `/api/handheld/lookup` (EPC → roll) yang ada.
- Produces: APK `0.5.0-lab`.

- [ ] **Step 1: Tulis uji yang gagal:**
  - `RollInfoTest`: JSON contoh §7 → `rollNo`, `qtyText "52,5 yd"`, jumlah dokumen dan event benar; `label_outdated true` → `needsReprint()`.
  - `RollEditFormTest`:
    - `parseQty("52,5") == 52.5`;
    - `parseQty("0")` → error "Qty harus lebih dari 0";
    - alasan <5 → error;
    - tanpa perubahan → `canSave() == false`;
    - `toBody()` hanya memuat field yang berubah + `expected`.
- [ ] **Step 2: Jalankan → gagal.** `gradlew.bat testDebugUnitTest` di `middleware/c72-app` (SDK `C:\Users\abc\android-build\sdk`).
- [ ] **Step 3: Implementasi** dengan `Ui.java` (appBar, subHead, tabBar).
  - Info roll: kartu data dengan qty besar; tab Riwayat / Dokumen; tombol Ubah data (bila `can_correct`) dan Cetak ulang label (bila `can_reprint`).
  - Ubin "Info roll": pegang pelatuk, baca tag terkuat, lalu `lookup` → `info`.
  - Ubah data hanya online. Konfirmasi sebelum → sesudah. 409 → muat ulang data terbaru dan beri pesan. Sukses → tawarkan cetak ulang.
  - Teks tanpa EPC/kode teknis.
- [ ] **Step 4: Jalankan → lulus**, lalu `gradlew.bat assembleDebug`. APK ada di `app/build/outputs/apk/debug/`.
- [ ] **Step 5: Commit** `[ADAPTASI] C5 0.5.0-lab: Info roll, Ubah data, Cetak ulang label`.

### Task 8: UX daftar Cetak & Verifikasi (P5)

**Files:**
- Modify: `frontend/src/features/rfid/RfidPrintVerifyPanel.jsx`; backend `GET /rfid/untagged-rolls` dan `GET /rfid/print-candidates` (+ `source_key`, `source_label` per roll, memakai resolver sumber yang sama dengan `print-jobs`/preview di `rfid_print_plan`).
- Test: `frontend/src/features/rfid/__tests__/RfidPrintVerifyPanel*.test.jsx` (berkas ada / baru), `backend/tests_mem/test_ADP8_sumber_kandidat_cetak.py`

**Interfaces:**
- Consumes: Task 1 (sumber `manual_receipt:<id>` terdaftar).
- Produces: baris kandidat membawa `source_key` (mis. `po:<id>`, `manual_receipt:<id>`, `registration:<id>`, `""`) dan `source_label` (nomor dokumen; kosong → "Tanpa dokumen").

- [ ] **Step 1: Tulis uji yang gagal:**
  - Backend: roll dari PO dan roll dari BMM masing-masing membawa `source_label` = nomor PO / nomor BMM.
  - Jest:
    - kotak cari menyaring per nomor roll / produk / lot;
    - kelompok per `source_label` dengan tombol "Pilih semua di dokumen ini" yang hanya memilih baris tersaring di kelompok itu;
    - "Pilih semua" bekerja pada hasil saring;
    - ringkasan "N roll · X yd" benar;
    - urutan stabil per nomor roll dalam kelompok.
- [ ] **Step 2: Jalankan → gagal.**
- [ ] **Step 3: Implementasi** (saring di sisi klien atas daftar yang sudah dimuat, plus tanda batas daftar yang ada).
- [ ] **Step 4: Jalankan → lulus.**
- [ ] **Step 5: Commit** `[ADAPTASI] P5 daftar Cetak & Verifikasi: cari, saring, per dokumen`.

### Task 9: Pembersihan data latihan — mode cek (P6)

**Files:**
- Create: `backend/scripts/bersihkan_stok_latihan.py`
- Test: `backend/tests_mem/test_ADP9_bersihkan_latihan.py`

**Interfaces — Produces:**
- CLI `python backend/scripts/bersihkan_stok_latihan.py --cek --keluaran DIR`. Ini bawaannya; menulis `laporan.json` + `laporan.md`:
  - per gudang / PT / produk: jumlah roll `acquired.via == "initial"`, total qty, mutasi, tag, lot yang akan kosong;
  - bagian **dirujuk dokumen**: roll yang muncul di SO/PO/GRN/TRF/PA/antar-PT/makloon/retur/BS/job cetak/registrasi, dengan rujukan;
  - bagian **dijaga**: semua roll non-`initial`, termasuk 48 `initial_registration`;
  - ringkasan jurnal latihan per PT dan `source_type` (informasi untuk §9 spec).
- `--terapkan --daftar FILE.json --backup-ok`:
  - hanya menghapus roll tidak-dirujuk yang tercantum, beserta mutasi `initial_stock`-nya, tag tanpa roll, dan lot yang kosong;
  - lalu `rebuild_balance` per segmen dan satu entri audit;
  - idempoten.
- Produk master tidak disentuh.

- [ ] **Step 1: Tulis uji yang gagal:**
  - `test_cek_tidak_mengubah`: jumlah dokumen semua koleksi tetap.
  - `test_roll_dirujuk_dikecualikan`: roll dicadangkan SO dan roll di job cetak masuk bagian dirujuk, tidak ada di daftar hapus.
  - `test_registrasi_dijaga`.
  - `test_terapkan_hanya_daftar`: roll di luar daftar tetap; saldo dihitung ulang sama dengan Σ roll tersisa.
  - `test_terapkan_dua_kali_aman`.
  - `test_terapkan_tanpa_backup_ok_ditolak`.
- [ ] **Step 2: Jalankan → gagal.**
- [ ] **Step 3: Implementasi** (baca berkelompok; tulis hanya di `--terapkan`).
- [ ] **Step 4: Jalankan → lulus.** Lalu `--cek` pada **salinan produksi** dari backup VPS terbaru: pulihkan ke DB lokal `kn_salin_prod_adp`, jalankan, hapus DB salinan sesudahnya. Laporan disimpan di `.superpowers/sdd/<plan>/p6-laporan/` (tidak di-commit).
- [ ] **Step 5: Commit** `[ADAPTASI] P6 skrip pembersihan stok latihan (mode cek)`. **STOP & ASK:** daftar final ke pemilik. `--terapkan` produksi hanya atas perintahnya.

### Task 10: Integrasi, uji pakai, gate & tinjauan akhir

**Files:**
- Create: `docs/operasional/MODE_ADAPTASI.md`. Isinya runbook:
  - urutan P6 → aktifkan mode per PT;
  - BMM untuk barang baru, stok rak lewat Pendaftaran awal;
  - koreksi & cetak ulang;
  - catatan gate keluar;
  - catatan go-live keuangan §9.
- Modify: `CODEBASE_MAP.md` (generator `scripts/gen_codebase_map.py`), berkas turunan izin/pengaturan sesuai generator repo.

- [ ] **Step 1:** Gabungkan cabang paket ke satu pohon integrasi. Selesaikan konflik, lalu buat ulang `CODEBASE_MAP.md` dan berkas turunan.
- [ ] **Step 2:** Jalankan suite terarah semua paket sekali pada pohon akhir:
  - tests_mem `test_ADP*`, ditambah uji yang menyentuh berkas yang diubah;
  - HTTP `test_bp_ADP*`;
  - jest berkas yang diubah;
  - uji host C5.

  Semua lulus.
- [ ] **Step 3:** `bash scripts/gate.sh --quick`, lalu `scripts/blueprint/bandingkan_pelanggaran_gate.py` terhadap baseline. Hasilnya: tidak ada pelanggaran baru. `memory/GATE_RECEIPT.md` dipulihkan, tidak di-commit.
- [ ] **Step 4:** Uji pakai di dev dengan peramban sebagai staf gudang. Jalur:
  1. aktifkan mode → BMM 3 roll → cetak;
  2. BKM sebagian → surat jalan → cetak ulang sisa;
  3. Laporan Mutasi periode ini → kartu stok;
  4. info roll → ubah qty → cetak ulang.

  Perbaiki temuan. Tangkapan layar masuk laporan.
- [ ] **Step 5:** Tinjauan akhir seluruh cabang (model paling mampu). Satu gelombang perbaikan, lalu commit runbook + map.
- [ ] **Step 6:** Laporkan ke pemilik. **Deploy ke produksi hanya atas perintah pemilik**, dengan gladi di salinan produksi.
