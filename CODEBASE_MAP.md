<!-- DIHASILKAN OTOMATIS oleh scripts/gen_codebase_map.py — JANGAN EDIT TANGAN -->
<!-- Dihasilkan dari commit: f4349312 pada 2026-12-29 -->
# CODEBASE MAP — Kain Nusantara (dihasilkan otomatis)

Peta ini dihitung dari kode oleh `scripts/gen_codebase_map.py`. Kalau angka di sini
tidak cocok lagi dengan kenyataan, `scripts/guardrails/verify_codebase_map.py` (INV-DOC-01)
memerah — jalankan ulang generatornya, jangan sunting tangan.

**Batas ukuran berkas (dari FRONTEND/ENGINEERING_GUARDRAILS):** `.jsx` ≤ 500 · router `.py` ≤ 800 · util `.js` ≤ 300.

## Ringkasan angka

| Ukuran | Nilai |
|---|---:|
| Router (`backend/routers/*.py`) | 233 |
| Endpoint (`@router.<method>`) | 2376 |
| Service (`backend/services/*.py`) | 768 |
| Koleksi MongoDB disentuh kode produksi | 252 |
| Direktori fitur frontend (`src/features/*`) | 43 |

## Backend — berkas inti

| Berkas | Baris |
|---|---:|
| `server.py` | 626 |
| `db.py` | 22 |
| `core_utils.py` | 501 |
| `schemas.py` | 1130 |
| `schemas_purchasing.py` | 739 |
| `dependencies.py` | 300 |
| `permissions_config.py` | 1591 |
| `entity_scope.py` | 1045 |
| `pagination.py` | 243 |
| `indexes.py` | 1918 |
| `bootstrap.py` | 2628 |
| `login_only_endpoints.py` | 101 |

### Fungsi utilitas — JANGAN re-implementasi

**`backend/core_utils.py`**

