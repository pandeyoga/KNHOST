# Kode produk baru — catatan integrasi (Task 5: berkas turunan, uji lama, suite, gate)

Worktree `C:/Users/abc/Documents/Codex/KNHOST/.claude/worktrees/kode-t0`, cabang `kode-t0`, dari `main` `1d878cdc`.
Tanggal 22 Des 2026 (WIB). Rancangan: `docs/superpowers/specs/2026-12-22-kode-produk-baru-design.md`; rencana:
`docs/superpowers/plans/2026-12-22-kode-produk-baru.md`; runbook: `docs/operasional/GANTI_KODE_PRODUK.md`.
**Belum di-merge ke main, belum di-push, belum di-deploy.**

## 1. Pohon

Task 0–4 dikerjakan berurutan di SATU cabang (`kode-t0`), jadi tidak ada penggabungan antar-cabang (berbeda dengan
integrasi mode adaptasi 21 Des). Commit cabang di atas `1d878cdc`:

| Commit | Isi |
|---|---|
| 45d2a5ea, 0e7c8fe3 | Task 0 — master kode singkat, nomor urut artikel, penyusun & penyamaran kode (+ perbaikan tinjauan) |
| e719fa03, f12f33e6 | Task 1 — satu pintu pembuat kode: induk, varian, POST produk, impor CSV (+ perbaikan) |
| e56ec515, 2fccdacc | Task 2 — R&D wajib induk, peringatan pemasok, PDF pelanggan tersamar, cari kode lama (+ perbaikan) |
| e9e165c2, 7bcc4fe0, 9d54800a | Task 4 — alat ganti kode lama: rencana Excel → terapkan di tempat → batalkan ketat (+ 2 ronde perbaikan) |
| 976a65c7 | Task 3 — layar master kode singkat & formulir induk |
| 8d6f9d9e | Task 5 — berkas turunan |
| 26f02e23, c76ab92d | Task 5 — uji server-hidup lama diperbarui ke aturan baru |
| (commit dokumen ini) | Task 5 — runbook + catatan integrasi |

**Perubahan rencana (pemilik, lewat pengendali, 22 Des):** Task 6 dan Task 7 akan digabung ke `kode-t0`. Suite penuh
(tests_mem, jest) dan gate dijalankan **sekali pada pohon akhir sesudah T6/T7 digabung** (AGENTS "uji hemat"); di sini
hanya langkah ringan + uji terarah berkas yang diubah. Satu `tests_mem` penuh sudah selesai sebelum arahan itu (§4).

## 2. Berkas turunan (dibangkitkan di pohon akhir)
- `CODEBASE_MAP.md` — `PYTHONUTF8=1 python scripts/gen_codebase_map.py` di host, CRLF→LF (8d6f9d9e): endpoint 2232 → 2233,
  service 573 → 575, ukuran berkas inti/router yang berubah.
- `frontend/src/config/__tests__/fixtures/access_builtin_fixture.json` — `python backend/tests/fe03_access_fixture.py` di
  kontainer (8d6f9d9e): `field_visibility` + `"supplier"` di semua peran bawaan pemegang `origin` (sales tidak). Fixture ini
  basi sejak Task 0.
- Dibangkitkan, **tanpa perubahan**: `frontend/src/features/__tests__/data/petaEndpointIzin.json`
  (`python scripts/audit_sales_roles_ux.py --ekspor-peta …` — 829 endpoint; sudah dibangkitkan Task 1),
  `access_nav_fixture.json`, `frontend/src/features/settings/config/configKeyIndex.json`
  (`python scripts/gen_config_key_index.py`), `docs/dokumen/INVENTARIS_JENIS_DOKUMEN.md`
  (`doc_print_inventory.render_markdown()`).
