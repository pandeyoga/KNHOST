# Task 10 — Integrasi: laporan (Langkah 1–3 + tumpukan pratinjau)

Worktree `C:/Users/abc/Documents/Codex/KNHOST/.claude/worktrees/adaptasi-integrasi`, cabang `adaptasi-integrasi`, dari
`main` b3546cfb. Tanggal 21 Des 2026 (WIB).

## 1. Penggabungan (urutan, `git merge --no-ff`)

| # | Commit gabung | Cabang @ | Konflik |
|---|---|---|---|
| 1 | 20414c62 | `adaptasi-p1` @ 36b50b2b (T0+T1+T2) | tidak ada |
| 2 | d53862ac | `adaptasi-p2` @ 36bbc8c9 (T4) | `ENTITY_REGISTRY.md`, `backend/indexes.py`, `petaEndpointIzin.json` |
| 3 | 453385bf | `adaptasi-p34` @ e51d2139 (T5+T6) | `backend/services/adaptasi_service.py` |
| 4 | 506c8e29 | `adaptasi-c5` @ 2534d5fb (T7) | tidak ada (e51d2139 tetap ada — diperiksa `merge-base --is-ancestor`) |
| 5 | 15ee6670 | `adaptasi-p5` @ 2fb2c6fc (T8) | tidak ada (tidak ada berkas yang sama dengan cabang lain sesudah a4e8baeb) |
| 6 | 2d1e06a0 | `adaptasi-p6` @ 72719294 (T9) | tidak ada |
| 7 | 3a969693 | `adaptasi-p1ui` @ 07c4514a (T3) | tidak ada |

### Penyelesaian konflik (semua menjaga maksud kedua sisi)
- **`backend/indexes.py`** — P1 dan P2 sama-sama membuat `ADP_INDEXES` (P1: indeks `manual_receipts`/`manual_issues`;
  P2: `ix_adp_mov_book` di `inventory_movements`) dan masing-masing mendaftarkannya di `ensure_performance_indexes`
  (`summary["adaptasi"]` vs `summary["adp"]`). Hasil: **satu** daftar `ADP_INDEXES` berisi kelima indeks, satu baris
  `summary["adaptasi"]`. Tidak ada kode lain yang membaca `summary["adp"]`.
  - Konsekuensi: `test_ADP4_laporan_mutasi.py::test_indeks_laporan_tersedia` membandingkan SELURUH `ADP_INDEXES` dengan
    `[ix_adp_mov_book]`. Asersinya dipersempit ke entri `collection == "inventory_movements"` (maksud uji tetap: indeks
    tanggal buku ada & tanpa kembaran). Diubah di commit gabung p2.
- **`ENTITY_REGISTRY.md`** — baris "Inventory Movement" diambil versi P2 (router `movement_report.py`, tab Mutasi =
  `MovementReport`, Kartu Stok = `StockCardPanel`); baris Barang Masuk Manual & Barang Keluar Manual dari P1 dipertahankan.
- **`backend/services/adaptasi_service.py`** — P1 menambah `INFO_BELUM_DIBUKUKAN`, P34 menambah `GALAT_MODE_TAK_TERBACA`
  di tempat yang sama: keduanya dipertahankan. Tidak ada fungsi kembar (`mode_aktif`, `mode_aktif_ketat`, `wajib_aktif`,
  `tujuan_keluar`).
- **`petaEndpointIzin.json`** (berkas turunan) — diambil sisi P1 saat bentrok, lalu dibangkitkan ulang (lihat §2).
- Digabung otomatis tetapi diperiksa: `scripts/verify_contract.py` (`roll_corrections` P34), `movement_label_service.py`
  (P2 `source_doc_ref` + P34 `doc_ref_of` — dua fungsi berbeda tujuan, keduanya memakai `_PREFIX_MAP`), `server.py`
  (router `movement_report`, `manual_receipt`, `manual_issue`), `routers/inventory.py` (P1 + P34 + p1ui `adaptasi_status`).