| Fungsi | Ringkas (baris pertama docstring) |
|---|---|
| `now_iso()` |  |
| `next_doc_number()` | Satu-satunya pembuat nomor dokumen (deletion-safe, sequence atomik `number_sequences`). |
| `entity_code()` | Kode pendek entitas untuk nomor dokumen (doc_prefix → short_name → upper id). |
| `invalidate_entity_code()` | FASE E-1 (E1.4) — buang cache kode entitas setelah entitas dibuat/diubah. |
| `new_id()` |  |
| `baca_angka()` | Satu arti teks angka, sama dengan layar (`frontend/src/utils/decimalInput.js::bacaAngka`; tabel cont |
| `teks_angka()` | Angka → teks yang tidak bisa salah dibaca: titik desimal, dan pecahan tepat tiga angka diberi satu n |
| `parse_decimal()` | Ubah input pengguna menjadi float desimal (mendukung koma-desimal). |
| `to_cents()` | Nominal rupiah → SEN BULAT (int, pembulatan setengah-ke-atas). |
| `from_cents()` | SEN BULAT → rupiah berdesimal dua (pasangan `to_cents`). |
| `total_dokumen()` | Nilai dokumen (termasuk PPN): `grand_total`; dokumen lama yang tidak mengisinya → `total_amount`, la |
| `rupiah()` | Format nominal ke gaya Indonesia: `rupiah(5131200)` → `"Rp 5.131.200"`. |
| `qty_num_id()` | Angka gaya Indonesia: `540.5` → `"540,5"` · `12.0` → `"12"`. |
| `qty_dual()` | Satu kalimat untuk DUA satuan: `qty_dual(12, 540.5, "yard")` → |
| `timeline_entry()` | Entri riwayat/timeline standar (dipakai PO approval history, dll). |
| `safe_doc()` | Recursively remove _id fields and convert ObjectId to str. |
| `hash_password()` | SEC-1 — bcrypt (salt otomatis per-hash). |
| `legacy_hash_password()` | Skema lama SHA256+pepper — hanya untuk verifikasi migrasi (rehash saat login). |
| `is_legacy_hash()` |  |
| `verify_password()` |  |
| `refresh_cost_safe_roles()` | G3-C (M41 b) — + syarat `nominal.harga_pokok` (izin lihat HPP tetap terpisah, ditambah syarat kelomp |
| `strip_cost_fields()` | S-10 — hapus field biaya (HPP/margin) dari respons bila peran tidak memegang `costing.view` (PR-T2). |

**`backend/dependencies.py`**

| Fungsi | Ringkas (baris pertama docstring) |
|---|---|
| `session_expiry()` | Kedaluwarsa sesi `hours` jam dari sekarang. KF-T7 — `hours` = `keamanan.umur_sesi_jam` yang dibaca p |
| `session_ttl_hours()` | KF-T7 — umur sesi INI (jam): `ttl_hours` yang dicatat saat login. Sesi yang dibuat sebelum umur sesi |
| `extract_token()` | Token sesi permintaan ini — SATU aturan: header Bearer DIUTAMAKAN, cookie HttpOnly hanya cadangan. |
| `current_user()` |  |
| `permission_matrix()` |  |
| `has_permission()` | Cek izin tanpa melempar (untuk cabang "boleh override?"). |
| `denied_message()` | Kalimat 403 tanpa kode izin: satu izin → "Anda belum punya akses untuk {frasa} {halaman}. Minta Admi |
| `denied()` | 403 baku: `detail` (kalimat khusus pemanggil) atau `denied_message` (+ `note`, kalimat penjelas tanp |
| `require_permission()` | `detail` (PK-17, standar Z6) — kalimat 403 khusus; kosong = `denied_message` (PR-T6). |
| `require_any_permission()` | Izin "SALAH SATU dari" — untuk layar yang menyatukan beberapa domain. |
| `audit_diff()` | Field yang berubah (level atas) dari before → after; after parsial hanya membandingkan kuncinya. |
| `audit()` | Tulis satu baris jejak audit. |

**`backend/entity_scope.py`**

| Fungsi | Ringkas (baris pertama docstring) |
|---|---|
| `field_for()` | Field entitas untuk koleksi. None bila SHARED. |
| `allowed_entities_for()` | Daftar badan usaha yang boleh dioperasikan user (satu sumber untuk HTTP & WebSocket). |
| `penugasan_pt()` | PT yang DITUGASKAN pada akun (tanpa lingkup gudang). |
| `entity_ctx()` | FastAPI dependency: resolve badan usaha aktif untuk request. |
| `pt_terjangkau()` | PT yang dokumennya boleh dijangkau konteks ini pada `collection`. Orang gudang (G3-A): semua PT hany |
| `saring_tampilan()` | Saringan gudang untuk daftar: pagar lokasi akunnya; di pintu gudang (T-41) sekaligus gudang yang sed |
| `apply_entity_scope()` | Suntik filter entitas ke query. |
| `stamp_entity()` | Set field entitas saat create (jika belum ada). |
| `proyeksi_pagar()` | Proyeksi untuk dokumen yang dibaca sebagian lalu dipagari (`assert_entity_access`, `pastikan_akses`, |
| `assert_entity_access()` | Cegah akses lintas-entitas (anti-IDOR) untuk GET/{id}. |
| `pastikan_akses()` | `assert_entity_access` untuk pintu yang juga dipakai orang gudang (G3-A): dokumen PT lain yang tidak |
| `assert_active_entity_access()` | Isolasi detail SEKETAT daftarnya: dokumen harus milik badan usaha AKTIF. |
| `guard_doc()` | Audit 2026-09-21 (KN-A01..A07, B29..B35) — penjaga entitas SATU BARIS untuk jalur TULIS. |
| `doc_parties()` | PK-09 — semua PT yang terlibat pada dokumen antar-PT (kolom pihak di dokumen DAN di anak pasangannya |
| `guard_party()` | PK-09 (IC-11) — penjaga PIHAK untuk dokumen antar-PT: akun harus ditugaskan di salah satu PT yang te |
| `resolve_write_entity()` | PK-09 — PT untuk TULIS dari isi permintaan: `all` → 400; di luar penugasan → 403; kosong → PT aktif. |
| `pt_disaring()` | T-41 — PT penyaring sebuah daftar: yang disebut permintaannya, selain itu saringan PT pemilik di men |
| `resolve_list_scope()` | Logika scope LIST yang baku & backward-compatible. |
| `resolve_work_scope()` | FIX-1 (K-B1-01/02, B2a D1, B3a keputusan 6) — cakupan daftar PEKERJAAN FISIK. |
| `cakupan_daftar()` | G3-A — `resolve_list_scope` untuk daftar pekerjaan gudang yang koleksinya tidak punya kolom gudang:  |
| `scope_meta()` | PK-16 (UX-06, RC-01, K-15) — keterangan cakupan PT untuk laporan dan unduhan. |
| `scope_line()` | Baris kepala unduhan: `PT: {nama lengkap}` atau `Cakupan: {label gabungan}`. |
| `resolve_scope_ids()` | Daftar entity_id dalam cakupan baca. Dipakai koleksi yang punya record |
| `pt_dokumen()` | G1-E — PT untuk riwayat SATU dokumen (koreksi, faktur, nota, umpan balik … atas pesanan/retur/PO yan |
| `resolve_list_scope_inherit()` | Seperti `resolve_list_scope`, tetapi baris **GLOBAL tetap terlihat**. |
| `scope_value()` | Nilai siap-pakai untuk field entitas: `str` bila satu, `{"$in": [...]}` bila banyak. |
| `assert_write_entity()` | Pagar mode "Semua Entitas": TULIS wajib memilih satu entitas (tutup E4). |
| `resolve_requested_entity()` | Entitas efektif untuk PRATINJAU/TULIS bila pemanggil menyebut entitas di payload. |

**`backend/pagination.py`**

| Fungsi | Ringkas (baris pertama docstring) |
|---|---|
| `is_paged()` | True bila klien meminta paginasi (ada param page / page_size). |
| `get_page_params()` | Ambil (page, page_size, q, sort) dari query string dengan aman. |
| `parse_sort()` | N2-a — parameter `?sort=` daftar → (field, arah Mongo). Bentuk: `field` (menaik), `-field` (menurun) |
| `search_pattern()` | Pola regex (tanpa opsi; selalu dipakai case-insensitive) untuk kotak cari daftar — SATU sumber untuk |
| `build_search()` | Bangun filter `$or` regex case-insensitive untuk daftar field. |
| `merge_query()` | Gabung dua filter Mongo dengan aman (pakai $and bila keduanya isi). |
| `urut_pasti()` | Urutan daftar berhalaman beserta pemecah serinya (`id`). Tanpa itu baris yang nilainya sama (tanggal |
| `fetch_page()` | Hitung total + ambil satu halaman (skip/limit), selalu dengan pemecah seri (`urut_pasti`). Return (i |
| `clamp_limit()` | FIX-5 (B3b LST-03) — `limit`/`skip` dari klien: bukan angka atau di bawah `minimum` → bawaan; di ata |
| `window_meta()` | FIX-5 (B3b LST-01) — penanda daftar berbatas: jumlah SUNGGUHAN + apakah masih ada sisa (tidak lagi s |
| `window_headers()` | Bentuk header (KN-D25, diekspos CORS) untuk endpoint yang mengembalikan array telanjang. |
| `envelope()` | Bungkus hasil sesuai kontrak paginasi. |
| `paged_with_counts()` | G7-L5 — satu halaman daftar + `counts` = jumlah per status pada saringan & pencarian yang sama (tanp |
| `paginate_list()` | Paginasi in-memory (untuk list yang sudah ter-enrich/di-hitung penuh). |
| `halaman_baris()` | Kembaran `halaman_berstatus` untuk baris yang SUDAH dihitung di Python (status turunan, isian gabung |
| `halaman_berstatus()` | Satu halaman daftar + `by_status` (jumlah dokumen per status untuk saringan & pencarian yang SAMA; s |

## Backend — router

| Berkas | Endpoint | Baris | Path |
|---|---:|---:|---|
| `access_review.py` | 2 | 87 | `/access/role-reality`, `/access/role-reality/{user_id}/apply` |
| `access_roles.py` | 13 | 232 | `/labels`, `/modules`, `/roles`, `/roles/preview`, `/roles/{rid}`, `/roles/{rid}/follow-base` … |
| `admin.py` | 9 | 620 | `/admin/seed-demo`, `/master-data/export-customers`, `/master-data/export-products`, `/master-data/export-warehouses`, `/master-data/export-yarn`, `/master-data/import-customers` … |
| `ai_analytics.py` | 29 | 496 | `/catalog`, `/chat`, `/export.xlsx`, `/facts/rebuild`, `/facts/status`, `/feedback` … |
| `ai_assist.py` | 7 | 82 | `/actions`, `/actions/{pid}`, `/actions/{pid}/confirm`, `/actions/{pid}/dismiss`, `/actions/{pid}/second`, `/insights` … |
| `ai_finance_packs.py` | 3 | 126 | `/finance/closing-pack`, `/finance/closing-pack/{pack_id}`, `/finance/closing-pack/{pack_id}/export.xlsx` |
| `alur_kirim.py` | 10 | 173 | `/bawaan`, `/bawaan/{bawaan_id}`, `/bawaan/{bawaan_id}/batal`, `/bawaan/{bawaan_id}/kembali`, `/bawaan/{bawaan_id}/tiba`, `/logistics/siap-dimuat` … |
| `amendments.py` | 11 | 199 | `/amendment-reasons`, `/amendments`, `/amendments/doc/{doc_type}/{doc_id}`, `/amendments/stats/summary`, `/amendments/{amd_id}`, `/amendments/{amd_id}/attachments` … |
| `ap_payments.py` | 4 | 125 | `/ap-payments/accounts`, `/ap-payments/pending`, `/ap-payments/{intent_id}/cancel`, `/ap-payments/{intent_id}/resume` |
| `approval_policies.py` | 5 | 149 | `/can-decide/me`, `/check`, `/kinds`, `/{doc_kind}` |
| `approval_rules.py` | 3 | 85 | `/approval-rules`, `/approval-rules/effective`, `/approval-rules/{rule_id}` |
| `approvals_matrix.py` | 3 | 56 | `/approvals/matrix`, `/approvals/matrix-log`, `/approvals/my-queue` |
| `ar_aging.py` | 4 | 104 | `/ar/advance-report`, `/ar/aging`, `/ar/aging/{customer_id}`, `/ar/aging/{customer_id}/accrue-penalties` |
| `ar_receipts.py` | 6 | 177 | `/ar-receipts`, `/ar-receipts/deposit`, `/ar-receipts/open-orders`, `/ar-receipts/{receipt_id}`, `/ar-receipts/{receipt_id}/void` |
| `audit.py` | 2 | 132 | `/audit-logs`, `/audit-logs/resource` |
| `auth.py` | 7 | 257 | `/auth/context`, `/auth/login`, `/auth/logout`, `/auth/me`, `/auth/password`, `/roles` |
| `bank.py` | 10 | 216 | `/bank-account-changes`, `/bank-account-changes/{change_id}/decision`, `/bank-accounts`, `/bank-accounts/kas-lama`, `/bank-accounts/kas-lama/tetapkan`, `/bank-accounts/position` … |
| `bank_reconciliation.py` | 35 | 751 | `/bank-reconciliation/auto-match`, `/bank-reconciliation/formats`, `/bank-reconciliation/formats/{format_id}`, `/bank-reconciliation/holding`, `/bank-reconciliation/import`, `/bank-reconciliation/import-file` … |
| `bs.py` | 12 | 332 | `/harga`, `/jenis`, `/karung`, `/penghapusan`, `/penghapusan/{doc_id}`, `/penghapusan/{doc_id}/putuskan` … |
| `budgets.py` | 10 | 207 | `/finance/budget-check`, `/finance/budget-keys`, `/finance/budget-rules`, `/finance/budget-vs-actual`, `/finance/budgets`, `/finance/budgets/{budget_id}` … |
| `cash.py` | 4 | 367 | `/cash-transactions`, `/cash-transactions/summary`, `/cash-transactions/{txn_id}/void` |
| `cash_account_cutover.py` | 5 | 94 | `/usulan`, `/usulan/{usulan_id}/setujui`, `/usulan/{usulan_id}/tolak`, `/{entity_id}/pratinjau`, `/{entity_id}/siapkan` |
| `cash_advances.py` | 27 | 258 | `/cash-advance-settlements`, `/cash-advance-settlements/reimburse-payables`, `/cash-advance-settlements/{stl_id}`, `/cash-advance-settlements/{stl_id}/approve`, `/cash-advance-settlements/{stl_id}/attachments`, `/cash-advance-settlements/{stl_id}/attachments/{att_id}` … |
| `cash_counts.py` | 6 | 146 | `/karyawan`, `/{count_id}`, `/{count_id}/approve`, `/{count_id}/batal`, `/{count_id}/pelunasan`, `/{count_id}/reject` |
| `cash_holdings.py` | 7 | 132 | `/cash-deposits`, `/cash-deposits/{dep_id}/cancel`, `/cash-deposits/{dep_id}/receive`, `/cash-deposits/{dep_id}/reject`, `/cash-holdings`, `/cash-holdings/me/summary` |
| `cash_out_requests.py` | 5 | 108 | `/batas`, `/{pengajuan_id}`, `/{pengajuan_id}/approve`, `/{pengajuan_id}/cancel`, `/{pengajuan_id}/reject` |
| `cash_vouchers.py` | 6 | 119 | `/calon`, `/kas/{cash_id}`, `/mutasi/{line_id}`, `/{voucher_id}`, `/{voucher_id}/batal` |
| `categories.py` | 5 | 210 | `/product-categories`, `/product-categories/{category_id}`, `/product-motifs` |
| `client_dataset.py` | 6 | 60 | `/batches`, `/batches/{batch_id}`, `/batches/{batch_id}/commit`, `/batches/{batch_id}/rollback`, `/template`, `/upload` |
| `closing.py` | 8 | 215 | `/finance/closing`, `/finance/closing/checklist`, `/finance/closing/close`, `/finance/closing/preview`, `/finance/closing/status`, `/finance/closing/wip-makloon` … |
| `color_library.py` | 16 | 241 | `/color-library`, `/color-library/customer-colors`, `/color-library/customer-colors/{customer_id}/card`, `/color-library/nearest`, `/color-library/pencocokan`, `/color-library/supplier-variants` … |
| `config.py` | 12 | 673 | `/effective`, `/explain`, `/health`, `/history`, `/layers`, `/registry` … |
| `consolidation.py` | 7 | 142 | `/consolidation/sync-g6`, `/finance/consolidation/eliminations`, `/finance/consolidation/eliminations/sync-from-pairs`, `/finance/consolidation/eliminations/{elim_id}`, `/finance/consolidation/ic-candidates`, `/finance/consolidation/summary` |
| `contra_bons.py` | 27 | 432 | `/contra-bons`, `/contra-bons/bank-line-candidates/{line_id}`, `/contra-bons/exchange-schedules`, `/contra-bons/meta`, `/contra-bons/prepare`, `/contra-bons/run-reminder` … |
| `costing.py` | 2 | 37 | `/wac`, `/wac/{product_id}` |
| `credit_desk.py` | 9 | 235 | `/credit-desk`, `/credit-desk/summary`, `/customers/{customer_id}/exposure`, `/customers/{customer_id}/net-position`, `/customers/{customer_id}/reminder-text`, `/customers/{customer_id}/statement` … |
| `credit_profiles.py` | 5 | 146 | `/credit-profile-requests`, `/credit-profile-requests/{request_id}/cancel`, `/credit-profile-requests/{request_id}/decision`, `/customers/{customer_id}/credit-profile`, `/customers/{customer_id}/credit-profile-requests` |
| `crm.py` | 28 | 640 | `/collection-reminders`, `/collection-reminders/mark`, `/collection-worklist`, `/credit-gate-rejections`, `/credit-gate-rejections/{rejection_id}`, `/credit-override-reasons` … |
| `crm_omnichannel.py` | 11 | 224 | `/crm/interactions`, `/crm/interactions/{intx_id}`, `/crm/leads`, `/crm/leads/board`, `/crm/leads/{lead_id}`, `/crm/leads/{lead_id}/convert` … |
| `customer_addresses.py` | 6 | 222 | `/customers/{customer_id}/addresses`, `/customers/{customer_id}/addresses/{address_id}`, `/customers/{customer_id}/addresses/{address_id}/archive`, `/customers/{customer_id}/addresses/{address_id}/billing`, `/customers/{customer_id}/addresses/{address_id}/primary`, `/customers/{customer_id}/addresses/{address_id}/restore` |
| `customer_balances.py` | 3 | 99 | `/ar/balances/rebuild`, `/customers/{customer_id}/balance`, `/customers/{customer_id}/billing-schedule` |
| `customer_card_lists.py` | 10 | 132 | `/customers/{customer_id}/card/cases`, `/customers/{customer_id}/card/invoices`, `/customers/{customer_id}/card/orders`, `/customers/{customer_id}/card/penalties`, `/customers/{customer_id}/card/prices`, `/customers/{customer_id}/card/products` … |
| `customer_claims.py` | 4 | 78 | `/customer-claims`, `/customer-claims/{request_id}/cancel`, `/customer-claims/{request_id}/decide`, `/customers/{customer_id}/claim-requests` |
| `customer_dormancy.py` | 3 | 73 | `/customer-dormancy-cases`, `/customer-dormancy-cases/{case_id}/decide`, `/customers/{customer_id}/dormancy-case` |
| `customer_feedback.py` | 5 | 93 | `/customer-feedback`, `/customer-feedback/meta`, `/customer-feedback/summary`, `/customer-feedback/{fb_id}` |
| `customer_movement.py` | 3 | 70 | `/moves`, `/stores`, `/summary` |
| `customer_picker.py` | 1 | 29 | `/customer-picker` |
| `customer_prices.py` | 10 | 294 | `/customer-prices`, `/customer-prices/export`, `/customer-prices/floor`, `/customer-prices/import`, `/customer-prices/pelanggan`, `/customer-prices/purchase-history` … |
| `customer_verification.py` | 4 | 104 | `/customers/{customer_id}/verification`, `/customers/{customer_id}/verification/decide`, `/customers/{customer_id}/verification/photo` |
| `customers.py` | 5 | 216 | `/customers`, `/customers/{customer_id}`, `/customers/{customer_id}/merge`, `/customers/{customer_id}/merge-preview` |
| `cutting.py` | 5 | 79 | `/desk`, `/locations`, `/locations/{wid}`, `/orders/{order_id}/receive`, `/tasks/{task_id}/receive` |
| `cycle_count.py` ⚠️>800 | 14 | 907 | `/cycle-count/sessions`, `/cycle-count/sessions/{session_id}`, `/cycle-count/sessions/{session_id}/approve`, `/cycle-count/sessions/{session_id}/reject`, `/cycle-count/sessions/{session_id}/reopen`, `/cycle-count/sessions/{session_id}/roll-finalize` … |
| `dasbor_penjualan.py` | 6 | 136 | `/dokumen`, `/opsi`, `/rincian`, `/ringkasan`, `/tren`, `/unduh` |
| `dashboard.py` | 1 | 183 | `/dashboard` |
| `data_hygiene.py` | 9 | 86 | `/data-hygiene/location/{collection}/{doc_id}`, `/data-hygiene/log`, `/data-hygiene/log/{log_id}/revert`, `/data-hygiene/preview`, `/data-hygiene/run`, `/data-hygiene/summary` … |
| `deliveries.py` | 9 | 144 | `/whatsapp/recipient/{doc_type}/{source_id}`, `/whatsapp/rules`, `/whatsapp/rules/{rule_id}`, `/whatsapp/send`, `/whatsapp/settings`, `/{doc_type}/{source_id}` |
| `design_gallery.py` | 18 | 392 | `/design-gallery`, `/design-gallery-ai/status`, `/design-gallery-products/unlink`, `/design-gallery/{gallery_id}`, `/design-gallery/{gallery_id}/ai-illustrate`, `/design-gallery/{gallery_id}/autotag` … |
| `design_requests.py` | 19 | 397 | `/design-requests`, `/design-requests-for-so/{so_id}`, `/design-requests/meta`, `/design-requests/{req_id}`, `/design-requests/{req_id}/approve`, `/design-requests/{req_id}/assign` … |
| `design_studio.py` | 22 | 303 | `/design-gallery/{gallery_id}/feedback`, `/design-gallery/{gallery_id}/files-kind/{kind}`, `/design-gallery/{gallery_id}/history`, `/design-gallery/{gallery_id}/lifecycle/activate`, `/design-gallery/{gallery_id}/lifecycle/approve`, `/design-gallery/{gallery_id}/lifecycle/archive` … |
| `doc_numbering.py` | 3 | 103 | `/preview`, `/{kind}` |
| `documents.py` | 12 | 441 | `/document-templates`, `/document-templates/{template_id}/preview`, `/documents/barcode`, `/documents/kejadian/{doc_type}/{doc_id}`, `/documents/ref-types`, `/documents/refs/backfill` … |
| `ekatalog.py` | 6 | 150 | `/barang`, `/pilihan`, `/{katalog_id}`, `/{katalog_id}/cabut`, `/{katalog_id}/pdf`, `/{katalog_id}/perbarui` |
| `ekatalog_publik.py` | 3 | 86 | `/katalog/{token}`, `/katalog/{token}/foto/{kunci}`, `/katalog/{token}/jejak` |
| `entities.py` | 14 | 342 | `/entities`, `/entities/count`, `/entities/{entity_id}`, `/entities/{entity_id}/archive`, `/entities/{entity_id}/audit`, `/entities/{entity_id}/deactivation-impact` … |
| `entity_masters.py` | 7 | 116 | `/entity-masters`, `/entity-masters/{kind}`, `/entity-masters/{kind}/effective`, `/entity-masters/{kind}/{row_id}`, `/entity-masters/{kind}/{row_id}/override` |
| `enums.py` | 4 | 107 | `/enums`, `/enums/stage-transitions`, `/enums/stage-transitions/validate`, `/enums/{name}` |
| `esign.py` | 4 | 98 | `/request`, `/signatures/{doc_type}/{source_id}`, `/verify`, `/verify/{code}` |
| `etalase.py` | 7 | 154 | `/bagian`, `/bagian/{bagian_id}`, `/barang/{product_id}`, `/urutan` |
| `expense_bills.py` | 6 | 73 | `/expense-bills`, `/expense-bills/meta`, `/expense-bills/ongkir-belum-dibayar`, `/expense-bills/{bill_id}`, `/expense-bills/{bill_id}/approve` |
| `expense_vendors.py` | 8 | 145 | `/expense-vendors`, `/expense-vendors/meta`, `/expense-vendors/{vendor_id}`, `/suppliers/{supplier_id}/vendor-kind`, `/suppliers/{supplier_id}/vendor-kind/preview` |
| `export_center.py` | 16 | 436 | `/coverage`, `/datasets`, `/jobs`, `/jobs/{job_id}`, `/jobs/{job_id}/download`, `/jobs/{job_id}/retry` … |
| `fabric_type_master.py` | 2 | 31 | `/master/fabric-types` |
| `finance_analytics.py` | 4 | 158 | `/finance/cashflow-forecast`, `/finance/profitability`, `/finance/profitability/export.xlsx`, `/finance/tower` |
| `finance_bi.py` | 1 | 36 | `/finance/bi` |
| `finance_cases.py` | 15 | 252 | `/finance-cases`, `/finance-cases/playbooks`, `/finance-cases/policy`, `/finance-cases/reasons`, `/finance-cases/scan`, `/finance-cases/stats` … |
| `financial_statements.py` | 8 | 294 | `/finance/balance-sheet`, `/finance/balance-sheet/export.csv`, `/finance/cash-flow`, `/finance/cash-flow/export.csv`, `/finance/equity-changes`, `/finance/equity-changes/export.csv` … |
| `fixed_assets.py` | 16 | 380 | `/fixed-assets`, `/fixed-assets/meta`, `/fixed-assets/run-depreciation`, `/fixed-assets/schedule-preview`, `/fixed-assets/summary`, `/fixed-assets/{asset_id}` … |
| `fulfillment.py` | 3 | 61 | `/fulfillment/wizard/{so_id}`, `/fulfillment/wizard/{so_id}/create-interco`, `/fulfillment/wizard/{so_id}/create-pr` |
| `fund_transfers.py` | 4 | 99 | `/{transfer_id}`, `/{transfer_id}/approve`, `/{transfer_id}/cancel`, `/{transfer_id}/receive` |
| `gl.py` | 25 | 562 | `/gl/accounts`, `/gl/accounts/{code}`, `/gl/accounts/{code}/ledger`, `/gl/cash-accounts`, `/gl/consolidation`, `/gl/inventory-drift-explain` … |
| `gl_mappings.py` | 5 | 88 | `/gl/account-mappings`, `/gl/account-mappings/history`, `/gl/account-mappings/{key}`, `/gl/account-mappings/{key}/candidates`, `/gl/account-mappings/{key}/reset` |
| `goods_receipts.py` | 39 | 347 | `/goods-receipts`, `/goods-receipts/arrival`, `/goods-receipts/arrival-candidates`, `/goods-receipts/dn-profiles`, `/goods-receipts/dn-profiles/{partner_id}`, `/goods-receipts/doc-variance` … |
| `gr_ir.py` | 2 | 47 | `/finance/gr-ir`, `/finance/gr-ir/{po_id}/clear` |
| `grade_master.py` | 4 | 65 | `/master/grades`, `/master/grades/{code}`, `/master/grades/{code}/active` |
| `handheld.py` | 36 | 605 | `/batches`, `/device/config`, `/devices`, `/devices/{device_id}/activity`, `/devices/{device_id}/enable`, `/devices/{device_id}/profile` … |
| `harga_pokok.py` | 6 | 95 | `/harga-pokok`, `/harga-pokok/ringkas`, `/harga-pokok/riwayat`, `/harga-pokok/roll`, `/harga-pokok/{doc_id}/batal` |
| `home.py` | 5 | 122 | `/admin`, `/finance`, `/manager`, `/sales`, `/warehouse` |
| `hp_gudang.py` | 2 | 35 | `/wms/hp/kartu-roll`, `/wms/hp/ringkas` |
| `hr.py` | 14 | 545 | `/hr/employees`, `/hr/employees/me`, `/hr/employees/{employee_id}`, `/hr/employees/{employee_id}/360`, `/hr/org-units`, `/hr/org-units/tree` … |
| `hr_analytics.py` | 1 | 23 | `/hr/analytics/summary` |
| `hr_attendance.py` | 22 | 613 | `/hr/attendance`, `/hr/attendance/clock-in`, `/hr/attendance/clock-out`, `/hr/attendance/import`, `/hr/attendance/ingest`, `/hr/attendance/manual` … |
| `hr_compensation.py` | 8 | 160 | `/hr/assignments/{row_id}/approve`, `/hr/assignments/{row_id}/reject`, `/hr/compensation/{row_id}/approve`, `/hr/compensation/{row_id}/cancel`, `/hr/compensation/{row_id}/reject`, `/hr/employees/{employee_id}/assignments` … |
| `hr_kpi.py` | 5 | 107 | `/hr/kpi`, `/hr/kpi/me`, `/hr/kpi/{kpi_id}` |
| `hr_leave.py` | 18 | 290 | `/hr/leave-balance/me`, `/hr/leave-balances`, `/hr/leave-balances/set`, `/hr/leave-calendar`, `/hr/leave-requests`, `/hr/leave-requests/me` … |
| `hr_pay_rules.py` | 6 | 157 | `/hr/employees/{employee_id}/tax-opening`, `/hr/holidays`, `/hr/holidays/{holiday_id}`, `/hr/payroll/overtime-impact` |
| `hr_payroll.py` | 32 | 550 | `/hr/payroll/components`, `/hr/payroll/components/{comp_id}`, `/hr/payroll/inputs`, `/hr/payroll/inputs/{input_id}/approve`, `/hr/payroll/inputs/{input_id}/cancel`, `/hr/payroll/pay-accounts` … |
| `hr_tracking.py` | 12 | 272 | `/hr/field-tracks`, `/hr/field-tracks/latest`, `/hr/visits`, `/hr/visits/check-in`, `/hr/visits/me`, `/hr/visits/mine` … |
| `inbound_receiving.py` | 6 | 367 | `/inbound/filter-options`, `/inbound/tasks`, `/inbound/tasks/{task_id}/complete`, `/inbound/tasks/{task_id}/escalate`, `/inbound/tasks/{task_id}/resolve-escalation`, `/inbound/tasks/{task_id}/scan-receive` |
| `inbound_receiving_extra.py` | 7 | 339 | `/inbound/po/{po_id}/receiving-goods-document`, `/inbound/qc/queue`, `/inbound/tasks/{task_id}/inspection-request`, `/inbound/tasks/{task_id}/preview-uom`, `/inbound/tasks/{task_id}/qc-decision`, `/inbound/tasks/{task_id}/uom-options` … |
| `inbound_scan_label.py` | 9 | 264 | `/inbound/rolls/{roll_id}/confirm-measure`, `/inbound/rolls/{roll_id}/putaway`, `/inbound/rolls/{roll_id}/scan`, `/inbound/rolls/{roll_id}/tag`, `/inbound/scan-label/stats`, `/inbound/tasks/{task_id}/scan-label` … |
| `incentive.py` | 28 | 559 | `/achievement`, `/achievement/export`, `/achievement/sources`, `/components`, `/components/{component_id}`, `/definitions/current` … |
| `incentive_rates.py` | 13 | 317 | `/incentive-rates`, `/incentive-rates/articles`, `/incentive-rates/articles/{template_id}/variants`, `/incentive-rates/bulk`, `/incentive-rates/categories`, `/incentive-rates/export` … |
| `initial_registration.py` | 22 | 357 | `/registration/freeze`, `/registration/sessions`, `/registration/sessions/{sid}`, `/registration/sessions/{sid}/approve`, `/registration/sessions/{sid}/approve-count`, `/registration/sessions/{sid}/bins` … |
| `input_tax.py` | 6 | 238 | `/input-tax-invoices`, `/input-tax-invoices/eligible-bills`, `/input-tax-invoices/{fpm_id}`, `/input-tax-invoices/{fpm_id}/cancel`, `/tax/vat-summary` |
| `inspections.py` | 25 | 662 | `/inspections`, `/inspections/export`, `/inspections/hp/ringkas`, `/inspections/meta`, `/inspections/meta/ref-docs`, `/inspections/qc-4point` … |
| `integrations.py` | 8 | 172 | `/admin/integrations`, `/admin/integrations/gemini/test`, `/admin/integrations/openai/test`, `/admin/integrations/whatsapp`, `/admin/integrations/whatsapp/adopt`, `/admin/integrations/whatsapp/test` |
| `interco.py` | 39 | 640 | `/interco/accounts`, `/interco/accounts/{from_entity_id}/{to_entity_id}`, `/interco/accounts/{payer_entity_id}/{payee_entity_id}/remind`, `/interco/contracts`, `/interco/margin-by-product`, `/interco/margin-report` … |
| `interco_charges.py` | 3 | 72 | `/interco/charges`, `/interco/charges/{charge_id}`, `/interco/charges/{charge_id}/settle` |
| `interco_loans.py` | 8 | 148 | `/interco/loans`, `/interco/loans/meta`, `/interco/loans/{loan_id}`, `/interco/loans/{loan_id}/cancel`, `/interco/loans/{loan_id}/disburse`, `/interco/loans/{loan_id}/repay` … |
| `interco_prices.py` | 5 | 76 | `/interco/prices/access`, `/interco/prices/bulk`, `/interco/prices/missing`, `/interco/prices/request`, `/interco/prices/summary` |
| `internal_requests.py` | 9 | 235 | `/internal-requests`, `/internal-requests-availability/{product_id}`, `/internal-requests/meta`, `/internal-requests/{req_id}`, `/internal-requests/{req_id}/cancel`, `/internal-requests/{req_id}/convert` … |
| `inventory.py` ⚠️>800 | 26 | 1087 | `/history/{product_id}`, `/inventory/adaptasi/status`, `/inventory/balances`, `/inventory/cut-children-unverified`, `/inventory/initial-stock`, `/inventory/low-stock-summary` … |
| `invoices.py` | 2 | 31 | `/invoices`, `/sales-orders/{order_id}/invoices` |
| `katalog.py` | 2 | 53 | `/products/katalog`, `/products/katalog/saringan` |
| `kerja.py` | 11 | 212 | `/berkas/{pesan_id}/{berkas_id}`, `/kanal`, `/kanal/pilihan`, `/kanal/{kanal_id}`, `/kotak`, `/obrolan/{tipe}/{ruang_id}` … |
| `kontrol.py` | 1 | 35 | `/aturan` |
| `label_printer.py` | 2 | 152 | `/labels/generate`, `/labels/preview` |
| `landed_cost.py` | 10 | 492 | `/landed-costs`, `/landed-costs/payables/summary`, `/landed-costs/{voucher_id}`, `/landed-costs/{voucher_id}/approve`, `/landed-costs/{voucher_id}/cancel`, `/landed-costs/{voucher_id}/pay` … |
| `live.py` | 2 | 45 | `/live`, `/live/status` |
| `logistics.py` | 27 | 451 | `/dashboard`, `/deliveries`, `/deliveries/{delivery_id}`, `/deliveries/{delivery_id}/manifest`, `/deliveries/{delivery_id}/photos`, `/deliveries/{delivery_id}/photos/{photo_id}` … |
| `logistik_ekspedisi.py` | 2 | 54 | `/resi`, `/sampai` |
| `logistik_ongkir.py` | 10 | 160 | `/rancang`, `/{biaya_id}`, `/{biaya_id}/batal`, `/{biaya_id}/kas-kecil`, `/{biaya_id}/lampiran`, `/{biaya_id}/lampiran/{bukti_id}` … |
| `logistik_rencana.py` | 21 | 321 | `/ekspedisi`, `/ekspedisi/{ekspedisi_id}`, `/kendaraan`, `/perjalanan`, `/perjalanan/{perjalanan_id}`, `/perjalanan/{perjalanan_id}/batal` … |
| `lots.py` | 16 | 332 | `/lots`, `/lots/identity-trace`, `/lots/merge`, `/lots/settings`, `/lots/stats`, `/lots/unassigned-rolls` … |
| `makloon_daftar_kirim.py` | 8 | 141 | `/makloon-orders/{mko_id}/steps/{seq}/issue-plan`, `/makloon-orders/{mko_id}/steps/{seq}/issue-plan/approve`, `/makloon-orders/{mko_id}/steps/{seq}/issue-plan/cancel`, `/makloon-orders/{mko_id}/steps/{seq}/issue-plan/check/cancel`, `/makloon-orders/{mko_id}/steps/{seq}/issue-plan/check/override`, `/makloon-orders/{mko_id}/steps/{seq}/issue-plan/issue` … |
| `makloon_hasil.py` | 9 | 171 | `/makloon-hasil/aturan`, `/makloon-hasil/aturan/riwayat`, `/makloon-hasil/aturan/{rule_id}/batal`, `/makloon-hasil/realisasi`, `/makloon-perkiraan`, `/makloon-perkiraan/berjalan` … |
| `makloon_orders.py` | 39 | 730 | `/makloon-orders`, `/makloon-orders/chain-check`, `/makloon-orders/claims`, `/makloon-orders/claims/stats`, `/makloon-orders/estimate`, `/makloon-orders/material-po/candidates` … |
| `makloon_wip.py` | 7 | 133 | `/makloon-wip`, `/makloon-wip/rantai-artikel/{product_id}`, `/makloon-wip/rantai/{mko_id}`, `/makloon-wip/{mko_id}/progress`, `/makloon-wip/{mko_id}/progress/{note_id}/lampiran/{att_id}`, `/makloon-wip/{mko_id}/steps/{seq}/progress` … |
| `makloons.py` | 6 | 229 | `/makloons`, `/makloons/{makloon_id}`, `/makloons/{makloon_id}/scorecard` |
| `manual_issue.py` | 7 | 195 | `/inventory/manual-issues`, `/inventory/manual-issues/roll-lookup`, `/inventory/manual-issues/{issue_id}`, `/inventory/manual-issues/{issue_id}/cancel`, `/inventory/manual-issues/{issue_id}/post` |
| `manual_receipt.py` | 6 | 195 | `/inventory/manual-receipts`, `/inventory/manual-receipts/{receipt_id}`, `/inventory/manual-receipts/{receipt_id}/cancel`, `/inventory/manual-receipts/{receipt_id}/post` |
| `manual_receipt_import.py` | 3 | 48 | `/inventory/manual-receipts/import/confirm`, `/inventory/manual-receipts/import/preview`, `/inventory/manual-receipts/import/template` |
| `marketing.py` | 34 | 570 | `/marketing/accounts`, `/marketing/accounts/{aid}`, `/marketing/assets`, `/marketing/calendar.pdf`, `/marketing/campaigns`, `/marketing/campaigns/budget-summary` … |
| `master_governance.py` | 13 | 142 | `/master-governance/batches`, `/master-governance/batches/{batch_id}/rollback`, `/master-governance/cleanup/apply`, `/master-governance/cleanup/batches`, `/master-governance/cleanup/batches/{batch_id}`, `/master-governance/cleanup/batches/{batch_id}/rollback` … |
| `movement_report.py` | 4 | 84 | `/inventory/movement-report/check`, `/inventory/movement-report/rows`, `/inventory/movement-report/summary`, `/inventory/stock-card` |
| `notifications.py` | 5 | 125 | `/notifications`, `/notifications/generate`, `/notifications/read-all`, `/notifications/unread-count`, `/notifications/{notification_id}/read` |
| `ocr_samples.py` | 7 | 89 | `/from-grn/{grn_id}`, `/runs`, `/runs/{run_id}`, `/{sample_id}`, `/{sample_id}/files/{page}` |
| `order_changes.py` | 6 | 93 | `/sales-orders/{order_id}/change-context`, `/sales-orders/{order_id}/change-preview`, `/sales-orders/{order_id}/changes`, `/sales-orders/{order_id}/versi`, `/sales-orders/{order_id}/versi-approval`, `/sales-orders/{order_id}/versi-approval/{approval_id}/cabut` |
| `outbound_picking.py` | 22 | 799 | `/outbound/filter-options`, `/outbound/loading-check/{session_id}/cancel`, `/outbound/loading-check/{session_id}/complete`, `/outbound/loading-check/{session_id}/scan`, `/outbound/loading-check/{session_id}/scan-label`, `/outbound/loading-check/{session_id}/scan-roll` … |
| `outbound_picking_extra.py` | 5 | 102 | `/outbound/so/{order_id}/loading-check/minta-izin`, `/outbound/so/{order_id}/surat-jalan`, `/shipments`, `/shipments/loads`, `/shipments/{shipment_id}/surat-jalan` |
| `payment_methods.py` | 2 | 47 | `/payment-methods`, `/sales-orders/{order_id}/payment-instruction` |
| `payment_plans.py` | 15 | 355 | `/customers/{customer_id}/penalty-policy`, `/payment-plans`, `/payment-plans/by-doc/{doc_type}/{doc_id}`, `/payment-plans/meta`, `/payment-plans/preview`, `/payment-plans/{plan_id}` … |
| `payment_reports.py` | 8 | 270 | `/customers/{customer_id}/payment-reports`, `/payment-reports/{report_id}/attachments`, `/payment-reports/{report_id}/attachments/{att_id}`, `/payment-reports/{report_id}/terima`, `/payment-reports/{report_id}/tolak`, `/sales-orders/{order_id}/payment-reports` |
| `payment_variance.py` | 8 | 216 | `/payment-variances`, `/payment-variances/assess`, `/payment-variances/meta`, `/payment-variances/pending`, `/payment-variances/receipt/{receipt_id}`, `/payment-variances/receipt/{receipt_id}/decide` … |
| `pdf.py` | 12 | 419 | `/branding/{entity_id}`, `/branding/{entity_id}/identity`, `/doc-types`, `/documents/{doc_type}`, `/preview`, `/render/{doc_type}/{source_id}` … |
| `pegging.py` | 3 | 135 | `/inventory/rolls/{roll_id}/earmark`, `/pegging/rolls` |
| `pembatalan.py` | 2 | 46 | `/{jenis}/{doc_id}` |
| `penjualan_saya.py` | 5 | 121 | `/outstanding`, `/pesanan`, `/retur`, `/retur-belum-kembali`, `/ringkasan` |
| `penyimpanan_foto.py` | 6 | 87 | `/admin/integrations/penyimpanan-foto`, `/admin/integrations/penyimpanan-foto/aktif`, `/admin/integrations/penyimpanan-foto/kosongkan`, `/admin/integrations/penyimpanan-foto/pindahkan`, `/admin/integrations/penyimpanan-foto/uji` |
| `period_unlocks.py` | 6 | 130 | `/finance/period-unlocks`, `/finance/period-unlocks/active`, `/finance/period-unlocks/reclose-expired`, `/finance/period-unlocks/{plu_id}/approve`, `/finance/period-unlocks/{plu_id}/reject` |
| `perkiraan_selesai.py` | 1 | 54 | `/perkiraan-selesai/{jenis}/{dok_id}` |
| `petty_expenses.py` | 11 | 202 | `/aturan`, `/{doc_id}`, `/{doc_id}/anulir`, `/{doc_id}/approve`, `/{doc_id}/batal`, `/{doc_id}/catat` … |
| `petty_float.py` | 2 | 71 | `/{account_id}`, `/{account_id}/isi-ulang` |
| `po_board.py` | 2 | 90 | `/purchase-orders/board`, `/purchase-orders/{po_id}/stage` |
| `pos.py` | 8 | 142 | `/pos/best-sellers`, `/pos/featured`, `/pos/frequently-bought-together`, `/pos/highlights-config`, `/pos/recommendations`, `/pos/sections` … |
| `posting_failures.py` | 4 | 123 | `/finance/posting-failures`, `/finance/posting-failures/count`, `/finance/posting-failures/niat_transaksi/{niat_id}/batalkan`, `/finance/posting-failures/{kind}/{doc_id}/retry` |
| `price_approvals.py` | 15 | 554 | `/price-approvals`, `/price-approvals/effective`, `/price-approvals/hint`, `/price-approvals/stats/summary`, `/price-approvals/{approval_id}`, `/price-approvals/{approval_id}/approve` … |
| `pricelist.py` | 9 | 213 | `/pricelist`, `/pricelist/export`, `/pricelist/impor`, `/pricelist/import`, `/pricelist/override/{product_id}`, `/pricelist/records` … |
| `process_recipes.py` | 5 | 147 | `/process-recipes`, `/process-recipes/forecast`, `/process-recipes/{recipe_id}` |
| `product_media.py` | 9 | 191 | `/product-catalog/meta`, `/products/{product_id}/catalog-relations`, `/products/{product_id}/media`, `/products/{product_id}/media/from-design`, `/products/{product_id}/media/generate-mockup`, `/products/{product_id}/media/{media_id}` … |
| `product_routes.py` | 8 | 112 | `/product-routes/chain-gaps`, `/product-routes/step-options`, `/product-routes/{route_id}`, `/product-routes/{route_id}/primary`, `/product-templates/{template_id}/routes`, `/product-templates/{template_id}/routes/suggest` … |
| `product_templates.py` | 8 | 140 | `/product-templates`, `/product-templates/kode-pratinjau`, `/product-templates/{template_id}`, `/product-templates/{template_id}/generate-variants`, `/product-templates/{template_id}/summary` |
| `product_traceability.py` | 1 | 255 | `/products/{product_id}/purchase-history` |
| `production.py` | 12 | 243 | `/production/boms`, `/production/boms/{bom_id}`, `/production/summary`, `/production/work-orders`, `/production/work-orders/{wo_id}`, `/production/work-orders/{wo_id}/cancel` … |
| `products.py` | 8 | 581 | `/products`, `/products/sales-owners`, `/products/{product_id}`, `/products/{product_id}/hpp-perkiraan`, `/products/{product_id}/stock-breakdown` |
| `purchase_orders.py` ⚠️>800 | 10 | 896 | `/purchase-orders`, `/purchase-orders/resolve-sourcing`, `/purchase-orders/status-counts`, `/purchase-orders/{po_id}`, `/purchase-orders/{po_id}/amend`, `/purchase-orders/{po_id}/approve` … |
| `purchase_orders_extra.py` | 12 | 326 | `/po-variance-tasks`, `/po-variance-tasks/{task_id}/decide`, `/purchase-orders/blanket`, `/purchase-orders/supplier-tax`, `/purchase-orders/{blanket_id}/call-off`, `/purchase-orders/{blanket_id}/close-contract` … |
| `purchase_requisitions.py` | 17 | 312 | `/material-reservations`, `/purchase-requisitions`, `/purchase-requisitions/eligible-suppliers`, `/purchase-requisitions/merge-suggestions`, `/purchase-requisitions/realize-many`, `/purchase-requisitions/reorder-suggestions` … |
| `purchase_returns.py` | 22 | 468 | `/purchase-returns`, `/purchase-returns/price`, `/purchase-returns/source-rolls`, `/purchase-returns/status-counts`, `/purchase-returns/{return_id}`, `/purchase-returns/{return_id}/approve` … |
| `push.py` | 5 | 87 | `/push/public-key`, `/push/status`, `/push/subscribe`, `/push/test`, `/push/unsubscribe` |
| `putaway_orders.py` | 15 | 292 | `/putaway-orders`, `/putaway-orders/auto-draft`, `/putaway-orders/suggest`, `/putaway-orders/verify-labels`, `/putaway-orders/{order_id}`, `/putaway-orders/{order_id}/arrival-trips` … |
| `qc_inspection.py` | 10 | 207 | `/inbound/qc/tasks/{task_id}/plan`, `/inbound/qc/tasks/{task_id}/rolls`, `/inbound/rolls/{roll_id}/inspect`, `/inventory/rolls/{roll_id}/grade-history`, `/inventory/rolls/{roll_id}/grade-override`, `/inventory/rolls/{roll_id}/hold` … |
| `qc_pesanan.py` | 2 | 51 | `/sales-orders/{order_id}/qc-request` |
| `recurring_templates.py` | 14 | 149 | `/recurring-bills`, `/recurring-bills/{tid}`, `/recurring-bills/{tid}/end`, `/recurring-bills/{tid}/pause`, `/recurring-bills/{tid}/resume`, `/recurring-journals` … |
| `reimbursements.py` | 13 | 233 | `/aturan`, `/karyawan`, `/{doc_id}`, `/{doc_id}/ajukan`, `/{doc_id}/anulir`, `/{doc_id}/approve` … |
| `rencana_kirim.py` | 2 | 64 | `/sales-orders/{order_id}/rencana-kirim` |
| `repair_orders.py` | 14 | 277 | `/inventory/rolls/{roll_id}/repairs`, `/repair-orders`, `/repair-orders/candidate-rolls`, `/repair-orders/target-products`, `/repair-orders/{ro_id}`, `/repair-orders/{ro_id}/cancel` … |
| `reporting.py` | 6 | 353 | `/reports/order-velocity`, `/reports/reservation-funnel`, `/reports/stock-aging`, `/reports/summary`, `/reports/top-customers`, `/reports/warehouse-utilization` |
| `restock_sources.py` | 3 | 38 | `/product-templates/{template_id}/restock-source`, `/restock-sources` |
| `return_claims.py` | 5 | 147 | `/sales-returns-claims`, `/sales-returns-claims/{claim_id}`, `/sales-returns-claims/{claim_id}/cancel`, `/sales-returns-claims/{claim_id}/check`, `/sales-returns-claims/{claim_id}/forward` |
| `return_disposition.py` | 8 | 150 | `/return-dispositions/inbox`, `/return-dispositions/summary`, `/sales-returns/{return_id}/disposition`, `/sales-returns/{return_id}/disposition/internal`, `/sales-returns/{return_id}/disposition/photos`, `/sales-returns/{return_id}/disposition/photos/{att_id}` … |
| `return_manifests.py` | 10 | 237 | `/sales-returns-manifests`, `/sales-returns-manifests/{manifest_id}`, `/sales-returns-manifests/{manifest_id}/cancel`, `/sales-returns-manifests/{manifest_id}/cost`, `/sales-returns-manifests/{manifest_id}/dispatch`, `/sales-returns-manifests/{manifest_id}/receive` … |
| `return_policies.py` | 7 | 250 | `/return-policies/supplier-deadlines`, `/sales-return-policies`, `/sales-return-policies/eligibility`, `/sales-return-policies/{policy_id}` |
| `rfid.py` ⚠️>800 | 51 | 1009 | `/rfid/cycle-count/start`, `/rfid/cycle-count/{session_id}/complete`, `/rfid/cycle-counts`, `/rfid/cycle-counts/{cc_id}`, `/rfid/device-health`, `/rfid/device-jobs/pending` … |
| `rfid_printers.py` | 25 | 514 | `/rfid/device-jobs/claim`, `/rfid/device-jobs/{job_id}/attempts/{attempt_id}`, `/rfid/device-jobs/{job_id}/attempts/{attempt_id}/renew`, `/rfid/device-jobs/{job_id}/attempts/{attempt_id}/results`, `/rfid/device-jobs/{job_id}/attempts/{attempt_id}/start`, `/rfid/label-dokumen` … |
| `rfid_v2.py` | 12 | 257 | `/rfid/v2/device/config`, `/rfid/v2/device/gate-state`, `/rfid/v2/device/telemetry`, `/rfid/v2/events`, `/rfid/v2/ops/devices/{device_id}`, `/rfid/v2/ops/devices/{device_id}/config` … |
| `rfid_v2_ops.py` | 13 | 209 | `/rfid/v2/ops/devices/{device_id}/config-versions`, `/rfid/v2/ops/devices/{device_id}/gate-latch/acknowledge`, `/rfid/v2/ops/devices/{device_id}/gate-parameters`, `/rfid/v2/ops/devices/{device_id}/health`, `/rfid/v2/ops/devices/{device_id}/protocol`, `/rfid/v2/ops/devices/{device_id}/radio` … |
| `rfid_v2_review.py` | 13 | 220 | `/rfid/v2/ops/crossings`, `/rfid/v2/ops/crossings/move`, `/rfid/v2/ops/crossings/release`, `/rfid/v2/ops/devices/{device_id}/kiosk`, `/rfid/v2/ops/reviews`, `/rfid/v2/ops/reviews/summary` … |
| `rfq.py` | 8 | 264 | `/rfqs`, `/rfqs/{rfq_id}`, `/rfqs/{rfq_id}/award`, `/rfqs/{rfq_id}/cancel`, `/rfqs/{rfq_id}/compare`, `/rfqs/{rfq_id}/quote` … |
| `rnd.py` ⚠️>800 | 49 | 1113 | `/rnd/base-fabrics`, `/rnd/labdip-history`, `/rnd/lifecycle-board`, `/rnd/meta`, `/rnd/products/{product_id}/supplier-eligibility`, `/rnd/reports/designer-kpi` … |
| `rnd_org.py` | 3 | 70 | `/rnd/divisions`, `/rnd/divisions/members` |
| `saga_locks.py` | 4 | 301 | `/saga-locks`, `/saga-locks/{collection}/{doc_id}/inspect`, `/saga-locks/{collection}/{doc_id}/release`, `/saga-locks/{collection}/{doc_id}/resume` |
| `sales_orders.py` ⚠️>800 | 3 | 982 | `/sales-orders`, `/sales-orders/{order_id}`, `/sales-orders/{order_id}/credit-recheck` |
| `sales_orders_extra.py` ⚠️>800 | 26 | 1008 | `/sales-orders`, `/sales-orders/cancel-requests`, `/sales-orders/frequent-products`, `/sales-orders/preview-allocation`, `/sales-orders/preview-lots`, `/sales-orders/preview-roll-reconcile` … |
| `sales_p04.py` | 5 | 78 | `/customers/{customer_id}/grade-rules`, `/sales-orders/{order_id}/items/{product_id}/roll-candidates`, `/sales/keep-pending`, `/sales/stock-summary` |
| `sales_return_exceptions.py` | 15 | 286 | `/sales-returns/cutloss/simulate`, `/sales-returns/discount/simulate`, `/sales-returns/{return_id}/compensation`, `/sales-returns/{return_id}/cutloss`, `/sales-returns/{return_id}/cutloss/{ctl_id}/return-shipment`, `/sales-returns/{return_id}/cutloss/{ctl_id}/split` … |
| `sales_returns.py` ⚠️>800 | 38 | 1363 | `/credit-notes`, `/credit-notes/{cn_id}`, `/returns/chain/{doc_id}`, `/sales-returns`, `/sales-returns/eligible-orders`, `/sales-returns/meta/complaint-reasons` … |
| `sales_returns_form.py` | 3 | 77 | `/sales-returns-form`, `/sales-returns-form/pesanan/{order_id}`, `/sales-returns-form/roll` |
| `sales_returns_qc2.py` | 13 | 286 | `/sales-returns-findings`, `/sales-returns-precheck`, `/sales-returns-precheck/lookup`, `/sales-returns-precheck/meta`, `/sales-returns/{return_id}/kembalikan`, `/sales-returns/{return_id}/qc2/fates` … |
| `sample_orders.py` | 13 | 369 | `/sample-orders`, `/sample-orders/catalogue/preview`, `/sample-orders/catalogue/templates`, `/sample-orders/desk`, `/sample-orders/kinds`, `/sample-orders/limits` … |
| `sample_sales.py` | 5 | 116 | `/outbound/so/{order_id}/cut-samples`, `/outbound/tasks/{task_id}/cut-sample`, `/sample-prices`, `/sample-prices/{template_id}`, `/sample-quote` |
| `saved_views.py` | 4 | 89 | `/saved-views`, `/saved-views/{view_id}` |
| `scheduler.py` | 10 | 242 | `/scheduler/digest-preview`, `/scheduler/jobs`, `/scheduler/jobs/{job_id}/run`, `/scheduler/runs`, `/scheduler/settings`, `/scheduler/summary` … |
| `settings.py` | 5 | 96 | `/payment-terms`, `/settings`, `/settings/compute-tax`, `/settings/effective`, `/settings/evaluate-approval` |
| `so_approvals.py` | 9 | 740 | `/approvals/backlog`, `/approvals/queue`, `/approvals/queue-board/{key}`, `/sales-orders/{order_id}/approvals/{approval_id}/decide`, `/sales-orders/{order_id}/approvals/{approval_id}/evidence`, `/sales-orders/{order_id}/approvals/{approval_id}/evidence/{att_id}/download` … |
| `so_release.py` | 3 | 61 | `/sales-orders/{order_id}/approvals/{approval_id}/continue-normal-price`, `/sales-orders/{order_id}/release`, `/sales-orders/{order_id}/review-release` |
| `special_orders.py` ⚠️>800 | 32 | 1687 | `/special-orders`, `/special-orders/{order_id}`, `/special-orders/{order_id}/approve`, `/special-orders/{order_id}/convert-to-so`, `/special-orders/{order_id}/create-pr`, `/special-orders/{order_id}/create-sku` … |
| `stock_buckets.py` | 5 | 62 | `/stock/atp`, `/stock/buckets`, `/stock/holds`, `/stock/pending-so`, `/stock/wip` |
| `stock_figures.py` | 4 | 128 | `/stock/figures`, `/stock/figures/{product_id}`, `/stock/my-site` |
| `store_credit.py` | 7 | 146 | `/store-credit`, `/store-credit/adjust`, `/store-credit/balance`, `/store-credit/entries/{entry_id}/reverse`, `/store-credit/ledger`, `/store-credit/open-orders` … |
| `subledger_check.py` | 2 | 37 | `/finance/subledger-check`, `/finance/subledger-check/run` |
| `supplier_advance_cutover.py` | 5 | 95 | `/uang-muka-pemasok/pindah/{entity_id}/pratinjau`, `/uang-muka-pemasok/pindah/{entity_id}/siapkan`, `/uang-muka-pemasok/pindah/{usulan_id}/setujui`, `/uang-muka-pemasok/pindah/{usulan_id}/tolak`, `/uang-muka/terbuka` |
| `supplier_card_lists.py` | 10 | 186 | `/suppliers/{supplier_id}/card/biaya_masuk`, `/suppliers/{supplier_id}/card/kontrabon`, `/suppliers/{supplier_id}/card/pembayaran`, `/suppliers/{supplier_id}/card/penerimaan`, `/suppliers/{supplier_id}/card/po`, `/suppliers/{supplier_id}/card/retur` … |
| `supplier_contracts.py` | 13 | 298 | `/makloon-claims/recap`, `/makloon-claims/recap.xlsx`, `/makloon-partners/scorecard`, `/supplier-contracts`, `/supplier-contracts/policy`, `/supplier-contracts/resolve` … |
| `supplier_items.py` | 11 | 219 | `/supplier-items`, `/supplier-items/import`, `/supplier-items/import-file`, `/supplier-items/import-template`, `/supplier-items/lookup`, `/supplier-items/stats` … |
| `supplier_prepayments.py` | 16 | 228 | `/supplier-prepayments`, `/supplier-prepayments/meta`, `/supplier-prepayments/tersedia`, `/supplier-prepayments/{ump_id}`, `/supplier-prepayments/{ump_id}/approve`, `/supplier-prepayments/{ump_id}/attachments` … |
| `suppliers.py` | 14 | 606 | `/supplier-price-list/{entry_id}`, `/suppliers`, `/suppliers/kembar`, `/suppliers/{supplier_id}`, `/suppliers/{supplier_id}/360`, `/suppliers/{supplier_id}/price-list` … |
| `tax_center.py` | 7 | 104 | `/tax/periods`, `/tax/periods/{period}/lock`, `/tax/periods/{period}/unlock`, `/tax/pph-records`, `/tax/pph-records/{record_id}`, `/tax/summary` |
| `tax_invoices.py` | 12 | 191 | `/sales-orders/{order_id}/tax-invoice`, `/tax-invoices`, `/tax-invoices/drafts/rebuild`, `/tax-invoices/{fkt_id}`, `/tax-invoices/{fkt_id}/cancel`, `/tax-invoices/{fkt_id}/discard` … |
| `tax_remittances.py` | 0 | 221 |  |
| `todo.py` | 20 | 303 | `/people`, `/tasks`, `/tasks/{tugas_id}`, `/tasks/{tugas_id}/ambil`, `/tasks/{tugas_id}/batal`, `/tasks/{tugas_id}/buka-lagi` … |
| `transfers.py` | 16 | 721 | `/transfers`, `/transfers/roll-tertahan`, `/transfers/roll-tertahan/lepas`, `/transfers/so-options`, `/transfers/so-rolls`, `/transfers/{transfer_id}` … |
| `uom_conversions.py` | 9 | 214 | `/uom-conversions/catalog`, `/uom-conversions/check-variance`, `/uom-conversions/convert`, `/uom-conversions/rules`, `/uom-conversions/rules/{rule_id}`, `/uom-conversions/rules/{rule_id}/status` … |
| `uoms.py` | 4 | 174 | `/uoms`, `/uoms/vocab`, `/uoms/{uom_id}` |
| `users.py` | 11 | 276 | `/hr-employees-available`, `/users`, `/users/count`, `/users/manageable-roles`, `/users/{user_id}`, `/users/{user_id}/reactivate` … |
| `vehicle_logs.py` | 9 | 234 | `/vehicle-usage-logs`, `/vehicle-usage-logs/summary`, `/vehicle-usage-logs/{log_id}`, `/vehicles`, `/vehicles/{veh_id}` |
| `vendor_bills.py` ⚠️>800 | 18 | 832 | `/purchase-orders/{po_id}/billing-context`, `/vendor-bills`, `/vendor-bills/payables/by-supplier`, `/vendor-bills/payables/by-supplier/{supplier_id}`, `/vendor-bills/payables/summary`, `/vendor-bills/status-counts` … |
| `visit_plans.py` | 13 | 225 | `/follow-ups`, `/follow-ups/{follow_up_id}/done`, `/follow-ups/{follow_up_id}/reschedule`, `/sales-visits`, `/sales-visits/{visit_id}`, `/visit-plans` … |
| `warehouse_sites.py` | 6 | 91 | `/warehouse-sites`, `/warehouse-sites/seed-blueprint`, `/warehouse-sites/{site_id}`, `/warehouse-sites/{site_id}/receiving` |
| `warehouses.py` | 12 | 406 | `/warehouse-sites/{site_id}/stock-tree`, `/warehouses`, `/warehouses/isi-rak`, `/warehouses/{warehouse_id}`, `/warehouses/{warehouse_id}/gate-policy`, `/warehouses/{warehouse_id}/locations` … |
| `wilayah.py` | 7 | 49 | `/wilayah/countries`, `/wilayah/districts`, `/wilayah/postal-code/{code}`, `/wilayah/provinces`, `/wilayah/regencies`, `/wilayah/search` … |
| `wms.py` | 4 | 155 | `/location-scope`, `/wms/my-location-scope`, `/wms/tasks`, `/wms/tasks/{task_id}/takeover` |
| `work_desks.py` | 10 | 260 | `/desks/me`, `/desks/so-tracker`, `/finance/desk`, `/md/desk`, `/sales-admin/desk`, `/sales-admin/orders/{order_id}/fulfillment` … |

## Backend — service

| Berkas | Baris | Ringkas |
|---|---:|---|
| `access_guard.py` | 111 | PR-T1 — penjaga KENAIKAN HAK lewat kelola akun dan kelola peran (docs/blueprint/02_STANDAR.md §3.3 E1–E4). |
| `adaptasi_service.py` | 195 | ADAPTASI P0 (spec `docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md` §6.2, §7) — kontrak MO |
| `advance_report_service.py` | 133 | KEB-PDPT (Sesi #090) — Laporan Uang Muka Pelanggan. |
| `ai_actions.py` | 451 | Tanya KN — draf tindakan dari jawaban AI. Tidak ada yang tersimpan/terkirim sebelum pengguna menekan Setujui. |
| `ai_card_rules.py` | 139 | AG-T5 — daftar larangan kartu tindakan asisten (`docs/blueprint/unit/AG-T5.md`, rancangan `08` §4.3). |
| `ai_cards.py` | 1703 | AG-T3 — mesin kartu tindakan asisten golongan A dan B lewat pintu aplikasi sendiri (K-44, K-45). |
| `ai_chat_service.py` | 571 | Tanya KN F2.2 — orkestrator chat bebas (pemanggilan alat lewat penyedia model). |
| `ai_cost.py` | 37 | Tanya KN F2.5 — biaya per panggilan model + rem anggaran bulanan (`ai.monthly_budget_usd`). |
| `ai_finance_reports.py` | 795 | AG-T4 — Asisten Keuangan: paket tutup buku bulanan dan ringkasan pagi keuangan. |
| `ai_finance_tools.py` | 604 | AG-T2 (AG-03) — alat baca Asisten Keuangan: tiap alat = satu atau dua `GET` ke endpoint layar lewat `SelfApi`. |
| `ai_forecast.py` | 110 | Tanya KN — perkiraan: kebutuhan stok 4–8 minggu + saran reorder, risiko pelanggan berhenti order. |
| `ai_insights.py` | 150 | Tanya KN — peringatan anomali otomatis (tanpa model; angka & penyebab dihitung server). |
| `ai_narrative.py` | 121 | Tanya KN F4 — narasi template: ringkasan otomatis dari angka server, atau AI (luna/sol) bila aktif. |
| `ai_number_check.py` | 88 | Tanya KN F2.4 — pemeriksa angka: setiap angka di jawaban harus ada di hasil tool giliran itu. |
| `ai_ops_metrics.py` | 172 | Tanya KN — metrik operasional gudang, QC, makloon & performa supplier (dihitung server, baca-saja). |
| `ai_privacy.py` | 146 | AG-T2 (AG-06, K-43) — nama pihak tidak dikirim ke penyedia model; gaji tidak pernah dikirim. |
| `ai_provider.py` | 174 | AG-T1 — satu lapisan antara mesin percakapan Tanya KN dan penyedia model. |
| `ai_provider_fake.py` | 78 | AG-T1 — pelaksana penyedia model TIRUAN untuk tes (tanpa panggilan ke luar, tanpa kunci). |
| `ai_schedules.py` | 200 | Tanya KN F4 — laporan terjadwal (in-app) + pemeliharaan harian (retensi sesi chat). |
| `ai_self_api.py` | 219 | AG-T2 (AG-03) — asisten membaca data lewat pintu aplikasi sendiri, dengan sesi pengguna yang bertanya. |
| `ai_templates.py` | 158 | Tanya KN F4 (dasar) — template laporan `tpl-v1`: resep dijalankan server TANPA model. |
| `ai_tools.py` | 700 | Tanya KN F2.1 — eksekusi 6 tool (Lampiran C). Semua baca-saja, identitas pengguna asli. |
| `ai_usage_report.py` | 113 | Halaman Biaya AI — pemakaian harian per fitur, per pengguna, per model (tanggal WIB). |
| `alamat_cetak.py` | 107 | G1-G — SATU pengambil alamat untuk semua cetakan (surat jalan, faktur, pesanan, retur, faktur pajak, mesin cet |
| `alert_ops_service.py` | 464 | PS-21 — Generator ALERT OPERASIONAL (quick win di atas mesin R6.5/R6.6). |
| `alert_service.py` | 369 | R6.5 — Generator ALERT untuk Scheduler & Notifikasi (Kain Nusantara). |
| `alokasi_pesanan.py` | 867 | G1-D (gelombang besar) — SATU pintu pencadangan roll untuk pesanan penjualan. |
| `amendment_service.py` | 1508 | FASE G-1 — **FONDASI AMANDEMEN**: tidak ada lagi perubahan angka secara diam-diam. |
| `analytics_catalog.py` | 159 | Tanya KN F1.2 — katalog semantik `cat-v1` sebagai DATA (satu-satunya tempat definisi). |
| `analytics_config.py` | 15 | Tanya KN F0.5 — kebijakan data asisten analitik (keputusan klien §7) dari konfigurasi. |
| `analytics_engine.py` | 798 | Tanya KN F1.3 — kompilator `query_metrics` & `analyze_change` → agregasi Mongo. |
| `analytics_facts.py` | 394 | Tanya KN F1.1 — tabel fakta `fact_sales_lines`. |
| `analytics_snapshots.py` | 88 | Tanya KN F5 — snapshot harian stok & piutang (23.55 WIB) → posisi `as_of` masa lalu di mesin analitik. |
| `analytics_time.py` | 218 | Tanya KN F0.1 — periode analitik dalam WIB (Asia/Jakarta) → batas UTC. |
| `ap_party_service.py` | 316 | S5 (pelatihan keuangan 18 Nov, permintaan pemilik: hutang & piutang per pihak) — **Hutang per Pemasok**. |
| `ap_payment_service.py` | 1386 | PK-05 — Bayar hutang pemasok (faktur langsung atau kontrabon) lewat SATU pintu: niat bayar (`ap_payment_intent |
| `app_url.py` | 90 | app_url — SATU sumber kebenaran **URL publik aplikasi** (untuk QR & tautan cetak). |
| `approval_backlog_service.py` | 1192 | services/approval_backlog_service.py — SATU sumber "apa yang menunggu keputusan". |
| `approval_matrix_service.py` | 539 | PS-20 (D-14) — **Penegakan matriks persetujuan divisi** + antrean "Persetujuan Saya". |
| `approval_policy_service.py` | 810 | services/approval_policy_service.py — SATU tabel kebijakan persetujuan untuk semua antrean (unit KP-T4). |
| `approval_reminder.py` | 164 | services/approval_reminder.py — PENGINGAT HARIAN "keputusan yang menunggu Anda". |
| `approval_service.py` | 111 | services/approval_service.py — **ATURAN AMBANG PERSETUJUAN** (`approval_rules`). |
| `ar_aging_service.py` | 862 | EPIC7-A — AR / Piutang Aging (read/derived report). |
| `ar_allocation_service.py` | 604 | PK-19 (SL-05, SL-06, SL-08, SL-14, FX-05, FX-06, FX-07, IA-07) — SATU fungsi alokasi pembayaran pesanan. |
| `ar_receipt_service.py` | 1622 | AR Receipt service (EPIC3B) — Penerimaan pembayaran customer + aplikasi ke SO. |
| `ar_reduction_guard.py` | 105 | PK-38 (FX-10, K-11) — satu pintu pemeriksaan **pengurang piutang tanpa uang masuk**. |
| `article_chain_service.py` | 408 | G2-E (MK-3) — rantai artikel teratur: benang A → greige A → PFD/PFP A → jadi A. |
| `asisten_kerja.py` | 116 | Asisten di obrolan (G8-B): merangkum percakapan dan MENGUSULKAN tugas. Tidak menulis apa pun ke data kerja: us |
| `atomic_claim.py` | 320 | Klaim atomik dokumen induk untuk endpoint tulis multi-koleksi (T-01 Opsi B — saga). |
| `atp_policy.py` | 164 | KN-D11 (audit 2026-09-21) — SATU definisi ATP (Available-to-Promise) untuk seluruh sistem. |
| `atribusi_sales.py` | 237 | PLG-T8 — atribusi sales BERTANGGAL: porsi per sales dan pemilik toko pada tanggal pesanan. |
| `baca_sekali.py` | 100 | G5-D — pengaturan dan data induk dibaca sekali selama satu pekerjaan panjang (checkout, bagi ulang barang pesa |
| `baca_tanggal.py` | 111 | SATU definisi "cara membaca tanggal yang diketik orang atau ditulis Excel" untuk seluruh sistem. |
| `backorder_service.py` | 609 | Backorder service (Sub-fase 1.6) — auto-fulfill lifecycle. |
| `badan_permintaan.py` | 40 | G2-D — SATU jawaban untuk "badan permintaan ini dibaca sebagai JSON atau bukan". |
| `bank_account_change_service.py` | 454 | PM-T1 — membuat & mengubah rekening kas/bank: langsung berlaku, atau diajukan dan menunggu orang kedua. |
| `bank_auto_receipt_service.py` | 1328 | F1 — kwitansi otomatis dari mutasi bank: fondasi (konstanta, waktu aktif, pembaca pengaturan), penilai baris, |
| `bank_line_booking_service.py` | 2050 | G3-E1 (RB-1, permintaan pemilik N6 + tambahan 29 Nov butir 2) — **Catat dari mutasi** di Rekonsiliasi Bank. |
| `bank_recon_service.py` | 2318 | FASE G-8 — REKONSILIASI BANK OTOMATIS (skor berbobot · split · aturan · titipan). |
| `bank_service.py` | 1111 | Bank/Cash Accounts service (EPIC7-B) — multi-akun kas & bank + rekonsiliasi. |
| `bank_statement_parser.py` | 626 | FASE G-8 — PARSER MUTASI BANK MULTI-FORMAT. |
| `baris_harga.py` | 21 | Isian harga yang datang lewat alamat (`?product_ids=a,b&jumlah=10,2&satuan=yard,meter`), satu pembaca untuk ke |
| `baris_pesanan.py` | 331 | P1-G — barang yang sama di beberapa baris pesanan: angkanya milik BARIS, bukan milik barang. |
| `baris_saldo.py` | 77 | P2-B — baris saldo stok: satu baris per barang × gudang × PT. |
| `base_fabric.py` | 58 | Kain dasar — rujukan induk master data (mis. kain polos woven yang menjadi bahan printing). |
| `batal_ambil.py` | 66 | PP-03 (PG-373, PG-983) — membatalkan satu pindaian ambil: rollnya kembali "belum diambil", tetap milik pesanan |
| `batal_sj.py` | 286 | G4-A — membatalkan surat jalan yang barangnya belum berangkat (salah muat, salah alamat, batal kirim). |
| `bawa_transit.py` | 572 | ALUR-KIRIM (C2) — barang pesanan yang sudah diambil dibawa dari gudang penyimpanan ke gedung Transit. Bukan su |
| `beli_tertutup.py` | 88 | Isi pembelian di dokumen yang bukan PO: hanya untuk yang boleh melihat PO. |
| `berkas_awan.py` | 513 | G9-A — di mana satu berkas disimpan (server atau Cloudflare), dan kapan salinannya boleh dihapus. |
| `bill_payment_void_service.py` | 235 | SATU layanan "Batalkan pembayaran" tagihan pemasok / tagihan biaya (putusan pemimpin, G6-C putaran perbaikan 1 |
| `billing_schedule_service.py` | 597 | CR-T2 (CR-06, CR-09; keputusan K-16) — JADWAL TAGIHAN: satu tempat jatuh tempo piutang. |
| `blanket_po_service.py` | 525 | Blanket / Contract PO service (P2 — call-off). |
| `bmm_import_service.py` | 1462 | BMM-IMPOR (pemilik 23 Des 2026) — impor Excel Barang Masuk Manual dalam format berkas opname pemilik. |
| `book_date.py` | 159 | PK-37 (GL-05, keputusan K-03) — SATU tanggal buku WIB dan kunci periode untuk dokumen, pembayaran, dan mutasi  |
| `bs_karung.py` | 223 | BSK (BS kiloan; spec `docs/superpowers/specs/2026-12-16-bs-kiloan-design.md` §6.1, §6.3, §7.1, §7.5, §14) — je |
| `bs_nilai.py` | 472 | BSK (BS kiloan; spec `docs/superpowers/specs/2026-12-16-bs-kiloan-design.md` §6.2, §6.4, §7.1–§7.2, §10, §11)  |
| `bs_penghapusan.py` | 472 | BSK-T10 (BS kiloan; spec `docs/superpowers/specs/2026-12-16-bs-kiloan-design.md` §6.5, §9, §10, §11, §14) — |
| `bs_penjualan.py` | 420 | BSK-T6 (BS kiloan; spec `docs/superpowers/specs/2026-12-16-bs-kiloan-design.md` §6.6, §8, §14; keputusan pemil |
| `bs_po.py` | 224 | BSK-T5 (BS kiloan; spec `docs/superpowers/specs/2026-12-16-bs-kiloan-design.md` §6.2, §7.3, §14) — BS dari PO. |
| `bs_regrade.py` | 415 | BSK-T4 (BS kiloan; spec `docs/superpowers/specs/2026-12-16-bs-kiloan-design.md` §7.2, §12, §14; R5, R15) — tur |
| `bs_stok.py` | 125 | BSK (spec §6.2, §13) — daftar Stok BS: semua roll dan karung ber-grade BS yang masih ada fisiknya, dengan kead |
| `budget_service.py` | 953 | R6.3 — Budget Control penuh: Anggaran vs Komitmen vs Realisasi + enforcement. |
| `cara_bayar_toko.py` | 222 | PP-10 — cara bayar dan PPN sebuah pesanan diambil dari TOKONYA, di semua pintu (checkout, HP, antrean luring,  |
| `cari_dokumen.py` | 138 | Pintu cari daftar dokumen (G5-D): kode dan nama barang di baris dokumen dicari seperti TERLIHAT pelaku. |
| `cash_account_cutover_service.py` | 826 | Kas & Bank bagian 1 (D1 aktif + D4) — alat pindah saldo per PT: pratinjau, siapkan, setujui, tolak. |
| `cash_account_mode.py` | 281 | Kas & Bank bagian 1 (D1) — akun buku besar per rekening: mode per PT dan sub-akun rekening. |
| `cash_advance_service.py` | 1933 | Service — Cash Advance (Form PD) + Pertanggungjawaban (Settlement) + Expense Categories. |
| `cash_count_service.py` | 1511 | Kas & Bank bagian 3 (C3) — **opname kas** (`cash_counts`, nomor `OPK-` per PT): hitung fisik uang di rekening  |
| `cash_entity_service.py` | 98 | FASE E-7 (E7.4 · keputusan pemilik 3a) — **KAS TINGKAT GRUP DIHAPUS**. |
| `cash_flow_service.py` | 244 | FINANCE — Laporan Arus Kas (Cash Flow Statement). FN-04: klasifikasi per jurnal kas |
| `cash_holding_service.py` | 767 | PM-T4 (PM-06, K-36) — tunai yang diterima sales dicatat sebagai TITIPAN di tangan pencatatnya sampai disetor. |
| `cash_ledger.py` | 456 | PK-20 (SL-11, `02_STANDAR.md` §1 P5) — SATU pembuat transaksi kas (`cash_transactions`). |
| `cash_out_request_service.py` | 603 | Kas & Bank bagian 2 (C6) — **pengajuan kas keluar manual** (`cash_out_requests`, nomor `PKK-`). |
| `cash_voucher_service.py` | 454 | G5-C (BK-1, permintaan pemilik N13 + tambahan pemilik 1; keputusan O7-3, O7-4) — **Bukti Kas Keluar / Masuk |
| `cashflow_forecast_service.py` | 126 | FINANCE — Proyeksi Arus Kas (Cash Flow Forecast) (EPIC P1-3). |
| `catalog_access.py` | 85 | Pagar bersama template, SKU, media dan relasi R&D. Produk tetap SHARED. |
| `catalog_rules.py` | 130 | Kontrak murni induk/axis/SKU; digunakan R&D, generator, editor dan impor. |
| `catatan_artikel.py` | 147 | PRODUK-1 (T-11, T-13, T-15) — catatan kerja pendaftaran dipisahkan dari keterangan untuk pelanggan (INV-PRODUK |
| `cetak_pdf.py` | 161 | Satu pintu pembuatan PDF: `buat(html)` untuk semua dokumen, `buat_kecil(fungsi, …)` untuk cetakan reportlab. |
| `cetak_pemasok.py` | 99 | Surat yang keluar ke pemasok dan mitra tidak menyebut nama pelanggan (keputusan pemilik 24 Des 2026). |
| `client_dataset_service.py` | 330 | L01 LN-011 — IMPOR DATASET CLIENT (DATA-01): artikel · tahap · jenis kain · supplier/warna. |
| `closing_checklist.py` | 594 | PK-43 (UX-16) — DAFTAR PERIKSA SEBELUM TUTUP BUKU: angka diambil dari sistem, satu PT, satu periode. |
| `closing_service.py` | 694 | FINANCE — Tutup Buku (Period Closing) bulanan & tahunan. |
| `color_card_pdf.py` | 78 | Kartu Warna Pelanggan (PDF) — swatch, kode, versi supplier per warna + kop badan usaha aktif. |
| `color_lock_service.py` | 184 | Kunci Warna Eksklusif + Penanda Warna Otomatis. |
| `color_service.py` | 445 | M0 — Color Library service (Pantone-style master warna). |
| `commission_rate_service.py` | 604 | KA-8 — layanan layar "Skema & Tarif": daftar kategori/artikel/varian, ubah banyak, Excel, indeks draf simulasi |
| `commission_rules.py` | 953 | KA-1 — aturan pengali komisi per artikel: validasi nilai tabel + pembaca kunci Pusat Pengaturan. |
| `config_currency.py` | 64 | FASE G-0 — Konsumen nyata untuk `finance.base_currency` & `finance.fiscal_year_end_month`. |
| `config_health.py` | 326 | FASE G-0 — KESEHATAN KONFIGURASI: apakah setiap setting benar-benar tersambung? |
| `config_overrides.py` | 115 | KF-T3 (KF-04, standar §2.2 / L6) — PENIMPAAN TERDAFTAR: aturan lain yang menimpa nilai sebuah pengaturan. |
| `config_resolver.py` | 1272 | FASE G-0 — CONFIG RESOLVER: nilai efektif berlapis + jejak "kenapa begini" + berlaku-sejak. |
| `config_scoped_rules.py` | 186 | KF-T5 — aturan khusus per pelanggan dan per barang (`docs/blueprint/unit/KF-T5.md`). |
| `config_service.py` | 821 | Config service (Fase 1A) — Configuration Foundation. |
| `config_simulator.py` | 728 | FASE G-0 — SIMULATOR KONFIGURASI ("Coba dulu"). |
| `consolidation_service.py` | 553 | FINANCE — Konsolidasi Grup + Eliminasi Intercompany. |
| `consolidation_stale_service.py` | 57 | consolidation_stale_service — deteksi entri eliminasi antar-PT yang BASI (Fase 4 · R6, G1-33). |
| `contra_bon_reminder.py` | 247 | FASE G-7 — **JADWAL TUKAR FAKTUR** per supplier + pengingat otomatis. |
| `contra_bon_scan.py` | 285 | FASE G-7 — Pemeriksa invarian **KONTRABON** (INV-CB-01..04). |
| `contra_bon_service.py` | 2078 | FASE G-7 — KONTRABON ADVANCED (siklus tukar faktur supplier). |
| `contract_service.py` | 661 | FASE D — KONTRAK MITRA/SUPPLIER (`supplier_contracts`) + MESIN TARIF CONFIGURABLE. |
| `costing_service.py` | 277 | Costing service (EPIC3A) — Weighted Average Cost (WAC) per produk/entitas. |
| `credit_desk_service.py` | 585 | CR-T5 (CR-08; keputusan K-31) — DAFTAR KERJA "Kredit & Plafon": enam antrean pengendali kredit, janji bayar, n |
| `credit_gate.py` | 759 | CR-T3 (CR-02, CR-04, CR-05; K-14, K-27–K-29, K-31) — SATU mesin gerbang kredit di empat titik periksa. |
| `credit_note_service.py` | 828 | PK-32 (FX-12, FX-13, FX-14, FX-15) — SATU mesin nota kredit dan nota debit pesanan. |
| `credit_override_service.py` | 216 | CR-T3 (CR-04, K-28) — izin kredit (`credit_overrides`, awalan `cro_`): selalu bernominal, berlingkup, bisa ber |
| `credit_profile_service.py` | 692 | CR-T1 — profil kredit per pelanggan per PT, diubah HANYA lewat pengajuan (`docs/blueprint/unit/CR-T1.md`, K-27 |
| `crm_omnichannel_service.py` | 384 | CRM Omnichannel (MVP manual) — Lead pipeline + timeline interaksi. |
| `csv_money.py` | 52 | SATU definisi “cara membaca angka rupiah dari CSV” untuk seluruh sistem. |
| `custom_role_service.py` | 1398 | PERAN KUSTOM & TINGKAT AKSES — aturan bisnis untuk layar "Peran & Hak Akses". |
| `customer_activity.py` | 281 | PLG-T6 — SATU definisi "belanja" dan turunan aktivitas toko (belanja pertama/terakhir, kirim terakhir). |
| `customer_balance_service.py` | 525 | CR-T2 (CR-09; `02` D2) — SALDO PIUTANG TERSIMPAN per (pelanggan, PT): koleksi `customer_balances` (awalan `cbl |
| `customer_claims.py` | 242 | PLB-T8 (Tahap 2, T3 spec §5.6) — permintaan pegang toko lepas (`customer_claim_requests`). |
| `customer_deposit_service.py` | 828 | G5-A T1 (keputusan pemilik M1, 29 Nov 2026) — BUKU TITIPAN PELANGGAN PER PT. |
| `customer_desk_queues.py` | 77 | PLB-T6 — pembangun baris antrean meja Admin Sales untuk kasus pelanggan (Task 6, 8, 9). Dipanggil |
| `customer_dormancy.py` | 96 | PLB-T5 — SATU hitungan "toko tanpa belanja" (spec §5.5, §6.5). Pembaca lain (tugas harian, keputusan manajer,  |
| `customer_dormancy_cases.py` | 223 | PLB-T5/T6 — kasus toko tanpa belanja (`customer_dormancy_cases`), satu kasus `terbuka` per toko (indeks unik s |
| `customer_dormancy_job.py` | 143 | PLB-T5 — tugas harian "Toko tanpa belanja" (06.30 WIB, supaya kasus sudah ada saat manajer mulai kerja). |
| `customer_feedback_service.py` | 165 | FEEDBACK / KOMPLAIN PELANGGAN per Sales Order (2026-09, sesi #075). |
| `customer_identity.py` | 171 | PLG-T1 — aturan identitas & status pelanggan (modul murni, tanpa efek samping selain baca pelanggan tujuan gab |
| `customer_import_service.py` | 252 | PLG-T5 — impor pelanggan (CSV/XLSX) lewat PINTU TULIS yang sama dengan form (`customer_write_service`). |
| `customer_merge_refs.py` | 234 | PLG-T12 — PETA RUJUKAN PELANGGAN untuk gabung (`customer_merge_service`) + alias id pelanggan yang sudah digab |
| `customer_merge_service.py` | 336 | P18 MASTER-05 / COMM-01 + PLG-T12 — gabung pelanggan duplikat (sumber → target) tanpa memutus riwayat. |
| `customer_movement.py` | 443 | PLB-T11 (Tahap 2, T5 spec §6.8) — laporan pergerakan pelanggan: siapa memegang berapa toko, siapa yang belanja |
| `customer_order_guard.py` | 150 | PLG-T10 (KP-5) — penjaga pesanan: SATU pemeriksaan pelanggan untuk semua jalur buat pesanan dari pelanggan. |
| `customer_ownership.py` | 457 | PLG-T2 — PINTU KEPEMILIKAN TUNGGAL pelanggan (toko) + riwayat pemilik bertanggal (`customer_owner_history`). |
| `customer_picker.py` | 186 | PLB-T2 (Tahap 2, T1 spec §6.3-§6.4) — pemilih toko di server. |
| `customer_price_service.py` | 756 | F1b (D-14) — **Daftar Harga per Pelanggan** (customer pricelist) dengan histori, |
| `customer_service.py` | 645 | Customer/CRM service (KN_17 CRM-lite). |
| `customer_statement_service.py` | 177 | CR-T5 (RP-05) — REKENING KORAN PELANGGAN disusun dari BARIS JURNAL akun piutang, bukan dari dokumen. |
| `customer_verification.py` | 199 | PLB-T9 (Tahap 2, T4 spec §6.7) — verifikasi toko: foto depan toko + lokasi, diputus orang lain (Admin Sales). |
| `customer_write_service.py` | 565 | PLG-T4 — PINTU TULIS TUNGGAL pelanggan (toko): buat, ubah, dan cek kembar lintas PT. |
| `cutting_service.py` | 338 | L06 LN-061 — Meja Cutting/Admin Cutting: kemampuan lokasi, antrean potong, serah-terima hasil potong. |
| `cycle_count_service.py` | 205 | CYCLE COUNT RFID — stock opname kilat via sweep handheld. |
| `cycle_count_state.py` | 133 | FIX-10 — TABEL TRANSISI status sesi OPNAME (`cycle_count_sessions`: opname per item & per roll, PENDAFTARAN AW |
| `daftar_muat.py` | 415 | PP-03 — satu truk, satu daftar roll, satu surat jalan: roll MANA naik truk MANA. |
| `dasbor_penjualan.py` | 659 | G5-A — angka Dasbor Penjualan: kartu, tren, rincian yang bisa dibelah, dan dokumen pembentuk angka. |
| `dasbor_penjualan_unduh.py` | 399 | G5-A — unduhan Dasbor Penjualan: Excel (ringkasan berkop, tren, rincian, daftar dokumen) dan PDF berkop PT. |
| `data_fix_guard.py` | 433 | FIX-7 (butir 6) — pagar & jejak skrip PERBAIKAN DATA: DB uji ↔ produksi. |
| `data_hygiene_service.py` | 211 | Kebersihan Data (K-1/K-2 otomatis) — normalisasi EYD nama & nomor telepon pada data LAMA. |
| `data_scope.py` | 144 | PR-T4 — CAKUPAN DATA per peran: dokumen ber-pemilik siapa yang terlihat dan bisa diubah (di dalam PT yang bole |
| `definisi_penjualan.py` | 153 | G5-A — SATU definisi angka penjualan (keputusan pemilik #2, `docs/gelombang-besar/KEPUTUSAN.md`). |
| `delivery_service.py` | 354 | delivery_service.py — Pengiriman dokumen via WhatsApp (mode simulasi default) + |
| `demo_seed_service.py` | 97 | Demo Seed Service |
| `depreciation_methods.py` | 324 | G3-E2 (AT-1, keputusan pemilik O6-1/O6-3) — mesin hitung penyusutan lima metode. Murni: tanpa database, tanpa  |
| `design_gallery_service.py` | 624 | HRD H5 services — Design Gallery (motif kain) + upload gambar (storage lokal). |
| `design_ownership_service.py` | 324 | UAT 24 Okt (P1 + P6) — KEPEMILIKAN DESAIN & rantai desain → SKU. |
| `design_request_service.py` | 925 | FASE D — **PERMINTAAN DESAIN** (`<ENT>/DSR-#####`) + rapor desainer. |
| `design_studio_service.py` | 716 | Design Studio — pengembangan master desain (`design_gallery`) menjadi siklus hidup utuh. |
| `desk_queue_access.py` | 357 | G2-C2 (12-IZ-01/02, M43 b) — SATU tabel antrean meja → izin, dipakai server, menu, halaman awal, dan layar. |
| `digest_service.py` | 295 | R6.6 — RINGKASAN HARIAN (Daily Digest) untuk kanal WhatsApp. |
| `dispatch_payment_gate.py` | 412 | F-10 (uji pra-UAT 2026-10-21, keputusan owner Q-02) — termin bayar-sebelum-kirim MENAHAN pengiriman. |
| `dn_rules.py` | 443 | GRN Fase 4 — aturan murni pembacaan surat jalan (§4.8): angka, qty declared, nomor PO, pencocokan baris, total |
| `doc_events.py` | 867 | Catatan kejadian dokumen (`doc_events`, hanya-tambah) — G2-B. |
| `doc_label_service.py` | 174 | doc_label_service — NOMOR DOKUMEN yang layak dibaca untuk pasangan (jenis sumber daya, id teknis). |
| `doc_numbering_service.py` | 463 | doc_numbering_service.py — format nomor dokumen yang berlaku (unit KP-T5, KP-12). |
| `doc_posting_claim.py` | 312 | ADAPTASI — mesin POSTING DOKUMEN BER-KLAIM yang dipakai bersama Barang Masuk Manual (`manual_receipt_service`) |
| `doc_print_inventory.py` | 315 | doc_print_inventory.py — INVENTARIS jenis dokumen bernomor × registri cetak × mesin cetak (G3-D, paket N3-a). |
| `doc_refs_service.py` | 1325 | FASE G-4 — **RELASI DOKUMEN TERSIMPAN** (`refs[]` dua arah) + Jejak Dokumen. |
| `document_relations_service.py` | 298 | EPIC 6 — Document Relations / Process Timeline service. |
| `dokumen_kerja.py` | 269 | Pagar dokumen untuk Kotak Kerja (G8-B): bolehkah ORANG INI membuka dokumen ini? |
| `dual_control.py` | 408 | KF-T6 — satu pembantu untuk kontrol "harus dua orang" (`docs/blueprint/unit/KF-T6.md`, `02_STANDAR.md` §2.3). |
| `dual_qty_service.py` | 318 | FASE U — DUA SATUAN (jumlah roll + ukuran) · satu pintu untuk semua dokumen. |
| `ekatalog_barang.py` | 346 | G8-A — barang yang boleh ditawarkan lewat e-katalog dan penyusun POTRET UNTUK UMUM. |
| `ekatalog_halaman.py` | 182 | G8-A — halaman umum e-katalog: HTML ringan yang disusun server dari potret `publik` saja (tanpa aplikasi, tanp |
| `ekatalog_pdf.py` | 63 | G8-A — PDF e-katalog: isi yang sama persis dengan halaman umum (potret `publik`), ber-kop badan usaha. |
| `ekatalog_publik.py` | 221 | G8-A — e-katalog, sisi umum (tanpa akun): membaca potret, foto, dan mencatat jejak dibuka. |
| `ekatalog_service.py` | 238 | G8-A — e-katalog: menyusun, memperbarui, mencabut, dan membaca katalog dari sisi sales. |
| `ekspedisi_service.py` | 102 | G4-A — daftar ekspedisi: nama, layanan, kontak, dan pemasok terkait (tempat tagihan ongkirnya dicatat). |
| `entity_context_service.py` | 179 | F0-A — Entity identity & context helper (Multi-Entity foundation). |
| `entity_lifecycle_service.py` | 931 | FASE E-1 — SIKLUS HIDUP BADAN USAHA (satu pintu untuk semua pagar). |
| `entity_location_service.py` | 32 | entity_location_service — lokasi tervalidasi pada UBAH badan usaha (Fase 4 · R6, G5-25). |
| `entity_master_service.py` | 799 | entity_master_service (FASE E-4 · E4a) — MASTER BERLAPIS: **global → badan usaha**. |
| `entity_provisioning_service.py` | 337 | F0-F + FASE E-1 — Provisioning & VALIDASI badan usaha (SATU JALUR). |
| `entity_readiness_service.py` | 223 | FASE E-1 (E1.9) — DAFTAR KESIAPAN BADAN USAHA. |
| `epc.py` | 45 | RF-01/RF-11 — SATU kontrak EPC: disimpan & dicocokkan sebagai 24 hex UPPERCASE tanpa pemisah. |
| `equity_statement_service.py` | 65 | FINANCE — Laporan Perubahan Ekuitas (Statement of Changes in Equity). |
| `escalation_service.py` | 242 | R6.6 — ESKALASI BERTINGKAT alert yang belum ditindak. |
| `esign_service.py` | 212 | esign_service.py — Logika e-sign: request OTP, verifikasi + simpan tanda tangan, |
| `etalase_service.py` | 260 | G5-B (S5) — bagian sorotan etalase: deretan barang bernama di kasir komputer dan katalog HP. |
| `expense_bill_service.py` | 796 | G4-C (VB-2, rancangan vendor biaya §5.4; keputusan F1, F3, F6, M7 a, O0-1) — TAGIHAN BIAYA tanpa PO. |
| `expense_vendor_service.py` | 289 | G4-C (VB-1, rancangan vendor biaya §5.1, keputusan F2–F4, M17) — master VENDOR NON-PRODUK (pemasok biaya). |
| `export_engine.py` | 901 | L11 LN-110/LN-113 — mesin Pusat Export: validasi kolom/filter, kueri ber-scope, join to-one, |
| `export_registry.py` | 529 | L11 LN-110 — registry dataset bisnis untuk Pusat Export. |
| `export_registry_more.py` | 507 | L11 lanjutan — dataset tambahan: analitik Finance (LN-111), rapor staf (LN-112), dan pemetaan sisa koleksi bis |
| `export_registry_wms.py` | 81 | FIX-4 (audit WMS-RFID 9 Nov 2026 · EXP-01/EXP-05 · K-B4-07 · K-B3b-04) — dataset Pusat Export untuk dokumen |
| `export_schedule.py` | 108 | L11 — Export terjadwal: template berjalan mingguan/bulanan dengan identitas & hak PEMILIK saat itu. |
| `fabric_type_master_service.py` | 51 | L01 — MASTER JENIS KAIN (`md_fabric_types`): woven/knit benih + tambahan admin (mis. dari laporan |
| `faktur_koreksi.py` | 315 | G6-B putaran 5 — PPN di faktur = PPN di buku sesudah harga dikoreksi lewat nota. |
| `field_visibility.py` | 383 | L01 (LN-012) — visibilitas atribut stok per peran: grade · LOT · asal lokal/impor · pemasok (KODE, R-11). |
| `finance_bi_service.py` | 139 | FINANCE — BI Keuangan (dashboard analitik) diturunkan dari GL. |
| `finance_case_actions.py` | 1487 | FASE G-9 — EKSEKUTOR AKSI PLAYBOOK KASUS KEUANGAN. |
| `finance_case_playbooks.py` | 249 | FASE G-9 — REGISTRY 11 PLAYBOOK KASUS KEUANGAN. |
| `finance_case_scan.py` | 291 | FASE G-9 — PEMINDAI KASUS OTOMATIS + PEMERIKSA INVARIAN. |
| `finance_case_service.py` | 836 | FASE G-9 — PUSAT KASUS KEUANGAN (Finance Exception Desk). |
| `finance_tower_service.py` | 138 | FINANCE — Control Tower (Dashboard Keuangan terpadu) (EPIC P1-5). |
| `financial_statement_service.py` | 324 | FINANCE — Laporan Keuangan (Laba-Rugi & Neraca) diturunkan dari GL. |
| `fixed_asset_service.py` | 2059 | R6.2 — Fixed Assets & Depresiasi (straight-line) + disposal gain/loss. |
| `fixed_asset_transfer_service.py` | 445 | PK-23 (FY-04) — pindah aset tetap antar-PT dan pembayarannya: dua PT atau tidak sama sekali, tidak dua kali. |
| `fleet_service.py` | 153 | Armada internal — master kendaraan (`fleet_vehicles`, SCOPED) + ketersediaan sopir. |
| `fulfillment_decision_service.py` | 367 | FASE E-8 (E8.10b#4 · US16) — **KEPUTUSAN PEMENUHAN** milik Admin Sales. |
| `fulfillment_plan_service.py` | 625 | 2026-10 — RENCANA PEMENUHAN per baris (keputusan pemilik): Admin Sales membagi |
| `fulfillment_service.py` | 501 | Fulfillment & ATP service (Fase 1 / Sub-fase 1.4 — ATP & Fulfillment Modes). |
| `fulfillment_status.py` | 298 | Fulfillment status engine (Sub-fase 1.8). |
| `fulfillment_wizard_service.py` | 181 | FASE R7 — FULFILLMENT WIZARD: matriks skenario S1–S8 menjadi aksi terpandu. |
| `fund_transfer_service.py` | 722 | Kas & Bank bagian 1 (D2) — dokumen **Pindah Dana** (`fund_transfers`, nomor `PDN-`): uang pindah antar dua rek |
| `gate_doc_movements.py` | 87 | Gate (P09) — dokumen keluar/masuk SELAIN putaway / transfer gudang / surat jalan SO: Order Makloon & Perbaikan |
| `gate_evaluator.py` | 365 | P09 — SATU evaluator gate (ingest perangkat, simulator, kiosk). Keputusan berbasis MOVEMENT aktif |
| `gate_review_actions.py` | 377 | PREP-D2 — tindakan antrean periksa gate V2 (AUD-MW-10) + koreksi klaim crossing beraudit (AUD-MW-08 pemulihan) |
| `gate_review_service.py` | 316 | PREP-D2 — antrean periksa admin gudang untuk gate V2 (AUD-MW-10, K-RFID-09/10, K-GDG-02). |
| `gate_txn_service.py` | 728 | PREP-D2 — lintasan gate V2 → transaksi gudang (K-GDG-02/03, K-RFID-09/10, K-OPN-03 — keputusan pemilik 8 Nov 2 |
| `gemini_image_service.py` | 193 | FB-01 — Ilustrasi AI Galeri Desain via Google Gemini "Nano Banana Pro" (SDK google-genai LANGSUNG). |
| `gl_mapping_registry.py` | 415 | GL-01 — registri kebutuhan akun (SSOT di kode). Satu baris = satu kebutuhan fitur. |
| `gl_mapping_service.py` | 285 | GL-01 — pemetaan akun terpusat. Resolver: mapping PT → mapping global → bawaan registri. |
| `gl_service.py` | 6784 | EPIC7-C — General Ledger & Chart of Accounts (akuntansi inti). |
| `goods_receipt_close_service.py` | 672 | GRN Fase 2 — rekonsiliasi (§4.4), penyelesaian selisih, penutupan (§4.5), sisa PO, tolak & batal. |
| `goods_receipt_ocr_service.py` | 614 | GRN Fase 4 — baca surat jalan dengan OpenAI: praproses, panggil, pembaca kedua, log biaya, rem anggaran, pemet |
| `goods_receipt_service.py` | 1485 | GRN Fase 2 — Kedatangan Barang (satu surat jalan · satu mitra): buat, berkas, kepala SJ, baris, hitung. |
| `grade_master_service.py` | 179 | L01 LN-012 — MASTER GRADE (`md_grades`): tambah, ubah, aktif/nonaktif tanpa ubah kode. |
| `grade_service.py` | 282 | Grade governance service — Fase A · PS-09 · D-01/D-19/D-23. |
| `grade_variant_service.py` | 707 | KODE Task 7 (keputusan pemilik 22 Des, P-12/P-13) — grade hanya lewat kode: GANTI GRADE ROLL = PINDAH VARIAN G |
| `grir_service.py` | 271 | PK-28 (IV-03) — daftar sisa GR/IR per PO (Hutang › GR/IR) dan kliring sisa yang tidak akan tertagih. |
| `grn_state.py` | 61 | FIX-6 — TABEL TRANSISI status Kedatangan Barang / GRN (`goods_receipts`). |
| `group_partner_service.py` | 312 | FASE E-7 (E7.2 + E7.7) — **PAGAR "LAWAN TRANSAKSI TERNYATA PT SENDIRI"**. |
| `hak_roll.py` | 676 | G5-B (putaran 4) — SATU pintu "roll ini boleh dipakai siapa". |
| `handheld_core.py` | 443 | PREP-G — inti API handheld Chainway C72: identitas perangkat + sesi operator + cakupan lokasi + profil. |
| `handheld_devices.py` | 213 | PREP-G — registri perangkat handheld C72 (admin): buat, terbitkan/rotasi key, cabut, aktifkan, profil, jejak p |
| `handheld_makloon.py` | 292 | GRG-T5 — jenis tugas handheld C5 `outbound_makloon` ("Keluar · Makloon"): cek muat daftar kirim bahan makloon |
| `handheld_manual_issue.py` | 372 | C5-BKL — Barang Keluar Manual dari C5 (keputusan pemilik 22 Des 2026). |
| `handheld_presence.py` | 59 | Penanda "sedang dikerjakan" per dokumen handheld. |
| `handheld_range.py` | 221 | DS-T20 — radio C5 per batch (spec §14, K-RFID-12/13/14): jangkauan yang dipakai, roll asing lemah, bacaan dike |
| `handheld_sync.py` | 463 | PREP-G — kiriman batch C72 (idempoten) + penyelesaian dokumen + potong sampel. |
| `handheld_tags.py` | 360 | PREP-G — EPC dibuat sistem lalu DITULIS ke tag oleh C72 (K-OPN-05: EPC bawaan tag dianggap TIDAK unik). |
| `handheld_tasks.py` | 704 | PREP-G — daftar tugas per jenis + unduhan "yang diharapkan" per dokumen untuk C72 (pencocokan di perangkat & o |
| `harga_beli.py` | 369 | PP-07 (A20) — SATU pencari harga beli untuk semua pintu pembelian. |
| `harga_berlaku.py` | 86 | G6-C — SATU pembaca harga barang di satu pesanan untuk retur: nilai retur, perkiraannya di layar, cutloss, dan |
| `harga_masa.py` | 93 | PP-08 — SATU aturan masa berlaku harga jual, untuk harga per PT (`entity_prices`) dan harga per pelanggan (`cu |
| `harga_pesanan.py` | 135 | G1-I (X1-18) — harga nol tidak boleh masuk pesanan (satu pintu untuk semua pembuat baris pesanan). |
| `harga_pokok_roll.py` | 527 | GUDANG-1 (T-36, U08) — SATU pintu mengisi harga pokok roll yang belum punya harga pokok: per PT, per artikel d |
| `harga_roll.py` | 61 | GUDANG-1 — harga pokok roll dan panjangnya berubah bersama, atau tidak sama sekali. |
| `hasil_baris.py` | 131 | Hasil satu baris SPK inspeksi (G3-C): satu simpan = satu hasil utuh dari satu orang. |
| `hitung_lantai.py` | 112 | BM-1 — "Ada berapa roll di lantai?": satu hitungan akhir sebelum hitungan barang datang selesai. |
| `home_service.py` | 658 | EPIC 1 — Agregasi Home/landing per role (Control Tower / Performa Saya). |
| `hp_gudang.py` | 195 | HP GUDANG — kartu roll hasil pindai dan jumlah pekerjaan di menu (G3-B). |
| `hp_mutu.py` | 101 | HP MUTU (G3-C) — data untuk aplikasi HP QC dan MD Quality di atas SPK inspeksi yang sudah ada. |
| `hpp_perkiraan.py` | 227 | G1-H (tinjauan 7) — harga satu barang untuk PENILAIAN: nilai order yang butuh persetujuan dan perkiraan laba. |
| `hr_ai_service.py` | 124 | H5 service — AI auto-tag motif via Anthropic Claude (SDK LANGSUNG, bukan Emergent). |
| `hr_analytics_service.py` | 220 | HRD H6 service — HR Analytics (Dashboard BI SDM). |
| `hr_attendance_service.py` | 358 | HRD H1 services — Absensi (attendance). |
| `hr_compensation_service.py` | 753 | PY-T2 (PY-09, K-37, K-38) — riwayat kompensasi dan penugasan PT karyawan bertanggal berlaku. |
| `hr_kpi_service.py` | 175 | HRD H5 services — KPI Design (input manual per karyawan/periode + rekap). |
| `hr_leave_service.py` | 476 | HRD H3 services — Cuti, Izin & Lembur (Leave/Permit & Overtime). |
| `hr_pay_components.py` | 631 | PY-T1 (PY-01, PY-02) — komponen gaji per PT (`hr_pay_components`): isi awal, validasi, pembangun `components[] |
| `hr_pay_inputs.py` | 297 | PY-T1 (PY-02, K-37, K-40) — antrean masukan komponen gaji (`hr_pay_inputs`). |
| `hr_pay_rules.py` | 363 | PY-T3 (PY-04, PY-07, PY-08, PY-12; K-38, K-39) — aturan hitung gaji per PT dari Pusat Pengaturan. |
| `hr_payroll_pay.py` | 407 | PY-T4 (PY-11; keputusan K-41, K-34) — bayar gaji dari rekening berperuntukan Gaji, dengan daftar transfer per  |
| `hr_payroll_pdf.py` | 186 | HRD H4 — Payslip PDF (reportlab). Slip gaji ringkas, profesional, Bahasa Indonesia. |
| `hr_payroll_service.py` | 1406 | HRD H4 — Payroll & Payslip engine + run lifecycle. |
| `hr_payslip_self.py` | 157 | PY-T5 — swalayan slip gaji karyawan (Profil Saya › kartu "Slip Gaji Saya"). |
| `hr_remittance_service.py` | 309 | PK-22 (FY-07) — setoran kewajiban gaji: hutang BPJS (2-1700) dan PPh 21 (2-1800) turun lewat dokumen setoran. |
| `hr_service.py` | 211 | HRD services (FASE H0) — helper murni-orchestration untuk modul HR. |
| `hr_work_calendar.py` | 170 | PY-T3 (PY-07, PY-08; K-38, K-39) — kalender kerja per PT: hari libur (`hr_holidays`) + pola hari kerja semingg |
| `idempotency_doc.py` | 104 | G1-F (tinjauan P1) — dokumen di balik jawaban yang diputar ulang (`idempotency.py`). |
| `impor_master.py` | 255 | G2-D — kaidah bersama semua impor (CSV/Excel) ke data yang SUDAH ADA. |
| `inbound_complete_service.py` | 795 | Penyelesaian penerimaan tugas inbound — SATU-SATUNYA jalur yang memposting stok, `received_qty` PO, |
| `inbound_qc_common.py` | 77 | Aturan barang MASUK GUDANG yang dipakai bersama jalur PO (`inbound_complete_service.complete_task`) dan hasil |
| `inbound_task_state.py` | 105 | FIX-3a — TABEL TRANSISI status tugas barang masuk (`wms_tasks`, `flow_type=inbound`). |
| `incentive_achievement.py` | 925 | KM-T2 (keputusan K-19, K-20, K-21, K-23, K-24) — **Capaian**: angka dasar insentif per sales, per PT dan perio |
| `incentive_definitions.py` | 67 | KM-T1 (keputusan K-19, K-20, K-21, K-23) — versi DEFINISI ANGKA insentif per PT (`incentive_definitions`). |
| `incentive_facts.py` | 1124 | KM-T1 (KM-01, KM-02, KM-03; keputusan K-19, K-20, K-21, K-23) — fakta insentif: omzet terkirim dan pencairan. |
| `incentive_me.py` | 145 | KM-T5 (keputusan K-22, K-46) — kartu **Capaian & Insentif Saya**: angka milik pelaku sendiri, satu PT, satu bu |
| `incentive_payroll.py` | 426 | KM-T4 (KM-07, PY-06; keputusan K-13, K-22, K-26) — Lembar Insentif tersambung ke gaji dan buku besar, per PT. |
| `incentive_periods.py` | 143 | KM-T1 (KM-04, keputusan K-24) — periode target insentif: bulan · triwulan · tahun, mengikuti tahun buku PT. |
| `incentive_sheet_service.py` | 718 | KM-T3 (KM-05, keputusan K-25; K-19 … K-24 lewat versi definisi yang dipotret) — **Lembar Insentif**. |
| `incentive_targets.py` | 248 | KM-T1 (KM-04, keputusan K-24) — target insentif per PT dan komponen insentif per PT; `sales_roster`. |
| `initial_registration_approve.py` | 286 | PREP-B — persetujuan massal pendaftaran awal (per produk×PT atau seluruh sesi) oleh `inventory.approve_count`. |
| `initial_registration_lines.py` | 348 | PREP-B — baris pendaftaran di lapangan (HP/handheld): EPC → produk → panjang → simpan & lanjut. |
| `initial_registration_plan.py` | 215 | PREP-B — rencana & rekonsiliasi pendaftaran awal gedung (K-OPN-01/02). |
| `initial_registration_service.py` | 283 | PREP-B — mode "pendaftaran awal gedung" (KEPUTUSAN_GATE_RFID §8, K-OPN-01..05): siklus sesi. |
| `input_tax_service.py` | 286 | Faktur Pajak Masukan (tax_invoices_in) service — Fase 5.5 / P0-3. |
| `inspection_foto.py` | 81 | Foto di baris SPK inspeksi (G3-C): foto cacat dari QC dan foto kain dari MD Quality. |
| `inspection_service.py` | 2230 | FASE I — **INSPEKSI & QC SEBAGAI DOKUMEN** (`<ENT>/INS-#####`). |
| `inspection_state.py` | 77 | FIX-10 — TABEL TRANSISI status SPK inspeksi / QC penerimaan (`inspections`: `po_receipt`, `makloon_output`, |
| `integrations_service.py` | 154 | H5 service — Integrasi pihak ketiga (config runtime di system_settings). |
| `interco_charge_service.py` | 524 | KM-T4 (K-26) — **tagihan antar-PT non-dagang** (`interco_charges`, nomor `ICC-` per PT penagih). |
| `interco_elimination_engine.py` | 484 | PK-31 (IC-03, IC-04, RP-10) — MESIN ELIMINASI ANTAR-PT PER PERIODE dari data BERTANGGAL. |
| `interco_loan_service.py` | 432 | FASE E-7 (E7f) — **PINJAMAN UANG ANTAR-PT** (`<ENT>/ICL-#####`). |
| `interco_margin.py` | 415 | FASE G-6b — **RAPOR MARGIN GRUP** antar-PT (realized vs unrealized). |
| `interco_money_service.py` | 251 | FASE E-7 (E7f + E7g) — **UANG & ASET ANTAR-PT** yang bukan jual-beli. |
| `interco_price_service.py` | 175 | 2026-10 — HARGA INTERNAL antar-PT (kontrak `supplier_contracts` contract_type=internal). |
| `interco_reminder.py` | 178 | FASE G-6b — **PENGINGAT SETTLEMENT** saldo antar-PT yang menganggur. |
| `interco_return_roll_service.py` | 564 | P1-A (temuan IC1) — roll milik retur antar-PT dan jalan keluarnya selama barangnya belum berangkat. |
| `interco_return_service.py` | 1033 | FASE G-6b — **RETUR ANTAR-PT** (jalan resmi setelah barangnya sudah berpindah). |
| `interco_service.py` | 2909 | FASE G-6 — Layanan **TRANSAKSI ANTAR ENTITAS** (jual-beli antar-PT dalam grup). |
| `interco_tax_service.py` | 509 | FASE G-6b — **FAKTUR PAJAK INTERNAL** untuk transaksi antar-PT ber-PPN. |
| `internal_request_service.py` | 641 | FASE E-7 (E7.1 · gelombang 2 “E7d”) — **PERMINTAAN INTERNAL** (`<ENT>/PIN-#####`). |
| `inventory_drift_watch.py` | 146 | services/inventory_drift_watch.py — PEMANTAU DRIFT PERSEDIAAN (INV-GL-DRIFT). |
| `inventory_service.py` | 491 | Inventory service: reservation expiry projections & document rendering. |
| `isi_opname.py` | 336 | PP-05 (PG-912, PG-913) — tempat menyimpan isi opname per roll: roll yang diharapkan, pindaian, dan catatan ope |
| `isi_tagihan.py` | 628 | PP-12 (INV-ISI-TAGIHAN-01) — SATU pemeriksa isi tagihan pemasok, dipakai semua cara mencatatnya. |
| `isian_tersembunyi.py` | 397 | G2-D — SATU pintu tulis-balik: isian yang disembunyikan dari pembacanya tidak tertimpa saat ia menyimpan formu |
| `izin_muat.py` | 114 | PP-03 — roll di muatan ini belum bertag atau belum dicek muat, dan orang gudangnya tidak berwenang mengizinkan |
| `jalur_kirim.py` | 87 | ALUR-KIRIM — dari gudang ini barang pesanan berangkat lewat mana: dibawa dulu ke gedung Transit, atau langsung |
| `jemput_niat.py` | 312 | G4-B — perjalanan barang retur di truk yang tahan mati (`services/niat.py`): hasil jemputan sopir, retur yang  |
| `jemput_retur.py` | 110 | G4-A — barang retur yang DIJEMPUT armada: ikut satu perjalanan sebagai titik jemput. |
| `journal_proposal_service.py` | 223 | KF-T6 (GL-06) — usulan jurnal manual yang menunggu orang kedua (`journal_proposals`). |
| `kabar_retur.py` | 214 | G4-B — kabar saat barang retur berpindah: hanya ketika keadaannya berubah, dan hanya kepada yang menunggu atau |
| `kanal_service.py` | 87 | Kanal tim (G8-B): ruang obrolan tetap per PT untuk satu lokasi, satu bagian, atau orang tertentu. |
| `kas_ongkir_retur.py` | 72 | PP-15 (PG-367) — ongkir retur yang dibayar dari kas atau bank selalu punya transaksi kasnya. |
| `kas_void_klaim.py` | 369 | G6-A T3 (butir parkir tinjauan akhir G4, sisa NB-3) — klaim BERSYARAT atas kas yang akan dibatalkan, SEBELUM j |
| `kata_sandi_service.py` | 56 | G2-C (keputusan D9) — aturan kata sandi satu tempat, dan ganti sandi oleh pemilik akunnya sendiri. |
| `katalog_service.py` | 211 | Katalog barang per halaman (G5-D) — dipakai POS, HP sales, Master Produk, dan pemilih barang. |
| `kategori_rujukan.py` | 140 | G1-F (SSOT-09) — rujukan nama kategori produk: SATU tempat yang tahu siapa saja yang menyimpan nama kategori. |
| `keep_pending.py` | 371 | G5-C (S14) — Keep dan Pending, per barang dan per pesanan. Satu definisi untuk layar, ringkasan, dan pemberita |
| `kelompok_antrean.py` | 109 | Kelompok antrean Meja Peran (U13): apa akibatnya bila pekerjaan ini tidak dikerjakan. SATU tempat, dipakai ser |
| `kendala_ambil.py` | 404 | G6-B putaran 4 — putusan atas kendala ambil barang di gudang (barang kurang, rol cacat), yang bisa diteruskan  |
| `kendala_gudang.py` | 46 | P1-E (G-9) — kabar barang datang yang tidak sesuai: ke yang boleh memutus saat dilaporkan, ke pelapornya saat  |
| `kendaraan_service.py` | 129 | G4-A — SATU pembaca kendaraan untuk dua daftar yang sudah ada. |
| `kirim_ekspedisi.py` | 203 | C4 — kiriman yang dibawa ekspedisi, sesudah diserahkan ke kurir: nomor resi per surat jalan, tanda sampai, dan |
| `kirim_ulang.py` | 101 | G4-A — barang yang gagal kirim dibawa truk lain dengan surat jalan yang SAMA. |
| `kode_cacat.py` | 42 | Bentuk kode cacat kain (G3-C): SATU aturan untuk Pengaturan, Lembar Inspect, HP, dan cetakan. |
| `kode_migrasi_service.py` | 1560 | KODE Task 4 (spec `docs/superpowers/specs/2026-12-22-kode-produk-baru-design.md` §5.6; ruling R-3, R-4, R-5, R |
| `kode_produk_service.py` | 1213 | KODE (spec `docs/superpowers/specs/2026-12-22-kode-produk-baru-design.md` §5.1–§5.5, ruling R-11/R-14) — SATU  |
| `komisi_kb0.py` | 426 | G2-B (paket komisi KB-0) — aturan bersama mesin komisi, KPI sales, dan Capaian yang memperbaiki cacat berjalan |
| `koreksi_sesudah_retur.py` | 346 | G6-B putaran 4 — koreksi harga atau diskon pada pesanan yang sebagian barangnya sudah diretur. |
| `kota.py` | 197 | G1-D (gelombang besar) — SATU penyeragam kota untuk alokasi, stok, dan pelanggan. |
| `kotak_kerja_service.py` | 191 | Kotak Kerja (G8-B): satu daftar pekerjaan untuk satu orang, apa pun asalnya. |
| `kunci_kerja.py` | 143 | Kunci pekerjaan (G8-B): satu pekerjaan punya SATU identitas = (jenis dokumen, id dokumen, jenis pekerjaan), di |
| `kunci_pesanan.py` | 149 | Satu kunci pendek untuk semua yang mengubah nilai, barang, faktur, atau uang SATU pesanan. |
| `kunci_uang_retur.py` | 81 | G6-C — uang satu retur jual dikerjakan di bawah kunci PESANAN asalnya (`kunci_pesanan`). |
| `kunjungan_rencana.py` | 265 | G6-D — RENCANA KUNJUNGAN MINGGUAN (`visit_plans`) dan papan tim. |
| `kunjungan_service.py` | 322 | G6-D — KUNJUNGAN SALES (`hr_visits`): masuk/keluar, jarak ke toko, foto, dokumen yang terjadi, dan tindak lanj |
| `kunjungan_usulan.py` | 106 | G6-D — USULAN TOKO untuk rencana kunjungan seorang sales, dengan alasan yang bisa dibaca. |
| `label_decoder_service.py` | 268 | FASE SL — Decoder LABEL SUPPLIER (GS1-128 · QR JSON · teks berpemisah · regex). |
| `label_printer_service.py` | 201 | Label printer service: Generate ZPL and ESC/POS commands for barcode labels. |
| `lampiran_tagihan.py` | 85 | Lampiran bukti tagihan pemasok (faktur, nota, foto), satu tempat untuk semua jenis tagihan (PP-12, PG-1127; po |
| `landed_cost_service.py` | 410 | Landed Cost service (Fase 5.4 — P0-5). |
| `lembar_inspeksi.py` | 47 | LN-051 — identitas tiap roll di lembar pemeriksaan, seperti di kertasnya: barang, kode, warna KN, warna pemaso |
| `lepas_reservasi.py` | 458 | Lepas roll: satu pintu melepas roll pesanan, sebagian (AS-03 / G5-B) atau semuanya (PP-28, keputusan pemilik A |
| `line_scope.py` | 434 | FASE L — PAGAR LINI PRODUK (woven · knit · printing · dan lini baru berikutnya). |
| `lingkup_gudang.py` | 684 | LINGKUP GUDANG — orang gudang bekerja per GUDANG, bukan per PT (keputusan pemilik, unit G3-A). |
| `live_bus.py` | 247 | Hub sinyal "data seketika" (DS) — dalam proses. |
| `live_signal.py` | 110 | DS-T3 — penentuan PT pemilik sinyal (spec §5.4a) dan penerbitan sinyal tulis 2xx (§5.2-1). |
| `live_stream.py` | 194 | Saluran SSE "data seketika" (DS-T4, spec §5.1, §5.4, §5.5) — format event, generator per koneksi, jawaban HTTP |
| `live_topics.py` | 154 | DS-T2 — peta topik dampak sinyal data seketika (spec §5.3). |
| `loading_check_service.py` | 989 | FASE R4 — FINAL LOADING CHECK: sweep handheld vs manifest SO sebelum naik mobil. |
| `location_scope.py` | 399 | IMP-20 (P01) — cakupan LOKASI KERJA pengguna gudang (site → gudang). |
| `location_service.py` | 686 | Location (Zona → Lemari/Rak → Tingkat → Bin) & Putaway — Fase 5, diperkuat P02. |
| `location_stock_tree.py` | 171 | L10 LN-100/LN-102 — stok per alamat fisik (Lokasi → Gudang → Zona → Lemari → Rak → Bin). |
| `log_retention.py` | 144 | FIX-7 (butir 5) — masa simpan LOG TEKNIS yang tumbuh tanpa batas (job malam `log_retention`). |
| `logistics_service.py` | 1041 | FB-02 — Modul Logistik (koleksi `logistics_deliveries`, SCOPED, nomor LG-). |
| `lot_checkout.py` | 116 | G1-D (gelombang besar) — aturan lot toko saat pesanan DIBUAT: pilihan bila tidak ada satu lot yang cukup. |
| `lot_migration.py` | 148 | FASE C — Migrasi & backfill lot (IDEMPOTEN). |
| `lot_service.py` | 719 | FASE C — LOT KELAS SATU (`inventory_lots`) · SSOT identitas batch & genealogi. |
| `lot_trace_service.py` | 320 | FASE C — Silsilah (genealogi), Recall, dan Label lot. |
| `makloon_ap_service.py` | 689 | MP-T4b — hutang jasa makloon & hasil klaim (keputusan pemilik K-63, K-64, K-78…K-81, 16 Nov 2026). |
| `makloon_calc_service.py` | 269 | FASE D — ESTIMASI OUTPUT MAKLOON BERBASIS GSM (PS-03) + EVALUASI SELISIH (PS-11). |
| `makloon_cek_muat.py` | 375 | GRG-T4 — sesi cek muat C5 untuk kirim bahan makloon (`rfid_verify_sessions` kind `makloon_loading`) |
| `makloon_claim_service.py` | 609 | FASE D — SELISIH & KLAIM MAKLOON (PS-11 · keputusan **D-09**). |
| `makloon_daftar_kirim.py` | 621 | GRG-T3 — daftar kirim bahan makloon, koleksi `makloon_issue_plans` (awalan `mip_`) |
| `makloon_hasil_service.py` | 411 | G5-D (MK-5) — Aturan Hasil makloon: susut, sisa, dan yield per tahap, per artikel, per mitra, bertanggal. |
| `makloon_issue_rolls.py` | 205 | Issue bahan makloon PER ROLL — kasus klien "20 roll Esmica Blue dikirim untuk dicelup hitam". |
| `makloon_kirim_toleransi.py` | 111 | GRG-T1 — toleransi kirim bahan ke mitra makloon |
| `makloon_kiriman_service.py` | 470 | G6-B (MK-2; laporan 15 N9-06, usulan §2.5-6; keputusan pemilik O9-4) — kiriman hasil makloon SEBAGIAN. |
| `makloon_loss_service.py` | 315 | L01 (keputusan owner 2026-10-16) — SUSUT / HILANG BAHAN DI MITRA untuk MKO batal. |
| `makloon_material_ledger.py` | 114 | L04 LN-043 — buku bahan makloon per MKO: forecast · dicadangkan · dikirim/di mitra · terpakai · kembali · susu |
| `makloon_order_service.py` | 3279 | M3 + FASE D — Makloon Order service: orkestrasi transaksi subkontrak (Procure→Process→Pay). |
| `makloon_perkiraan_service.py` | 461 | G5-D (MK-5, N12-01 / N12-04; keputusan O12-2, O12-4) — Perkiraan Hasil Jadi: "saya punya benang A / greige A,  |
| `makloon_persetujuan.py` | 413 | G1-H (tinjauan 7, F4) — persetujuan order makloon, dengan batas dan jenjang Permintaan Pembelian (PR). |
| `makloon_po_bahan.py` | 379 | PO bahan order makloon "Beli + Proses" (T-26 lanjutan, 28 Des 2026). |
| `makloon_recap_service.py` | 106 | L01 — REKAP SUSUT & KLAIM PER MITRA MAKLOON (baca saja). |
| `makloon_receipt_qc.py` | 235 | Hasil langkah TERAKHIR Order Makloon = barang masuk gudang, diperlakukan seperti barang PO. |
| `makloon_rekon_service.py` | 122 | G6-A T6 (MK-1; laporan `docs/audit/permintaan-pemilik-2026-11-29/15_wip_makloon_rantai.md` N9-03, N9-09, §2.6) |
| `makloon_roll_lock.py` | 542 | FIX-9 (audit 9 Nov 2026 — B3a SSOT-4, FIX-2 §5 butir 1 & 5) — cadangan bahan makloon DIKUNCI PER ROLL. |
| `makloon_roll_saran.py` | 194 | GRG-T2 — saran roll UTUH untuk kirim bahan ke mitra makloon |
| `makloon_service.py` | 174 | M1 — Makloon service: Makloon 360 + scorecard proses (dari data nyata). |
| `makloon_wip_service.py` | 1045 | G2-F (MK-4 dimajukan) — stok WIP di mitra makloon: tenggat langkah, catatan progres, posisi di mitra, rantai l |
| `manual_issue_service.py` | 754 | ADAPTASI P1b — Barang Keluar Manual (BKL, `manual_issues`; spec |
| `manual_receipt_service.py` | 566 | ADAPTASI P1a — Barang Masuk Manual (BMM, `manual_receipts`; spec |
| `marketing_cost_service.py` | 381 | COMM-04 (keputusan PG04) — realisasi biaya kampanye marketing → jurnal Beban Pemasaran. |
| `marketing_ext.py` | 314 | marketing_ext.py — Marketing lanjutan: master Akun Sosmed per badan usaha, dashboard analitik |
| `marketing_service.py` | 363 | marketing_service.py — Sosial Media & Konten: kampanye, kalender/perencana post, lampiran, |
| `masa_tahan.py` | 130 | PP-28 (C32) — sampai kapan barang ditahan selama pesanannya menunggu keputusan manajer. |
| `master_cleanup_refs.py` | 249 | PREP-A — data rujukan lembar perbaikan master produk (hanya MEMBACA). |
| `master_cleanup_service.py` | 364 | PREP-A (K-OPN-06) — terapkan lembar perbaikan master produk sebagai SATU batch berjejak + rollback. |
| `master_cleanup_sheet.py` | 242 | PREP-A — lembar perbaikan master produk: susun baris (unduh) & baca unggahan. |
| `master_cleanup_validate.py` | 303 | PREP-A — validasi lembar perbaikan master produk (pratinjau, TIDAK menulis apa pun). |
| `master_governance_service.py` | 155 | W2-REQ-02 — tata kelola master produk: preview legacy → batch migrasi berjejak → rollback per batch. |
| `master_registry.py` | 474 | master_registry (FASE L, diperluas FASE T) — JEMBATAN master ↔ `domain_registry`. |
| `master_status.py` | 44 | G2-C (SEK-11) — status data master hanya nilai yang dikenal. |
| `master_usage_service.py` | 89 | IMP-14 (P01) — jejak pemakaian master & kebijakan hapus. |
| `material_reservation_service.py` | 319 | W2-REQ-07 — reservasi bahan makloon sejak PR makloon disetujui (soft-reservation, tanpa jurnal). |
| `mdq_cut_service.py` | 129 | L04 LN-042 — POTONG MD QUALITY (default 0,25 yard) sebagai MUTASI PEMAKAIAN tersendiri. |
| `minimum_potong.py` | 27 | FASE G-0 — `inventory.min_cut_qty` (Pengaturan, Stok, Satuan & Alokasi): kain tidak dipotong lebih pendek dari |
| `movement_catalog.py` | 169 | ADAPTASI P0 (spec `docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md` §5 butir 3, §6.1) — |
| `movement_label_service.py` | 350 | movement_label_service — nomor dokumen yang LAYAK DIBACA pada mutasi stok. |
| `movement_report_service.py` | 990 | ADAPTASI P2 (spec `docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md` §6.3, §6.8 B-6) — |
| `movement_service.py` | 72 | ADAPTASI P0 (spec `docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md` §5 butir 2, §6.1) — |
| `muat_data.py` | 72 | Pembaca data untuk koleksi besar — satu tempat (G5-D): barang yang disebut dokumen, dan koleksi per kelompok. |
| `muat_pindah.py` | 118 | PP-03 (PG-918) — pindah gudang: hanya roll yang tercatat dimuat yang berangkat; yang tertinggal disebut dan te |
| `muat_truk.py` | 196 | G4-A — isi satu truk dibandingkan rencananya: barang yang tidak ikut, gudang asalnya, hasil tiap kiriman, dan  |
| `mungkin_kembar.py` | 218 | PP-15 — SATU pemeriksa "ini sudah pernah dicatat?" untuk yang tidak bisa dikenali dari nomornya: faktur tanpa  |
| `nama_pemasok.py` | 111 | Nama pemasok bagi pembaca tanpa `field_visibility.supplier` (bawaan: sales). |
| `niat.py` | 626 | G7-T — tahan mati di tengah transaksi: niat ditulis dulu, langkahnya bisa diulang, dan yang terhenti dilanjutk |
| `nilai_pengaturan.py` | 25 | KF-T7 — pembaca SATU nilai pengaturan untuk mesin; galat baca = bawaan registry (`02_STANDAR.md` §2.2, KF-06). |
| `nilai_retur_beli.py` | 273 | PP-12 — nilai retur ke pemasok, satu pintu (`hargai`) untuk retur manual, retur dari QC, dan retur terusan dar |
| `nominal.py` | 907 | G3-C — REDAKTOR NOMINAL satu pintu (permintaan pemilik 29 Nov; keputusan M36–M42). |
| `nota_debit_service.py` | 220 | PP-13 — NOTA DEBIT retur beli yang memotong hutang: satu pembaca yang masih tersedia, dan satu catatan pemakai |
| `notification_audience.py` | 239 | notification_audience — SATU penyelesai "siapa yang harus diberi tahu". |
| `notification_doc_ref.py` | 241 | notification_doc_ref — DOKUMEN yang dituju sebuah notifikasi (bukan hanya layarnya). |
| `notification_read.py` | 35 | Status DIBACA per orang. |
| `notification_scope.py` | 56 | notification_scope — SATU aturan "notifikasi mana yang relevan untuk pengguna ini". |
| `notification_service.py` | 943 | Notification service — pembuatan notifikasi + generator dari event REAL. |
| `obrolan_service.py` | 161 | Obrolan Kotak Kerja (G8-B): satu bentuk pesan untuk dokumen, tugas, dan kanal tim. |
| `ocr_openai_client.py` | 168 | GRN Fase 4 — satu-satunya modul yang meng-import `openai` (§4.8). |
| `ocr_sample_service.py` | 245 | Sample Uji OCR — foto SJ nyata + kunci jawaban yang dicek manusia, untuk mengukur ketepatan baca sebelum dipak |
| `ocr_sj_v2.py` | 159 | GRN Fase 4 — prompt & JSON Schema `sj-v2` (disalin persis dari Lampiran A & B spesifikasi GRN/OCR). |
| `od_biaya_service.py` | 273 | G1-H (X1-04) — biaya satu barang pesanan khusus per SATUAN DASAR barangnya: dasar laba, lantai nego, harga pok |
| `od_cancel_credit_note.py` | 118 | Keputusan owner 2026-10-21 — batal item Pesanan Khusus pada SO yang SUDAH TERBIT → NOTA KREDIT otomatis. |
| `od_pricing_service.py` | 407 | UAT 24 Okt (P2) — harga Pesanan Khusus sesuai arahan pemilik SO-12 + nego lewat harga khusus SO. |
| `ongkir_nota.py` | 358 | G4-A — ongkir yang ditanggung pelanggan → tagihan tambahan pesanannya. |
| `ongkir_retur_niat.py` | 234 | G4-B — jurnal ongkir retur yang tahan mati (`services/niat.py`). |
| `ongkir_service.py` | 623 | G4-A — ongkos kirim yang benar-benar dibayar, per PT, dan siapa yang menanggungnya. |
| `opname_aturan.py` | 160 | PP-18 — aturan opname per roll yang dipakai lebih dari satu tempat. |
| `opname_per_pt.py` | 609 | G3-A — OPNAME SATU KALI JALAN untuk semua PT di satu gudang. |
| `order_journey_service.py` | 392 | FASE E-8 (E8.14 · US12) — **PERJALANAN PESANAN** (read-only, untuk sales lapangan). |
| `outbound_task_state.py` | 160 | FIX-3b — TABEL TRANSISI status tugas ambil BARANG KELUAR (`wms_tasks`, `flow_type=outbound`, sumber SO & sampe |
| `owner_scope.py` | 445 | G1-E — SATU PINTU cakupan pemilik: siapa yang boleh membuka, mendaftar, dan mengubah dokumen ber-pemilik. |
| `papan_kirim.py` | 158 | G4-A — papan "Rencana kirim" logistik: semua kiriman yang belum selesai, satu baris per kiriman, terlihat sebe |
| `papan_stok.py` | 98 | Papan Status Persediaan per halaman (G5-D) — hitungan tab, total per satuan, dan pencarian di server. |
| `party_card.py` | 229 | MN-T3 — kartu pelanggan & kartu pemasok: bagian kartu menurut izin (K-18) dan bagian keuangan kartu pemasok. |
| `party_card_lists.py` | 343 | G4-A (Kartu Bagian 1, E2–E3) — daftar kartu PELANGGAN berhalaman: Pesanan berbarang, Surat Jalan per muatan |
| `party_resolver.py` | 680 | G5-A T3 (rancangan kartu pihak §6 E5, pendekatan B) — SATU pemeta jurnal → pihak. |
| `party_statement_service.py` | 411 | G5-A (kartu pihak Bagian 2, keputusan pemilik E5) — REKENING KORAN GABUNGAN & POSISI BERSIH per pihak per PT. |
| `pasokan_bebas.py` | 545 | G5-B (S11) — SATU hitungan "akan datang bebas": dari barang yang sedang datang, berapa yang sudah milik pesana |
| `pay_hold_service.py` | 411 | Lapor Bayar CBD & DP — tahan bayar SEBELUM gudang (rancangan |
| `payment_code_service.py` | 668 | PM-T2 — cara bayar & rekening tujuan di pesanan, kode bayar, dan instruksi bayar (`docs/blueprint/unit/PM-T2.m |
| `payment_method_service.py` | 267 | PM-T1 — SATU daftar induk cara bayar (`docs/blueprint/unit/PM-T1.md`, keputusan K-34, K-35). |
| `payment_plan_service.py` | 825 | FASE G-2 — **RENCANA PEMBAYARAN FLEKSIBEL** (`payment_plans`). |
| `payment_report_service.py` | 1115 | Lapor Bayar CBD & DP (LB-T1, LB-T3, LB-T4) — layanan laporan bayar pelanggan. |
| `payment_variance_service.py` | 1722 | FASE G-3 — **SELISIH PEMBAYARAN: LEBIH & KURANG BAYAR** (`payment_variance_decisions`). |
| `pdf_engine.py` | 465 | pdf_engine.py — Mesin render PDF asli (server-side) untuk semua dokumen bisnis. |
| `pdf_lampiran.py` | 78 | P1-E (N2) — lampiran Daftar Kemasan dibagi menurut tinggi barisnya, supaya "Lampiran x/y" = lembar kertas yang |
| `pdf_pekerja.py` | 61 | Proses pekerja PDF: menerima HTML dari `cetak_pdf`, menjawab berkas PDF, satu per satu sampai jalurnya ditutup |
| `pdf_resolvers.py` | 2609 | pdf_resolvers.py — Ubah dokumen sumber (per doc_type) menjadi CONTEXT ternormalisasi |
| `pdf_service.py` | 998 | pdf_service.py — Orkestrasi render dokumen: template config + branding entitas + |
| `pegangan.py` | 285 | G7-T — pegangan: proses yang hidup memperpanjang kuncinya; proses yang sudah kehilangan kuncinya berhenti menu |
| `pemasok_barang.py` | 70 | PP-07 — pemasok yang biasa memasok sebuah barang, untuk mengisi Saran Beli, permintaan, dan kartu Tanya KN. |
| `pembagian.py` | 257 | G5-B (putaran 6) — membagikan barang yang baru bebas ke pesanan yang menunggu, di satu tempat. |
| `pembatalan.py` | 300 | PP-41 — SATU pintu membatalkan uang yang sudah tercatat, dari dokumennya. |
| `pembatalan_antar_pt.py` | 185 | PP-41 (PG-577) — uang antar-PT yang salah catat dibatalkan di DUA buku sekaligus: kas kembar, jurnal kembar, d |
| `pembatalan_dokumen.py` | 421 | PP-41 — aturan batal per dokumen untuk pintu `pembatalan.py`: apa yang dibalik, kapan ditolak, dan bagaimana d |
| `pemegang_roll.py` | 187 | PP-06 — SIAPA MEMEGANG satu roll: satu jawaban dan satu kalimat untuk semua layar. |
| `pemilik_dokumen.py` | 143 | G1-C — SATU penyaring kepemilikan per koleksi, dipakai daftar layar DAN unduhan Pusat Export. |
| `penalty_service.py` | 932 | FASE G-2 — **DENDA KETERLAMBATAN SEBAGAI DOKUMEN** (`penalties`). |
| `penanda_per_pt.py` | 65 | Penanda per PT sekali tulis — SATU pembantu untuk saklar "PT ini sudah pindah" (Kas & Bank 1 akun per rekening |
| `penanggung_tagih.py` | 117 | G2-B (10-DP-02, DP-03; keputusan pemilik M2, O1-6) — SATU aturan "penanggung jawab tagih" pesanan. |
| `penjualan_saya_service.py` | 148 | G4-E (N2-b; keputusan pemilik O1-1, O1-6, O1-7) — layar "Penjualan Saya": pesanan, retur, dan outstanding mili |
| `penyaji_sample.py` | 243 | Penyaji sample R&D — SATU pintu yang memisahkan isi untuk divisi dari yang boleh dibaca orang lain. |
| `penyimpanan_awan.py` | 260 | G9-A — sambungan ke Cloudflare R2 (penyimpanan foto): pengaturan tersimpan, klien, dan operasi satu berkas. |
| `penyimpanan_foto.py` | 295 | G9-A — pengaturan "Penyimpanan foto" (Cloudflare R2) di Integrasi & Audit. |
| `penyimpanan_jenis.py` | 54 | G9-A — jenis berkas yang disimpan aplikasi: awalan path → nama sehari-hari. |
| `period_unlock_service.py` | 309 | FASE G-5 — UNLOCK PERIODE BEROTORITAS ("wajib dua orang & menutup sendiri"). |
| `periodic_posting.py` | 64 | PK-22 (FY-02, keputusan K-13) — tanggal buku jurnal PERIODIK: gaji, penyusutan aset, dan akrual insentif. |
| `perjalanan_service.py` | 1324 | G4-A — perjalanan: satu truk (atau satu serahan ke ekspedisi) yang membawa beberapa kiriman, boleh dari bebera |
| `permintaan_perubahan_service.py` | 1539 | G6-B (gelombang besar, keputusan pemilik 6) — SATU pintu "Permintaan perubahan" pesanan penjualan. |
| `persediaan_berjalan.py` | 129 | G7-T3 — saldo awal persediaan tidak dihitung selagi ada barang yang stoknya sudah berubah tetapi jurnalnya bel |
| `pesanan_ganti_kota.py` | 177 | G1-D (gelombang besar, tinjauan 3) — pesanan yang diubah jadi AMBIL SENDIRI tidak boleh memegang roll kota lai |
| `pesanan_tuntas.py` | 103 | G6-B putaran 5 — kunci pesanan untuk semua pintu yang membaca HARGA atau JUMLAH pesanan: koreksi yang prosesny |
| `petty_expense_service.py` | 901 | G5-C (KK-1, permintaan pemilik N8 + N14; keputusan O7-1, O7-2, O7-6) — **pengeluaran kas kecil** (`petty_expen |
| `petty_float_service.py` | 487 | Kas & Bank bagian 3 (C2) — **dana tetap kas kecil**: posisi per rekening dan **isi ulang** terkunci. |
| `picking_list.py` | 237 | ALUR-KIRIM (C2) — picking list: satu daftar per GUDANG untuk satu KIRIMAN pesanan, bukan satu per barang. |
| `pindah_gudang.py` | 384 | PINDAH-1 — melahirkan pindah gudang, menjaga isinya, dan melepas roll yang tertahan tanpa pindahan. Satu pintu |
| `pintu_status.py` | 251 | Pintu menulis status dokumen (G2-B): menulis dan mencatat kejadiannya sekaligus. |
| `placement_rules.py` | 439 | P02 (IMP-22/24/25) — evaluator penempatan BERSAMA untuk semua jalur (putaway manual, scan |
| `po_amendment_service.py` | 577 | Phase 7.2 — PO Amendment / Version History (logic extracted from router). |
| `po_board_service.py` | 664 | FASE P — **PAPAN PO PER LINI** (progres tahap seperti kertas kerja MD). |
| `po_close_settlement_service.py` | 94 | L02 LN-023-T02 — rekonsiliasi PO saat ditutup-kurang: sisa order, tagihan (AP) dan kelebihan bayar. |
| `po_line_guard.py` | 16 | KN-B15 — satu produk hanya boleh muncul di SATU baris PO (semua jalur: buat PO, PR→PO, amandemen). |
| `po_penolakan.py` | 255 | G1-H — akibat menolak PO yang menunggu persetujuan. |
| `po_persetujuan.py` | 216 | G1-H — kebutuhan persetujuan PO, dinilai dari isi PO yang AKHIRNYA dipakai: jenjang Aturan Persetujuan menurut |
| `po_pricing.py` | 82 | PK-28 (IV-03) — harga neto satu baris PO: SATU hitungan untuk nilai penerimaan barang (Dr Persediaan / Cr GR/I |
| `po_susun.py` | 382 | PP-07 (A19) — SATU penyusun PO untuk semua pintu. |
| `po_variance_task_service.py` | 201 | W2-REQ-06 — tugas keputusan MD atas selisih penerimaan PO (tunggu / amendment / short-close). |
| `pos_recommendation_service.py` | 287 | F-4b — POS advanced recommendations, dihitung dari histori `sales_orders` (TANPA AI, TANPA koleksi baru). |
| `posisi_kirim.py` | 261 | C6 — barang satu pesanan sampai mana: dipesan, sudah dikirim, dan sisanya. SATU perhitungan untuk rincian pesa |
| `posisi_retur.py` | 426 | G4-B — di mana barang retur sekarang, siapa pemegangnya, kapan kira-kira tiba, dan siapa yang harus bertindak. |
| `posisi_retur_saring.py` | 152 | G4-B — saringan "Posisi" di daftar retur jual dan retur beli, dikerjakan server supaya halaman dan jumlahnya b |
| `posting_registry.py` | 1722 | PK-18 (GL-02, GL-12, IV-04) — registri jenis dokumen yang menjurnal: SATU tempat panel Posting Gagal membaca |
| `pr_nilai_makloon.py` | 202 | G1-H (tinjauan 6) — nilai order makloon yang akan lahir dari PR, dan apakah persetujuan PR-nya mencakup nilai  |
| `pr_persetujuan.py` | 185 | G1-H — persetujuan Permintaan Pembelian (PR): jenjangnya, dan SATU pintu untuk menyetujui. |
| `pr_pisah_service.py` | 124 | G1-H — keluarkan sebagian baris satu PR ke PR baru; baris lainnya tetap berjalan di PR asalnya. |
| `pr_sourcing_service.py` | 1526 | FASE E — SOURCING PR: routing `purchase|makloon` + realisasi PR → PO / Order Makloon. |
| `price_approval_service.py` | 363 | Sub-fase 1.7 + F1b — bagian **BERSAMA** alur Harga Khusus (`price_approvals`). |
| `price_guard_service.py` | 258 | F1b — SATU definisi **batas bawah harga jual** (price floor) untuk seluruh sistem. |
| `pricelist_service.py` | 676 | F1a — Pricelist per-entitas (harga jual per-PT) dengan histori & tanggal efektif. |
| `printer_stuck_watch.py` | 94 | Sesi 15 — label tertahan: antrean label menunggu > N menit tanpa printer online di gudang itu. G1-B — label ya |
| `process_recipe_service.py` | 114 | M1 — Process Recipe service: CRUD helper + forecast konversi (aman). |
| `product_exclusivity.py` | 150 | PS-20 — Produk eksklusif per sales ("PO sendiri"). |
| `product_media_service.py` | 111 | Media per SKU, lokal, ber-versi CAS. Foto nyata/mockup ditinjau sebelum sales melihat. |
| `product_route_service.py` | 813 | MP-T1 — Rute Produk: urutan langkah dari bahan sampai barang, per artikel per PT. |
| `product_supersede.py` | 109 | PREP-A (K-OPN-06) — produk "digantikan oleh" (`superseded_by`). |
| `product_template_service.py` | 885 | F1b — Product Templates & Variants (pendekatan ADDITIVE/non-destruktif). |
| `product_variant_service.py` | 366 | Satu induk, SKU tetap: jalur bersama untuk seluruh penulis produk. |
| `production_service.py` | 806 | R6.4 — Produksi In-House (BOM + Work Order). |
| `profitability_service.py` | 568 | FINANCE — Analisis Profitabilitas / Margin (EPIC P0-2 · R5.6). |
| `purchase_requisition_service.py` | 651 | Depth #2 — Purchase Requisition (PR) service + Reorder/Replenishment. |
| `purchase_return_doc_state.py` | 69 | FIX-6 — TABEL TRANSISI status DOKUMEN Retur Beli (`purchase_returns.status`). |
| `purchase_return_remedy.py` | 356 | FIX-6 (keputusan pemilik 10 Nov 2026, D2 · audit B2a FLW-IN-11) — TOLAK QC + RETUR KE SUPPLIER dipilih PER KAS |
| `purchase_return_service.py` | 1706 | Depth #1 — Retur Beli (Purchase Return / Nota Debit). |
| `purchase_return_state.py` | 66 | R4 — Supplier RMA lifecycle untuk Retur Beli (Purchase Return). |
| `putaway_arrival_service.py` | 300 | PREP-C (K-GDG-10, K-RFID-10 — keputusan pemilik 8 Nov 2026) — TIBA BERTAHAP Putaway Order per trip. |
| `putaway_draft_service.py` | 446 | PREP-C (K-GDG-10 + K-GDG-04, keputusan pemilik 8 Nov 2026) — DRAF Putaway Order otomatis. |
| `putaway_order_service.py` | 716 | FASE R2 — PUTAWAY ORDER (PA): dokumen pemindahan roll dari gedung transit ke |
| `putaway_state.py` | 98 | FIX-10 — TABEL TRANSISI status Putaway Order (`putaway_orders`, termasuk DRAF PA PREP-C/FIX-3a). |
| `qc_inspection_service.py` | 422 | QC 4-Point Inspection service — Fase 6.2 (P1). |
| `qc_pesanan.py` | 658 | GQ-1 — QC yang diminta sales untuk satu pesanan: satu pintu dari permintaan sampai barangnya boleh berangkat. |
| `qc_service.py` | 713 | Depth #3a — QC Hold / Quarantine saat Goods Receipt. |
| `receiving_mode_service.py` | 84 | GRN Fase 7 — beralih penuh: mode penerimaan per badan usaha (`receiving.mode` = legacy | grn). |
| `receiving_roll_service.py` | 635 | Kelahiran roll `receiving` saat penerimaan (GRN Fase 1: dipindah dari `routers/inbound_scan_label.py`). |
| `receiving_uom_service.py` | 518 | FASE F-1 — PENERIMAAN BERBASIS **SATUAN SUPPLIER** (lanjutan Fase B & Fase E). |
| `recurring_template_service.py` | 484 | G6-A (VB-3; rancangan `docs/superpowers/specs/2026-11-29-vendor-biaya-design.md` §5.7; keputusan F7 "lahir dra |
| `redaksi_respons.py` | 219 | G3-C — SATU middleware redaksi respons JSON (12-NM-07; audit 07 §5.2): atribut stok (L01 `field_visibility`),  |
| `registration_freeze.py` | 156 | PREP-B (K-OPN-03) — pembekuan gerakan roll selama pendaftaran awal gedung. |
| `reimbursement_service.py` | 1179 | G5-C (KK-1, permintaan pemilik N14; keputusan O7-1, O7-5) — **klaim reimbursement karyawan tanpa uang muka** |
| `rekening_diganti.py` | 145 | PP-14 (C08, C42; PG-806, 1364) — rekening tujuan uang yang diganti: langsung berlaku, tetapi yang berwenang di |
| `reminder_policy.py` | 345 | KP-T7 — pengingat terjadwal yang bisa diatur: PENERIMA dan AMBANG per PT. |
| `rencana_keadaan.py` | 236 | G4-A — keadaan tiap kiriman, DIBACA dari tugas gudang, surat jalan, dan pengirimannya (tidak disimpan di pesan |
| `rencana_kirim.py` | 465 | G4-A — rencana kirim: SATU pembaca dan satu pemeriksa untuk "barang apa dikirim ke mana, kapan, dan lewat apa" |
| `rencana_tugas.py` | 377 | G4-A — barang yang sudah dicadangkan dibagi per kiriman, lalu tugas ambil gudang mengikutinya. |
| `rencana_ubah.py` | 328 | G4-A — mengubah rencana kirim: oleh sales sampai gudang mulai menyiapkan, oleh logistik sampai truk berangkat. |
| `repair_order_service.py` | 714 | UAT 24 Okt (P7) — dokumen Perbaikan (`repair_orders`, nomor RPR-…): roll jadi yang cacat / warnanya meleset |
| `repair_tagihan_service.py` | 179 | P1-A (temuan RP1) — tagihan jasa untuk perbaikan yang dikerjakan mitra. |
| `report_basis.py` | 517 | PK-41 (RP-01, RP-03, RP-05, RP-06, RP-11, RP-12; keputusan K-16) — dasar hitung laporan pendukung. |
| `restock_service.py` | 320 | PS-21(a) — Repeat/Restock 1-klik dari Sales Order → Purchase Requisition. |
| `restock_source_service.py` | 188 | P05 IMP-19 — sumber restock per ARTIKEL (product_templates) dan penegakan jalur PR/PO/MKO. |
| `retur_beli_roll.py` | 235 | P2-A (temuan 4 dan 5) — roll yang DIPEGANG retur lewat pemasok, dari diajukan sampai rollnya keluar atau kemba |
| `retur_tanpa_harga.py` | 169 | PP-07 — retur beli yang harga belinya belum diketahui. SATU tempat untuk nilai retur, tanda "Harga belum diisi |
| `return_attachment_service.py` | 87 | Lampiran bukti retur — satu jalur untuk retur ke supplier & retur antar-PT (permintaan pemilik 23 Okt 2026). |
| `return_chain_service.py` | 336 | FASE E-9 (E9.6) — **JEJAK RANTAI RETUR**. |
| `return_compensation_service.py` | 159 | LN-092 — cutloss & diskon retur (KLR-01/02/06/07, owner 2026-10-19). |
| `return_custody_service.py` | 152 | RQC-T3 — pemegang barang retur qc2: ambil dari pelanggan, tanda terima (cetak/WA), kembalikan ke pelanggan. |
| `return_cutloss_split_service.py` | 494 | CUT-01..05 — pemecahan fisik roll cutloss setelah QC: potongan baik / BS / dibuang. |
| `return_disposition_service.py` | 506 | LN-093 — tujuan barang retur berantai Sukacita → CST → supplier. |
| `return_evidence_service.py` | 72 | L08 LN-080-T03 — kewajiban bukti (lampiran) retur per tahap, dapat dikonfigurasi per badan usaha. |
| `return_exception_service.py` | 159 | LN-083/LN-092 — pengecualian retur (alasan + bukti foto + keputusan berwenang) dan gerbang settle. |
| `return_grade_impairment.py` | 115 | LN-091-T02 — kerugian turun grade barang retur. |
| `return_identity_service.py` | 220 | L08 LN-082 — identitas roll retur: roll utuh kembali dengan ID/nomor/EPC yang sama, |
| `return_intake_service.py` | 437 | FIX-6 (keputusan pemilik 10 Nov 2026, D5 · audit B2a FLW-IN-09) — barang RETUR PENJUALAN MASUK STOK saat dipin |
| `return_journey_service.py` | 486 | L08 LN-081 — perjalanan fisik barang retur per roll (terima → kirim/dalam perjalanan → tiba), |
| `return_logistics_service.py` | 216 | GL-01 × KLR-11 — biaya logistik retur: cara kirim, penanggung, dan jurnal otomatis. |
| `return_manifest_cost.py` | 180 | RQC-T6 — biaya kiriman retur ke Rancamalang: dijurnal sekali per kiriman (per revisi biaya), dibagi per roll k |
| `return_manifest_service.py` | 394 | RQC-T6 — kiriman retur ke Rancamalang (manifes, nomor `KRT-`): satu dokumen memuat banyak retur & roll (RQ-3f) |
| `return_manifest_trip.py` | 177 | RQC-T6 — kiriman retur ke Rancamalang: BERANGKAT dan TIBA (dipisah dari `return_manifest_service` supaya tiap  |
| `return_operator_view.py` | 149 | F-11-layar (uji pra-UAT 2026-10-21) — Gudang & QC membuka retur pelanggan untuk scan & QC. |
| `return_policy_service.py` | 559 | R0 — Return Policy Engine (Master Data). |
| `return_qc2_approval.py` | 158 | RQC — putusan boleh retur untuk retur pemeriksaan dua tahap (spec `docs/superpowers/specs/2026-12-16-retur-qc- |
| `return_qc2_bandung.py` | 211 | RQC-T7 — QC Rancamalang lewat SPK QC retur untuk retur pemeriksaan dua tahap (`flow="qc2"`) — bagian SPK. |
| `return_qc2_desk.py` | 293 | RQC-T10 — baris antrean meja untuk retur alur pemeriksaan dua tahap (`sales_returns.flow = "qc2"`). |
| `return_qc2_flow.py` | 319 | RQC — penanda alur retur pemeriksaan dua tahap (`sales_returns.flow = "qc2"`) dan gerbang bersama alur itu. |
| `return_qc2_migrasi.py` | 105 | RQC — migrasi sekali jalan retur QC dua tahap (spec §11 M4; dipanggil `bootstrap.run_bootstrap`, idempoten). |
| `return_qc2_nasib.py` | 455 | RQC-T8 — "Terapkan nasib" barang retur pemeriksaan dua tahap (`flow="qc2"`) per roll, sesudah QC Rancamalang. |
| `return_qc2_nasib_baca.py` | 93 | RQC-T8 — bacaan nasib barang retur qc2: panel Nasib barang per roll (`GET /sales-returns/{id}/qc2/fates`), tem |
| `return_qc2_ongkir.py` | 344 | RQC-T6 — ongkir retur tanggungan pelanggan untuk retur qc2 (spec |
| `return_qc2_precheck.py` | 277 | RQC — pemeriksaan awal retur di HP sales (spec retur QC dua tahap §5.5(1), §6.1, §12). |
| `return_qc2_stock.py` | 309 | RQC-T4 — nilai barang retur qc2 SEJAK NOTA KREDIT (spec §5.5(3), §6.2, §7; keputusan pemilik RQ-6 membalik D5) |
| `return_qc2_transit.py` | 436 | RQC-T5 — nilai dalam perjalanan roll retur qc2 SESUDAH nota kredit: mendarat saat barang tiba, ditandai hilang |
| `return_replacement_service.py` | 536 | LN-090 T02/T03 — pesanan pengganti nyata untuk retur tukar barang (KLR-03/04/05, owner 2026-10-19). |
| `return_ringkas_service.py` | 332 | G6-C — mengajukan retur jual dalam satu kali isi (komputer dan HP). |
| `return_roll_settlement_service.py` | 949 | UAT 23 Okt (permintaan pemilik) — PENYELESAIAN RETUR PER ROLL, boleh bertahap. |
| `return_rolls_service.py` | 349 | L08 LN-080 — retur hanya dari barang yang BENAR-BENAR terkirim (roll per SJ) + batas kumulatif atomik per SO. |
| `return_service.py` | 2536 | Sub-fase 1.11 — Returns & Barang Sisa |
| `return_settlement_policy.py` | 37 | LN-091/LN-092 — kebijakan penyelesaian retur (owner 2026-10-19: KLR-01/02/06/07/10). |
| `return_state.py` | 150 | R1 — State machine retur jual (Sales Return). |
| `return_supplier_claim_service.py` | 409 | RQC-T9 — draf klaim retur ke pemasok / makloon dari hasil QC Rancamalang (`return_supplier_claims`, nomor `KRP |
| `return_timeline_service.py` | 266 | L08 LN-081 — satu timeline kasus retur dengan jalur terpisah: izin · perjalanan masuk · |
| `rfid_incident_service.py` | 221 | FASE R6 — Insiden gate MERAH: alarm → acknowledge operator → resolve, |
| `rfid_ingest_service.py` | 355 | FASE R3 — Device Ingest API (kontrak hardware: gate Chainway UR300 / handheld / |
| `rfid_label_template.py` | 704 | PREP-F — templat label RFID 70 × 22 mm untuk printer Chainway CP30EN (+ pratinjau). |
| `rfid_live.py` | 207 | DS-T16 — sinyal "data seketika" untuk kejadian RFID (spec §13; inventaris RFID G1–G5, G7, G11, G14, G16). |
| `rfid_print_plan.py` | 1241 | Paket RFID A–B (20 Des 2026, `docs/superpowers/specs/2026-12-20-paket-rfid-abcd-design.md`) — RENCANA cetak la |
| `rfid_print_service.py` | 2412 | FASE R1 — Print job tag RFID (bulk dari GR/roll transit) + sesi verifikasi handheld. |
| `rfid_print_ulang.py` | 195 | G1-B (pemilik 23 Des) — CETAK ULANG label: satu roll atau beberapa roll terpilih, ke printer mana pun. |
| `rfid_printer_protocol.py` | 687 | PREP-F — protokol perangkat printer label RFID (connector PC gudang ↔ ERP), kontrak `kn-printer-1`. |
| `rfid_printer_tujuan.py` | 220 | G1-B (keputusan pemilik 23 Des) — PRINTER TUJUAN label, terpisah dari gudang roll. |
| `rfid_service.py` | 652 | RFID service (Fase 5 — SIMULATOR). |
| `rfid_v2_common.py` | 47 | Utilitas bersama protokol gate U300 V2 (dipakai rfid_v2_service & modul pendukungnya). |
| `rfid_v2_core.py` | 560 | Inti protokol gate U300 V2: kontrak 2.1, profil commissioning berversi, gate, lintasan, binding manual, protok |
| `rfid_v2_envelope.py` | 113 | PREP-D1 — pembangun envelope kontrak 2.1 (MURNI: tanpa DB/HTTP) untuk simulator lintasan, skrip |
| `rfid_v2_health.py` | 106 | PREP-D1 — aturan kesehatan reader U300 V2 → notifikasi (AUD-MW-17). |
| `rfid_v2_ingest.py` | 190 | Penerimaan bukti lintasan V2: event mentah (0.4), ringkasan TagSummary & tepi photo-eye GpiEdge (2.1). |
| `rfid_v2_kiosk.py` | 87 | PREP-D2 — status kios / layar monitor gate untuk reader V2 (bentuk sama dengan `/rfid/gate/{id}/status` lama)  |
| `rfid_v2_latch.py` | 118 | PREP-D1 — SATU kunci per gate (K-RFID-09 / AUD-MW-03). |
| `rfid_v2_params.py` | 96 | PREP-D1 — parameter lintasan per gate di profil commissioning BERVERSI (bukan konstanta kode). |
| `rfid_v2_policy.py` | 329 | PREP-D1 — kebijakan keputusan lintasan gate V2 (aturan bisnis tetap di `gate_evaluator`). |
| `rfid_v2_radio.py` | 814 | RFID-D (paket D, rancangan 20 Des 2026 disetujui pemilik) — form "Pengaturan reader" U300 tanpa JSON. |
| `rfid_v2_retention.py` | 261 | PREP-H — masa simpan bukti mentah gate RFID: arsip JSONL terkompresi di penyimpanan lokal → baru dihapus. |
| `rfid_v2_service.py` | 451 | Protokol gate U300 V2 (Kubus V2 + PREP-D1). Pengamatan tidak pernah mengubah stok atau akuntansi. |
| `rfid_v2_sessions.py` | 174 | PREP-D1 — sesi dokumen bertahap (K-RFID-10 / AUD-MW-22) + klaim crossing tanpa bocor (AUD-MW-08). |
| `rfid_v2_simulator.py` | 148 | PREP-D1 — simulator lintasan TANPA perangkat (alat admin/dev, dipakai paket E & UAT). |
| `rfid_v2_sources.py` | 218 | PREP-D1 — sumber dokumen gate V2: manifest dari dokumen bisnis (bukan dari klien) + auto-cocok (AUD-MW-15). |
| `rfq_service.py` | 492 | RFQ / Quotation service — Fase 6.1 (P1 Sourcing). |
| `rincian_pelanggan.py` | 265 | G5-C (S15) — isi rincian pelanggan yang sama untuk komputer dan HP: ringkasan belanja dan daftar yang dulu han |
| `rnd_catalog_validation.py` | 69 | Validate source relations before saving any R&D specification. |
| `rnd_flow_service.py` | 412 | UAT 24 Okt (P3/P4) — aturan alur R&D produk baru yang dipakai `rnd_sample_service` & router. |
| `rnd_gate.py` | 216 | FASE F (PS-12) — **Penjaga lifecycle produk** + resolver kebijakan R&D. |
| `rnd_kpi_export.py` | 554 | PS-18 — **EKSPOR LAPORAN KPI DESAINER** (CSV · Excel · PDF). |
| `rnd_kpi_service.py` | 777 | PS-18 — Layanan **KPI DESAINER** (kinerja pelaksana R&D yang terhitung sendiri). |
| `rnd_org_service.py` | 95 | PS-17 — Layanan Organisasi R&D (divisi + anggota). |
| `rnd_required_tests.py` | 91 | W2-REQ-03 — uji wajib SKU hasil MD (keputusan pemilik 2026-10-04: PERINGATAN, bukan blokir). |
| `rnd_revalidation_service.py` | 344 | L03 LN-034 — uji ulang SKU existing per supplier: siklus terpisah, hasil teknis tanpa kontrak, keputusan PIC. |
| `rnd_sample_service.py` | 2004 | FASE F · PS-12/13/14/18/19 — Layanan **PERMINTAAN SAMPLE** (`md_samples`), |
| `rnd_sla_service.py` | 176 | PS-18 — **ESKALASI SLA SAMPLE R&D** (dari papan pasif menjadi pengingat aktif). |
| `rnd_spec_service.py` | 755 | FASE F · PS-12 — Layanan **SPESIFIKASI PRODUK versi R&D** (`md_specs`). |
| `role_desk_service.py` | 678 | U-2 (2026-09) — Meja Saya: satu layar tiap pagi berisi apa yang menunggu tindakan pemegangnya. |
| `role_insight_service.py` | 242 | PR-T6 — RINGKASAN, POTRET, dan RIWAYAT peran untuk layar "Peran & Hak Akses" dan "Akun & Akses". |
| `role_reality_service.py` | 691 | **CEK KENYATAAN PERAN** — utang migrasi (ii) FASE E-8/E-6. |
| `roll_adjust_service.py` | 160 | ADAPTASI P4 — SATU fungsi inti penyesuaian qty roll (spec `docs/superpowers/specs/2026-12-20-mode-adaptasi-inv |
| `roll_correction_service.py` | 482 | ADAPTASI P4 — UBAH DATA ROLL (ERP `POST /inventory/rolls/{id}/correct` + C5 `POST /api/handheld/rolls/{id}/cor |
| `roll_cost_history.py` | 129 | services/roll_cost_history.py — JEJAK setiap perubahan HPP satu roll. |
| `roll_ditolak_pesanan.py` | 789 | Roll yang sudah dipegang pesanan (atau disisihkan) lalu DITAHAN: MD Quality menolak warnanya, QC 4 poin gagal, |
| `roll_hold_service.py` | 532 | Tahanan roll: SATU pintu, dan tiap tahanan punya PEMILIK (G3-C putaran 4). |
| `roll_service.py` | 3744 | Roll service (Fase 0.5) — Roll-as-SSOT inventory engine. |
| `roll_state.py` | 398 | FIX-10 (audit 9 Nov 2026 B3a SSOT-1) — SATU penulis status roll (`inventory_rolls.status`). |
| `roll_timeline_service.py` | 698 | JEJAK BARANG / INFO ROLL — SATU fungsi riwayat roll untuk ERP dan C5 (ADAPTASI P3, |
| `saga_lock_watch.py` | 99 | services/saga_lock_watch.py — PEMANTAU KUNCI SAGA MENGGANTUNG (T-01 Opsi B). |
| `saldo_tertinggal.py` | 97 | G7-T — saldo gudang dan lot yang tertinggal karena prosesnya putus. |
| `sales_force_service.py` | 1107 | Sales Force service (KN_17 §6) — KPI per salesperson + komisi (pencairan + tiered). |
| `sales_order_dashboard.py` | 99 | Dasbor Pesanan HP sales — omzet, status, tren 8 minggu, pelanggan teratas & pesanan butuh tindakan (data milik |
| `sales_order_helpers.py` | 420 | Helper functions extracted from routers/sales_orders.py. |
| `sales_order_niat.py` | 57 | G7-T (UANG-08) — pesanan yang prosesnya mati di tengah pembuatan (`niat_transaksi` jenis `sales_order`). |
| `sales_ownership.py` | 166 | FASE E-8 (E8.4 · US11) — **SATU definisi "Pesanan Saya"**. |
| `sales_p04_service.py` | 394 | P04 — aturan grade pelanggan, kandidat roll berkelayakan, ringkasan stok Sales, rujukan pemenuhan pesanan. |
| `sales_return_transition.py` | 47 | FIX-6 — TULIS status Retur Penjualan (`sales_returns`) lewat tabel transisi + CAS + `status_history`. |
| `sales_stock_service.py` | 112 | Stok GLOBAL untuk layar sales (Kasir/POS, katalog): sales tidak memilah per entitas — |
| `samar_berkas.py` | 202 | G5-D — SATU pintu berkas: kode dan nama barang di CSV, Excel, halaman cetak, dan PDF tampil seperti di layar p |
| `sample_sale_service.py` | 688 | §3-C Jual Sample — SATU alur dengan pesanan roll (keputusan pemilik 2026-09-16). |
| `saringan_gudang.py` | 421 | Saringan pekerjaan gudang, dikerjakan di server (G3-A, keputusan pemilik G2). |
| `saringan_layar.py` | 115 | G1-C — saringan LAYAR untuk unduhan: layar yang menyaring memakai aturan server (kelompok status "Penjualan Sa |
| `saved_view_service.py` | 285 | FIX-8 (K-B4-12 = YA, B4 §3.4 [6–8]) — TAMPILAN TERSIMPAN daftar utama gudang. |
| `scheduler_service.py` | 1050 | R6.5 — Scheduler (APScheduler) untuk alert & notifikasi terjadwal. |
| `secret_box.py` | 69 | KP-T8 (KP-15) — satu cara menyimpan rahasia (docs/blueprint/unit/KP-T8.md, bagian Server · Pembungkus rahasia) |
| `serempak.py` | 47 | G5-D — beberapa pekerjaan yang tidak saling menunggu dijalankan bersamaan, hasilnya tetap berurutan. |
| `shipment_load_service.py` | 295 | G1-E (SJ-1 + SJ-2) — **MUATAN**: satu nomor Surat Jalan = satu SO × satu gudang × satu kendaraan. |
| `shipment_service.py` | 312 | Shipment service (Sub-fase 1.8) — partial/multi shipment, SSOT-safe. |
| `siap_dimuat.py` | 220 | ALUR-KIRIM (C1, C3) — barang yang sudah ada di tempat muatnya dan menunggu dibuatkan pengiriman. |
| `simpan_usang.py` | 247 | P1-C — satu pintu untuk "layar ini sudah usang": simpanan orang lain tidak tertimpa diam-diam. |
| `site_receiving_service.py` | 121 | UAT 24 Okt (P9, fase F1) — LOKASI (site) sebagai tujuan kirim & konteks kerja. |
| `site_stock_service.py` | 68 | UAT 24 Okt (P8, fase F1) — stok per LOKASI untuk katalog POS / HP. |
| `so_approvals.py` | 389 | F5 — Unified Approval SSOT pada Sales Order (`pending_approvals[]`). |
| `so_cancel_service.py` | 998 | services/so_cancel_service.py — permintaan batal pesanan + persetujuan (BTP-2). |
| `so_close_remaining_service.py` | 786 | services/so_close_remaining_service.py — tutup sisa pesanan yang dikirim sebagian (BTP-4). |
| `so_delivery_service.py` | 83 | F-06 (uji pra-UAT 2026-10-21, keputusan owner Q-01a) — bukti terima (POD) menutup SO otomatis. |
| `so_lifecycle_service.py` | 196 | Inti siklus SO yang dipakai bersama rute & `so_release_service` (Trial 22 Okt 2026, E8): **ajukan persetujuan* |
| `so_line_cancel_service.py` | 237 | FE-01 lanjutan (keputusan owner 2026-10-21) — batalkan SATU baris SO yang lahir dari item Pesanan Khusus. |
| `so_override_service.py` | 904 | 2026-10 — mesin UBAH PESANAN. Yang belum disiapkan gudang bisa diubah, dinilai per barang dan per kiriman (PP- |
| `so_release_service.py` | 302 | Trial 22 Okt 2026 (E8/E10, keputusan pemilik) — **Periksa & lepas ke gudang** dalam SATU langkah Admin Sales. |
| `so_special_price_service.py` | 52 | Trial 22 Okt 2026 (E10, keputusan pemilik) — harga khusus yang diminta di CHECKOUT berlaku **hanya untuk pesan |
| `so_status.py` | 273 | F4 — SSOT Status SO 2-level: STAGE (induk, linear) + SUB-STATUS (anak, kontekstual). |
| `so_tracker_service.py` | 160 | Pelacak SO di setiap meja — pesanan aktif (baru muncul, hilang saat selesai/batal) beserta |
| `so_verify_service.py` | 344 | FASE E-8 (E8.13) — **VERIFIKASI ADMINISTRATIF** pesanan oleh Admin Sales. |
| `special_order_bayar.py` | 130 | PP-10 — syarat bayar dan PPN sebuah Pesanan Khusus: ditentukan saat pesanan khususnya dibuat, terlihat sejak a |
| `special_order_beli.py` | 359 | G1-H — barang pesanan khusus yang dipenuhi lewat PEMBELIAN, dari pintu mana pun PR dan PO-nya dibuat. |
| `special_order_brief.py` | 220 | special_order_brief.py — SATU penyusun isi pesanan khusus untuk semua penerimanya (G1-A). |
| `special_order_fulfillment.py` | 1139 | L03 LN-033 — rute pemenuhan per item Pesanan Khusus: supplier (PR→PO) atau makloon (PR→MKO). |
| `special_order_items.py` | 245 | L03 LN-030 — item Pesanan Khusus: multi-produk, sumber desain per item, redesign. |
| `special_order_link.py` | 80 | Tautan Pesanan Khusus (OD) ↔ SKU hasil R&D: SKU yang lahir dari OD otomatis jadi katalog eksklusif pelanggan. |
| `special_order_makloon.py` | 150 | G1-H (tinjauan 5) — kesiapan order makloon satu barang pesanan khusus. |
| `special_order_nilai.py` | 150 | G1-H — nilai BERLAKU satu pesanan khusus: per barang dan totalnya. Satu aturan untuk layar rincian, daftar, pr |
| `special_order_perkiraan.py` | 435 | G6-A — perkiraan selesai pesanan khusus: satu perhitungan untuk layar lacak, daftar, pemberitahuan sales, dan  |
| `special_order_permintaan.py` | 529 | G1-H — semua permintaan pembelian (PR) sebuah barang pesanan khusus, dari pintu mana pun lahirnya. |
| `special_order_phase2.py` | 1143 | special_order_phase2.py — Fase 2 Special Order (OD): |
| `special_order_routing.py` | 366 | special_order_routing.py — Fase 1 Special Order (OD) terstruktur: |
| `special_order_service.py` | 431 | Special Order Service - Sub-fase 1.12 |
| `special_order_status.py` | 125 | G1-H — keadaan pesanan khusus yang DITAMPILKAN. Satu aturan untuk saringan & angka daftar, unduhan, dan cetaka |
| `special_order_tutup_sisa.py` | 124 | G1-H — sisa pesanan khusus yang tidak jadi dikirim. |
| `status_history.py` | 50 | SSOT bentuk satu entri `status_history[]` — dipakai SEMUA koleksi. |
| `stock_analytics_service.py` | 527 | Stock Analytics service (Fase 5) — kelas laju jual + aging + nilai persediaan. |
| `stock_availability.py` | 132 | K-04 (keputusan pemilik 26 Okt 2026) — SATU definisi stok "Tersedia" & "Stok rendah". |
| `stock_bucket_service.py` | 921 | F2 — Multi-bucket Stock: operasi WIP & Hold (Pending SO) + papan bucket. |
| `stock_count_roll_service.py` | 646 | L10 LN-101 — opname per roll: snapshot scope node → scan → rekonsiliasi → finalisasi. |
| `stock_count_service.py` | 257 | P10 — stock opname: scope hitung per bin, adjustment per baris (CAS) + jurnal selisih. |
| `stock_figures.py` | 845 | FIX-2 (audit 9 Nov 2026 — B3a STK-1…14/SSOT-4/DUP-1…4, B1 UI-06/07/40) — SATU layanan angka stok. |
| `stok_pilih_roll.py` | 192 | PP-17 — kain yang ada di gudang tetapi TIDAK ikut "Tersedia", karena mutunya di bawah grade kode barangnya. |
| `stok_sales.py` | 168 | G5-B (S11) — tiga angka stok untuk yang berjualan: Tersedia · Dipesan · Akan datang bebas, per kota. |
| `storage_service.py` | 171 | Satu pintu penyimpanan berkas: disk server, dan Cloudflare R2 bila pemilik menghidupkannya (G9-A). |
| `store_credit_service.py` | 878 | R5.2 — Store Credit (Saldo Kredit Pelanggan) ledger service. |
| `subledger_check_service.py` | 509 | G6-D T7 (kartu pihak Bagian 4, E8; rancangan §6 "Cek harian", 08-DP-K10, 08-NL-11) — CEK HARIAN BUKU PEMBANTU. |
| `supplier_advance_cutover_service.py` | 453 | Kas & Bank bagian 4 (C8) — pindah saldo uang muka pemasok per PT: pratinjau, siapkan, setujui orang kedua, tol |
| `supplier_advance_mode.py` | 36 | Kas & Bank bagian 4 (C8) — penanda per PT: uang muka pemasok memakai akunnya sendiri. |
| `supplier_advance_service.py` | 916 | Kas & Bank bagian 4 (C8) — buku pembantu uang muka pemasok per PT, penahan pindah saldonya, dan daftar uang mu |
| `supplier_card_lists.py` | 322 | G4-A (Kartu Bagian 1, E3–E4) — daftar kartu PEMASOK berhalaman: tagihan, kontrabon, pembayaran, PO, retur beli |
| `supplier_dn_profile_service.py` | 251 | GRN — profil surat jalan per mitra (`supplier_dn_profiles`): format angka, nama lain, pemetaan barang. |
| `supplier_item_service.py` | 750 | FASE E — SERVICE `supplier_items` (Barang Supplier / katalog versi supplier). |
| `supplier_prepayment_service.py` | 903 | G5-B (E7 + VB-4 + O9-3) — UANG MUKA PEMASOK (UMP-): satu dokumen uang muka ke pihak pemasok tanpa PO/tagihan. |
| `supplier_service.py` | 603 | Depth #3 — Supplier Intelligence: Price-List resolution + Scorecard. |
| `syarat_kirim.py` | 533 | C5 — satu pintu syarat bayar: sebelum tugas gudang lahir dan sebelum surat jalan terbit, di SEMUA jalur. |
| `tagihan_po_service.py` | 352 | PP-12 — penyusun tagihan barang dari PO (`POST /api/vendor-bills`). Isinya diperiksa `services/isi_tagihan.py` |
| `tahap_retur.py` | 134 | G4-B — tujuh langkah satu retur untuk linimasanya: diajukan → disetujui → dibawa → tiba → diperiksa → keputusa |
| `tanggal_hutang.py` | 105 | G1-I (temuan X1-08) — tanggal lahirnya hutang dan uang muka pemasok, untuk menolak pelunasan yang mendahuluiny |
| `tax_center_service.py` | 468 | EPIC 7 — Pusat Pajak (PPN + PPh) service. |
| `tax_config_service.py` | 320 | TX-T1 (K-33, TX-06) — aturan pajak per PT yang bisa dijadwalkan, potret aturan di dokumen, dan data pajak pela |
| `tax_invoice_service.py` | 1531 | Faktur Pajak Jual (tax_invoices) service — Sub-fase 1.9. |
| `tax_remittance_service.py` | 770 | G1-B (TAX-S, 14-RB-04) — dokumen Setor pajak: PPN, PPh 23, PPh 4(2), dan jenis tambahan per PT. |
| `terbit_sj.py` | 455 | ALUR-KIRIM (C1) — surat jalan mulai berlaku: satu-satunya saat barang pesanan keluar dari stok. |
| `text_normalize.py` | 88 | K-1/K-2 (feedback klien 2026-09) — normalisasi penulisan (EYD) & nomor telepon/WhatsApp. |
| `three_way_policy.py` | 32 | KN-D16 (audit 2026-09-21) — SATU ambang toleransi 3-way match (PO ↔ terima ↔ faktur). |
| `tindak_lanjut.py` | 204 | G6-D — TINDAK LANJUT BERTANGGAL sales: satu daftar untuk kunjungan, prospek, dan interaksi. |
| `titik_pesan.py` | 62 | G1-I (temuan X1-12) — titik pesan ulang & jumlah pesan yang BERLAKU untuk satu barang. |
| `todo_berulang_service.py` | 267 | G4-E (N5-1) — TUGAS BERULANG: templat (`todo_templates`) + job `todo_recurring` (penjadwal) + pemberitahuan le |
| `todo_service.py` | 612 | G4-E (N5-1; permintaan pemilik 29 Nov, keputusan O4-2…O4-4) — TUGAS manual & berulang per staf. |
| `tolerances.py` | 9 | KN-A13 (audit 2026-09-21) — SATU sumber toleransi numerik. |
| `trace_print_service.py` | 89 | Cetak Jejak Dokumen — seluruh rantai dokumen satu jangkar sebagai satu PDF audit. |
| `tracking_service.py` | 134 | HRD H2 services — Live Field Tracking (WebSocket). |
| `transfer_receipt_service.py` | 823 | P03 (IMP-26/27) + sisa P02 — transfer terkait SO, penerimaan AKTUAL per roll, exception, cek ulang aturan tuju |
| `trip_service.py` | 261 | L07 LN-070/071 — daftar ambil gabungan beberapa pesanan per gudang, cek siap terbit surat jalan, dan manifest  |
| `tugas_otomatis.py` | 718 | Tugas otomatis dari kejadian dokumen (G8-B): pesanan disahkan → ambil barang, labdip ditolak → ulang labdip, d |
| `tugas_sopir.py` | 67 | G4-A — kiriman yang ditugaskan kepada seorang sopir, untuk PT mana pun. |
| `turn_notification_service.py` | 390 | Notifikasi "giliran Anda" — setiap dokumen berpindah tahap, peran yang harus bertindak |
| `turunan_pesanan.py` | 60 | G2-C (SKM-16) — kerja gudang yang lahir dari pesanan dan harus ikut ditutup ketika pesanannya mati. |
| `twin_journal.py` | 130 | PK-06 — Jurnal KEMBAR (dua buku PT) yang utuh dan bisa diulang per sisi (docs/blueprint/02_STANDAR.md §1 P6). |
| `uang_dobel.py` | 125 | G7-T — uang yang mungkin sudah dicatat ulang selagi prosesnya terhenti. |
| `uang_keluar.py` | 227 | PP-14 — SATU pintu orang kedua untuk uang keluar. |
| `uang_muka_mundur.py` | 233 | P1-F (INV-CASH-03) — kelebihan bayar yang sudah menjadi uang muka pemasok ikut mundur saat pembayaran asalnya  |
| `uang_muka_pemakaian_service.py` | 324 | G5-B (E7 + VB-4 + O9-3) — PEMAKAIAN uang muka pemasok: satu catatan per pemakaian baru (`uang_muka_pemakaian`) |
| `ubah_roll.py` | 149 | PP-27 (PG-722) — barang yang dibeli per roll: mengurangi, menambah, dan menggantinya memilih ROLL, dan jumlah  |
| `ubah_sebagian.py` | 347 | PP-27 — bagian mana dari pesanan yang masih bisa diubah, dinilai per barang dan per kiriman. |
| `uom_rules_service.py` | 515 | FASE B — REGISTRY KONVERSI SATUAN **GLOBAL** + TOLERANSI (D-06/D-07). |
| `uom_service.py` | 625 | Sub-fase 1.13 — UOM Conversion Engine (Multi-UOM). |
| `user_admin_service.py` | 440 | FASE E-2 — AKUN PENGGUNA TERTAUT BADAN USAHA (via HR) & PENEGAKAN AKSES. |
| `varian_pemasok_migrasi.py` | 855 | VP-2 (U01, V3; `docs/gelombang-besar/SPEK_VARIAN_PEMASOK.md` §1.6–§1.8) — memindahkan artikel yang SUDAH ADA k |
| `varian_pemasok_service.py` | 480 | VP-1 (U01, U04b, V1; `docs/gelombang-besar/SPEK_VARIAN_PEMASOK.md` §1) — satu kain = satu artikel, pemasok ber |
| `variant_axes.py` | 56 | Sumbu varian yang dapat dikonfigurasi pemilik (rnd.variant_axes_default / _optional). |
| `vendor_bill_service.py` | 756 | Vendor Bill service (Fase 5.2 — P0-2) — 3-Way Matching PO ↔ GR ↔ Bill. |
| `vendor_kind.py` | 170 | G4-C (VB-1, keputusan pemilik F2, M17) — JENIS vendor di satu master `suppliers`. |
| `versi_warna.py` | 1273 | VP-3 (`docs/gelombang-besar/SPEK_VARIAN_PEMASOK.md` §2) — satu warna dari beberapa pemasok di sisi PENJUALAN. |
| `wa_alert_service.py` | 302 | R6.5 — Kanal WhatsApp untuk notifikasi/alert (Kain Nusantara). |
| `wa_connection.py` | 276 | KP-T8 (KP-16) — satu koneksi WhatsApp untuk dua pemakai: Pengingat (`alerts`) dan Kirim Dokumen (`documents`). |
| `warehouse_profile_service.py` | 370 | FASE R0 — Profil gudang: site (lokasi), peran gedung, rules penyimpanan, gate config. |
| `warehouse_scope_service.py` | 304 | FASE E-4 (E4.1) — GUDANG BERSAMA vs GUDANG KHUSUS BADAN USAHA. |
| `warna_varian.py` | 197 | G5-B (S16) — SATU cara mengetahui warna tampil sebuah barang, dari Pustaka Warna (`color_library`). |
| `web_push_service.py` | 117 | Web Push (PWA) — kirim notifikasi lonceng ke HP walau aplikasi sedang ditutup. |
| `wilayah_service.py` | 213 | Wilayah (2026-09) — registry wilayah Indonesia (Kepmendagri 300.2.2-2138/2025 + kode pos) dan |
| `wms_health_service.py` | 125 | DASHBOARD KESEHATAN GUDANG — satu layar ringkas per gudang: |
| `work_desk_service.py` | 1804 | FASE E-8 (E8.7/E8.15/E8.20) — **MEJA KERJA BERBASIS ANTREAN** (Admin Sales & Finance). |
| `work_labels.py` | 59 | FIX-1 (K-B1-02, B2a FLW-IN-07) — label baris daftar PEKERJAAN FISIK lintas PT. |
| `zpl_text.py` | 18 | RF-11 — teks bebas di label ZPL di-encode lewat ^FH (hex escape) sehingga ^ ~ _ tidak pernah |

## Koleksi MongoDB (dari pola `db.<nama>.<op>` di kode produksi)

`ai_action_proposals`, `ai_chat_sessions`, `ai_fact_state`, `ai_feedback`, `ai_finance_packs`, `ai_insights`, `ai_result_cache`, `ai_results`, `ai_schedule_runs`, `ai_schedules`, `ai_usage_log`, `ai_user_templates`, `amendment_reasons`, `ap_payment_intents`, `approval_policies`, `approval_rules`, `ar_receipt_failures`, `ar_receipts`, `audit_logs`, `bank_accounts`, `bank_match_rules`, `bank_statement_formats`, `bank_statement_lines`, `biaya_kirim`, `bin_locks`, `budgets`, `business_entities`, `cash_advance_settlements`, `cash_advances`, `cash_counts`, `cash_deposits`, `cash_holdings`, `cash_out_requests`, `cash_transactions`, `client_dataset_imports`, `collection_followups`, `color_library`, `commission_period_rules`, `complaint_reasons`, `config_values`, `contra_bons`, `credit_gate_rejections`, `credit_notes`, `credit_overrides`, `crm_interactions`, `crm_leads`, `custom_roles`, `customer_balances`, `customer_credit_profiles`, `customer_grade_rules`, `customer_owner_history`, `customer_prices`, `customers`, `cycle_count_sessions`, `data_hygiene_log`, `data_hygiene_runs`, `design_categories`, `design_gallery`, `design_requests`, `design_tags`, `doc_amendments`, `document_branding`, `document_deliveries`, `document_signatures`, `document_templates`, `ekspedisi`, `entity_prices`, `esign_requests`, `etalase_bagian`, `expense_categories`, `export_jobs`, `export_templates`, `fact_ar_daily`, `fact_collections`, `fact_sales_lines`, `fact_shipment_sales`, `fact_stock_daily`, `fin_budget_rules`, `fin_depreciation_entries`, `fin_fixed_assets`, `finance_cases`, `fleet_vehicles`, `generated_documents`, `gl_accounts`, `goods_receipts`, `handheld_requests`, `handheld_tag_writes`, `hr_attendance`, `hr_devices`, `hr_employee_assignments`, `hr_employees`, `hr_field_tracks`, `hr_geofences`, `hr_holidays`, `hr_kpi`, `hr_leave_balances`, `hr_leave_requests`, `hr_org_units`, `hr_overtime`, `hr_pay_components`, `hr_pay_inputs`, `hr_payroll_runs`, `hr_payslips`, `hr_shifts`, `hr_statutory_remittances`, `hr_visits`, `idempotency_keys`, `incentive_components`, `incentive_rates`, `incentive_sheets`, `initial_registration_lines`, `inspections`, `integration_settings`, `interco_accounts`, `interco_charges`, `interco_loans`, `interco_returns`, `interco_settlements`, `interco_transactions`, `intercompany_eliminations`, `internal_requests`, `inventory_balances`, `inventory_lots`, `inventory_movements`, `inventory_rolls`, `invoices`, `journal_entries`, `kerja_baca`, `kerja_kanal`, `kerja_pesan`, `landed_cost_vouchers`, `location_corrections`, `location_migrations`, `login_attempts`, `logistics_deliveries`, `makloon_issue_plans`, `makloon_orders`, `makloon_shipments`, `makloons`, `manual_receipts`, `master_governance_batches`, `material_reservation_locks`, `material_reservations`, `md_samples`, `md_specs`, `mdq_cuts`, `mfg_boms`, `mfg_work_orders`, `migrations`, `mkt_accounts`, `mkt_campaign_costs`, `mkt_campaigns`, `mkt_posts`, `mkt_templates`, `niat_transaksi`, `nota_debit_pemakaian`, `notifications`, `number_sequences`, `ocr_sample_runs`, `ocr_samples`, `order_work_locks`, `payment_codes`, `payment_plans`, `payment_reports`, `payment_terms`, `payment_variance_decisions`, `pdf_templates`, `penalties`, `period_close_locks`, `period_closings`, `period_unlock_requests`, `perjalanan_kirim`, `permission_settings`, `petty_expenses`, `po_variance_tasks`, `price_approvals`, `process_recipes`, `process_stages`, `product_categories`, `product_lines`, `product_routes`, `product_templates`, `products`, `purchase_orders`, `purchase_requisitions`, `purchase_returns`, `push_subscriptions`, `putaway_orders`, `registration_area_status`, `reimbursement_claims`, `repair_orders`, `return_create_locks`, `return_manifests`, `return_roll_fates`, `return_supplier_claims`, `return_transit_values`, `rfid_cycle_counts`, `rfid_devices`, `rfid_incidents`, `rfid_observations`, `rfid_passages`, `rfid_print_jobs`, `rfid_reads`, `rfid_tag_events`, `rfid_tags`, `rfid_v2_crossings`, `rfid_verify_sessions`, `rfqs`, `rnd_person_divisions`, `roll_label_prints`, `roll_scans`, `sales_incentives`, `sales_orders`, `sales_return_policies`, `sales_returns`, `sales_targets`, `sample_price_master`, `sample_types`, `sessions`, `shipments`, `special_order_reconciliation`, `special_orders`, `store_credit_ledger`, `store_credit_redemptions`, `supplier_contracts`, `supplier_dn_profiles`, `supplier_items`, `supplier_prepayments`, `supplier_price_lists`, `supplier_roll_claims`, `suppliers`, `sys_digest_claims`, `sys_scheduler_runs`, `sys_wa_outbox`, `system_settings`, `tax_invoices`, `tax_invoices_in`, `tax_pph_records`, `tax_remittances`, `todo_tasks`, `todo_templates`, `turn_marks`, `uang_muka_pemakaian`, `uoms`, `user_onboarding`, `users`, `vendor_bills`, `visit_plans`, `warehouse_sites`, `warehouse_transfers`, `warehouses`, `wms_tasks`

## Frontend

| Fitur (`src/features/`) | Berkas | Baris |
|---|---:|---:|
| `__tests__` | 398 | 65858 |
| `admin` | 54 | 7089 |
| `approvals` | 14 | 1874 |
| `catalog` | 46 | 4630 |
| `costing` | 1 | 103 |
| `crm` | 68 | 8009 |
| `design` | 9 | 1119 |
| `designer` | 9 | 906 |
| `desks` | 32 | 3284 |
| `documents` | 55 | 4429 |
| `export` | 10 | 747 |
| `finance` | 199 | 36486 |
| `home` | 7 | 820 |
| `hr` | 39 | 6653 |
| `incentive` | 18 | 4210 |
| `inspections` | 21 | 2505 |
| `interco_prices` | 4 | 224 |
| `internal_requests` | 5 | 585 |
| `inventory` | 32 | 4652 |
| `kerja` | 11 | 1170 |
| `kunjungan` | 15 | 1350 |
| `logistics` | 37 | 3876 |
| `manager` | 3 | 386 |
| `marketing` | 13 | 1403 |
| `mobile` | 92 | 9385 |
| `notifications` | 1 | 70 |
| `orders` | 47 | 5888 |
| `pdf` | 5 | 1026 |
| `pettycash` | 17 | 4446 |
| `pos` | 33 | 3254 |
| `pricing` | 2 | 151 |
| `production` | 4 | 673 |
| `purchasing` | 148 | 22359 |
| `rfid` | 51 | 9227 |
| `rnd` | 69 | 6543 |
| `sales` | 163 | 19558 |
| `sales_admin` | 18 | 2810 |
| `samples` | 12 | 1136 |
| `settings` | 81 | 13667 |
| `tanya` | 27 | 2401 |
| `todo` | 5 | 508 |
| `transfers` | 1 | 18 |
| `wms` | 174 | 21369 |

**Komponen bersama (`src/components/*.jsx`, 145):** `AlasanTombolMati.jsx`, `ArchivedReadOnlyBanner.jsx`, `AskKnButton.jsx`, `AttachmentThumb.jsx`, `AturanList.jsx`, `AuditHistoryPanel.jsx`, `BackToOriginBar.jsx`, `BaseFabricPicker.jsx`, `BatalkanUang.jsx`, `BentrokIsian.jsx`, `BinSelect.jsx`, `BudgetCheckNotice.jsx`, `Button.jsx`, `CashAccountField.jsx`, `CommandPalette.jsx`, `ConfirmHost.jsx`, `ConfirmModal.jsx`, `CoreWidgets.jsx`, `DaftarRincian.jsx`, `DateRangeFilter.jsx`, `DecimalInput.jsx`, `DesktopOnlyNotice.jsx`, `DetailDrawer.jsx`, `DetailModal.jsx`, `DetailParts.jsx`, `DetailPopup.jsx`, `DocNumber.jsx`, `DrafPerbaikan.jsx`, `DualName.jsx`, `EmptyState.jsx`, `EntityBadge.jsx`, `EntityGatedButton.jsx`, `EntityRequiredNotice.jsx`, `EntityScopeBanner.jsx`, `EntitySwitcher.jsx`, `ErrorBoundary.jsx`, `ErrorNotice.jsx`, `ExportMenu.jsx`, `FilterChips.jsx`, `FilterSelect.jsx`, `FocusNotice.jsx`, `FormModal.jsx`, `FormSection.jsx`, `FulfillmentInfo.jsx`, `GantiSandi.jsx`, `Grafik.jsx`, `GroupEntityBadge.jsx`, `GuidedTour.jsx`, `HasilImpor.jsx`, `HelpTip.jsx`, `HubTabs.jsx`, `JanjiTerdampak.jsx`, `JendelaPortal.jsx`, `JournalStatusBadge.jsx`, `KNDatePicker.jsx`, `KNDateTimePicker.jsx`, `KNMonthPicker.jsx`, `KNMultiSelect.jsx`, `KNPager.jsx`, `KNSelect.jsx`, `KNTimePicker.jsx`, `Kalender.jsx`, `KotaSelect.jsx`, `Kotak.jsx`, `LabelPrinterModal.jsx`, `LangkahList.jsx`, `LencanaStok.jsx`, `LineFilter.jsx`, `LinkCard.jsx`, `ListControls.jsx`, `ListPageParts.jsx`, `ListToolbar.jsx`, `LiveStatusDot.jsx`, `LoadingLine.jsx`, `LocationFields.jsx`, `LocationScopeBar.jsx`, `LoginScreen.jsx`, `MakloonLockBadge.jsx`, `MakloonSelect.jsx`, `MediaLightbox.jsx`, `MetricRow.jsx`, `MixedLotConfirmModal.jsx`, `MoneyInput.jsx`, `NotificationCenter.jsx`, `OkNotice.jsx`, `OpeningCostBanner.jsx`, `OrderBrief.jsx`, `PageTabs.jsx`, `PagedRows.jsx`, `PaginationBar.jsx`, `PantoneFinder.jsx`, `Papan.jsx`, `PaymentBadge.jsx`, `PeggingModal.jsx`, `PemilikBarang.jsx`, `PeringatanTerpotong.jsx`, `PeriodUnlockBanner.jsx`, `PeriodUnlockCard.jsx`, `PerkiraanSelesai.jsx`, `PilihRoll.jsx`, `PosisiRetur.jsx`, `PrinterStatusWidget.jsx`, `ProductColorChip.jsx`, `ProductColorTriad.jsx`, `ProductGallery.jsx`, `ProductQuickView.jsx`, `ProductSelect.jsx`, `QcRequestPicker.jsx`, `QcStatusBadge.jsx`, `QtyDual.jsx`, `ResponsiveTable.jsx`, `ReturnPolicyEditor.jsx`, `ReturnTimeline.jsx`, `RevisionProgress.jsx`, `RollCheckChips.jsx`, `RollLabelActions.jsx`, `RollPicker.jsx`, `RollReconcileSheet.jsx`, `RowMenu.jsx`, `SalesStockSummary.jsx`, `SampleKindChooser.jsx`, `SaringHp.jsx`, `SaringanGudang.jsx`, `SaringanPt.jsx`, `SavedViewsMenu.jsx`, `ScopeReadOnlyBanner.jsx`, `SearchInput.jsx`, `SeeAllModal.jsx`, `SiteSelect.jsx`, `SoStatusBadges.jsx`, `StatusBadge.jsx`, `StockFigures.jsx`, `StokSales.jsx`, `StoreCreditBadge.jsx`, `SupersedeHint.jsx`, `TableFilter.jsx`, `TandaJanjiRoll.jsx`, `TitikWarna.jsx`, `TourMenu.jsx`, `TreeCell.jsx`, `UomConvertHint.jsx`, `UomInputConvert.jsx`, `VariantAxisPicker.jsx`, `VersiWarna.jsx`, `WaitingQueueBoard.jsx`

**Hooks (`src/hooks/`):** `use-toast.js`, `useAcuan.js`, `useAksiKosong.js`, `useAppActions.js`, `useAppNavigation.js`, `useAturanSandi.js`, `useBlobUrl.js`, `useBukaDokumen.js`, `useCanDecide.js`, `useCaseDeepLink.js`, `useCatalogMasters.js`, `useConfigDeepLink.js`, `useDaftarLokal.js`, `useDeepLinks.js`, `useDomainEnums.js`, `useDrafOtomatis.js`, `useEffectivePrices.js`, `useFocusDoc.js`, `useGalatJendela.js`, `useGrades.js`, `useHalamanOtomatis.jsx`, `useIntentKey.js`, `useIsMobile.js`, `useKatalog.js`, `useKirim.js`, `useKolomMenuGudang.js`, `useKolomMuat.js`, `useListSearch.jsx`, `useLive.js`, `useLiveAppSlices.js`, `useLiveList.js`, `useLogisticsDeepLink.js`, `useMenuGudang.js`, `useMuatUlang.js`, `usePagedList.js`, `usePagedRows.js`, `usePilihanPt.js`, `useProcessTypes.js`, `useReceivingMode.js`, `useReceivingUom.js`, `useRingkas.js`, `useRndDeepLink.js`, `useSaatBuka.js`, `useSavedViews.js`, `useSessionSync.js`, `useSimpanLama.js`, `useSimpanUsang.js`, `useSyaratPesanan.js`, `useTabTerlihat.js`, `useTampilanHp.js`, `useTempatTab.js`, `useTombolCari.js`, `useTraceDeepLink.js`, `useUomConversions.js`, `useViewDeepLink.js`, `useViewPreset.js`

**Utils (`src/utils/`):** `actorLabel.js`, `alamatPelanggan.js`, `apiError.js`, `batasMutu.js`, `batasTunggu.js`, `cleanText.js`, `csvExport.js`, `decimalInput.js`, `docLink.js`, `docPrint.js`, `docStatus.js`, `entityLabel.js`, `escapeLayers.js`, `exportSpec.js`, `feedback.js`, `formatters.js`, `fotoTitipan.js`, `fulfillment.js`, `intentKeys.js`, `isianBerubah.js`, `isianTertutup.js`, `janjiRoll.js`, `kamusStatus.json`, `keepPending.js`, `labelQueue.js`, `lapisan.js`, `lifecycle.js`, `moneyConfirm.js`, `moneyRequest.js`, `offlineQueue.js`, `orderBilling.js`, `overlayDismiss.js`, `parseMoney.js`, `pasokan.js`, `pecahanPt.js`, `pembatalanUang.js`, `penjagaIsian.js`, `periksaPesanan.js`, `polaKode.js`, `pricing.js`, `productImage.js`, `productSearch.js`, `ptLain.js`, `qtyByUnit.js`, `qtyDualCsv.js`, `refreshSignal.js`, `rencanaKirim.js`, `riwayatKembali.js`, `rollLabels.js`, `salinTeks.js`, `sampleOrder.js`, `simpanUsang.js`, `sirenAlarm.js`, `soStatus.js`, `sourcingVisibility.js`, `statusVocab.js`, `tanpaKode.js`, `taxBreakdown.js`, `text.js`, `tutupBilaBerhasil.js`, `uom.js`, `uomCatalog.js`, `variants.js`, `viewAlias.js`, `warnaGrafik.js`, `writeScope.js`

## Berkas melewati batas ukuran

26 berkas.

| Berkas | Baris | Batas |
|---|---:|---:|
| `backend/routers/special_orders.py` | 1687 | 800 |
| `backend/routers/sales_returns.py` | 1363 | 800 |
| `backend/routers/rnd.py` | 1113 | 800 |
| `backend/routers/inventory.py` | 1087 | 800 |
| `backend/routers/rfid.py` | 1009 | 800 |
| `backend/routers/sales_orders_extra.py` | 1008 | 800 |
| `backend/routers/sales_orders.py` | 982 | 800 |
| `backend/routers/cycle_count.py` | 907 | 800 |
| `backend/routers/purchase_orders.py` | 896 | 800 |
| `backend/routers/vendor_bills.py` | 832 | 800 |
| `frontend/src/features/purchasing/makloon/MakloonWizard.jsx` | 709 | 500 |
| `frontend/src/features/finance/payments/ReceivePaymentModal.jsx` | 689 | 500 |
| `frontend/src/features/orders/OrderDetailPanel.jsx` | 680 | 500 |
| `frontend/src/features/purchasing/PurchaseReturns.jsx` | 678 | 500 |
| `frontend/src/features/purchasing/CashManagementView.jsx` | 632 | 500 |
| `frontend/src/features/pos/CheckoutDrawer.jsx` | 593 | 500 |
| `frontend/src/features/wms/manual/ManualReceiptImport.jsx` | 582 | 500 |
| `frontend/src/features/pettycash/ReimbursementView.jsx` | 569 | 500 |
| `frontend/src/features/finance/FinanceDesk.jsx` | 563 | 500 |
| `frontend/src/features/wms/manual/__tests__/ManualIssue.test.jsx` | 560 | 500 |
| `frontend/src/features/incentive/IncentiveSheetDetail.jsx` | 537 | 500 |
| `frontend/src/features/finance/TaxInvoices.jsx` | 514 | 500 |
| `frontend/src/AppViewRouter.jsx` | 509 | 500 |
| `frontend/src/features/finance/TaxCenterView.jsx` | 508 | 500 |
| `frontend/src/features/finance/interco/IntercoView.jsx` | 504 | 500 |
| `frontend/src/features/settings/entities/EntityDetailDrawer.jsx` | 501 | 500 |