- `ENTITY_REGISTRY.md` diperiksa — sudah memuat semua field baru (ditulis Task 0–4): `business_entities.kode_produk`,
  `product_categories.kode2`, `suppliers.kode_singkat` (+ `kode_singkat_kunci`), induk `pt_pendaftar` / `origin` /
  `supplier_id` / `nomor_warna_terakhir` / `kode_lama` / `ganti_kode`, produk `nomor_warna` / `kode_lama` / `ganti_kode`,
  kunci visibilitas `field_visibility.supplier`, `inventory_rolls.label_cetak_ulang`. Tidak perlu diubah.

## 3. Uji lama yang rusak karena aturan baru (server hidup)

Cara jalan (pola catatan 21 Des): `uvicorn server:app --port 8095` di `kn-retur-uji` dari salinan pohon
`/srv/kode5/backend` atas DB buangan `kn_uji_kode5_t` (salinan `test_database` di `kn-dev-mongo-1`); pembanding
**main `1d878cdc`** di `/srv/kode5_main` (`:8096`, DB `kn_uji_kode5_m`). POC di `backend/` dijalankan lewat salinan sementara
yang jalur `/app/backend|/app/scripts`-nya dialihkan ke salinan pohon. Kedua DB di-drop sesudahnya.

Pembantu baru `backend/tests/_induk_uji.py`: pemasok uji ber-kode singkat (`UJK`, satu baris ditandai `notes`, dipakai
ulang), induk berkode baru (PT ST, kategori Woven/WV, asal lokal), `POST /products` tanpa `sku`.

| Berkas | Dulu | Kini (aturan baru, bukan dilonggarkan) | Cabang sebelum → sesudah | main 1d878cdc |
|---|---|---|---|---|
| `tests/test_prep_a_master_cleanup.py` | GANTI_KODE produk biasa | jalur GANTI_KODE diuji dengan produk khusus `MTO-…`; + GANTI_KODE produk biasa (3 baris) → galat yang menunjuk `ganti_kode_produk.py` (R-5) | 5 merah → **12/12** | lulus |
| `tests/test_iter284_pb01_md02_md08.py` MD-02 | POST produk benang tanpa induk | lewat induk benang berkode baru; + tanpa induk → 400 `INDUK_WAJIB`; SKU = artikel `-001` | 2 merah → **3/3** | lulus |
| `tests/test_iter305_hpp_from_po.py` POST | POST tanpa induk | + `INDUK_WAJIB`; lewat induk; `harga_pokok` tetap dipaksa 0 | 1 merah → lulus | lulus |
| `backend/test_core_lini_poc.py` | produk uji ber-SKU ketikan | induk uji per produk (lini dibawa SKU, INV-LINE-02 tetap diuji); + `INDUK_WAJIB`; induk uji dibersihkan di L9 | 33 PASS · 6 FAIL → 40 PASS · 2 FAIL | 38 PASS · 2 FAIL (2 yang sama) |
| `backend/backend_test_m0_color.py` | POST grey tanpa induk | + `INDUK_WAJIB`; lewat induk greige (jenis kain/gramasi/lebar dari induk) | 1 merah → **20/20** | 19/20 (validasi domain grey) |
| `backend/test_fase_f_rnd_poc.py` TEST 2 | ACC tanpa induk + SKU ketikan `POC-RND-001` | ACC tanpa induk → 400 `INDUK_WAJIB` tanpa tulis (spesifikasi tetap `review`); induk diberi lewat PATCH; ACC → `ST-WV26000009-L-UJK-001`, isian SKU diabaikan | mati di TEST 2 → TEST 2–4 lulus, mati di TEST 5 | mati di TEST 5 |
| `tests/test_iter316_catalog_rnd_security.py` | induk warna × ukuran × bahan, `sku_prefix` ketikan | 4 warna × 2 grade lewat induk berkode baru; kode `-001…-004[-B]`; + sumbu ukuran → 400 `SUMBU_TIDAK_DIDUKUNG`; ganti warna varian → 409 `IDENTITAS_VARIAN_TETAP` + kombinasi ganda SKU baru tetap 409; ACC R&D → `-001`; >200 kombinasi = 15 × 15 | 9 merah → **13/13** | lulus |
| `tests/test_iter317_completion_targets.py` | tautkan varian ke induk lain | induk berkode baru; tautkan varian berkode baru → 409 `IDENTITAS_VARIAN_TETAP`, tidak ada yang berpindah, stok tetap; satuan beda tetap 400 | 8 merah → 1–2 merah | 2 merah (sama) |
| `tests/test_iter4_browser_seed_setup.py` | induk 4 sumbu, SKU ketikan | warna × grade, SKU dari penyusun (`-001`, `-002-B`) | 1 merah → lulus | lulus |
| `tests/test_iter60_…` impor | SKU ketikan membuat produk | baris ganda satu artikel → galat kombinasi ganda; SKU tak dikenal → galat; baris baru tanpa isian kode → galat PT; baris ber-SKU memperbarui | 2 merah → lulus | lulus |