### Perbaikan di cabang integrasi (commit sendiri)
- **e2352a7e** — `config_catalog_kontrol._TITIK["barang_keluar_manual"]` menunjuk
  `services/manual_issue_service.py:_kerja` (dulu `:post`). Sesudah posting BKL dipindah ke mesin bersama
  `doc_posting_claim.jalankan` (T2 ronde perbaikan), badan `post` tidak lagi menyebut aksi `"barang_keluar_manual"`,
  sehingga pemeriksa kesehatan pengaturan menandai `kontrol.barang_keluar_manual.min_orang` **STALE**. Merah di pohon
  integrasi (juga di `adaptasi-p1` sendiri), hijau di main: `test_KFT2_U11`, `test_KFT3_U16`, `test_KFT8_U14`. `_kerja`
  adalah fungsi yang memanggil `dual_control.tolak_bila_pelaku_sama("barang_keluar_manual", …)`. Sesudah perbaikan ketiganya
  lulus.
- **f5d38c9d** — `frontend/src/features/wms/manual/RollStockPicker.jsx`: `PaginationBar` diberi `exportConfig` (CSV
  kolom-layar `CSV_KOLOM`, `fetchAll: paged.fetchAll`, berkas `roll-tersedia`) di samping `exportSpec` (Excel) yang sudah
  ada — satu menu Unduh, dua format. Satu-satunya pelanggaran gate baru (`guard:list_export`, INV-UI-07) berasal dari
  layar p1ui ini. `python scripts/guardrails/verify_list_export.py` → `38 cek lolos, 0 pelanggaran`; jest
  `src/features/wms/manual` → 3 suite, **24/24**.

**HEAD integrasi akhir: `f5d38c9d`** (main b3546cfb + 7 gabung + 4 commit integrasi: a252d9bf, e2352a7e, ef2b838d,
f5d38c9d). Belum di-merge ke main, belum di-push.

## 2. Berkas turunan (dibangkitkan ulang di pohon akhir)
- `CODEBASE_MAP.md` — `PYTHONUTF8=1 python scripts/gen_codebase_map.py`, CRLF→LF (a252d9bf, lalu ef2b838d sesudah p1ui).
- `frontend/src/features/__tests__/data/petaEndpointIzin.json` — `python scripts/audit_sales_roles_ux.py --ekspor-peta …`
  di kontainer: +3 GET laporan mutasi P2 (hilang karena bentrok diambil sisi P1) (a252d9bf). Sesudah p1ui: tanpa perubahan.
- Dibangkitkan, **tanpa perubahan**: `frontend/src/config/__tests__/fixtures/access_{nav,builtin}_fixture.json`
  (`python backend/tests/fe03_access_fixture.py`), `frontend/src/features/settings/config/configKeyIndex.json`
  (`python scripts/gen_config_key_index.py`), `docs/dokumen/INVENTARIS_JENIS_DOKUMEN.md`
  (`doc_print_inventory.render_markdown()`).

## 3. Uji (pohon akhir; kode di-`docker cp` ke `kn-retur-uji:/srv/integrasi`, `.env` dari `/app/backend/.env`)

| Suite | Perintah | Hasil |
|---|---|---|
| tests_mem ADP* | `python -m pytest backend/tests_mem/test_ADP*.py -n 0 -q` | **187 passed** |
| tests_mem **penuh** (pohon sebelum p1ui & perbaikan KFT) | `python -m pytest backend/tests_mem -n 0 -q -rfE` | **6341 passed, 32 failed**, 3 skipped, 3 xfailed (47 mnt) |
| ulang terdampak sesudah p1ui + e2352a7e | ADP* + KFT* + 15 berkas kontrol dua orang/kas + G3A_T6, G2C2_T5, G3D | **1197 passed, 1 failed** (`test_KB3_1_U13` — juga gagal di main) |
| HTTP Mongo asli | uvicorn :8095 di `kn-retur-uji` atas `kn_uji_integrasi_t` (salinan `test_database`), `test_bp_ADP1/2/6` | **7 passed** |
| HTTP Mongo asli, pemanggil `reserve_specific_rolls` | `test_fix10_roll_state`, `test_fix3b_outbound_integrity`, `test_fix9_makloon_lock`, `test_aud_wms_01` | **74 passed, 3 skipped, 1 failed** (`test_fix9…migrasi` — allowlist nama DB, diketahui) |
| jest target (`kn-bs-fe`, `--maxWorkers=2`) | `src/features/wms/`, `src/features/rfid/`, `src/config/__tests__/`, + 31 berkas pengimpor modul yang berubah / tutup buku | **59 suite, 797 passed** |
| jest **penuh** sekali | `yarn test --watchAll=false --maxWorkers=2` | **3267 passed, 7 failed** (5 suite, semua "Exceeded timeout of 5000 ms"); 5 suite itu diulang sendiri → **19/19 passed** |
| C5 host | `powershell -File middleware/c72-app/test-host.ps1 -ToolRoot C:\Users\abc\android-build` | **520 PASS, 0 FAIL** |

