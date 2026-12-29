"""F0-B — Entity scoping core (Multi-Entity foundation).

Lapisan TERPUSAT agar semua modul (kini & nanti) sadar-entitas tanpa menulis
ulang logika. Berisi:
- **Scope Registry**: koleksi → nama field entitas (atau SHARED).
- **EntityContext** dependency: resolve entitas aktif dari user + header X-Entity-Id.
- **scope_query / stamp_entity**: helper query & tulis.

Pakai di endpoint:
    ctx = Depends(entity_ctx)                  # konteks entitas
    q = apply_entity_scope("sales_orders", {...}, ctx)  # filter otomatis
    doc = stamp_entity(doc, "sales_orders", ctx)  # stamp saat create
"""
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from fastapi import Request, HTTPException

from dependencies import current_user
from services.entity_context_service import (
    PRIMARY_ENTITY_ID, CROSS_ENTITY_ROLES, resolve_allowed_entities,
    all_active_entity_ids,
)

# ─── SCOPE REGISTRY ──────────────────────────────────────────────────────────
# Field entitas per koleksi. Nilai None = SHARED (tidak di-scope).
SHARED = None
SCOPE_FIELD: Dict[str, Optional[str]] = {
    # Inventory: pakai owner_entity_id (semantik kepemilikan, dukung konsinyasi)
    "inventory_rolls": "owner_entity_id",
    "inventory_balances": "owner_entity_id",
    "inventory_movements": "owner_entity_id",
    # Fase C — lot kelas satu: kepemilikan mengikuti roll (owner_entity_id)
    "inventory_lots": "owner_entity_id",
    # FASE E-0 (L15) — RFID mengikuti KEPEMILIKAN roll, jadi fieldnya `owner_entity_id`
    # (bukan `entity_id`). Tanpa ini registry salah field dan gate ikut salah menilai.
    "rfid_tags": "owner_entity_id",
    "rfid_reads": "owner_entity_id",
    "roll_label_prints": "owner_entity_id",  # LN-042-T03 — histori cetak label mengikuti pemilik roll
    "roll_scans": "owner_entity_id",     # Sesi 13 — jejak pindai HP gudang mengikuti pemilik roll
    # FASE R1/R2 — print job, verifikasi & putaway order mengikuti pemilik roll
    "rfid_print_jobs": "owner_entity_id",
    "rfid_verify_sessions": "owner_entity_id",
    "putaway_orders": "owner_entity_id",
    "material_reservations": "owner_entity_id",   # FIX-9 — cadangan bahan makloon mengikuti pemilik roll
    "warehouse_sites": SHARED,
    # G4-A — master ekspedisi dipakai semua PT; satu perjalanan (truk) boleh membawa kiriman beberapa PT sekaligus, jadi PT-nya
    # daftar (`entity_ids`), diperiksa di pintunya (`routers/logistik_rencana.py`).
    "ekspedisi": SHARED,
    "rekening_terakhir": SHARED,   # PP-14 — rekening pemasok/karyawan yang terakhir berlaku; tidak dibuka lewat rute mana pun
    "perjalanan_kirim": SHARED,
    # FASE R6 — log keamanan lintas entitas (insiden gate & cycle count)
    "rfid_incidents": SHARED,
    "rfid_cycle_counts": SHARED,
    # SHARED / global (tidak di-scope)
    "uoms": SHARED,
    # FASE E-4 (E4.1) — `warehouses` TETAP SHARED dengan sengaja. Pembatasan
    # pemakaiannya relasi BANYAK-KE-BANYAK (`sharing_mode` + `entity_ids`), bukan
    # satu kolom pemilik: satu gudang boleh dipakai 2 badan usaha tanpa dibuka
    # untuk semuanya. Aturan & pagarnya di `services/warehouse_scope_service.py`.
    "warehouses": SHARED,
    "products": SHARED,             # definisi SKU bersama (D1a) — kepemilikan via stok
    "product_templates": SHARED,    # F1b — template katalog (induk varian), SHARED lintas-entitas
    "color_library": SHARED,        # M0 — master warna Pantone-style, SHARED lintas-entitas
    "product_categories": SHARED,
    "business_entities": SHARED,
    "users": SHARED,
    "sessions": SHARED,
    "permission_settings": SHARED,
    "system_settings": SHARED,
    # ── FASE E-4 (E4.2/E4.3) — MASTER BERLAPIS: baris `entity_id="all"` = GLOBAL
    # (bawaan untuk semua badan usaha), baris ber-`entity_id` = OVERRIDE yang MENANG.
    # Dulu SHARED sehingga satu nilai memaksa seluruh grup: kop surat KSC terpakai
    # di dokumen CV Kanda Suka, dan syarat bayar badan usaha non-PKP tak bisa beda.
    # Mesinnya `services/entity_master_service.py`; daftar bacanya WAJIB memakai
    # `resolve_list_scope_inherit` supaya baris global tidak hilang dari layar.
    "payment_terms": "entity_id",
    "expense_categories": "entity_id",
    "document_templates": "entity_id",
    "sales_return_policies": "entity_id",
    # FASE L — master LINI PRODUK: berlapis global→badan usaha, sama seperti master
    # E-4 di atas. Baris `entity_id="all"` = lini yang berlaku untuk seluruh grup.
    "product_lines": "entity_id",
    # FASE T — master TAHAPAN PROSES: berlapis global→badan usaha, sama seperti lini.
    "process_stages": "entity_id",
    # FASE S — master JENIS SAMPLING: berlapis global→badan usaha, sama seperti lini
    # & tahapan. Baris `entity_id="all"` = jenis yang berlaku untuk seluruh grup.
    "sample_types": "entity_id",
    # FASE I — master ALASAN KELUHAN RETUR: berlapis global→badan usaha, sama seperti
    # lini · tahapan · jenis sampling. Baris `entity_id="all"` = kode keluhan baku grup.
    "complaint_reasons": "entity_id",
    # PM-T1 — master CARA BAYAR (berlapis global → PT) dan pengajuan perubahan rekening (milik PT rekeningnya).
    "payment_methods": "entity_id",
    "bank_account_changes": "entity_id",
    # CR-T1 — profil kredit dan pengajuannya milik PT PESANAN (bukan PT pemilik data pelanggan).
    "customer_credit_profiles": "entity_id",
    "credit_profile_requests": "entity_id",
    # CR-T3 — penolakan gerbang kredit milik PT pesanan yang ditolak.
    "credit_gate_rejections": "entity_id",
    # PM-T2 — kode bayar milik PT pesanannya (unik lintas PT, dibaca lewat pesanan).
    "payment_codes": "entity_id",
    "number_sequences": SHARED,
    "counters": SHARED,
    "user_onboarding": SHARED,
    # FASE E-0 (L1) — notifikasi WAJIB per entitas. Baris ber-`entity_id: None`
    # = notifikasi sistem/global dan tetap terlihat di semua konteks
    # (dilayani `resolve_list_scope_inherit`, bukan `resolve_list_scope`).
    "notifications": "entity_id",
    # FASE E-0 (L7) — jejak audit. PERHATIAN: `audit_logs.entity_id` sudah lama
    # dipakai sebagai **id sumber daya** (resource id), bukan badan usaha. Karena itu
    # entitas bisnis disimpan pada field terpisah `scope_entity_id`.
    "audit_logs": "scope_entity_id",
    # R6.5 — Scheduler & kanal WhatsApp: infrastruktur sistem (lintas entitas).
    "sys_scheduler_runs": SHARED,
    "sys_wa_outbox": SHARED,
    "sys_berkas_awan": SHARED,   # G9-A — letak berkas foto (server/Cloudflare); PT-nya ada di dokumen pemilik foto
    # F0-E: Chart of Accounts = SHARED by-code (template bersama). Buku & saldo
    # terpisah per-PT hidup di `journal_entries.entity_id` (bukan di master CoA).
    "gl_accounts": SHARED,
}
DEFAULT_FIELD = "entity_id"