Sisa merah di 15 berkas server-hidup sesudah pembaruan (51 failed + 4 error) **identik dengan main** — semuanya data
acuan yang tidak ada di `test_database` atau kebijakan lain yang lebih baru (bukan dari paket ini): `test_customer_colors`
(pelanggan "Butik Bali Indah"/kunci warna KN-SJT-01 tidak ada; 9 + 4 error), `test_iter284` PB-01/MD-08/lencana labdip (9),
`test_iter305` HPP dari roll (3), `test_f1b_product_templates` (13), `test_iter40_design_rnd` (7), `test_iter60` stock-aging
(2, urutan data), `test_iter317` SO (alasan batal ≥ 5 huruf), `test_uat24_f3`, `test_uat26_d3_decisions`; POC lini L3 &
pesan SO; POC R&D mati di TEST 5 (labdip wajib dari handfeel ACC — sama di main). `test_customer_colors` tidak perlu diubah:
induknya `ptpl_9714…` berformat lama (SKU tetap diketik, masih sah).

**Mongo asli** `tests/test_bp_KODE0_urut_serentak.py` (DB buangan `kn_uji_kode0_t5` di `kn-dev-mongo-1`, di-drop
sesudahnya, sisa dokumen uji 0): **2 passed**.

## 4. Suite

| Suite | Perintah | Hasil |
|---|---|---|
| tests_mem KODE* | `python -m pytest backend/tests_mem/test_KODE*.py -n 0 -q` (KODE0–4) | **69 passed** |
| Mongo asli | `test_bp_KODE0_urut_serentak.py` (§3) | **2 passed** |
| tests_mem **penuh** (pohon `c76ab92d`, kode `kn-retur-uji:/srv/kode5` lewat `git archive` → tar, `.env` dari `/app/backend/.env`) | `python -m pytest backend/tests_mem -n 0 -q -rfE` | **6430 passed, 27 failed**, 3 skipped, 3 xfailed (60 mnt, 07.35–09.53 WIB). Selesai SEBELUM arahan tunda; pohon akhir belum (T6/T7) → **ulang sekali sesudah gabung** |
| jest penuh | — | **ditunda sampai pohon akhir (T6/T7 digabung)** — tidak dijalankan. Ruang kerja siap: `kn-retur-fe:/srv/kode5fe` (konfigurasi `/srv/kode3`, md5 `package.json`/`craco.config.js` sama, `src` = `git archive HEAD frontend/src`, `node_modules` symlink) |

Rincian 27 kegagalan tests_mem penuh — **0 regresi**:
- **26 = daftar "juga gagal di main" catatan 21 Des** (bergantung tanggal Desember/akhir tahun dan data lama):
  `test_G3C_FX_I4_U1`, `test_G6A_T8_*` (11), `test_G6A_T9_*` (4), `test_G6C_T8_U4`, `test_KB3_1_U13`, `test_KMT5_U11`,
  `test_PMT2_token_rekening…`, `test_PYT3_aturan_hitung` U9a/U10/U12, `test_PYT3_setara` (2), `test_TZ17`.