`kn_uji_integrasi_t` di-drop sesudahnya; uvicorn :8095 dihentikan.

### Rincian 32 kegagalan tests_mem penuh
Dijalankan ulang di salinan **main** (b3546cfb) `kn-retur-uji:/srv/integrasi_base`:
- **26 juga gagal di main** (bukan regresi; kebanyakan bergantung tanggal — Desember/akhir tahun 2026):
  `test_G3C_FX_I4_U1`, `test_G6A_T8_*` (11), `test_G6A_T9_*` (4), `test_G6C_T8_U4`, `test_KB3_1_U13`, `test_KMT5_U11`,
  `test_PMT2_token_rekening…` (diketahui), `test_PYT3_aturan_hitung` U9a/U10/U12, `test_PYT3_setara` (2), `test_TZ17`.
- **3 regresi integrasi → diperbaiki** (e2352a7e): `test_KFT2_U11`, `test_KFT3_U16`, `test_KFT8_U14`.
- **3 flake** (lulus saat modulnya diulang di pohon integrasi): `test_G4E_T6…lewat_tenggat` (juga gagal di main bila
  modulnya dijalankan utuh — data tugas Desember jadi lewat tenggat), `test_KP1_U24_grn_hitung_buta` ('997' muncul
  di id acak), `test_PRN_M10` (indeks latar belum selesai dibuat saat beban penuh).

## 4. Gate
`bash scripts/gate.sh --quick` di host (worktree integrasi, `PYTHONUTF8=1`), dibandingkan
`python scripts/blueprint/bandingkan_pelanggaran_gate.py <gate_baseline.log> <log baru>`:
- Sebelum p1ui (2d1e06a0+turunan): **"tidak ada pelanggaran baru"**; gate merah sama dengan garis dasar (26 FAIL / 60 PASS).
- Sesudah p1ui (ef2b838d): **1 pelanggaran baru** — `guard:list_export`: `features/wms/manual/RollStockPicker.jsx`
  `<PaginationBar>` tanpa `exportConfig` → diperbaiki (f5d38c9d).
- **Akhir (f5d38c9d): "HASIL: tidak ada pelanggaran baru"** (rc 0); himpunan gate merah identik dengan garis dasar
  (26 FAIL / 60 PASS — semua sudah merah di garis dasar, mis. `guard:numeric_bounds`, `guard:auth_coverage`, gate yang
  butuh pydantic/motor di host).
- `memory/GATE_RECEIPT.md` dipulihkan sesudah tiap jalan; tidak di-commit.

## 5. Tumpukan pratinjau
- DB `kn_uji_integrasi` di `kn-dev-mongo-1`: `mongorestore --gzip --archive=kainnusantara-2026-12-20_2200.archive.gz
  --nsFrom "kainnusantara.*" --nsTo "kn_uji_integrasi.*" --drop` (228 koleksi, 46.634 roll — salinan SEBELUM P6).
- **Backend** `kn-adp-pratinjau-be` (image `kn-uji-snap:16des`, jaringan `kn-dev_default`, `127.0.0.1:8071->8001`), kode
  `git archive` backend → `docker cp` ke `/srv/pratinjau/backend` (tanpa bind mount), `.env` dari `kn-retur-uji`, ditimpa
  `DB_NAME=kn_uji_integrasi`, `MONGO_URL=mongodb://kn-dev-mongo-1:27017`, `CORS_ORIGINS=http://localhost:3071,http://127.0.0.1:3071`,
  `KN_DEMO_DATA=false`, `SEED_DEMO_ENABLED=false`, `PUBLIC_APP_URL=http://localhost:3071`; `uvicorn server:app --host 0.0.0.0
  --port 8001` (tanpa `--reload`). `curl http://127.0.0.1:8071/api/` → 200.