# Koleksi yang WAJIB ter-scope (untuk gate kepatuhan F0-C). Sisanya SHARED.
SCOPED_COLLECTIONS = {
    "sales_orders", "sales_returns", "special_orders", "price_approvals", "sample_requests",
    "ar_receipts", "cash_transactions", "bank_accounts", "journal_entries",
    "payment_reports",   # LB-T1 — laporan bayar CBD & DP milik satu PT
    # FASE G-8 — mutasi bank & perkakasnya WAJIB ter-scope. Sebelum fase ini
    # `bank_statement_lines` tidak terdaftar sehingga user PT-A cukup mengirim
    # `bank_account_id` PT-B untuk membaca mutasinya (ditutup + POC bukti-merah).
    "bank_statement_lines", "bank_statement_formats", "bank_match_rules",
    # FASE G-9 — kasus keuangan menyangkut UANG satu PT (titipan, refund, settlement)
    # sehingga wajib ter-scope: kasus PT lain tidak boleh terlihat maupun ditutup.
    "finance_cases",
    # FASE E-0 (L16) — drift nama dibetulkan: koleksi NYATA faktur pajak MASUKAN
    # bernama `tax_invoices_in` (bukan `input_tax_invoices` yang tidak pernah ada di DB).
    "tax_invoices", "tax_invoices_in",
    "contra_bons",                    # FASE G-7 — kontrabon (siklus tukar faktur supplier)
    "ap_payment_intents",             # PK-05 — niat bayar hutang (faktur/kontrabon) milik PT dokumennya
    # FASE G-6 — antar-PT (jual-beli): dokumen kembar, saldo pasangan, settlement/netting.
    # FASE G-6b — retur antar-PT (dokumen kembar nota retur ↔ nota kredit).
    "interco_transactions", "interco_accounts", "interco_settlements",
    "interco_returns",
    "purchase_orders", "purchase_requisitions", "rfqs", "vendor_bills",
    # FASE E-0 (L16) — drift kedua: koleksi NYATA voucher landed cost bernama
    # `landed_cost_vouchers`; nama lama `landed_costs` dipertahankan sebagai alias
    # supaya `assert_entity_access("landed_costs", …)` yang sudah dipakai tetap sah.
    "landed_costs", "landed_cost_vouchers", "incentive_rates", "customers", "suppliers",
    "inventory_rolls", "inventory_balances", "inventory_movements",
    "inventory_lots",                 # Fase C — lot kelas satu (D-10/D-26)
    "wms_tasks", "shipments",
    "goods_receipts", "supplier_dn_profiles",   # GRN Fase 2
    "ocr_samples", "ocr_sample_runs",   # Sample Uji OCR
    # FASE I — dokumen inspeksi (SPK QC). `qc_inspections` DICABUT pada commit yang
    # sama: koleksi itu terdaftar di sini sejak lama dengan **0 dokumen dan tanpa satu
    # pun penulis** (drift D2). Membiarkan nama mati di registry membuat gate
    # "menjaga" sesuatu yang tidak ada — dan agen berikutnya percaya koleksinya ada,
    # persis yang terjadi pada v1. Namanya juga bukan `qc_*` lagi karena cakupannya
    # lebih luas dari QC: penerimaan PO, hasil makloon, retur, dan barang pengganti.
    "inspections",
    # 2026-06 — JEJAK NILAI (HPP) roll. Ber-`entity_id` karena rollnya milik satu badan
    # usaha; riwayat nilai persediaan PT lain tidak boleh terbaca (endpoint
    # `/api/inventory/rolls/{id}/cost-history` menolak 403 di luar penugasan).
    "roll_cost_history",
    "entity_prices",
    "customer_prices",                # F1b — harga langganan per pelanggan×produk (SCOPED)
    "hr_employees", "hr_org_units",
    "hr_shifts", "hr_geofences", "hr_attendance", "hr_devices",
    "hr_field_tracks", "hr_visits",
    "hr_payroll_runs", "hr_payslips",
    "hr_statutory_remittances",       # PK-22 — setoran kewajiban gaji (BPJS, PPh 21) milik satu PT
    "hr_pay_components", "hr_pay_inputs",   # PY-T1 — komponen gaji per PT + antrean masukan komponen
    "hr_employee_assignments",        # PY-T2 — penugasan PT karyawan bertanggal berlaku (PT tujuan)
    "hr_holidays", "hr_tax_opening_balances",   # PY-T3 — hari libur PT + saldo awal pajak karyawan per PT
    "hr_leave_requests", "hr_leave_balances", "hr_overtime",
    "hr_kpi", "design_gallery",
    "logistics_deliveries",   # FB-02 — pengiriman logistik (foto muat/POD, posisi)
    "biaya_kirim",            # G4-A — ongkos kirim nyata, satu catatan per PT per perjalanan
    "fleet_vehicles",         # Armada internal (master kendaraan per badan usaha)
    "tax_pph_records",
    "tax_period_locks",               # PK-40 — kunci masa pajak per PT (dilaporkan / dibuka lagi)
    "visit_plans",                    # G6-D — rencana kunjungan mingguan sales, milik satu PT
    "ekatalog", "ekatalog_kunjungan",   # G8-A — e-katalog untuk pelanggan dan jejak dibukanya, milik satu PT
    "etalase_bagian",                 # gelombang besar G5-B — bagian sorotan etalase kasir, disusun per PT
    "todo_tasks", "todo_templates",   # G4-E (N5-1) — tugas manual & templat berulang milik satu PT
    "kerja_kanal",                    # G8-B — kanal tim milik satu PT (pesannya ikut pagar ruangnya, bukan daftar per PT)
    "recurring_templates",            # G6-A (VB-3) — templat tagihan & jurnal berulang milik satu PT
    "tax_remittances",                # G1-B (TAX-S) — setor pajak (PPN, PPh 23, PPh 4(2)) milik satu PT
    "mkt_campaign_costs",             # COMM-04 — realisasi biaya kampanye (uang satu PT)
    "makloons", "process_recipes",   # M1 — master mitra makloon + resep proses (SCOPED)
    "product_routes",                 # MP-T1 — rute produk per artikel per PT (mitra/kontrak milik PT)
    "makloon_orders",                 # M3 — transaksi makloon/subkontrak (SCOPED)
    "makloon_yield_rules",            # G5-D — aturan hasil makloon (susut/sisa/yield) per PT × tahap × artikel × mitra
    "makloon_shipments",              # MP-T5a — surat jalan kirim bahan makloon (per pengiriman)
    "supplier_contracts",             # Fase D/E — kontrak mitra & supplier (SCOPED)
    "doc_amendments",                 # FASE G-1 — amandemen dokumen finansial (SCOPED)
    "supplier_items",                 # Fase E — katalog barang versi supplier (SCOPED)
    "mfg_boms", "mfg_work_orders",    # R6.4 — Produksi in-house (BOM + Work Order) (SCOPED)
    "md_specs", "md_samples",         # FASE F — R&D: spesifikasi & permintaan sample (SCOPED)
    # Digitalisasi Formulir Sukacita (Cash Advance/Settlement + Kendaraan) — SCOPED
    "cash_advances", "cash_advance_settlements",
    "cash_holdings", "cash_deposits",   # PM-T4 — titipan tunai sales & setorannya (uang satu PT)
    "vehicles", "vehicle_usage_logs",
    # ── FASE E-0 (L15) — 18 koleksi ber-`entity_id` yang sebelumnya TIDAK
    # terdaftar (bukan SCOPED, bukan SHARED) sehingga lolos dari gate kepatuhan.
    # Keputusan per koleksi ditulis EKSPLISIT, tidak diam-diam.
    "notifications",                  # L1 — notifikasi milik entitas (global = entity_id None)
    "doc_events",                     # G2-B — catatan kejadian dokumen, PT = PT dokumennya
    "audit_logs",                     # L7 — jejak audit per entitas (field scope_entity_id)
    "payment_plans",                  # L2 — rencana bayar = uang satu entitas
    "payment_variance_decisions",     # L3 — keputusan selisih bayar
    "penalties",                      # L4 — nota denda
    "sales_targets", "sales_incentives",   # L5/L6 — target & insentif sales
    "incentive_components", "incentive_definitions",   # KM-T1 — komponen & versi definisi angka insentif per PT
    "incentive_sheets",                                # KM-T3 — lembar insentif (dokumen keputusan per PT)
    "fact_shipment_sales", "fact_collections",         # KM-T1 — fakta omzet terkirim & pencairan (turunan, per PT)
    # Gate merah lama 17 Nov (audit_entity_isolation E0.10 / POC E-0 L15): tiga koleksi ber-entitas belum terdaftar.
    "customer_balances",              # CR-T2 — saldo piutang tersimpan per (pelanggan, PT), turunan
    "fact_sales_lines",               # Tanya KN F1.1 — fakta baris penjualan per PT pesanan (turunan)
    "material_reservations",          # FIX-9 — cadangan bahan makloon per roll (field `owner_entity_id`)
    # Data latihan keuangan 18 Nov (sapuan statik baca-saja ke DB bersama): enam koleksi uang/buku ber-entitas lagi.
    "niat_transaksi",                 # G7-T — niat dokumen yang sedang lahir (kwitansi, pesanan), milik PT dokumennya
    "store_credit_redemptions",       # pemakaian saldo kredit pelanggan (uang satu PT)
    "collection_followups",           # tindak lanjut penagihan per PT
    "credit_overrides",               # izin lewat batas kredit per pesanan (PT pesanan)
    "period_closings", "period_unlock_requests",   # tutup buku & permintaan buka periode per PT
    "gl_account_mappings", "gl_account_mapping_history",   # pemetaan akun berlapis (global "" → PT)
    "warehouse_transfers",            # L13/L14 — transfer gudang (antar-entitas: lihat E0.8b)
    "purchase_returns",               # retur beli = dokumen entitas
    "repair_orders",                  # UAT 24 Okt (P7) — perbaikan / celup ulang roll milik entitas
    "credit_notes",                   # nota kredit = dokumen keuangan entitas
    "budgets", "fin_budget_rules",    # anggaran & aturannya per entitas
    "budget_history",                 # PK-39 — riwayat pagu (milik PT pagunya)
    "approval_rules",                 # aturan persetujuan (warisan global→entitas di E-4)
    "approval_policies",              # KP-T4 — kebijakan persetujuan (baris grup "all" + baris khusus PT)
    "cycle_count_sessions",           # stock opname per entitas
    "supplier_price_lists",           # daftar harga supplier = data komersial entitas
    "roll_label_prints",              # LN-042-T03 — histori cetak label roll
    "rfid_tags", "rfid_reads", "roll_scans",   # tag, pembacaan RFID & pindai HP mengikuti roll/entitas
    "rnd_person_divisions",           # penugasan orang R&D per entitas
    "customer_feedbacks",             # 2026-09 — feedback/komplain pelanggan per SO (warisan entitas SO)
    # ── FASE E-4 (E4.2/E4.3) — master berlapis (global → badan usaha). Terdaftar
    # SCOPED supaya gate kepatuhan ikut menjaga; baris global tetap sah dan dibaca
    # lewat `resolve_list_scope_inherit`/`entity_master_service`.
    "payment_terms", "expense_categories", "document_templates",
    "sales_return_policies",
    # FASE L — master lini produk (berlapis global→badan usaha). Terdaftar SCOPED
    # supaya gate kepatuhan F0-C ikut menjaga: lini khusus satu badan usaha tidak
    # boleh terbaca badan usaha lain, sementara baris global tetap terlihat semua
    # (dilayani `resolve_list_scope_inherit` / `entity_master_service`).
    "product_lines",
    # PM-T1 — master cara bayar (berlapis) + perubahan rekening yang menunggu orang kedua (rekening satu PT).
    "payment_methods", "bank_account_changes",
    "payment_codes",                  # PM-T2 — kode bayar pesanan (milik PT pesanan)
    # FASE T — master tahapan proses (berlapis global→badan usaha). Alasannya sama
    # dengan lini: tahap khusus satu badan usaha tidak boleh terbaca badan usaha
    # lain, sedangkan baris global tetap terlihat semua lewat
    # `resolve_list_scope_inherit`/`entity_master_service`.
    "process_stages",
    # FASE S — master jenis sampling (berlapis global→badan usaha). Alasannya sama
    # dengan lini & tahapan: jenis khusus satu badan usaha tidak boleh terbaca badan
    # usaha lain, sedangkan baris global tetap terlihat semua lewat
    # `resolve_list_scope_inherit`/`entity_master_service`.
    "sample_types",
    # FASE I — master alasan keluhan retur (berlapis global→badan usaha). Alasannya
    # sama dengan lini · tahapan · jenis sampling: kode keluhan khusus satu badan
    # usaha tidak boleh terbaca badan usaha lain, sedangkan baris global tetap
    # terlihat semua lewat `resolve_list_scope_inherit`/`entity_master_service`.
    "complaint_reasons",
    # FASE E-7 (E7d) — permintaan internal (sales minta barang dari badan usaha lain).
    # SCOPED pada badan usaha PEMINTA: PT lain tidak boleh membaca daftar permintaan
    # orang lain, dan sales hanya melihat permintaan miliknya (dijaga router).
    "internal_requests",
    # FASE D — permintaan desain (`<ENT>/DSR-#####`). SCOPED: pekerjaan desain milik
    # satu badan usaha (brief pelanggannya pun tidak boleh terbaca badan usaha lain).
    "design_requests",
    # FASE E-7 (E7f) — pinjaman uang antar-PT: dokumen kembar, satu baris per badan
    # usaha (pemberi & penerima), jadi SCOPED seperti `interco_transactions`.
    "interco_loans",
    # KM-T4 — tagihan antar-PT non-dagang (insentif sales lintas PT). `entity_id` = PT penagih; daftar & pelunasan
    # memakai pihak (`from_entity_id`/`to_entity_id`, `guard_party`).
    "interco_charges",
    # FASE E-7 (E7g) — aset tetap & histori penyusutannya milik SATU badan usaha
    # (jalur pindah aset antar-PT membuatnya berpindah lewat dokumen, bukan lewat
    # mengganti `entity_id` diam-diam). Sebelum ini koleksinya kosong sehingga gate
    # kepatuhan diam; begitu ada aset, ia wajib terdaftar.
    "fin_fixed_assets", "fin_depreciation_entries",
    # FASE E-7 — `approval_matrix_log` (PS-20) ber-`entity_id` sejak lahir dan sudah
    # ditulis SCOPED di `ENTITY_REGISTRY.md`, tetapi belum pernah terdaftar DI SINI.
    # Selama koleksinya masih kosong gate diam; begitu ada satu keputusan persetujuan
    # tercatat, gate langsung memerah ("koleksi ber-entitas tidak terdaftar") — itulah
    # yang terjadi saat pagar E7.2 diuji. Didaftarkan supaya jejak keputusan satu PT
    # tidak pernah terbaca PT lain dan gate menjaga selamanya.
    "approval_matrix_log",
    # FASE E-9 — `store_credit_ledger` = UANG milik pelanggan pada SATU badan usaha
    # (saldo kredit dari retur/kelebihan bayar). Sama seperti `approval_matrix_log`,
    # koleksinya kosong di data demo sehingga gate diam bertahun-tahun; begitu ada
    # satu retur diselesaikan dengan "store credit" (rantai retur E-9), gate langsung
    # memerah: sales PT-B membaca saldo kredit pelanggan PT-A lewat
    # `/api/store-credit` & `/api/store-credit/ledger`.
    "store_credit_ledger",
    # Gate audit_entity_isolation — jejak perubahan data hygiene mewarisi `entity_id`
    # dari master (pelanggan/supplier) yang diubah; baris tanpa entitas = master bersama.
    "data_hygiene_log",
    # KF-T6 — usulan jurnal manual yang menunggu orang kedua: buku satu PT.
    "journal_proposals",
    # CR-T1 — profil kredit per (pelanggan, PT) dan pengajuan perubahannya: plafon satu PT tidak terbaca PT lain.
    "customer_credit_profiles", "credit_profile_requests",
    # CR-T3 — penolakan gerbang kredit (isi permintaan pesanan + potret eksposur satu PT).
    "credit_gate_rejections",
    # Kas & Bank 1 (Tugas 3) — usulan pindah saldo kas ke akun per rekening: buku satu PT.
    "cash_account_cutovers",
    # Kas & Bank 4 (Tugas 3) — usulan pindah saldo uang muka pemasok: buku satu PT.
    "supplier_advance_cutovers",
    # Kas & Bank 1 (Tugas 4) — Pindah Dana antar dua rekening satu PT.
    "fund_transfers",
    # Kas & Bank 2 (C6) — pengajuan kas keluar manual di atas batas: kas satu PT yang menunggu orang kedua.
    "cash_out_requests",
    # Kas & Bank 3 (C3) — opname kas rekening tunai satu PT (saldo buku, selisih, piutang karyawan).
    "cash_counts",
    # G5-C (KK-1) — pengeluaran kas kecil satu PT (rekening kas kecil, kas + jurnal beban kategori).
    "petty_expenses",
    # G5-C (KK-1) — klaim reimbursement karyawan satu PT (jurnal beban / hutang reimburse, bayar kas atau slip gaji).
    "reimbursement_claims",
    # G5-C (BK-1) — Bukti Kas Keluar/Masuk satu PT (menunjuk 1…n kas satu rekening & arah; tanpa jurnal).
    "cash_vouchers",
    # G5-B (E7 + VB-4) — uang muka pemasok (UMP) dan pemakaiannya (potongan tagihan, kembali, hangus): uang satu PT.
    "supplier_prepayments", "uang_muka_pemakaian",
    "uang_keluar_hari",   # PP-14 — jumlah uang keluar per aksi, pemasok, dan hari (batas orang kedua "per pemasok per hari")
    "nota_debit_pemakaian",   # PP-13 — nota debit retur yang memotong tagihan saat dibayar
}
# BSK (Barang BS, spec §6.4) — penurunan nilai roll BS: dokumen satu PT (`entity_id` = PT pemilik roll).
SCOPED_COLLECTIONS |= {"bs_penurunan_nilai"}
# GUDANG-1 (U08) — isian harga pokok roll stok awal: dokumen satu PT (PT pemilik rollnya).
SCOPED_COLLECTIONS |= {"pengisian_harga_pokok"}
# BSK-T10 (spec §6.5) — pengajuan penghapusan barang BS: dokumen satu PT (`entity_id` = PT pemilik barang).
SCOPED_COLLECTIONS |= {"bs_penghapusan"}
# GRG-BSK-FIX (review akhir, M3) — daftar kirim bahan makloon (GRG-T3): dokumen satu PT (`entity_id` = PT SPK). Akses tetap
# lewat SPK (`routers/makloon_daftar_kirim.assert_akses_spk`); terdaftar supaya gerbang isolasi tidak menandainya.
SCOPED_COLLECTIONS |= {"makloon_issue_plans"}
# ADAPTASI P1a — Barang Masuk Manual: dokumen satu PT (`entity_id` = PT pemilik roll yang lahir).
SCOPED_COLLECTIONS |= {"manual_receipts"}
# ADAPTASI P1b — Barang Keluar Manual: dokumen satu PT (`entity_id` = PT pemilik roll yang keluar).
SCOPED_COLLECTIONS |= {"manual_issues"}