- **1** `test_G4E_T6_berulang::test_lewat_tenggat_diberitahukan_ke_pemberi_sekali` — modul diulang sendiri: merah di cabang
  DAN di salinan main `1d878cdc` (`kn-retur-uji:/srv/kode5_main`) — tanggal tenggat Desember sudah lewat; bukan dari paket ini.
- Flake catatan 21 Des `KP1_U24`, `PRN_M10` kali ini lulus.

## 5. Gate
**Ditunda sampai pohon akhir (T6/T7 digabung)** — `bash scripts/gate.sh --quick` belum dijalankan di cabang ini.
Saat dijalankan: host, worktree, `PYTHONUTF8=1`; bandingkan
`python scripts/blueprint/bandingkan_pelanggaran_gate.py <gate_baseline.log> <log baru>` sampai "tidak ada pelanggaran baru";
pulihkan `memory/GATE_RECEIPT.md` (jangan di-commit). Penjaga statik yang dijalankan Task 0–4 per berkas (lihat laporan
tugas): `verify_permission_checked`, `verify_atomic_claim`, `verify_config_convention`, `verify_money_idempotency`,
`verify_error_notice`, `verify_custom_modals`, `verify_picker_portal`, `verify_escape_layers` — PASS; `verify_numeric_bounds`
(5 field lama) dan `verify_line_scope` (1 lama) merah di berkas yang tidak disentuh.

## 6. Dokumen
- `docs/operasional/GANTI_KODE_PRODUK.md` — runbook admin/pemilik: bentuk kode, mengisi kode singkat PT/kategori/pemasok
  (letak di aplikasi), membuat induk, yang dilihat sales, `--rencana` → Excel (kolom pt/asal/pemasok, kode masalah) →
  `--terapkan --backup-ok` sesudah `deploy/backup.sh` atas perintah pemilik → cetak ulang label di Cetak & Verifikasi →
  aturan `--batalkan` → melepas kunci proses basi.

## 7. Catatan / terbuka
- **Ditunda (pohon akhir sesudah T6/T7)**: jest penuh sekali (`--maxWorkers=2`, ulang sendiri bila hanya timeout),
  tests_mem penuh sekali, gate `--quick` + pembanding per pelanggaran, `CODEBASE_MAP.md` dan berkas turunan dibangkitkan
  ulang bila T6/T7 mengubah router/layanan/izin/pengaturan.
- Uji server-hidup lain yang membuat produk biasa dengan cara lama mungkin masih ada di `backend/tests/` (±300 berkas; hanya
  15 berkas di §3 yang dijalankan). Yang kini pasti merah bila dijalankan: tidak ada di 15 berkas itu selain yang juga
  merah di main.
- Tur panduan "Manage Master Data" (`frontend/src/data/tours/adminTours.js`) langkah 3–5 menunjuk tombol/formulir "Buat
  Produk" yang dihapus Task 1 (`toggle-admin-create-form-button` di tab Produk) — tur itu sudah basi sebelumnya (Admin Panel
  kini hanya Integrasi & Audit); tidak ada uji/e2e yang memakainya. Tidak diubah.
- Pemasok uji `UJK` ("Pemasok Uji Kode Produk", ditandai `notes`) dibuat sekali oleh uji server-hidup di DB yang dipakai uji
  itu dan dipakai ulang; induk uji menghabiskan nomor urut artikel (seperti nomor dokumen POC lain).
- Sisa di kontainer: `kn-retur-uji:/srv/kode5` (salinan pohon + `out_tests_mem.txt`, `uvicorn_8095.log`),
  `/srv/kode5_main` (salinan main untuk pembanding), `kn-retur-fe:/srv/kode5fe` (ruang kerja jest). uvicorn :8095/:8096
  dihentikan; DB `kn_uji_kode5_t`, `kn_uji_kode5_m`, `kn_uji_kode0_t5` di-drop. DB `kn_salin_kode` (salinan produksi milik
  pengendali) tidak disentuh.
- Pertanyaan pemilik (runbook §6): R-7 pemasok milik PT sendiri, `KNKNT0036`, konfirmasi R-1/R-10, label QR 58×40.