- **Login**: sandi demo TIDAK berlaku di salinan prod (sandi asli). Di DB pratinjau saja, `password_hash` admin
  `admin@kainnusantara.id` disetel ke sandi demo AGENTS.md (pakai `core_utils.hash_password`); `login_attempts` salinan itu
  dikosongkan. Login API → token, peran admin.
- **Mode adaptasi**: `PUT /api/config/values` `inventory.mode_adaptasi=true` cakupan `entity` `ent_kanda` (alasan "Pratinjau
  uji pakai Mode Adaptasi (Task 10)") → `GET /api/inventory/adaptasi/status` Kanda: `aktif: true`, izin manual_in/out/correct
  true, 5 tujuan bawaan; KSC tetap `aktif: false`.
- **Frontend** `kn-adp-pratinjau-fe` (image `kn-dev-frontend`, volume `kn-dev_fe_node_modules`, `127.0.0.1:3071->3000`,
  sumber `git archive frontend` (f5d38c9d) → `docker cp`, perintah `node static_server.js`). Bundel statis sekali:
  `yarn build` dengan `REACT_APP_BACKEND_URL=http://localhost:8071 GENERATE_SOURCEMAP=false DISABLE_ESLINT_PLUGIN=true
  CI=false NODE_OPTIONS=--max-old-space-size=2048` → **Done in 78 s**, rc 0 (saat itu kn-uji-frontend dihentikan
  sementara oleh controller). `static_server.js` memanggil `bash rebuild_frontend.sh` bila `build/index.html` tidak ada
  (bash tidak ada di image → kontainer mati) — maka sebelum start dipasang `build/index.html` sementara.
- **Diperiksa:** `http://127.0.0.1:3071/` → HTML aplikasi; `main.32431de7.js` 200 (3,1 MB) memuat `localhost:8071`;
  `http://127.0.0.1:8071/api/` → 200; preflight CORS dari `http://localhost:3071` → `access-control-allow-origin` cocok;
  login admin → token; `adaptasi/status` Kanda `aktif: true`. Log backend: 0 Traceback.
- **Penyegaran sesudah perbaikan:** backend — `git archive HEAD -- backend` → `docker cp` ke
  `kn-adp-pratinjau-be:/srv/pratinjau/backend`, `docker restart`; frontend — `docker cp` `frontend/src` lalu `yarn build`
  dengan env di atas (bundel lama langsung diganti; static server membaca disk tiap permintaan).

## 6. Catatan / kekhawatiran
- **Docker VM hang dua kali**: 11:31 WIB (saat `docker cp` tar 163 MB, memori VM penuh) dan 13:22 WIB (saat `yarn build`
  pertama, heap 2560 MB, kn-uji-frontend masih hidup). Batas `.wslconfig` 6 GB + RAM host sempit: VM menyentuh 6186 MB
  lalu hang, bukan OOM-kill. Pertama kali Docker Desktop mati total dan saya nyalakan lagi (11:51); kedua kali controller
  yang memulihkan. Akibatnya kontainer uji lain (`kn-retur-uji`, `kn-retur-fe`, `kn-bs-fe`, `kn-bs-uji`, `kn-adp-fe`) berhenti
  dan proses di dalamnya hilang.
- **Sisa di kontainer berhenti** `kn-retur-uji`: `/srv/integrasi` (salinan pohon + `out_tests_mem.txt`, `collect.txt`,
  `uvicorn_8095.log`) dan `/srv/integrasi_base` (salinan main untuk pembanding) — belum dihapus (kontainer sengaja
  dibiarkan berhenti).
- `middleware/c72-app/local.properties` disalin ke worktree integrasi untuk uji host C5 (di-`.gitignore`, tidak di-commit).
- **DB pratinjau `kn_uji_integrasi` = salinan PRODUKSI 20 Des 22:00** (sebelum pembersihan P6 — 46.634 roll latihan masih
  ada). Di salinan itu saja: hash sandi admin diganti sandi demo, `login_attempts` dikosongkan, `inventory.mode_adaptasi`
  Kanda ON. Hapus DB itu sesudah uji pakai.
- 26 kegagalan tests_mem yang juga merah di main lebih banyak dari daftar "diketahui" (G6A_T8/T9 berulang, PYT3, KMT5_U11,
  KB3_1_U13, G6C_T8_U4, G3C_FX_I4_U1, TZ17) — tampaknya bergantung tanggal (Desember 2026); bukan dari paket ini, tetapi
  layak ditinjau terpisah.
- Pohon di tests_mem penuh = sebelum p1ui + e2352a7e; sesudahnya hanya suite terdampak yang diulang (1197/1 — main juga
  merah di yang 1 itu), sesuai uji hemat.
- `RollStockPicker` CSV memakai `paged.fetchAll` atas `/inventory/rolls` (batas MAX_PAGE_SIZE hook) — perilaku sama dengan
  daftar lain berpola sama.

## 7. Perbaikan temuan uji pakai staf (21 Des, sesudah walkthrough controller)

HEAD integrasi: **`6897820e`** (di atas f5d38c9d). Semua commit `[ADAPTASI] Uji pakai: …`:

| Temuan | Commit | Perubahan | Uji |
|---|---|---|---|
| **T1** lot label/Excel ("LOT 9") vs kode lot ERP | f0fc187d | `movement_report_service`: saringan lot → `_kode_lot` (SATU kueri `inventory_lots` cakupan PT: `lot_number`/`dye_lot`/`supplier_lot`/`legacy_lot_codes`, cocok persis tanpa beda huruf; teks aslinya ikut; sekali per permintaan) dipakai mutasi & roll; `lot_kode` dikembalikan di ringkasan/rincian/kartu. `label_lot`: teks lot staf per kode, satu kueri per halaman (rincian/kartu/ekspor per PT pemilik baris; ringkasan per lot per cakupan PT). Baris `lot_label`, ringkasan per lot, judul kartu, kolom Pusat Export `lot_label` (kait baris, `FIELD_EKSPOR` + `owner_entity_id`), kolom Excel ringkasan. Layar: `teksLot` → "LOT 9 (KANDA/LOT-2612-0005)" (rincian, ringkasan per lot, kartu stok + baris kartu, CSV kolom "Lot label/Excel" + "Lot ERP"); Unduh memakai `lotFilter` = `["lot","in",lot_kode]` → baris ekspor = baris layar. | `test_ADP4` +2 (saring "LOT 9" / "lot 9" / kode → mutasi masuk & keluar; per lot; kartu; ekspor `in` kode = layar + kolom label; master lot PT lain tidak menambah kode); jest MovementReport +2 |
| **T2** induk tidak menyebut dokumen pengambil potongan | 0928bf66 | `roll_timeline_service._muat_penunjuk`: `reserved_ref` anak ikut rujukan induk (resolusi berkelompok, tanpa N+1) → `documents[]` induk memuat BKL; kejadian "Dipotong → RL-…-1 (20 yard) · BKL-2612-0001", `doc_number` terisi. Dokumen PT lain tidak ikut. | `test_ADP5` +1; asersi judul potong lama diperbarui |
| **T3** rincian BMM "Sudah ada tag" padahal label masih antre | 6862a5ea | `manual_receipt_service.tampil` → `label_state` per roll dari `rfid_print_plan.classify` (keputusan cetak yang sama dengan rencana cetak; `classify` kini menyertakan `job_number` untuk `di_antrean`): `queued` (+`label_job`), `unprinted`, `none`, `tagged`. Layar: "Label menunggu cetak (PJ…)", "Tag ada, label belum tercetak", "Belum dicetak", "Sudah ada tag". | `test_ADP1` (preview cetak BMM: none → queued + nomor job); jest ManualReceipt +1 |
| **T4** "terakhir terlihat … UTC" | 6862a5ea | Sumber: `rfid_print_plan.printer_readiness` (state `offline`). Kini `waktu_wib()` → "20 Des 2026, 19.06 WIB" (format `formatDateTime` layar; tanpa zona = UTC tersimpan). | `test_ADP8` +1 (WIB, lewat tengah malam UTC, tanpa zona, tak terbaca) |
| **T6** kartu roll masih qty lama sampai "Selesai" | 24f98dda | `RollCorrectionDialog` memanggil `onSaved(result)` sesaat sesudah tersimpan; `RollJourneyPopup` memuat ulang info roll (langkah hasil & Cetak ulang label tetap). | jest RollJourneyPopup +1 |
| (T5 Esc menutup form BMM) | — | ditunda (perilaku bersama FormModal), sesuai controller | — |
| map | 6897820e | `CODEBASE_MAP.md` dibangkitkan ulang; peta endpoint, fixture akses, configKeyIndex dibangkitkan → tanpa perubahan | — |

**Uji (satu kontainer sekaligus):**
- tests_mem di `kn-adp-pratinjau-be:/srv/uji` (salinan pohon kerja; dihapus sesudahnya): ADP0/1/2/4/5/6/8/9 + G3C_T6, G3C_T7, G4C_T3,
  G6A_T10, HH_radio_mode, KB2_4, KB3_4, M41, PK17, PK42, PRT3, RFID_ABCD, RFID_AB, PRN, latih_ekspor_tagihan →
  **386 passed**; G4C_T8 + G3A_T6 + G2C2_T5 (dengan `frontend/src`) → lulus.
- jest (`kn-adp-pratinjau-fe`, `--maxWorkers=2`): `src/features/wms` + `src/features/rfid` → **18 suite, 189 passed**.
- Gate `--quick` (6897820e) vs garis dasar: **"tidak ada pelanggaran baru"** (26 FAIL / 60 PASS = garis dasar).
  `GATE_RECEIPT.md` dipulihkan.

**Pratinjau disegarkan:** backend `kn-adp-pratinjau-be` ← `git archive` 6897820e, restart, `/api/` 200. Cek data uji pakai:
`rows?lot=LOT 9` → 20 mutasi termasuk BMM-2612-0001 / BKL-2612-0001 / KOR-…, `lot_kode` = ["LOT 9","KANDA/LOT-2612-0005"],
`lot_label` "LOT 9"; Jejak RL-46630 → dokumen BKL-2612-0001 + "Dipotong → RL-46630-1 (20 yard) · BKL-2612-0001"; rincian
BMM-2612-0001 → RL-46630/46632 `queued` PJ00051, RL-46631 (sudah keluar) `tagged`. Frontend dibangun ulang (kn-uji-frontend
dihentikan selama build, lalu dinyalakan lagi; build 77 dtk rc 0), bundel memuat kode baru.
URL: http://127.0.0.1:3071 · http://127.0.0.1:8071/api/

## 8. Gelombang perbaikan tinjauan akhir (21 Des)

HEAD integrasi: **`bf1c820a`** (di atas 6897820e). Commit `[ADAPTASI] Tinjauan akhir: …`:

| Butir | Commit | Perubahan | Uji |
|---|---|---|---|
| **I1** koreksi lot merusak saldo per lot (penulis) + **m1** CAS + **m4** operator C5 | 8a6d14c9 | `_ubah_lot`: satu mutasi `roll_correction` qty 0 (arah pindah) kini menyimpan `lot_move_qty`, `from_lot_code`/`to_lot_code`, `from_lot_id`/`to_lot_id` (+ teks `from_lot`/`to_lot`). Urutan: lot DULU, lalu mutasi qty di lot BARU. m1: `_cas()` (kunci koreksi + status saat dikunci + `reserved_ref` kosong + `length_reserved` ≤ 0 + `active_movement.id` kosong) dipakai tulisan lot, qty (status lewat `from_status` = status saat dikunci, karena transisi `consumed` menolak status di `extra_filter`), grade, catatan. m4: reprint-label handheld memanggil `assert_operator`. Keputusan **B-8** ditambahkan ke tabel §6.8 spec. | test_ADP6 +5 (B-8 per lot selisih 0 & saldo kedua lot, qty+lot → qty di lot baru, reservasi di tengah koreksi → 409 tanpa perubahan, status berubah di tengah koreksi lot → 409, reprint C5 operator lain → 409 tanpa job); 3 uji gagal-sebagian disesuaikan (langkah yang gagal kini qty sesudah lot) |
| **I1** (pembaca) | a4db996a | `movement_report_service.tahap_lot`: di ringkasan per lot dan semua jalur bersaringan lot (rincian, kartu stok, `_buku`, `_jumlah_roll`, `_segmen_cocok`) baris pindah lot dibelah −L (lot asal, "keluar") / +L (lot tujuan, "masuk") lewat `$concat`/`$split` + `$unwind includeArrayIndex` (array literal ber-field tidak dievaluasi mongomock); tingkat produk/gudang tetap 0. Saringan lot mutasi = `lot` ATAU `from_lot_code`. Id baris belahan kedua `…#masuk` (unik). Pusat Export: kolom saringan `from_lot_code`, `lot_move_qty`. | (di test_ADP6 B-8: per lot, saringan "LOT 7"/"LOT 8" pada ringkasan, rincian ±55, kartu stok saldo & saldo berjalan) |
| **I2** dokumen adaptasi di peta dokumen + **m7** klik ganda | 9bbeaaaf | `DOC_TYPES`: `manual_receipt` (operations/bmm), `manual_issue` (operations/bkl), `roll_correction` (operations/stok, `focus_type` `inventory_roll`, `focus_from` `roll_id`), izin `inventory.view`. `_SUMBER` roll timeline tanpa label/field cadangan untuk ketiganya; `rfid_print_plan` membaca label/koleksi/field `manual_receipt` dari peta. `nominal_registry.JEJAK` += manual_receipt, roll_correction (`harga_pokok`). Layar: `DocLink` opt-in `link` (jenis tanpa pratinjau → tombol buka layar via `openDocument`), pembaca fokus `useFocusDoc` di daftar BMM/BKL dan Stok (Jejak Barang roll), Operasi Gudang meneruskan `focusDoc`; Laporan Mutasi/Kartu Stok/Info roll memakai tautan. m7: penjaga sinkron (`useRef`) di Cetak ulang Info roll, hasil Ubah data, sisa BKL (per roll & semua). Unduh lot layar = `{or: lot, from_lot_code}`. | test_ADP5 +2 (tautan & label dari peta, satu sumber, label asal cetak), test_PK44 U05 48 → 51 jenis; jest RollJourneyPopup +1 (klik ganda = 1 job), MovementReport diperbarui |
| **m2** lokasi kerja rincian + **m3** penomoran per PT | e16789fc | `_dokumen` BMM/BKL: `location_scope.doc_in_scope(…, ctx.warehouse_ids)` → 404 (pagar yang sama dengan daftar: `resolve_list_scope` → `narrow`). `next_doc_number(…, entity_id=…)`. | test_ADP2 +2 (petugas berlokasi: rincian 404 & tidak di daftar → 200 sesudah gudang ditambahkan; format PT `MSK-`/`KLR-` berlaku) |
| **m5** cakupan mode adaptasi | 5756e251 | `inventory.mode_adaptasi` `scopes=("entity",)`; nilai "Semua PT" → 400; teks bantuan tetap. Uji putaran KF-T8 mendukung kunci khusus PT (P1 = lapisan grup wajib ditolak; putaran lapisan PT; P4/P5 di lapisan PT; pembaca lama tanpa nilai = bawaan). | test_ADP0 +1, test_KFT8[inventory.mode_adaptasi] lulus |
| **m6** "Buang perubahan?" | 8cddce91 | `manualShared.useTutupAman(isi, onClose)` → `onClose` FormModal BMM/BKL (Esc, klik luar, ✕, Batal); tanpa perubahan langsung tertutup. FormModal & formulir lain tidak diubah. | jest ManualReceipt +1 (Esc/✕ + fokus dokumen membuka rincian), ManualIssue +2 (Buang perubahan, klik ganda sisa = 1 job) |
| **I3** runbook | a6fc02b2 | `docs/operasional/MODE_ADAPTASI.md` lengkap: urutan pemasang (deploy → P6 sudah → mode PER PT segera; izin diberikan saat boot ke admin/manager/finance/warehouse/warehouse_admin → koreksi di PT bermode mati berjurnal), BMM vs Pendaftaran awal (B-1), Ubah data & cetak ulang (B-8), BKL & surat jalan, catatan gate keluar (spec §9), posting BMM/BKL macet (mode mati / periode tutup / baris dilepas), Laporan Mutasi, go-live keuangan (jurnal latihan + 47 roll ditahan; `inventory.trueup_hanya_saldo_awal`), C5 0.5.0-lab butuh server ini. | — |
| map | bf1c820a | `CODEBASE_MAP.md`; peta endpoint, fixture akses, configKeyIndex, INVENTARIS_JENIS_DOKUMEN dibangkitkan → tanpa perubahan | — |

Catatan kecil: pesan commit 9bbeaaaf kehilangan satu kata ("opt-in `link`" tertulis "opt-in ") karena backtick tereksekusi
shell — isi perubahan tidak terpengaruh; tidak di-amend (bukan HEAD).

**Uji (satu kontainer sekaligus — `kn-adp-pratinjau-be:/srv/uji`, dihapus sesudahnya; jest di `kn-adp-pratinjau-fe`):**
- tests_mem ADP0/1/2/4/5/6/8 → **189 passed**.
- tests_mem luas (45 berkas: PK44, KFT*, KPT5*, HH*, GRG5, RFID_AB(CD), PRN, G3C_T6/T7/FX_I2, PK17, PK42, G3A_T6, G2C2_T5,
  G3D, KB*_layar, G6A_T10, M41, PRT3, latih_ekspor, ADP9 …) → 1112 passed / 3 failed → diperbaiki: G3C_FX_I2_U5
  (klasifikasi nominal jenis baru), KFT8[mode_adaptasi] (penanganan kunci khusus PT); G3D = berkas docs tidak disalin ke
  kontainer (lulus sesudah `docs/dokumen` disalin). Ulang → lulus (KFT8 terkait 5/5, G3C_FX_I2 + G3D 12/12).
- **Mongo asli** (jalur konkurensi berubah, m1): uvicorn :8096 atas `kn_uji_integrasi_t` (salinan `test_database`,
  di-drop sesudahnya): `test_bp_ADP1_posting_ganda`, `test_bp_ADP2_balapan_keluar`, `test_bp_ADP6_koreksi_balapan`,
  `test_aud_wms_01` → **20 passed**.
- jest `--maxWorkers=2`: `src/features/wms` + `rfid` + `documents` + 7 berkas pengguna DocLink/OperationsView/InventoryStockView
  → 25 suite lulus sesudah perbaikan impor; ulang `src/features/wms` → **10 suite, 96 passed**.
- Gate `--quick` (bf1c820a) vs garis dasar: **"tidak ada pelanggaran baru"**, 26 FAIL / 60 PASS = garis dasar.
  `GATE_RECEIPT.md` dipulihkan.

**m8 — pemeriksaan pra-deploy:**
- (a) Pusat Export Excel dataset mutasi **end-to-end di pratinjau** (`POST /api/export-center/quick`, PT Kanda, saringan lot
  `{or: lot ∈ kode, from_lot_code ∈ kode}`, tanggal buku Des 2026): HTTP 200, `X-Export-Rows: 20` (= 20 baris layar
  `rows?lot=LOT 9`), berkas `.xlsx` 2 lembar; kolom kait baris terisi (Tanggal buku (WIB), Dokumen BMM-2612-0001 /
  BKL-2612-0001 / KOR-RL-46630-1, No. roll, Lot label/Excel "LOT 9", Dari/Ke terbaca), 0 id teknis di baris data. (Lembar
  sampul menulis "Badan usaha: ent_kanda" mentah — perilaku Pusat Export yang sudah ada, di luar paket ini.)
- (b) Hitung baca-saja `kn_uji_integrasi.inventory_movements` (salinan prod 20 Des): `roll_id` ada, tidak null, bukan
  string = **0** (46.727 baris, semua string) → tidak perlu penjaga `$split`.

**Pratinjau disegarkan:** backend ← `git archive` bf1c820a, restart, `/api/` 200; Info roll RL-46630 → dokumen
BMM/BKL/KOR bertautan (operations/bmm|bkl|stok). Frontend dibangun ulang (kn-uji-frontend dihentikan selama build lalu
dinyalakan lagi; build 129 dtk rc 0; bundel memuat kode baru). URL: http://127.0.0.1:3071 · http://127.0.0.1:8071/api/

**Catatan:** C5 0.5.0-lab belum mengirim `operator_session_id` pada cetak ulang (badan kosong) → pemeriksaan m4 berlaku
bila dikirim; menambahkannya di C5 = perubahan APK (tidak dikerjakan). Baris pindah lot LAMA (sebelum B-8, tanpa
`lot_move_qty`) tetap 0 di tingkat lot — produksi belum punya baris seperti itu (fitur belum di-deploy).