# Temuan lama #19 — koleksi Tanya KN (ai_*) TIDAK disaring per entitas melainkan per PENGGUNA
# (setiap baca wajib memakai `user_id` pemilik; admin boleh lintas pengguna). Hasil kueri sudah
# terpagar entitas saat dibuat (Scope.entity_ids), jadi pagar pengguna cukup. Didaftarkan di sini
# supaya gerbang registri tahu koleksi ini sengaja tidak masuk SCOPED_COLLECTIONS.
USER_SCOPED_COLLECTIONS = {
    "ai_chat_sessions", "ai_results", "ai_schedules", "ai_schedule_runs", "ai_user_templates", "ai_feedback",
    "ai_action_proposals",   # AG-T1 (D9) — kartu tindakan Tanya KN: dibaca pemiliknya (`user_id`); PT kartu = `entity_id`
    "ai_finance_packs",      # AG-T4 (D9) — paket tutup buku: dibaca pembuatnya (`user_id`); PT paket = `entity_id`
    "export_jobs", "export_templates",   # L11 — pekerjaan export milik pengguna (dibaca hanya oleh pemiliknya)
    # FIX-8 (K-B4-12) — tampilan tersimpan daftar: milik pengguna; dibagikan admin ke peran/PT lewat `share.*`
    # (penerima disaring `saved_view_service._applies_to` terhadap PT yang bisa ia baca). Tanpa `entity_id`.
    "saved_views",
}
# Koleksi sistem Tanya KN (status sinkron fakta, cache, log biaya) — bukan data bisnis per entitas.
SYSTEM_AI_COLLECTIONS = {"ai_fact_state", "ai_result_cache", "ai_usage_log"}

# Koleksi yang punya baris GLOBAL sah (berlaku untuk semua entitas) dan karena itu
# WAJIB memakai `resolve_list_scope_inherit` alih-alih `resolve_list_scope`.
# Nilai = daftar nilai field entitas yang dianggap "global".
INHERITED_GLOBAL_VALUES: Dict[str, List[Any]] = {
    "notifications": [None, ""],          # notifikasi sistem tanpa entitas
    "data_hygiene_log": [None, ""],       # perubahan pada master bersama (tanpa entitas)
    "audit_logs": [None, ""],             # jejak lama (pra-E0) belum ber-stempel
    "incentive_rates": ["all"],           # bawaan grup; override per entitas menang (E-4)
    "approval_rules": ["all"],            # idem
    "approval_policies": ["all"],         # KP-T4 — idem (baris PT menggantikan baris grup per jenis dokumen)
    # FASE E-7 (E7.4) — `cash_transactions` & `bank_accounts` SENGAJA TIDAK LAGI di sini:
    # keputusan pemilik 3a menghapus kas tingkat grup (setiap uang wajib milik satu badan
    # usaha). Dengan dicabut dari daftar ini, gate kepatuhan akan MEMERAH bila ada lagi
    # baris kas ber-`entity_id="all"` — itulah yang kita inginkan. Data lama dipetakan
    # lewat `scripts/migrate_e7_group_cash.py --report|--apply`.
    # FASE E-4 (E4.2/E4.3) — master berlapis. `""`/None ditoleransi karena baris
    # lama pernah ditulis tanpa stempel sebelum migrasi `migrate_e4_master_scoped.py`.
    "payment_terms": ["all", "", None],
    # LN-140 — supplier luar milik grup (`entity_id="all"`) dipakai semua PT; dulu hilang
    # dari daftar & pemilih PO di setiap badan usaha (rantai CST → supplier buntu).
    "suppliers": ["all"],
    # UAT 24 Okt (audit UI 027) — mitra makloon milik grup (`entity_id="all"`) dipakai semua PT; dulu daftar Mitra
    # Makloon & pemilih mitra di resep proses kosong padahal kontrak menyebut mitra itu.
    "makloons": ["all"],
    # G1-E — resep proses & harga beli lama ada yang bertanda "all" (berlaku semua PT): tetap bisa dibuka lewat id.
    "process_recipes": ["all"],
    "supplier_price_lists": ["all"],
    "expense_categories": ["all", "", None],
    "document_templates": ["all", "", None],
    "sales_return_policies": ["all", "", None],
    # FASE L — lini produk: baris global "all" WAJIB tetap terlihat di semua badan
    # usaha. Tanpa baris ini, layar Master → Lini Produk akan tampak kosong padahal
    # lininya sedang dipakai 12 layar lain.
    "product_lines": ["all", "", None],
    "payment_methods": ["all", "", None],   # PM-T1 — baris global cara bayar berlaku di semua PT
    "gl_account_mappings": ["", None],         # pemetaan akun global (entity_id kosong) berlaku di semua PT
    "gl_account_mapping_history": ["", None],  # idem — riwayat pemetaan global
    # FASE T — tahapan proses: baris global "all" WAJIB tetap terlihat di semua badan
    # usaha. Tanpa baris ini, pemilih langkah SPK & layar Master → Tahapan Proses
    # akan tampak KOSONG padahal tahapnya sedang dipakai SPK.
    "process_stages": ["all", "", None],
    # FASE S — jenis sampling: baris global "all" WAJIB tetap terlihat di semua badan
    # usaha. Tanpa baris ini, form Permintaan Sample tidak menawarkan satu jenis pun
    # dan pekerjaan sampling berhenti sama sekali.
    "sample_types": ["all", "", None],
    # FASE I — alasan keluhan retur: baris global "all" WAJIB tetap terlihat di semua
    # badan usaha. Tanpa baris ini, form retur tidak menawarkan satu sebab pun dan
    # lembar retur kembali menjadi "barang kembali" tanpa alasan yang bisa dihitung.
    "complaint_reasons": ["all", "", None],
}


# ─── CAKUPAN PEMILIK (G1-E) ──────────────────────────────────────────────────
#: Koleksi ber-PEMILIK → field mana yang menunjukkan pemiliknya. Dibaca pelaksananya `services/owner_scope.py`
#: (`saring_daftar`, `ambil_dokumen`, `pagari_dokumen`) dan `guard_doc` di bawah; berlaku hanya untuk peran yang sifat
#: `data_scope`-nya bukan "semua" (PR-T4). Keputusan pemilik E8.10: sales melihat toko dan pesanannya sendiri.
#:
#: Dokumen terlihat bila SALAH SATU jejak menunjuk pelaku (atau timnya):
#:   toko          field id pelanggan → toko yang ia pegang / ia anggota timnya
#:   pesanan       field id pesanan (boleh bertitik, boleh daftar) → pesanan miliknya (`sales_ownership.owns`)
#:   pesanan_bila  (field jenis, nilai, field id) → rujukan pesanan hanya bila jenisnya cocok
#:   pembuat       field id akun pembuat / pengaju / penanggung jawab tindak lanjut
#:   pembuat_nama  (field nama, field id) → nama pembuat, HANYA untuk data lama yang field id-nya kosong
#:   penerima_nama field nama orang yang ditugasi (dokumen yang hanya menyimpan namanya)
#:   aturan        nama aturan khusus di `owner_scope` (pesanan, pelanggan, pemegang uang muka, pertanggungjawaban)
OWNER_SCOPE: Dict[str, Dict[str, Any]] = {
    "sales_orders": {"aturan": "pesanan"},
    "customers": {"aturan": "pelanggan"},
    # Retur jual: aturan lama "pesanan saya atau saya yang membuat" (`sales_ownership.return_clause`) — tanpa jejak toko.
    "sales_returns": {"pesanan": ("order_id",), "pembuat": ("created_by_id",)},
    "ar_receipts": {"toko": ("customer_id",), "pesanan": ("allocations.order_id",), "pembuat": ("created_by",)},
    "credit_notes": {"toko": ("customer_id",), "pesanan": ("order_id",)},
    "credit_overrides": {"toko": ("customer_id",), "pesanan": ("order_id", "consumed_order_id"),
                         "pembuat": ("requested_by_id",)},
    "credit_gate_rejections": {"toko": ("customer_id",), "pesanan": ("order_id",), "pembuat": ("actor_id",)},
    "customer_feedbacks": {"toko": ("customer_id",), "pesanan": ("order_id",),
                           "pembuat": ("created_by_id", "assignee_id")},
    "customer_prices": {"toko": ("customer_id",)},
    "doc_amendments": {"pesanan_bila": ("doc_type", "sales_order", "doc_id"), "pembuat": ("proposed_by_id",)},
    "finance_cases": {"toko": ("customer_id",), "pesanan": ("order_ids",), "pembuat": ("created_by_id",),
                      "pembuat_nama": ("created_by", "created_by_id"), "penerima_nama": ("assignee",)},
    "payment_plans": {"toko": ("customer_id",), "pesanan_bila": ("doc_type", "sales_order", "doc_id")},
    "penalties": {"toko": ("customer_id",), "pesanan_bila": ("doc_type", "sales_order", "doc_id")},
    "payment_variance_decisions": {"toko": ("customer_id",), "pesanan": ("target_order_ids",)},
    "store_credit_ledger": {"toko": ("customer_id",)},
    "store_credit_redemptions": {"toko": ("customer_id",), "pesanan": ("allocations.order_id",)},
    "tax_invoices": {"toko": ("customer_id",), "pesanan": ("order_id",)},
    # Uang muka karyawan: pembuat atau pemegang uangnya; pertanggungjawaban ikut uang mukanya.
    "cash_advances": {"aturan": "uang_muka"},
    "cash_advance_settlements": {"aturan": "pertanggungjawaban"},
}
#: Koleksi ber-pemilik yang cakupannya BELUM diputuskan pemilik: terdaftar supaya kelihatan, tetapi tidak disaring.
#: Begitu diputuskan, pindahkan barisnya ke `OWNER_SCOPE` (pintunya sudah memakai pengambil/penyaring yang sama atau
#: dilaporkan `scripts/guardrails/verify_doc_fence.py`).
OWNER_SCOPE_MENUNGGU: Dict[str, str] = {
    "special_orders": "Pesanan Khusus sales lain (dilihat/ditindak) belum diputuskan",
    "logistics_deliveries": "pengiriman pesanan sales lain di layar Kirim Barang belum diputuskan",
    "inventory_movements": "pergerakan stok yang menyebut pesanan sales lain belum diputuskan",
    "inventory_rolls": "roll yang dipesan untuk pesanan sales lain belum diputuskan",
}


def field_for(collection: str) -> Optional[str]:
    """Field entitas untuk koleksi. None bila SHARED."""
    if collection in SCOPE_FIELD:
        return SCOPE_FIELD[collection]
    return DEFAULT_FIELD


# ─── EntityContext ───────────────────────────────────────────────────────────
@dataclass
class EntityContext:
    user: Dict[str, Any]
    active_entity_id: str
    allowed_entity_ids: List[str] = field(default_factory=list)
    view_all: bool = False  # cross-entity "Semua Entitas" mode (header X-Entity-Id: all)
    warehouse_ids: Optional[List[str]] = None  # IMP-20 — None = tanpa batas lokasi kerja
    # FIX-1 (K-B1-01) — pilihan bilah cakupan (header X-Location-Scope); dievaluasi malas oleh
    # `location_scope.view_for` hanya di daftar yang memakainya (pemeriksa akses tidak membayar kuerinya).
    location_choice: str = ""
    # G3-A — akun bekerja per gudang di pintu gudang (`services/lingkup_gudang.py`): `allowed_entity_ids` = semua PT
    # aktif, `view_all` menyala, pagarnya `warehouse_ids`. `pt_tugas` = PT yang ditugaskan pada akunnya.
    lintas_pt_gudang: bool = False
    pt_diminta: str = ""                 # PT yang tegas dipilih di permintaan (header), "" = gabungan/tidak disebut
    pt_tugas: List[str] = field(default_factory=list)
    # T-41 — peran lain yang sedang di menu Gudang & Logistik: `lintas_pt_gudang` menyala, tetapi `allowed_entity_ids` tetap PT
    # penugasannya. `saring_pt` = saringan PT pemilik di layar; `gudang_tampil` = gudang yang dilihat (`location_scope.view_for`).
    # Keduanya hanya diisi untuk permintaan baca, jadi tidak pernah ikut memutus boleh tidaknya sebuah tindakan.
    menu_gudang: bool = False
    saring_pt: str = ""
    gudang_tampil: Optional[Dict[str, Any]] = None

    @property
    def pt_izin_gudang(self) -> Any:
        """PT untuk `warehouse_scope_service.assert_usable`: orang gudang tidak dinilai dari PT-nya ("all"; gudang khusus
        PT lain tetap tempat kerjanya), peran lain di menu gudang dari PT penugasannya (cukup salah satu), selain itu PT aktif."""
        if self.menu_gudang:
            return list(self.allowed_entity_ids)
        return "all" if self.lintas_pt_gudang else self.active_entity_id

    @property
    def gudang_semua_pt(self) -> bool:
        """Di pintu gudang benar-benar semua PT: orang gudang, atau peran lintas PT. Peran per PT yang membuka menu gudang (T-41)
        tetap dibatasi PT penugasannya, jadi "tanpa saringan PT" tidak berlaku baginya."""
        return self.lintas_pt_gudang and (not self.menu_gudang or self.is_cross_entity)

    @property
    def is_cross_entity(self) -> bool:
        return self.user.get("role") in CROSS_ENTITY_ROLES

    @property
    def can_view_combined(self) -> bool:
        """Boleh melihat gabungan ("Semua Entitas")? — diukur dari PENUGASAN, bukan nama peran.

        FASE E-8 (cacat nyata yang ditemukan 2026-08-14): dulu mode gabungan hanya
        berlaku untuk peran lintas-entitas (`is_cross_entity`). Sejak keputusan pemilik
        E8.10b#1, `sales_admin` **boleh ditugaskan ke beberapa badan usaha** lewat
        `users.allowed_entity_ids` tanpa menjadi peran lintas-PT. Akibat aturan lama:
        Admin Sales bertugas di KSC + Kanda memilih "Semua Entitas" lalu layar
        **hanya** menampilkan 8 pesanan KSC — 1 pesanan Kanda hilang tanpa pesan apa
        pun (dia baru melihatnya setelah menukar konteks satu-satu). Lebih buruk lagi:
        karena `view_all` ikut FALSE, pagar tulis mode gabungan tidak menyala sehingga
        dokumen yang dibuat sambil "melihat gabungan" mendarat diam-diam di badan usaha
        HOME.

        Isolasi tetap utuh: yang dibuka hanya `allowed_entity_ids` — daftar penugasan
        itu sendirilah pagarnya (bukan nama peran).
        """
        return len(self.allowed_entity_ids) > 1

    def can_access(self, entity_id: str) -> bool:
        return entity_id in self.allowed_entity_ids


async def allowed_entities_for(user: Dict[str, Any]) -> List[str]:
    """Daftar badan usaha yang boleh dioperasikan user (satu sumber untuk HTTP & WebSocket).

    G3-A — akun yang bekerja per gudang, selama permintaan ke pintu gudang: semua PT aktif (pagarnya gudang)."""
    from request_context import pt_gudang
    lintas = pt_gudang(user)
    return lintas if lintas else await penugasan_pt(user)


async def penugasan_pt(user: Dict[str, Any]) -> List[str]:
    """PT yang DITUGASKAN pada akun (tanpa lingkup gudang)."""
    home = user.get("home_entity_id") or PRIMARY_ENTITY_ID
    role = user.get("role", "")
    if role in CROSS_ENTITY_ROLES:
        # admin/manager: akses dinamis ke SEMUA entitas aktif (termasuk yang baru dibuat).
        return resolve_allowed_entities(role, home, await all_active_entity_ids())
    # FASE E-1 (E1.5) — buang badan usaha terarsip dari daftar yang boleh dioperasikan.
    stored = user.get("allowed_entity_ids") or [home]
    from services.entity_lifecycle_service import entity_status_map, WRITE_LOCKED_STATUSES
    smap = await entity_status_map()
    allowed = [e for e in stored
               if smap.get(e, {}).get("status", "active") not in WRITE_LOCKED_STATUSES]
    return allowed or [home]


async def entity_ctx(request: Request) -> EntityContext:
    """FastAPI dependency: resolve badan usaha aktif untuk request.

    FASE E-1 (E1.5) — **berhenti jatuh diam-diam**. Dulu `X-Entity-Id` yang tidak
    diizinkan / sudah diarsipkan diabaikan begitu saja dan request dilayani atas
    nama badan usaha HOME. Akibatnya pengguna melihat angka badan usaha lain tanpa
    sadar (layar bilang "Kanda", datanya KSC) dan tulis bisa mendarat di badan
    usaha yang salah. Sekarang: **403 dengan pesan yang menjelaskan**.
    Nilai khusus `all` (mode gabungan) tetap ditangani terpisah.
    """
    user = await current_user(request)
    home = user.get("home_entity_id") or PRIMARY_ENTITY_ID
    allowed = await allowed_entities_for(user)
    from request_context import pt_gudang
    lintas_gudang = bool(pt_gudang(user))
    requested = (request.headers.get("X-Entity-Id") or "").strip()
    view_all = False
    if requested == "all":
        # FASE E-8 — mode gabungan ditentukan JUMLAH PENUGASAN, bukan nama peran:
        # baca = semua `allowed`, tulis tetap dipagari `entity_write_guard` (409).
        # Pengguna ber-satu-badan-usaha tidak berubah perilakunya (tak ada gabungan
        # untuk dilihat), jadi tulisnya tetap boleh seperti sebelumnya.
        view_all = len(allowed) > 1
        active = home if home in allowed else (allowed[0] if allowed else home)
    elif requested:
        if requested not in allowed:
            from services.entity_lifecycle_service import archived_read_target, entity_denied_message
            if not await archived_read_target(request, user):
                raise HTTPException(
                    status_code=403,
                    detail=await entity_denied_message(requested, allowed))
            # badan usaha terarsip: baca saja (tulis dikunci di current_user)
            allowed = [*allowed, requested]
        active = requested
    else:
        active = home if home in allowed else (allowed[0] if allowed else home)
    if lintas_gudang:   # G3-A — PT bukan saringan; PT aktif = PT dokumen yang sedang dikerjakan bila sudah diketahui
        view_all = len(allowed) > 1
        active = getattr(request.state, "pt_dokumen", "") or active
    # FASE E-0 — konteks final (paling akurat) juga disimpan untuk stempel audit.
    try:
        from request_context import set_active_entity
        set_active_entity(active)
    except Exception:  # noqa: BLE001
        pass
    from services.location_scope import warehouse_ids_for, view_for, VIEW_HEADER
    ctx = EntityContext(user=user, active_entity_id=active,
                        allowed_entity_ids=allowed, view_all=view_all,
                        warehouse_ids=await warehouse_ids_for(user),
                        lintas_pt_gudang=lintas_gudang, pt_diminta="" if requested in ("", "all") else requested,
                        pt_tugas=await penugasan_pt(user) if lintas_gudang else list(allowed),
                        location_choice=(request.headers.get(VIEW_HEADER) or "").strip()[:80])
    if lintas_gudang:   # T-41 — menu Gudang & Logistik: daftarnya menurut gudang yang dilihat, PT pemilik hanya saringan
        from services.lingkup_gudang import bekerja_per_gudang, lingkup_diminta
        dari_menu, pt = lingkup_diminta(request)
        ctx.menu_gudang = not bekerja_per_gudang(user)
        if request.method in ("GET", "HEAD") or getattr(request.state, "baca_daftar", False):
            if dari_menu and pt and not request.path_params:   # rincian satu dokumen tidak ikut saringan daftarnya
                if pt not in allowed:
                    raise HTTPException(status_code=403, detail="Tidak berwenang atas entitas ini")
                ctx.saring_pt = pt
            ctx.gudang_tampil = await view_for(ctx)
    return ctx
# CATATAN: pembangun pesan 403 dipindah ke `services/entity_lifecycle_service.
# entity_denied_message` supaya `dependencies.current_user` (choke point auth)
# bisa memakainya juga tanpa impor melingkar.

# ─── Helper query & tulis ────────────────────────────────────────────────────
def pt_terjangkau(ctx: EntityContext, collection: str) -> List[str]:
    """PT yang dokumennya boleh dijangkau konteks ini pada `collection`. Orang gudang (G3-A): semua PT hanya untuk koleksi
    pekerjaan gudang (punya kolom gudang, atau kaitannya dikenal `lingkup_gudang.KLAUSA`); dokumen lain — tagihan, faktur,
    harga — tetap PT penugasannya. Yang dibatasi lokasi: koleksi tanpa kolom gudang juga kembali ke PT penugasan di sini,
    PT lain diperiksa lewat kaitan fisiknya di `pastikan_akses` / `resolve_work_scope`."""
    if getattr(ctx, "lintas_pt_gudang", False):
        from services.lingkup_gudang import KLAUSA, MASTER_GUDANG
        from services.location_scope import WAREHOUSE_FIELDS
        if collection in MASTER_GUDANG or collection in WAREHOUSE_FIELDS:
            return list(ctx.allowed_entity_ids)
        if collection not in KLAUSA or getattr(ctx, "warehouse_ids", None) is not None:
            return list(ctx.pt_tugas)
    return list(ctx.allowed_entity_ids)


def _tanpa_gudang_pt_lain(collection: str, doc: Dict[str, Any], ctx: EntityContext) -> bool:
    """Orang gudang berpagar lokasi: dokumen PT di luar penugasannya yang belum mencatat gudang apa pun."""
    from services.location_scope import WAREHOUSE_FIELDS
    kolom = WAREHOUSE_FIELDS.get(collection)
    return bool(getattr(ctx, "lintas_pt_gudang", False) and getattr(ctx, "warehouse_ids", None) is not None and kolom
                and not any((doc or {}).get(k) for k in kolom)
                and (doc or {}).get(field_for(collection)) not in ctx.pt_tugas)


def saring_tampilan(collection: str, query: Dict[str, Any], ctx: EntityContext) -> Dict[str, Any]:
    """Saringan gudang untuk daftar: pagar lokasi akunnya; di pintu gudang (T-41) sekaligus gudang yang sedang dilihat di bilah atas,
    supaya dua orang yang melihat gudang yang sama melihat isi yang sama. Saringan gudang yang tegas di layarnya tetap menang."""
    from services.location_scope import narrow, narrow_view
    q = narrow(collection, query, getattr(ctx, "warehouse_ids", None))
    lihat = getattr(ctx, "gudang_tampil", None)
    if not lihat or isinstance(query.get("warehouse_id"), str):
        return q
    return narrow_view(collection, q, lihat)


def apply_entity_scope(collection: str, query: Optional[Dict[str, Any]], ctx: EntityContext,
                       mode: str = "active") -> Dict[str, Any]:
    """Suntik filter entitas ke query.

    mode="active"  → hanya entitas aktif (default; isolasi ketat).
    mode="allowed" → semua entitas yang diizinkan (dashboard lintas-PT).
    SHARED collection → query tidak disentuh.
    """
    q = saring_tampilan(collection, dict(query or {}), ctx)
    fld = field_for(collection)
    if fld is None:
        return q
    if getattr(ctx, "saring_pt", ""):
        q[fld] = ctx.saring_pt
    elif mode == "allowed" or getattr(ctx, "lintas_pt_gudang", False):
        q[fld] = {"$in": pt_terjangkau(ctx, collection)}
    else:
        q[fld] = ctx.active_entity_id
    return q


def stamp_entity(doc: Dict[str, Any], collection: str, ctx: EntityContext) -> Dict[str, Any]:
    """Set field entitas saat create (jika belum ada)."""
    fld = field_for(collection)
    if fld is not None and not doc.get(fld):
        doc[fld] = ctx.active_entity_id
    return doc


def proyeksi_pagar(collection: str, *kolom: str) -> Dict[str, int]:
    """Proyeksi untuk dokumen yang dibaca sebagian lalu dipagari (`assert_entity_access`, `pastikan_akses`, `guard_doc`): id,
    kolom PT, dan kolom gudangnya selalu ikut. Tanpa kolom gudang, pagar tidak tahu barangnya ada di mana."""
    from services.location_scope import WAREHOUSE_FIELDS
    return {"_id": 0, **{k: 1 for k in ("id", field_for(collection) or "entity_id", *WAREHOUSE_FIELDS.get(collection, ()), *kolom)}}


def assert_entity_access(doc: Dict[str, Any], collection: str, ctx: EntityContext) -> None:
    """Cegah akses lintas-entitas (anti-IDOR) untuk GET/{id}."""
    from services.location_scope import doc_in_scope
    if not doc_in_scope(collection, doc, getattr(ctx, "warehouse_ids", None)):
        raise HTTPException(status_code=404, detail="Data di luar lokasi tugas Anda")
    fld = field_for(collection)
    if fld is None or not doc:
        return
    ent = doc.get(fld)
    if ent and ent not in pt_terjangkau(ctx, collection) and ent not in INHERITED_GLOBAL_VALUES.get(collection, ()):
        raise HTTPException(status_code=404, detail="Data tidak ditemukan untuk entitas ini")
    if ent and _tanpa_gudang_pt_lain(collection, doc, ctx):
        raise HTTPException(status_code=404, detail="Data di luar lokasi tugas Anda")


async def pastikan_akses(doc: Dict[str, Any], collection: str, ctx: EntityContext) -> None:
    """`assert_entity_access` untuk pintu yang juga dipakai orang gudang (G3-A): dokumen PT lain yang tidak mencatat
    gudangnya boleh dibuka bila barangnya menyangkut gudang tempat kerjanya (`lingkup_gudang.terkait_gudang`). ALUR-KIRIM (W5) — pesanan yang
    seluruh barangnya di gudang lain tidak dibuka staf yang punya gudang tugas, PT mana pun."""
    if collection == "sales_orders" and getattr(ctx, "warehouse_ids", None) is not None:
        from services.lingkup_gudang import pesanan_di_gudang_lain
        if await pesanan_di_gudang_lain(ctx, doc):
            raise HTTPException(status_code=403, detail="Barang pesanan ini tidak ada di gudang tempat Anda bekerja.")
    if getattr(ctx, "lintas_pt_gudang", False) and doc:
        ent = doc.get(field_for(collection) or "")
        if ent and ent in ctx.allowed_entity_ids and ent not in pt_terjangkau(ctx, collection):
            from services.lingkup_gudang import terkait_gudang
            if await terkait_gudang(ctx, collection, doc):
                return
    try:
        assert_entity_access(doc, collection, ctx)
    except HTTPException:   # G4-A — sopir membuka kiriman yang ditugaskan kepadanya, PT dan gedung mana pun
        from services.tugas_sopir import ditugaskan
        if not await ditugaskan(ctx.user, collection, doc):
            raise


def assert_active_entity_access(doc: Dict[str, Any], collection: str, ctx: EntityContext) -> None:
    """Isolasi detail SEKETAT daftarnya: dokumen harus milik badan usaha AKTIF.

    `assert_entity_access` hanya memeriksa PENUGASAN akun (`allowed_entity_ids`), jadi
    akun multi-entitas yang sedang berdiri di KSC tetap bisa membuka dokumen KANDA
    lewat id — padahal daftarnya sudah menyembunyikannya (T3 audit training 2026-06).
    Mode gabungan (`X-Entity-Id: all`) kembali ke pagar penugasan.
    """
    assert_entity_access(doc, collection, ctx)
    fld = field_for(collection)
    if fld is None or not doc or ctx.view_all:
        return
    ent = doc.get(fld)
    if ent in INHERITED_GLOBAL_VALUES.get(collection, ()):
        return
    if ent and ctx.active_entity_id and ent != ctx.active_entity_id:
        raise HTTPException(status_code=404, detail="Data tidak ditemukan untuk entitas ini")


async def guard_doc(request: Request, collection: str, doc: Optional[Dict[str, Any]],
                    *, strict: bool = True, not_found: str = "Data tidak ditemukan") -> EntityContext:
    """Audit 2026-09-21 (KN-A01..A07, B29..B35) — penjaga entitas SATU BARIS untuk jalur TULIS.

    Dokumen wajib milik badan usaha aktif (`strict=True`, sama ketatnya dengan daftar)
    atau minimal berada di penugasan akun (`strict=False`). 404 bila dokumen tak ada.

    G1-E — koleksi ber-pemilik (`OWNER_SCOPE`) sekaligus dipagari pemiliknya (403) untuk peran bercakupan terbatas.
    """
    if not doc:
        raise HTTPException(status_code=404, detail=not_found)
    ctx = await entity_ctx(request)
    ent = doc.get(field_for(collection) or "")
    if getattr(ctx, "lintas_pt_gudang", False):
        await pastikan_akses(doc, collection, ctx)   # G3-A
        if ent and ent in ctx.allowed_entity_ids:   # selanjutnya permintaan ini bekerja atas nama PT dokumennya
            from request_context import set_active_entity
            request.state.pt_dokumen = ctx.active_entity_id = ent
            set_active_entity(ent)
    elif strict:
        assert_active_entity_access(doc, collection, ctx)
    else:
        assert_entity_access(doc, collection, ctx)
    if collection in OWNER_SCOPE:
        from services.owner_scope import pagari_dokumen
        await pagari_dokumen(ctx.user, collection, doc)
    return ctx


PARTY_FIELDS = ("entity_id", "seller_entity_id", "buyer_entity_id", "from_entity_id", "to_entity_id",
                "payer_entity_id", "payee_entity_id", "dest_entity_id", "entity_from", "entity_to")
PARTY_CHILDREN = ("seller", "buyer", "returner", "receiver")


def doc_parties(doc: Optional[Dict[str, Any]]) -> set:
    """PK-09 — semua PT yang terlibat pada dokumen antar-PT (kolom pihak di dokumen DAN di anak pasangannya)."""
    out: set = set()
    for src in [doc or {}] + [(doc or {}).get(c) for c in PARTY_CHILDREN]:
        if isinstance(src, dict):
            out |= {src.get(f) for f in PARTY_FIELDS if src.get(f) and src.get(f) != "all"}
    return out


async def guard_party(request: Request, doc: Optional[Dict[str, Any]], *, label: str = "Data",
                      allow_no_party: bool = False) -> Dict[str, Any]:
    """PK-09 (IC-11) — penjaga PIHAK untuk dokumen antar-PT: akun harus ditugaskan di salah satu PT yang terlibat.

    Dokumen kosong → 404 "{label} tidak ditemukan."; tanpa pihak → 404 (kecuali `allow_no_party`); tanpa irisan dengan
    penugasan akun → 404 "Data tidak ditemukan untuk entitas ini". Mengembalikan dokumen."""
    if not doc:
        raise HTTPException(status_code=404, detail=f"{label} tidak ditemukan.")
    parties = doc_parties(doc)
    if not parties:
        if allow_no_party:
            return doc
        raise HTTPException(status_code=404, detail=f"{label} tidak ditemukan.")
    ctx = await entity_ctx(request)
    if not (parties & set(ctx.allowed_entity_ids)):
        raise HTTPException(status_code=404, detail="Data tidak ditemukan untuk entitas ini")
    return doc


def resolve_write_entity(ctx: EntityContext, requested: Optional[str]) -> str:
    """PK-09 — PT untuk TULIS dari isi permintaan: `all` → 400; di luar penugasan → 403; kosong → PT aktif."""
    if (requested or "") == "all" or (not requested and getattr(ctx, "active_entity_id", "") in ("", "all")):
        raise HTTPException(status_code=400, detail="Pilih satu PT untuk tindakan ini.")
    return resolve_requested_entity(ctx, requested)


def pt_disaring(ctx: EntityContext, entity_id_param: Optional[str]) -> Optional[str]:
    """T-41 — PT penyaring sebuah daftar: yang disebut permintaannya, selain itu saringan PT pemilik di menu gudang."""
    return entity_id_param if entity_id_param and entity_id_param != "all" else getattr(ctx, "saring_pt", "") or entity_id_param


def resolve_list_scope(collection: str, query: Optional[Dict[str, Any]], ctx: EntityContext,
                       entity_id_param: Optional[str] = None) -> Dict[str, Any]:
    """Logika scope LIST yang baku & backward-compatible.

    - entity_id_param == "all" & role lintas-entitas → semua entitas diizinkan.
    - entity_id_param eksplisit → harus ∈ allowed (else 403), filter ke entitas itu.
    - tidak ada param → scope ke entitas AKTIF (isolasi default).
    """
    q = saring_tampilan(collection, dict(query or {}), ctx)
    fld = field_for(collection)
    if fld is None:
        return q
    entity_id_param = pt_disaring(ctx, entity_id_param)
    if entity_id_param == "all":
        # FASE E-8 — gabungan = SEMUA yang ditugaskan (dulu: hanya peran lintas-PT,
        # sehingga Admin Sales bertugas 2 badan usaha kehilangan data badan usaha
        # keduanya tanpa pesan). `allowed_entity_ids` adalah pagarnya.
        q[fld] = {"$in": pt_terjangkau(ctx, collection)}
    elif entity_id_param:
        if entity_id_param not in pt_terjangkau(ctx, collection):
            raise HTTPException(status_code=403, detail="Tidak berwenang atas entitas ini")
        q[fld] = entity_id_param
    else:
        if getattr(ctx, "view_all", False):
            q[fld] = {"$in": pt_terjangkau(ctx, collection)}
        else:
            q[fld] = ctx.active_entity_id
    return q


async def resolve_work_scope(collection: str, query: Optional[Dict[str, Any]], ctx: EntityContext,
                             entity_id_param: Optional[str] = None, *, cross_pt: bool = True) -> Dict[str, Any]:
    """FIX-1 (K-B1-01/02, B2a D1, B3a keputusan 6) — cakupan daftar PEKERJAAN FISIK.

    * Lokasi: gedung dalam cakupan TAMPILAN (`location_scope.view_for`: lokasi kerja bawaan, "Semua lokasi" /
      lokasi lain hanya lewat aksi eksplisit; petugas berpagar tidak bisa melebar).
    * PT: `cross_pt=True` → SEMUA badan usaha yang ditugaskan ke akun (K-GDG-07: gedung dipakai bersama; PT jadi
      label + saringan). `entity_id_param` = saringan PT eksplisit (wajib ∈ penugasan, else 403).
      `cross_pt=False` → aturan lama `resolve_list_scope` (PT aktif) + saringan lokasi tampilan.
    Penugasan PT (`allowed_entity_ids`) tetap pagarnya; aksi tulis tetap diperiksa per dokumen di server.
    """
    from services.location_scope import narrow_view, view_for
    view = await view_for(ctx)
    q = narrow_view(collection, dict(query or {}), view)
    fld = field_for(collection)
    if fld is None:
        return q
    entity_id_param = pt_disaring(ctx, entity_id_param)
    if entity_id_param and entity_id_param != "all":
        if entity_id_param not in ctx.allowed_entity_ids:
            raise HTTPException(status_code=403, detail="Tidak berwenang atas entitas ini")
        if collection == "cycle_count_sessions":   # GUDANG-1 — satu sesi menghitung barang beberapa PT: disaring menurut barangnya
            from services.opname_per_pt import saring_pt
            q[fld] = {"$in": list(ctx.allowed_entity_ids)}
            q["$and"] = [*(q.get("$and") or []), await saring_pt(entity_id_param)]
        else:
            q[fld] = entity_id_param
    elif cross_pt or entity_id_param == "all" or getattr(ctx, "view_all", False):
        q[fld] = {"$in": list(ctx.allowed_entity_ids)}
    else:
        q[fld] = ctx.active_entity_id
    if getattr(ctx, "lintas_pt_gudang", False):   # G3-A — koleksi tanpa kolom gudang: PT lain lewat kaitan fisiknya
        from services.lingkup_gudang import KLAUSA, saring_kaitan
        if collection in KLAUSA:
            q = await saring_kaitan(collection, q, ctx, fld)
        elif pt_terjangkau(ctx, collection) != list(ctx.allowed_entity_ids):
            q["$and"] = [*(q.get("$and") or []), {fld: {"$in": pt_terjangkau(ctx, collection)}}]
    return q


async def cakupan_daftar(collection: str, query: Optional[Dict[str, Any]], ctx: EntityContext,
                         entity_id_param: Optional[str] = None) -> Dict[str, Any]:
    """G3-A — `resolve_list_scope` untuk daftar pekerjaan gudang yang koleksinya tidak punya kolom gudang: orang gudang
    mendapat dokumen semua PT yang barangnya menyangkut gudangnya (`lingkup_gudang.KLAUSA`); peran lain tidak berubah."""
    if getattr(ctx, "lintas_pt_gudang", False):
        return await resolve_work_scope(collection, query, ctx, entity_id_param)
    return resolve_list_scope(collection, query, ctx, entity_id_param)


def _entity_full(e: Dict[str, Any]) -> str:
    return e.get("legal_name") or e.get("name") or e.get("short_name") or e.get("code") or e.get("id", "")


def _entity_short(e: Dict[str, Any]) -> str:
    return e.get("short_name") or e.get("code") or e.get("name") or e.get("legal_name") or e.get("id", "")


async def scope_meta(ctx: EntityContext, entity_id_param: Optional[str] = None) -> Dict[str, Any]:
    """PK-16 (UX-06, RC-01, K-15) — keterangan cakupan PT untuk laporan dan unduhan.

    Aturan cakupan SAMA dengan `resolve_list_scope`/`resolve_scope_ids`. `mode` `single` bila satu PT, `combined` bila
    lebih; `eliminated` selalu salah (angka gabungan = penjumlahan; konsolidasi menyusul PK-31). Id PT tidak masuk
    `label`."""
    from db import db
    ids = [i for i in resolve_scope_ids(ctx, entity_id_param) if i and i != "all"]
    rows = await db.business_entities.find(
        {"id": {"$in": ids}}, {"_id": 0, "id": 1, "short_name": 1, "legal_name": 1, "name": 1, "code": 1}).to_list(50)
    by_id = {r["id"]: r for r in rows}
    ents = [by_id.get(i) or {"id": i} for i in ids]
    combined = len(ids) > 1
    if combined:
        label = (f"Penjumlahan semua PT ({', '.join(_entity_short(e) for e in ents)}) — "
                 "transaksi antar-PT belum dieliminasi")
    else:
        label = _entity_full(ents[0]) if ents else ""
    return {"mode": "combined" if combined else "single", "entity_ids": ids,
            "entities": [{"id": e.get("id"), "short_name": _entity_short(e), "legal_name": _entity_full(e)}
                         for e in ents],
            "eliminated": False, "label": label}


def scope_line(meta: Dict[str, Any]) -> str:
    """Baris kepala unduhan: `PT: {nama lengkap}` atau `Cakupan: {label gabungan}`."""
    return f"Cakupan: {meta.get('label', '')}" if meta.get("mode") == "combined" else f"PT: {meta.get('label', '')}"


def resolve_scope_ids(ctx: EntityContext, entity_id_param: Optional[str] = None) -> List[str]:
    """Daftar entity_id dalam cakupan baca. Dipakai koleksi yang punya record
    'all' (grup) yang harus selalu terlihat (mis. kas_besar / akun bank grup)."""
    entity_id_param = pt_disaring(ctx, entity_id_param)
    if entity_id_param == "all":
        return list(ctx.allowed_entity_ids)   # FASE E-8 — lihat `can_view_combined`
    if entity_id_param:
        if entity_id_param not in ctx.allowed_entity_ids:
            raise HTTPException(status_code=403, detail="Tidak berwenang atas entitas ini")
        return [entity_id_param]
    if getattr(ctx, "view_all", False):
        return list(ctx.allowed_entity_ids)
    return [ctx.active_entity_id]


def pt_dokumen(entity_id_param: Optional[str], *doc_ids: Optional[str]) -> Optional[str]:
    """G1-E — PT untuk riwayat SATU dokumen (koreksi, faktur, nota, umpan balik … atas pesanan/retur/PO yang disebut).

    Dokumennya sudah diketahui, jadi PT-nya ikut dokumen itu, bukan bilah PT: tanpa ini riwayat pesanan yang dibuka dari
    kabar atau pencarian tampil KOSONG begitu PT aktif bukan PT pesanannya. Pagarnya tetap penugasan
    (`allowed_entity_ids`). `entity_id` yang diminta eksplisit menang; tanpa dokumen → PT aktif seperti biasa."""
    return entity_id_param or ("all" if any(doc_ids) else None)


# ─── FASE E-0 — helper baru ──────────────────────────────────────────────────
def resolve_list_scope_inherit(collection: str, query: Optional[Dict[str, Any]],
                              ctx: EntityContext,
                              entity_id_param: Optional[str] = None,
                              global_values: Optional[List[Any]] = None) -> Dict[str, Any]:
    """Seperti `resolve_list_scope`, tetapi baris **GLOBAL tetap terlihat**.

    Dipakai koleksi di `INHERITED_GLOBAL_VALUES`: notifikasi sistem (`entity_id`
    None), jejak audit lama, tarif insentif/aturan approval bawaan grup
    (`entity_id="all"`). Tanpa helper ini, memindahkan koleksi SHARED→SCOPED akan
    **menghilangkan** baris global dari layar (regresi diam-diam).
    """
    q = dict(query or {})
    fld = field_for(collection)
    if fld is None:
        return q
    ids = resolve_scope_ids(ctx, entity_id_param)
    if global_values is None:
        global_values = INHERITED_GLOBAL_VALUES.get(collection, [None, ""])
    ent_clause = {"$or": [{fld: {"$in": list(ids)}}, {fld: {"$in": list(global_values)}}]}
    if fld in q:
        # penelepon sudah memfilter field entitas sendiri → hormati, jangan tumpuk
        return q
    if "$and" in q:
        q["$and"] = list(q["$and"]) + [ent_clause]
        return q
    if "$or" in q:
        others = {k: v for k, v in q.items() if k != "$or"}
        return {**others, "$and": [{"$or": q["$or"]}, ent_clause]}
    return {**q, **ent_clause}


def scope_value(ctx: EntityContext, entity_id_param: Optional[str] = None) -> Any:
    """Nilai siap-pakai untuk field entitas: `str` bila satu, `{"$in": [...]}` bila banyak.

    Dipakai service lapis bawah yang menerima "entity_id" apa adanya sehingga tidak
    perlu diubah tanda tangannya satu-satu.
    """
    ids = resolve_scope_ids(ctx, entity_id_param)
    return ids[0] if len(ids) == 1 else {"$in": ids}


def assert_write_entity(ctx: EntityContext, action: str = "membuat data") -> str:
    """Pagar mode "Semua Entitas": TULIS wajib memilih satu entitas (tutup E4).

    Mengembalikan `active_entity_id` bila konteks sah; melempar 409 dengan pesan
    menuntun bila pengguna sedang dalam mode gabungan.
    """
    if getattr(ctx, "view_all", False):
        raise HTTPException(
            status_code=409,
            detail=("Mode \u201cSemua Entitas\u201d hanya untuk melihat. Pilih satu entitas "
                    f"dulu untuk {action}."))
    return ctx.active_entity_id


def resolve_requested_entity(ctx: EntityContext, requested: Optional[str]) -> str:
    """Entitas efektif untuk PRATINJAU/TULIS bila pemanggil menyebut entitas di payload.

    FASE E-0 (L21) — akar masalah kritis: `preview-allocation`/`preview-lots`
    memakai `payload.entity_id` mentah lalu jatuh ke `DEFAULT_ENTITY_ID`, sehingga
    sales CV Kanda dijanjikan stok PT Kain Suka Cita. Aturan barunya:
      * `requested` kosong  → entitas AKTIF dari konteks (bukan default global).
      * `requested` terisi  → wajib ∈ `allowed_entity_ids`, kalau tidak **403**.
    """
    req = (requested or "").strip()
    if req and req != "all":
        if req not in ctx.allowed_entity_ids:
            raise HTTPException(status_code=403,
                                detail="Tidak berwenang atas entitas ini")
        return req
    if req == "all":
        # FASE E-8 — yang menentukan bukan nama peran, tetapi apakah orang ini memang
        # ditugaskan di lebih dari satu badan usaha.
        if not ctx.can_view_combined:
            raise HTTPException(
                status_code=403,
                detail=("Anda hanya ditugaskan di satu badan usaha — tidak ada gabungan "
                        "untuk dilihat."))
        return ctx.active_entity_id
    return ctx.active_entity_id
