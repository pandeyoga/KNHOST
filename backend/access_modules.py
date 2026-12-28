"""KATALOG MODUL HAK AKSES — bahasa manusia di atas matriks izin teknis.

Satu "modul" = kelompok sumber daya izin (`permissions_config`) + menu/tab yang
membukanya. Admin mengatur per modul dengan 3 tingkat: none · view · manage ("Tidak ada" · "Lihat saja" · "Semua aksi");
tingkat yang tidak berlaku untuk sebuah modul tidak ditawarkan (`levels_available`, PR-T5). Aksi berisiko diberi kalimat
akibat per aksi (`SENSITIVE_ACTIONS`). Label sumber daya & aksi di sini adalah SATU kamus untuk editor peran, pesan
penolakan, dan jejak audit (`GET /api/access/labels`).
"""
from typing import Any, Dict, List, Tuple

from permissions_config import AI_TEMPLATES, DEFAULT_PERMISSIONS, EXTRA_ACTIONS
from services import desk_queue_access as _dqa   # G2-C2 — pintu meja (tanpa ketergantungan lain)

LEVELS = ("none", "view", "manage")
LEVEL_LABEL = {"none": "Tidak ada", "view": "Lihat saja", "manage": "Semua aksi"}   # PR-T5 — dulu "Kelola penuh"

#: Menu yang selalu terlihat oleh peran kustom apa pun.
ALWAYS_NAV = ["hr-my-profile"]

MODULE_CATALOG: List[Dict[str, Any]] = [
    {"id": "penjualan", "group": "Penjualan", "label": "Pesanan Penjualan",
     "description": "Pesanan (SO), koreksi, retur, pesanan khusus, dan permintaan internal antar PT.",
     "resources": ["order", "sales_return", "internal_request", "od_fulfillment", "od_pricing"],
     "nav": ["penjualan", "sales", "sales-orders", "orders", "amendments", "returns", "returns-hub",
             "return-policies", "special-orders", "internal-requests", "keep-pending", "my-sales",
             # Fase 3 · P8 (P16-K1) — Pengaturan kini GRUP: Kebijakan Retur di Pengaturan › Penjualan (+ aturannya).
             "settings-hub", "settings-sales", "settings-cfg-sales"]},
    {"id": "sample_order", "group": "Penjualan", "label": "Pesanan Sample",
     "description": "Pesanan sample (SOS) yang terpisah dari pesanan roll biasa.",
     "resources": ["sample_order"], "nav": ["penjualan", "sample-orders"]},
    {"id": "customer", "group": "Penjualan", "label": "Pelanggan & CRM",
     "description": "Data pelanggan, riwayat, dan kunjungan sales.",
     "resources": ["customer"], "nav": ["penjualan", "customers-crm", "crm-leads", "crm-interactions", "hr-visits", "customers-movement"]},
    {"id": "product", "group": "Penjualan", "label": "Produk, Kategori & Satuan",
     "description": "Master produk & varian, kategori, pustaka warna, satuan, dan template dokumen.",
     "resources": ["product", "product_route", "uom", "color", "template"],
     "nav": ["penjualan", "products-pricing", "md-products", "product-templates", "client-dataset-import",
             "md-categories", "color-library", "md-uoms",
             # Fase 3 · P8 (P16-K1) — Koreksi Harga (dulu tab Pusat Pengaturan): server pratinjau product.view,
             # terapkan product.update — karena itu modul Produk (bukan Harga).
             "price-corrections"]},
    {"id": "pricing", "group": "Penjualan", "label": "Harga & Persetujuan Harga",
     "description": "Daftar harga per PT, harga per pelanggan, dan persetujuan harga khusus.",
     "resources": ["pricelist", "price_approval"],
     "nav": ["penjualan", "products-pricing", "pricelist", "cs-price-list",
             "approval-inbox", "price-approvals",
             "settings-hub", "settings-sales", "settings-cfg-sales"]},   # fase 3 · P8 — aturan harga & diskon
    {"id": "purchasing", "group": "Pembelian", "label": "Pembelian & Pengadaan",
     "description": "Permintaan pembelian (PR), RFQ, pesanan pembelian (PO), dan retur pembelian.",
     "resources": ["purchase_order", "purchase_requisition", "rfq", "purchase_return"],
     "nav": ["pembelian", "sourcing", "reorder", "purchase-requisitions", "rfq",
             "purchase-orders", "purchasing", "po-board", "blanket-po",
             "approval-inbox", "purchase-approval", "purchase-returns", "returns-hub",   # FE-03: tab Hutang milik modul payable
             "settings-hub", "settings-purchasing", "settings-cfg-purchasing"]},   # fase 3 · P8 — aturan pembelian (KP-T9: hub Gudang, Pembelian & Produksi)
    {"id": "supplier", "group": "Pembelian", "label": "Pemasok & Makloon",
     "description": "Master pemasok, mitra makloon, kontrak, barang supplier, resep proses & order makloon.",
     "resources": ["supplier", "supplier_contract", "supplier_item", "makloon",
                   "makloon_order", "process_recipe", "makloon_estimate"],
     "nav": ["pembelian", "master-pembelian", "suppliers", "makloons", "supplier-contracts",
             "supplier-items", "process-recipes", "purchase-orders", "makloon-orders", "makloon-claim-recap",
             # U06 (28 Des) — klaim selisih makloon kini di hub Retur (bersama Klaim Pemasok & Mitra).
             "returns-hub", "makloon-claims",
             # G2-F — tab Gudang › Stok & ATP › Stok di Mitra (sumber izin `makloon_order`, lihat VIEW_RESOURCE_OVERRIDES).
             "gudang", "stock-atp", "makloon-wip",
             # G5-D — Master Pembelian › Aturan Hasil Makloon; Pengadaan › Perkiraan Hasil Jadi (U11, 28 Des; dulu Stok & ATP).
             "makloon-yield-rules", "sourcing", "makloon-estimate",
             # Fase 3 · P8 (D-23) — Harga Internal dari Kontrak (tab tersembunyi Master Pembelian; tulis = interco_price).
             "supplier-internal-prices",
             "settings-hub", "settings-purchasing", "settings-cfg-purchasing"]},
    {"id": "payable", "group": "Pembelian", "label": "Hutang Supplier & Kontrabon",
     "description": "Tagihan supplier, kontrabon (tukar faktur), landed cost, dan faktur pajak masukan.",
     # G5-B (E7) — `supplier_prepayment`: Uang Muka Pemasok tanpa PO/tagihan (pemasok produk & mitra makloon).
     "resources": ["vendor_bill", "contra_bon", "landed_cost", "input_tax", "supplier_prepayment"],
     "nav": ["pembelian", "accounts-payable", "vendor-bills", "contra-bons", "landed-cost",
             "gr-ir",   # PK-28 — tab Hutang › GR/IR (Diterima Belum Ditagih)
             "ap-by-supplier",   # S5 (pelatihan 18 Nov) — tab Hutang › Hutang per Pemasok (`vendor_bill.view`)
             "keuangan", "akuntansi", "tax-hub", "input-tax",   # fase 3 · P8: Pajak ada di grup Akuntansi & Pajak
             "settings-hub", "settings-purchasing", "settings-cfg-purchasing"]},   # fase 3 · P8 — aturan kontrabon
    {"id": "interco", "group": "Pembelian", "label": "Transaksi Antar-PT",   # KP-T9 — istilah PT (dulu "Antar Badan Usaha")
     "description": "Jual-beli antar PT dalam grup, settlement, dan saldo pasangan PT.",
     "resources": ["interco", "interco_finance", "interco_price"],
     "nav": ["pembelian", "interco-transactions", "interco-returns", "returns-hub",   # FE-03: tab Hutang milik modul payable
             "akuntansi",   # fase 3 · P8 — induk Antar Entitas (Grup) ikut katalog, palet/deep link peran kustom sah
             "supplier-internal-prices"]},   # fase 3 · P8 (D-23) — Harga Internal Antar-PT dari Kontrak
    {"id": "rnd", "group": "Produk & Desain", "label": "Riset & Sample (R&D)",
     "description": "Spesifikasi produk, permintaan sample, labdip, handfeel, proofing, dan laporan R&D.",
     "resources": ["rnd"],
     # Fase 3 · P8 (D-24b) — `rnd-labdip` dkk. kini alias ke `rnd-samples` (chip jenis); id lama TETAP di sini: dikenal
     # rute cadangan, sah sebagai `hidden_views` (menyembunyikan chip jenisnya), dan dipakai `canOpen` layar.
     "nav": ["rnd-hub", "rnd-specs", "rnd-samples", "rnd-revalidation", "rnd-labdip", "rnd-handfeel",
             "rnd-proofing", "rnd-reports",
             "settings-hub", "settings-rnd", "settings-cfg-rnd",
             "settings-access", "settings-rnd-team"]},   # G7-L6 — Tim R&D (dulu di bawah R&D & Desain)
    {"id": "design", "group": "Produk & Desain", "label": "Desain & Desainer",
     "description": "Permintaan desain, galeri desain & pattern, KPI desainer.",
     "resources": ["design_request", "design_ownership"],
     "nav": ["designer-hub", "design-requests", "designer-kpi", "rnd-designs",
             "cs-design-gallery", "rnd-divisions",   # fase 3 · P8 (D-09) — cs-design-gallery = alias mode Galeri
             # G7-L6 — `rnd-divisions` = alias ke Aturan Persetujuan; divisi, tim, dan matriksnya kini di Pengguna & Hak
             # Akses › Tim R&D. Aturan R&D tetap di Gudang, Pembelian & Produksi › R&D & Desain.
             "settings-hub", "settings-access", "settings-rnd-team", "settings-rnd", "settings-cfg-rnd"]},
    {"id": "marketing", "group": "Penjualan", "label": "Marketing & Sosial Media",
     "description": "Kalender konten, kampanye, persetujuan konten, performa post.",
     "resources": ["marketing"],
     "nav": ["marketing-hub", "mkt-calendar", "mkt-campaigns", "mkt-analytics", "mkt-accounts"]},
    {"id": "warehouse_ops", "group": "Gudang", "label": "Operasi Gudang (WMS)",
     "description": "Barang masuk/keluar, lokasi rak, data gudang, label, produksi sendiri, RFID.",
     "resources": ["wms", "goods_receipt", "warehouse", "label", "production", "repair_order"],
     # FE-03 — tab Barang Masuk/Keluar & hub RFID ikut modul ini (dulu `rfid` = ID tak dikenal menu).
     "nav": ["gudang", "wms-operations", "operations", "goods-receipts", "wms-outbound", "wms-cutting", "repair-orders",
             "quality-hub", "qc-inspection",
             "wms-locations", "md-warehouses", "production", "escalations", "rfid-hub", "cs-rfid-lokasi",
             "cs-rfid-tags", "cs-rfid-devices", "cs-rfid-gate",
             # F-11-layar — retur pelanggan yang menunggu scan terima/kirim/tiba (tampilan tanpa uang)
             "returns-hub", "returns",
             # Fase 3 · P8 (D-29) — Perangkat RFID kini tab Pengaturan › Sistem › Perangkat RFID (KP-T9)
             # (`cs-rfid-devices` = alias); aturan gudang di Pengaturan › Gudang, Pembelian & Produksi.
             "settings-hub", "settings-warehouse", "settings-cfg-warehouse", "settings-system", "settings-devices"]},
    {"id": "inventory", "group": "Gudang", "label": "Stok & Persediaan",
     "description": "Stok barang, lot dan asal barangnya, stock opname, transfer antar gudang/PT.",
     "resources": ["inventory", "transfer"],
     "nav": ["gudang", "stock-atp", "inventory-board", "stock-buckets", "inventory-lots",
             "wms-operations", "operations", "interco-transfers", "cs-stock-analytics",   # FE-03 · P8 (D-16): interco-transfers = alias Transfer "Antar PT"
             # Fase 3 · P8 — induk hub Analitik ikut modul yang memuat tab Analitik Stok: tanpa ini `analytics` hanya
             # milik modul Laporan dan Admin Gudang (izin inventory, tanpa reports) terblokir dari Analitik Stok.
             "analytics",
             # KF-T1 — kunci `lot.*` kini diubah lewat `inventory.configure`: tab Aturan Gudang & Mutu ikut modul ini
             # (isi tab disaring server; tanpa izin baca/ubah tab menampilkan pesan, bukan galat).
             "settings-hub", "settings-warehouse", "settings-cfg-warehouse"]},
    {"id": "inspection", "group": "Kualitas", "label": "Inspeksi & QC",
     "description": "SPK inspeksi, hasil pemeriksaan warna/handfeel, keputusan terima/tolak.",
     "resources": ["inspection"],
     "nav": ["quality-hub", "inspections", "qc-inspection",   # 23 Okt — menu Kualitas
             "settings-hub", "settings-warehouse", "settings-cfg-warehouse"]},   # fase 3 · P8 — aturan kualitas & lot
    {"id": "md_quality", "group": "Kualitas", "label": "MD Quality",
     "description": "Warna & handfeel vs sample ACC (penerimaan PO & hasil makloon), lepas/tolak tahanan.",
     "resources": ["md_quality"],
     "nav": ["quality-hub", "qc-inspection", "inspections"]},   # 23 Okt — menu Kualitas
    {"id": "qc", "group": "Kualitas", "label": "QC (4-point & random check)",
     "description": "Cacat 4-point & grade per roll, random check roll di stok.",
     "resources": ["qc"],
     # F-11-layar — retur pelanggan yang menunggu/menjalani QC (tampilan tanpa uang)
     "nav": ["quality-hub", "qc-inspection", "inspections", "returns-hub", "returns"]},   # 23 Okt — menu Kualitas
    {"id": "logistics", "group": "Gudang", "label": "Pengiriman & Kendaraan",
     "description": "Pengiriman (ekspedisi/armada), foto muat & POD, log kendaraan.",
     "resources": ["logistics", "vehicle_log"],
     "nav": ["gudang", "logistics", "kas-aset", "vehicle-logs"]},
    {"id": "ar", "group": "Keuangan", "label": "Uang Masuk, Piutang & Faktur Pajak",
     "description": "Kwitansi AR, piutang, rencana bayar, denda, selisih bayar, faktur pajak keluaran, profil kredit "
                    "pelanggan (plafon, blokir, pengajuan perubahan kredit).",
     # CR-T1 — `credit_profile` (profil kredit per pelanggan per PT); layarnya tab Kredit di kartu pelanggan.
     "resources": ["ar_receipt", "tax_invoice", "payment_plan", "penalty", "payment_variance", "credit_profile",
                   "payment_report"],   # LB-T1 — lapor bayar CBD & DP
     "nav": ["keuangan", "ar-aging", "advance-report", "payment-plans", "store-credit", "customers-crm",
             "akuntansi", "tax-hub", "tax-invoices", "tax-output-recon", "cs-pajak",   # fase 3 · P8: grup Akuntansi & Pajak
             "settings-hub", "settings-finance", "settings-cfg-finance"]},   # fase 3 · P8 — aturan piutang & pajak
    {"id": "finance_ops", "group": "Keuangan", "label": "Kas, Bank & Kasus Keuangan",
     "description": "Dasbor keuangan, rekening & saldo, transaksi kas, rekonsiliasi bank, kasus uang nyangkut, amandemen.",
     # PK-17 — `cash.configure` (kelola rekening kas & bank, menu `bank-accounts`) ikut tingkat "Kelola penuh"
     # (aksi penuh = aksi Admin di DEFAULT_PERMISSIONS).
     "resources": ["cash", "finance_case", "finance_amendment"],
     "nav": ["keuangan", "finance-tower", "cash-bank", "bank-accounts", "cash-management",
             "bank-reconciliation", "finance-cases",
             "fund-transfers",   # Kas & Bank 1 (Tugas 6) — tab Kas & Bank › Pindah Dana (`cash.*`)
             "cash-counts",      # Kas & Bank 3 (Tugas 4b) — tab tersembunyi Kas & Bank › Opname Kas (`cash.*`)
             "settings-hub", "settings-finance", "settings-cfg-finance"]},   # fase 3 · P8 — aturan bank & periode
    {"id": "accounting", "group": "Keuangan", "label": "Akuntansi & Tutup Buku",
     "description": "Buku besar, laporan keuangan, anggaran, aset tetap, tutup buku & buka periode.",
     "resources": ["accounting", "period", "budget", "fixed_asset", "gl_mapping"],
     "nav": ["keuangan", "akuntansi", "ledger", "general-ledger", "chart-of-accounts", "gl-account-mappings", "fin-reports",
             "financial-statements", "profitability", "cashflow-forecast", "budget",
             "consolidation", "closing", "period-unlock", "posting-failures", "kas-aset", "fixed-assets",
             "recurring-journals",   # G6-A (VB-3) — tab Buku Besar › Jurnal Berulang (`accounting.view`)
             "stock-cost",           # GUDANG-1 — tab Buku Besar › Harga Pokok Stok (`costing.view`, isi `costing.set`)
             # Kas & Bank 1 (Tugas 6) — alat pindah saldo kas ke akun per rekening (tab tersembunyi Kas & Bank ›
             # Akun per rekening, dibuka dari Rekening & Saldo; `accounting.manage`, lihat VIEW_ACTION_REQUIREMENTS).
             "kas-per-rekening",
             # Kas & Bank 4 (Tugas 4b) — alat pindah saldo uang muka pemasok ke akunnya sendiri (tab tersembunyi Kas & Bank ›
             # Pindah saldo uang muka pemasok, dibuka dari Kas Kecil › Uang muka terbuka; `accounting.manage`).
             "uang-muka-pemasok",
             # Fase 3 · P8 (P16-K1) — Pemetaan Akun kini di Pengaturan › Keuangan & Pajak.
             "settings-hub", "settings-finance", "settings-cfg-finance"]},
    {"id": "petty_cash", "group": "Keuangan", "label": "Kas Kecil (PD / LPJ)",
     "description": "Pengajuan dana, pertanggungjawaban, kategori beban.",
     "resources": ["cash_advance", "cash_settlement"],
     "nav": ["kas-aset", "petty-cash", "cash-advances", "settlements", "expense-categories",
             # Fase 3 · P8 (D-02) — Kategori Beban kini di Pengaturan › Keuangan & Pajak.
             "settings-hub", "settings-finance", "settings-cfg-finance"]},
    {"id": "hr", "group": "Organisasi", "label": "SDM & Penggajian",
     "description": "Karyawan, struktur organisasi, presensi, cuti, lembur, payroll, KPI.",
     # PK-22 — `payroll` (siapkan · sahkan · posting · void · bayar & setor kewajiban); tab Setoran & Pajak (PY-T4).
     "resources": ["hr", "payroll"],
     "nav": ["hrd", "hr-people", "hr-employees", "hr-org-units", "hr-attendance-hub",
             "hr-attendance", "hr-leave", "hr-overtime", "hr-live-tracking",
             "hr-attendance-setup", "hr-payroll-hub", "hr-payroll-runs", "hr-payslips", "hr-payroll-remittances",
             "hr-pay-components", "hr-pay-inputs",   # PY-T1 — tab Komponen Gaji · Masukan Bulanan (G7-L5)
             "hr-holidays",         # PY-T3 — tab Pengaturan › SDM › Kalender Libur
             "hr-kpi-hub", "cs-kpi",
             # Fase 3 · P8 (P16-K1, D-29) — Shift & Lokasi Absen + aturan SDM di Pengaturan › SDM; KP-T9 — mesin absen
             # kini tab Pengaturan › SDM › Mesin Absen (blok KP-T9 di bawah).
             "settings-hub", "settings-hr", "settings-cfg-hr", "settings-system", "settings-devices"]},
    {"id": "documents", "group": "Alat", "label": "Dokumen, Cetak & Tanda Tangan",
     "description": "Pusat dokumen, jejak dokumen, pusat cetak, e-sign, pengiriman dokumen.",
     "resources": ["document", "esign", "document_delivery", "pdf_template"],
     "nav": ["document-center", "doc-trace", "documents"]},
    {"id": "reports", "group": "Alat", "label": "Laporan & Analitik",
     "description": "Dasbor analitik, margin & HPP, BI keuangan/SDM, jejak audit.",
     "resources": ["reports", "audit"],
     "nav": ["analytics", "reports", "costing", "bi-finance", "cs-bi-hrd",   # FE-03: cs-bi-sales/stock tidak ada lagi di menu
             # Fase 3 · P8 (D-11) — Margin & HPP (`costing`, kini alias) = tab "Margin katalog" di Akuntansi & Pajak ›
             # Laporan › Profitabilitas & Margin. Tab Realisasi tetap dijaga izin akuntansi (server + layar).
             # `akuntansi` (id grup) WAJIB ikut: palet Ctrl+K / deep link / `canOpen` hanya menelusuri grup yang terlihat
             # menurut katalog — tanpa itu alias `costing` buntu untuk peran kustom bermodul Laporan.
             "akuntansi", "fin-reports", "profitability"]},
    {"id": "data_export", "group": "Alat", "label": "Pusat Export Data",
     "description": "Memilih dataset, kolom, filter & periode lalu mengunduh XLSX/CSV. Isi tetap dibatasi izin modul "
                    "sumber, PT/lokasi, dan visibilitas field (grade/LOT/HPP).",
     "resources": ["data_export"], "nav": ["export-center"]},
    {"id": "approval", "group": "Alat", "label": "Pusat Persetujuan",
     "description": "Melihat antrean persetujuan lintas modul. Keputusan tetap dijaga izin dokumennya.",
     "resources": ["approval"], "nav": ["approval-inbox", "my-approvals"]},
    {"id": "grade_master", "group": "Produk & Desain", "label": "Master Grade Mutu",
     "description": "Daftar grade & urutan mutu (rank). Tambah, ubah, aktif/nonaktif dipisah; grade nonaktif "
                    "tidak bisa dipakai input baru di semua form, histori tetap terbaca.",
     "resources": ["grade_master"],
     "nav": ["grade-master", "settings-hub", "settings-warehouse"]},   # Pengaturan › Gudang, Pembelian & Produksi
    # PR-T5 — modul sakelar (Mati/Nyala); pindah ke grup Gudang. Modul "Profil POV Sales Komersial" (`sales_pov`) dihapus:
    # tidak dibaca kode mana pun (`services/field_visibility.hidden_for` sengaja mengabaikannya).
    {"id": "field_visibility", "group": "Gudang", "label": "Melihat grade, nomor lot, asal & pemasok barang",
     "description": "Boleh melihat grade, LOT (internal/supplier/dye lot), asal lokal/impor dan pemasok barang (di data "
                    "produk & katalog) di layar, API, detail, ekspor dan dokumen cetak. Tanpa izin ini atribut "
                    "disembunyikan server.",
     "resources": ["field_visibility"], "nav": []},
    # PR-T2 (K-47) — wewenang yang dulu ditentukan nama peran kini modul akses yang terlihat & bisa dicabut.
    {"id": "sales_force", "group": "Penjualan", "label": "Pengawasan Tim Sales & Kredit",
     "description": "Target & insentif sales, tarif komisi, penugasan ulang pelanggan, akrual insentif ke buku besar, "
                    "dan izin kredit (melihat, mengajukan, memutus).",
     "resources": ["sales_force", "credit_override"],
     # CR-T3 — izin kredit diajukan dari kartu pelanggan dan checkout (menu Pelanggan & CRM, `customers-crm`).
     "nav": ["settings-hub", "settings-sales", "incentive-rates", "customers-crm"]},
    # Gelombang besar G5-A — angka penjualan (dulu tersebar di Pesanan, Ringkasan, dan beranda).
    {"id": "sales_dashboard", "group": "Penjualan", "label": "Dasbor Penjualan",
     "description": "Angka penjualan per tanggal, pelanggan, barang, kota, dan sales, berikut pembandingnya. Isinya mengikuti "
                    "cakupan data peran (sales hanya melihat bagiannya); 'Unduh' membuat laporan Excel dan PDF.",
     "resources": ["sales_dashboard"], "nav": ["penjualan", "sales-dashboard"]},
    {"id": "costing", "group": "Alat", "label": "HPP & Margin Produk",
     "description": "Harga pokok rata-rata (HPP) per produk dan kolom biaya/margin di layar lain. Tanpa izin ini kolom "
                    "biaya disembunyikan server. 'Isi harga pokok' mengisi harga roll yang belum punya harga pokok.",
     # GUDANG-1 — `stock-cost` = tab Buku Besar › Harga Pokok Stok.
     "resources": ["costing"], "nav": ["costing", "akuntansi", "ledger", "stock-cost", "fin-reports", "profitability"], "sensitive": True},
    {"id": "manager_home", "group": "Alat", "label": "Beranda Manajer",
     "description": "Ringkasan beranda manajer & admin (angka penjualan, stok, dan antrean lintas modul).",
     "resources": ["manager_home"], "nav": []},
    {"id": "system_tools", "group": "Organisasi", "label": "Kebersihan Data & Alat Sistem",
     "description": "Riwayat & pratinjau kebersihan data, perbaikan lokasi, peta notifikasi giliran; 'Kelola penuh' juga "
                    "menjalankan/mengembalikan pembersihan dan melepas kunci proses yang macet.",
     "resources": ["system_tools"], "nav": [], "sensitive": True},
    {"id": "devices", "group": "Gudang", "label": "Perangkat RFID & Handheld",
     "description": "Mendaftarkan dan mengatur reader RFID, printer label, dan handheld (kunci API, profil, parameter "
                    "gerbang), serta mencabut akses perangkat yang hilang.",
     "resources": ["rfid_device"], "nav": ["settings-hub", "settings-system", "settings-devices"], "sensitive": True},
    {"id": "assistant", "group": "Alat", "label": "Asisten Tanya KN",
     "description": "Asisten analitik: chat, templat laporan (per templat), jadwal laporan; margin & nilai persediaan "
                    "dipisah; pemakaian & biaya asisten; Asisten Keuangan (pertanyaan soal jurnal, laporan, piutang, "
                    "hutang, kas, pajak).",
     # AG-T2 — `ai_finance` (Asisten Keuangan: mode Keuangan di Tanya KN; menu sama).
     "resources": ["ai", "ai_template", "ai_finance"], "nav": ["tanya-kn"]},
    # PR-T5 (PR-08) — modul "Pengaturan, Pengguna & Hak Akses" (`admin`) DIPECAH lima: memberi "kelola akun" tidak lagi
    # ikut memberi "ubah peran", "kelola PT", "ubah pengaturan", dan "penjadwal". Id lama `admin` tetap diterima sebagai
    # alias kelimanya (`MODULE_ALIASES`). `pdf-templates`/`settings-documents` pindah ke modul Dokumen (pemilik
    # `pdf_template`); `settings-devices` tetap milik Operasi Gudang, SDM, dan Perangkat (PR-T2).
    {"id": "accounts", "group": "Organisasi", "label": "Akun Pengguna",
     "description": "Membuat, mengubah, menonaktifkan akun dan mereset sandi.",
     "resources": ["user"], "nav": ["settings-hub", "settings-company", "entities-access"], "sensitive": True},
    {"id": "roles", "group": "Organisasi", "label": "Peran & Hak Akses",
     "description": "Mengatur hak akses peran. Hati-hati: bisa mengubah hak akses orang lain.",
     "resources": ["permission"], "nav": ["settings-hub", "settings-company", "entities-access"], "sensitive": True},
    {"id": "entities", "group": "Organisasi", "label": "Data PT",   # KP-T9 — istilah PT (dulu "Badan Usaha (PT)")
     "description": "Data PT dalam grup (identitas, pajak, kode dokumen), master per PT, dan pengarsipan PT.",
     "resources": ["entity"],
     "nav": ["settings-hub", "settings-company", "entities-access", "settings-masters", "entity-masters"],
     "sensitive": True},
    {"id": "settings", "group": "Organisasi", "label": "Pusat Pengaturan",
     "description": "Aturan sistem yang dipakai mesin: persetujuan, master domain, dokumen, notifikasi, dan integrasi.",
     # KP-T8 (KP-32) — `integration` = kunci layanan luar & koneksi WhatsApp (layar Integrasi & Audit, id menu `admin`).
     "resources": ["settings", "integration"],
     "nav": ["settings-hub", "settings-system", "settings-config", "settings-cfg-system", "admin",
             "settings-approval", "approval-rules", "settings-cfg-approval", "settings-masters", "domain-registry",
             # G7-L6 — `settings-cfg-documents` kembali menjadi tab (Dokumen & Notifikasi › Aturan Pengingat & Dokumen);
             # grup induknya `settings-documents` sudah ditambahkan di bawah (KP-T5). `settings-cfg-notify` = alias.
             "settings-cfg-documents", "settings-cfg-notify"],
     "sensitive": True},
    # G4-E (N5-1), G8-B — tugas dan obrolan di Kotak Kerja. Menunya `my-desk` mengikuti izin Lihat tugas
    # (`role_registry.apply_traits`); `todo-tasks` = id lamanya, kini alias ke sana.
    {"id": "tasks", "group": "Alat", "label": "Tugas & Kotak Kerja",
     "description": "Kotak Kerja: tugas manual, otomatis, dan berulang, delegasi, obrolan, dan kanal tim.",
     "resources": ["task"], "nav": ["todo-tasks"]},
    {"id": "scheduler", "group": "Organisasi", "label": "Penjadwal & Notifikasi Otomatis",
     "description": "Jadwal tugas otomatis (pengingat, ringkasan, sinkronisasi) dan saluran notifikasi otomatisnya.",
     "resources": ["scheduler"], "nav": ["settings-hub", "settings-notify", "scheduler"]},
]

# KF-T6 — tab Pengaturan › Persetujuan › Kontrol dua orang ikut modul Pusat Pengaturan (PR-T5: dulu modul `admin`).
next(m for m in MODULE_CATALOG if m["id"] == "settings")["nav"].append("settings-dual-control")
# KP-T5 — tab Pengaturan › Dokumen & Notifikasi › Penomoran Dokumen ikut modul Pusat Pengaturan, beserta grup induknya
# `settings-documents` (tab Template Dokumen di grup yang sama tetap milik modul Dokumen, PR-T5).
next(m for m in MODULE_CATALOG if m["id"] == "settings")["nav"].extend(["settings-documents", "settings-doc-numbering"])

# ─── PR-T5 — menu/tab di luar katalog (lampiran B C.2) masuk modul pemilik datanya ─────────────────────────────────
# Meja peran + grup `meja-peran` ikut modul alur kerjanya (menu baru tampil hanya bila syarat aksi
# `VIEW_ACTION_REQUIREMENTS` terpenuhi). `home` dan `my-desk` tidak masuk modul: menurut sifat peran
# (`role_registry.apply_traits`). `permission-matrix` (alias), `cs-bom` (segera hadir), `hr-my-profile` tidak berubah.
_PRT5_NAV = {
    "penjualan": ["sales-admin-desk", "meja-peran"],
    "ar": ["finance-desk", "meja-peran"],
    "design": ["md-desk", "meja-peran"],
    "warehouse_ops": ["warehouse-admin-desk", "meja-peran", "settings-receiving-ocr"],
    "sample_order": ["sample-admin-desk", "meja-peran"],
    "customer": ["customers-master"],
    "interco": ["internal-prices"],
    "petty_cash": ["reimburse-payables"],
    "finance_ops": ["amendment-reasons", "bank-recon-rules"],
    "documents": ["pdf-templates", "settings-documents"],
}
for _m in MODULE_CATALOG:
    _m["nav"].extend(v for v in _PRT5_NAV.get(_m["id"], []) if v not in _m["nav"])

# ─── MN-T1 — menu keuangan & SDM dipindah dan dikelompokkan (docs/blueprint/unit/MN-T1.md, tabel "Katalog modul") ─────
# Aturan: tiap id menu/tab masuk `nav` modul pemilik SUMBER DAYA yang dituntut endpoint utama layarnya, bersama id grup
# dan id hub induknya. Grup `kas-aset` hilang (Kas Kecil → Keuangan › Kas & Bank, Kendaraan → Gudang & Logistik, Aset
# Tetap → Akuntansi & Pajak); Antar-PT pindah ke grup Keuangan; Landed Cost menjadi tab Pembelian › Pesanan Pembelian
# (modul `payable` tetap memegang Hutang); Meja Finance kini tab "Perlu Tindakan" di Beranda Keuangan (`finance-tower`),
# bukan butir grup Meja Peran; "Target & Aturan" (Komisi & Insentif) pindah dari Pengaturan › Penjualan ke
# SDM › Kinerja & Insentif. Id lama (`cash-advances`, `settlements`, `reimburse-payables`, `advance-report`,
# `store-credit`) tetap di modulnya: dikenal rute cadangan, sah sebagai `hidden_views`, dan dipakai chip pembungkus.
_MNT1_NAV_ADD = {
    # G2-C2 (M43 b) — + tab Meja Keuangan (& Pantau): hub `finance-tower` sudah milik modul ini, dan `accounting.view`
    # membuka antrean "Piutang lewat jatuh tempo" (syarat tampil tetap `VIEW_ACTION_REQUIREMENTS`).
    "accounting": ["keuangan", "finance-tower", "bi-finance", "cash-bank", "petty-cash", "finance-desk",
                   "finance-desk-pantau"],
    "finance_ops": ["ar-aging"],                                   # induk tab Kasus
    # Meja gelombang 1 (R4) — tab hub Pantau Meja Keuangan (`finance-desk-pantau`) ikut modul & syarat tab mejanya.
    "ar": ["customer-credit", "finance-tower", "finance-desk", "finance-desk-pantau"],
    "penjualan": ["keuangan", "ar-aging", "collection-worklist", "hrd", "hr-kpi-hub", "sales-performance"],
    "customer": ["keuangan", "ar-aging", "credit-overrides"],
    "payable": ["keuangan"],                                       # Hutang (U06, 28 Des: tab Biaya Masuk kembali ke hub ini)
    "interco": ["keuangan"],
    "petty_cash": ["keuangan", "cash-bank", "petty-cash"],
    "sales_force": ["hrd", "hr-kpi-hub", "incentive-schemes",
                    # CR-T3 — endpoint utama tab Kredit & Plafon (`GET /api/credit-overrides`) kini `credit_override.view`;
                    # pembaca pelanggan (`customer`, MN-T1) tetap membuka tabnya (panel pengajuan profil kredit di sana).
                    "keuangan", "ar-aging", "credit-overrides"],
}
_MNT1_NAV_REMOVE = {
    "accounting": ["kas-aset"],
    "finance_ops": ["finance-tower"],          # layar Posisi menuntut `accounting.view`, bukan izin kas
    "ar": ["meja-peran"],                      # Meja Finance bukan lagi butir grup Meja Peran
    "interco": ["akuntansi"],
    "petty_cash": ["kas-aset"],
    "logistics": ["kas-aset"],
    "sales_force": ["settings-hub", "settings-sales"],   # tidak ada lagi tab modul ini di Pengaturan
}
for _m in MODULE_CATALOG:
    _m["nav"] = [v for v in _m["nav"] if v not in _MNT1_NAV_REMOVE.get(_m["id"], [])]
    _m["nav"].extend(v for v in _MNT1_NAV_ADD.get(_m["id"], []) if v not in _m["nav"])

# ─── KP-T9 — menu Pengaturan sembilan hub (docs/blueprint/unit/KP-T9.md, tabel "Server") ────────────────────────────
# Aturan umum: modul yang memuat id tab Pengaturan juga memuat id hub induknya dan `settings-hub` (dijaga
# `scripts/guardrails/verify_access_catalog_nav.py` aturan 3 & 4). Hub yang hilang diganti hub barunya; tab yang
# dinaikkan dari bagian layar wadah lama masuk modul pemilik sumber daya bagiannya (PR-T5 memecah modul `admin`).
# Id lama yang masih punya rute (`entities-access`, `settings-cfg-documents`, `settings-cfg-notify`) TETAP: dikenal rute
# cadangan dan sah sebagai `hidden_views` (tab pecahannya ikut tersembunyi lewat `inheritsHiddenFrom` di layar).
_KPT9_NAV_REPLACE = {
    "purchasing": {"settings-purchasing": "settings-warehouse"},
    "supplier": {"settings-purchasing": "settings-warehouse"},
    "payable": {"settings-purchasing": "settings-warehouse"},
    "rnd": {"settings-rnd": "settings-warehouse"},
    "design": {"settings-rnd": "settings-warehouse"},
    "entities": {"settings-masters": "settings-company"},   # pemuat `entity-masters`
    "settings": {"settings-masters": "settings-system"},    # pemuat `domain-registry`
    "scheduler": {"settings-notify": "settings-documents"},
}
_KPT9_NAV_ADD = {
    "entities": ["settings-pt-profile", "settings-pt-readiness"],
    "accounts": ["settings-access", "settings-accounts"],
    "roles": ["settings-access", "permission-matrix", "settings-role-check"],
    "hr": ["settings-attendance-devices"],
    "scheduler": ["settings-whatsapp"],
    "finance_ops": ["settings-sales"],                      # induk tab Alasan Koreksi (finance_amendment)
    "documents": ["settings-hub"],                          # induk grup tab Template Dokumen (pdf_template)
    "product": ["settings-hub", "settings-system"],         # induk tab Impor Data Awal (product.import)
}
_KPT9_NAV_REMOVE = {
    "accounts": ["settings-company"],                       # hub Perusahaan (PT) milik modul Data PT
    "roles": ["settings-company"],
    "hr": ["settings-system", "settings-devices"],          # Perangkat RFID bukan milik modul SDM
}
for _m in MODULE_CATALOG:
    _rep = _KPT9_NAV_REPLACE.get(_m["id"], {})
    _nav = [_rep.get(v, v) for v in _m["nav"] if v not in _KPT9_NAV_REMOVE.get(_m["id"], [])]
    _nav += _KPT9_NAV_ADD.get(_m["id"], [])
    _m["nav"] = list(dict.fromkeys(_nav))
del _m, _rep, _nav

# ─── KM-T1 — Meja Insentif: modul akses "Kinerja & Insentif" (docs/blueprint/unit/KM-T1.md, "Izin dan peran") ──────
# Sumber daya `incentive` (target per PT per jenis periode, komponen insentif, definisi angka, pencocokan angka); tab
# SDM › Kinerja & Insentif › Target Sales (`incentive-setup`) · Aturan Insentif (`incentive-rules`). Ditaruh sesudah modul
# SDM & Penggajian (grup sama).
MODULE_CATALOG.insert(next(i for i, m in enumerate(MODULE_CATALOG) if m["id"] == "hr") + 1, {
    "id": "incentive", "group": "Organisasi", "label": "Kinerja & Insentif",
    "description": "Target omzet dan pencairan per sales per PT (bulan, triwulan, tahun), komponen insentif, definisi "
                   "angka, dan pencocokan omzet dengan buku besar serta pencairan dengan kas masuk.",
    "resources": ["incentive"], "nav": ["hrd", "hr-kpi-hub", "incentive-setup", "incentive-rules",
                                        # KM-T2 — tab Capaian (`incentive.view`; kolom margin `incentive.view_margin`)
                                        "incentive-capaian",
                                        # KM-T3 — tab Lembar Insentif (`incentive.prepare` / `incentive.approve`)
                                        "incentive-sheets",
                                        # definisi angka `insentif.*` diubah di Pengaturan › Penjualan › Aturan
                                        "settings-hub", "settings-sales", "settings-cfg-sales"]})

# ─── G2-B (KB-0) — penanda penerima komisi (modul sakelar Mati/Nyala, tanpa menu; `permissions_config` blok G2-B) ────
MODULE_CATALOG.insert(next(i for i, m in enumerate(MODULE_CATALOG) if m["id"] == "incentive") + 1, {
    "id": "commission_earner", "group": "Organisasi", "label": "Penerima komisi penjualan",
    "description": "Akun berperan ini menerima komisi penjualan: masuk daftar sales PT, bisa menjadi anggota tim "
                   "pesanan, pesanan walk-in buatannya berkomisi, dan komisinya dihitung di slip gaji serta diakru.",
    "resources": ["commission_earner"], "nav": []})

# ─── PM-T4 — titipan tunai sales (docs/blueprint/unit/PM-T4.md, "Izin dan peran") ──────────────────────────────────
# Sumber daya `cash_holding` masuk modul "Kas, Bank & Kasus Keuangan"; tab Keuangan › Kas & Bank › Titipan Sales
# (`cash-holdings`). Kartu "Titipan Saya" di HP sales bukan menu (Beranda HP).
for _m in MODULE_CATALOG:
    if _m["id"] == "finance_ops":
        _m["resources"].append("cash_holding")
        _m["nav"].extend(v for v in ("cash-bank", "cash-holdings") if v not in _m["nav"])
del _m

# ─── G1-B (TAX-S) — Setor pajak (PPN, PPh 23, PPh 4(2)) ─────────────────────────────────────────────────────────────
# Sumber daya `tax_remittance` masuk modul "Uang Masuk, Piutang & Faktur Pajak" (`ar`): layarnya tab Pajak › PPN & PPh
# (`cs-pajak`) yang sudah ada di `nav` modul itu. Menu yang HANYA milik modul ini tetap dibuka sumber daya modul tanpa
# `tax_remittance` (`RESOURCE_NAV_ONLY` di bawah; tujuan sama dengan blok PM-T4).
for _m in MODULE_CATALOG:
    if _m["id"] == "ar":
        _m["resources"].append("tax_remittance")
        _m["description"] += " Setor pajak (PPN, PPh 23, PPh 4(2))."
del _m

# ─── KM-T5 — layar insentif lama dicabut (docs/blueprint/unit/KM-T5.md, "Izin dan peran") ──────────────────────────
# Tab "Komisi Otomatis" (`incentive-rates`), "Kinerja Sales" (`sales-performance`), dan "Skema (Arsip)"
# (`incentive-schemes`) hilang dari SDM › Kinerja & Insentif (alias ke Capaian / Target & Aturan, `viewAliases.js`) →
# dicabut dari `nav` modul mana pun. Modul Pesanan Penjualan (`penjualan`) dan Pengawasan Tim Sales & Kredit
# (`sales_force`) hanya membuka hub SDM itu lewat tab tersebut (MN-T1) → id grup `hrd` dan hub `hr-kpi-hub` ikut dicabut
# dari keduanya. `nav` modul Kinerja & Insentif (`incentive`) tidak berubah.
_KMT5_DICABUT = ("incentive-rates", "sales-performance", "incentive-schemes")
_KMT5_TANPA_HUB = {"penjualan", "sales_force"}
for _m in MODULE_CATALOG:
    _m["nav"] = [v for v in _m["nav"] if v not in _KMT5_DICABUT
                 and not (_m["id"] in _KMT5_TANPA_HUB and v in ("hrd", "hr-kpi-hub"))]
del _m

# ─── KA-9 — tab SDM › Kinerja & Insentif › Skema & Tarif (`incentive-scheme`; rancangan komisi per artikel §6.6–§6.7) ───
# Sumber insentif, tarif komisi Kategori → Artikel → Varian, pengali, akrual, simulasi. Endpoint utamanya
# (`GET /api/incentive-rates/*`) dijaga `sales_force.view` → modul Pengawasan Tim Sales & Kredit (`sales_force`) kembali
# membuka hub SDM lewat tab ini (id grup `hrd` + hub `hr-kpi-hub` + tab). Modul Kinerja & Insentif (`incentive`) TIDAK
# ikut: pemegang `incentive.*` tanpa `sales_force.*` tidak melihat tab ini (sumber izin layar, `VIEW_RESOURCE_OVERRIDES`).
for _m in MODULE_CATALOG:
    if _m["id"] == "sales_force":
        _m["nav"].extend(v for v in ("hrd", "hr-kpi-hub", "incentive-scheme") if v not in _m["nav"])
del _m

# ─── G2-C1 (keputusan pemilik M7 b) — izin memutuskan dokumen sendiri per aksi kontrol dua orang ──────────────────
# Sumber daya `putus_sendiri` (satu aksi per aksi `config_catalog_kontrol.KONTROL_AKSI`) di modulnya sendiri, sesudah
# Pusat Pengaturan: tanpa aksi lihat → sakelar Mati/Nyala + "Atur rinci" per aksi. Tanpa menu (berlaku di layar dokumen
# masing-masing). Sensitif: pemegangnya bisa melewati aturan dua orang (tiap kejadian dicatat di jejak persetujuan).
MODULE_CATALOG.insert(next(i for i, m in enumerate(MODULE_CATALOG) if m["id"] == "settings") + 1, {
    "id": "putus_sendiri", "group": "Organisasi", "label": "Memutuskan Dokumen Sendiri",
    "description": ("Boleh menyetujui atau menolak dokumen yang diajukan sendiri walau aturan dua orang berlaku, per "
                    "jenis keputusan. Tiap kejadian dicatat di jejak persetujuan. Aturan per PT di Pengaturan › "
                    "Persetujuan › Kontrol dua orang."),
    "resources": ["putus_sendiri"], "nav": [], "sensitive": True})

# ─── G3-C (permintaan pemilik 29 Nov; M36–M42) — visibilitas nominal per kelompok ───────────────────────────────────
# Sumber daya `nominal` (satu aksi positif per kelompok yang ditegakkan, `nominal_registry.AKTIF`) di modulnya sendiri,
# sesudah "Memutuskan Dokumen Sendiri": tanpa aksi lihat → sakelar Mati/Nyala + "Atur rinci" per kelompok. Tanpa menu
# (berlaku di semua layar, API, cetak, WA, ekspor, Tanya KN). Sensitif: kelompok harga pokok membuka HPP & margin.
MODULE_CATALOG.insert(next(i for i, m in enumerate(MODULE_CATALOG) if m["id"] == "putus_sendiri") + 1, {
    "id": "nominal", "group": "Organisasi", "label": "Visibilitas Nominal",
    "description": ("Boleh melihat angka uang per kelompok (harga jual & nilai penjualan; HPP, biaya, nilai stok & "
                    "margin). Tanpa izin kelompok, angkanya tampil “Rp ••••” di layar, cetak, WA, ekspor dan Tanya KN; "
                    "daftar dan kolomnya tetap ada. Angka yang membuka harga ikut disamarkan (total, DPP, PPN, sisa "
                    "tagihan, pembayaran); jumlah, satuan, diskon %, tarif PPN dan status tetap terlihat."),
    "resources": ["nominal"], "nav": [], "sensitive": True})

# ─── G4-C (VB-1; keputusan pemilik F2/F3) — pemasok non-produk (pemasok biaya) dikelola Keuangan ───────────────────────
# Modul sendiri di grup Keuangan (bukan "Pemasok & Makloon"): pemegang `supplier.*` (mis. peran pembelian/MD) tidak
# otomatis mengelola atau melihat pemasok biaya. Tab Keuangan › Hutang › Pemasok Non-produk (`expense-vendors`).
MODULE_CATALOG.insert(next(i for i, m in enumerate(MODULE_CATALOG) if m["id"] == "payable") + 1, {
    "id": "vendor_biaya", "group": "Keuangan", "label": "Pemasok Non-produk & Tagihan Biaya",
    "description": ("Pemasok non-produk (ATK, sewa, listrik, jasa, kurir) yang dipakai semua PT: daftar, tambah, ubah, "
                    "nonaktifkan, dan ubah jenis pemasok produk ↔ non-produk. Tagihan biaya tanpa PO per PT (Hutang "
                    "Biaya): buat, ubah, lampiran, ajukan."),
    # G4-C (VB-2) — tab Hutang › Tagihan memuat tagihan biaya (pemegang `expense_bill.*` saja melihatnya di sana).
    # G6-A (VB-3) — + tab Hutang › Tagihan Berulang (templat tagihan biaya berulang, `expense_bill.view`).
    "resources": ["vendor_biaya", "expense_bill"], "nav": ["keuangan", "accounts-payable", "expense-vendors",
                                                           "vendor-bills", "recurring-bills"]})

# G8-A — modul "E-katalog" di grup Penjualan (sesudah Pelanggan & CRM): tab Pelanggan › E-katalog (`ekatalog`).
MODULE_CATALOG.insert(next(i for i, m in enumerate(MODULE_CATALOG) if m["id"] == "customer") + 1, {
    "id": "ekatalog", "group": "Penjualan", "label": "E-katalog",
    "description": ("Menyusun pilihan barang untuk pelanggan menjadi tautan dan PDF: buat, perbarui isi, cabut tautan, dan "
                    "lihat kapan dibuka serta barang apa yang dilihat."),
    # Tab di menu Pelanggan; menunya sendiri tetap menuntut `customer.view` (VIEW_RESOURCE_OVERRIDES di bawah).
    "resources": ["ekatalog"], "nav": ["penjualan", "customers-crm", "ekatalog"]})

# Gelombang besar G5-B — modul "Sorotan Etalase" di grup Penjualan: menu Penjualan › Sorotan Etalase (`etalase`).
MODULE_CATALOG.insert(next(i for i, m in enumerate(MODULE_CATALOG) if m["id"] == "ekatalog") + 1, {
    "id": "etalase", "group": "Penjualan", "label": "Sorotan Etalase",
    "description": ("Menyusun deretan barang yang ditonjolkan di layar kasir dan katalog HP (mis. Produk fokus, Baru datang, "
                    "Promo): nama, isi, urutan, tanggal tayang, dan menyalakan atau mematikan Produk Terlaris."),
    "resources": ["etalase"], "nav": ["penjualan", "etalase"]})

# BSK (Barang BS, spec §12) — modul "Barang BS": Stok BS, karung kiloan, jenis BS (sumber daya `bs`).
MODULE_CATALOG.append({"id": "barang_bs", "group": "Gudang", "label": "Barang BS",
                       "description": "Stok barang sortir (BS) per roll dan per karung kiloan, terima karung dari SPK "
                                      "makloon atau stok lama, dan jenis BS kiloan.",
                       # Menu "Barang BS" = tab `stock-bs` di hub `stock-atp` (sumber izin layar: VIEW_RESOURCE_OVERRIDES).
                       "resources": ["bs"], "nav": ["gudang", "stock-atp", "stock-bs"]})
MODULE_BY_ID = {m["id"]: m for m in MODULE_CATALOG}
#: PR-T5 — id modul lama → id modul penggantinya. `apply_levels`/`nav_for_levels` menerima id lama (permintaan, uji, dan
#: `custom_roles.levels` lama); jawaban selalu memakai id baru.
MODULE_ALIASES: Dict[str, List[str]] = {"admin": ["accounts", "roles", "entities", "settings", "scheduler"]}
_ADMIN = DEFAULT_PERMISSIONS["admin"]


def full_actions(resource: str) -> List[str]:
    return list(_ADMIN.get(resource, [])) or list(EXTRA_ACTIONS.get(resource, []))


def _held_total(perms: Dict[str, List[str]], mod: Dict[str, Any]) -> Tuple[int, int]:
    """PR-T5 — (aksi dipegang, aksi penuh) sebuah modul; "*" = semua aksi sumber daya itu."""
    held = total = 0
    for r in mod["resources"]:
        full = full_actions(r)
        have = set(perms.get(r, []) or [])
        total += len(full)
        held += len(full) if "*" in have else len(have & set(full))
    return held, total


def level_of(perms: Dict[str, List[str]], module_id: str) -> Dict[str, Any]:
    """Tingkat efektif sebuah modul dari daftar aksi mentah. PR-T5: + `held`/`total` (jumlah aksi dipegang / penuh)
    supaya layar menulis "Sebagian (7 dari 13 aksi)" alih-alih "Kelola penuh · sebagian"."""
    mod = MODULE_BY_ID[module_id]
    held, total = _held_total(perms, mod)
    acts = set()
    for r in mod["resources"]:
        acts.update(perms.get(r, []) or [])
    if not acts:
        return {"level": "none", "partial": False, "held": 0, "total": total}
    if acts <= {"view"}:
        return {"level": "view", "partial": False, "held": held, "total": total}
    full = all(set(perms.get(r, []) or []) >= set(full_actions(r)) for r in mod["resources"])
    return {"level": "manage", "partial": not full, "held": held, "total": total}


def levels_of(perms: Dict[str, List[str]]) -> Dict[str, Dict[str, Any]]:
    return {m["id"]: level_of(perms, m["id"]) for m in MODULE_CATALOG}


def expand_aliases(levels: Dict[str, Any]) -> Dict[str, Any]:
    """PR-T5 — `{"admin": x}` → kelima modul penggantinya bernilai x; id baru yang disebut langsung menang."""
    out: Dict[str, Any] = {}
    for k, v in (levels or {}).items():
        for nk in MODULE_ALIASES.get(k, []):
            out[nk] = v
    out.update({k: v for k, v in (levels or {}).items() if k not in MODULE_ALIASES})
    return out


def levels_available(module_id: str) -> List[str]:
    """PR-T5 — tingkat yang berlaku untuk modul ini. Tanpa aksi `view` di sumber daya mana pun = modul sakelar
    (`none`/`manage`, layar: Mati/Nyala); satu-satunya aksi semua sumber dayanya `view` = `none`/`view`."""
    acts = [full_actions(r) for r in MODULE_BY_ID[module_id]["resources"]]
    if not any("view" in a for a in acts):
        return ["none", "manage"]
    if all(set(a) <= {"view"} for a in acts):
        return ["none", "view"]
    return list(LEVELS)


def view_excludes(module_id: str) -> List[str]:
    """PR-T5 — label sumber daya yang DIBUANG pada "Lihat saja" karena tidak punya aksi lihat."""
    if "view" not in levels_available(module_id):
        return []
    return [RESOURCE_LABEL.get(r, r) for r in MODULE_BY_ID[module_id]["resources"] if "view" not in full_actions(r)]


def level_error(module_id: str, level: str) -> str:
    return (f"Tingkat “{LEVEL_LABEL.get(level, level)}” tidak berlaku untuk modul "
            f"“{MODULE_BY_ID[module_id]['label']}”.")


def check_levels(levels: Dict[str, Any]) -> None:
    """PR-T5 — `ValueError` bila ada tingkat di luar `levels_available` modulnya (alias diperluas dulu)."""
    for module_id, level in expand_aliases(levels).items():
        lvl = level.get("level") if isinstance(level, dict) else level
        if module_id in MODULE_BY_ID and lvl in LEVELS and lvl not in levels_available(module_id):
            raise ValueError(level_error(module_id, lvl))


def apply_levels(base: Dict[str, List[str]], levels: Dict[str, str]) -> Dict[str, List[str]]:
    """Terapkan tingkat per modul ke matriks aksi. Modul yang tidak disebut tetap utuh.
    PR-T5: id lama `admin` diperluas (`MODULE_ALIASES`); tingkat yang tidak berlaku → `ValueError` (`check_levels`)."""
    check_levels(levels)
    out = {k: list(v) for k, v in (base or {}).items()}
    for module_id, level in expand_aliases(levels).items():
        mod = MODULE_BY_ID.get(module_id)
        if not mod or level not in LEVELS:
            continue
        for r in mod["resources"]:
            if level == "none":
                out.pop(r, None)
            elif level == "view":
                if "view" in full_actions(r):
                    out[r] = ["view"]
                else:
                    out.pop(r, None)
            else:
                out[r] = full_actions(r)
    return out


def nav_for_levels(levels: Dict[str, str]) -> Dict[str, List[str]]:
    levels = expand_aliases(levels)   # PR-T5 — `custom_roles.levels` lama ber-id `admin`
    add, remove = set(ALWAYS_NAV), set()
    for m in MODULE_CATALOG:
        lvl = (levels.get(m["id"]) or {}) if isinstance(levels.get(m["id"]), dict) else levels.get(m["id"])
        lvl = lvl.get("level") if isinstance(lvl, dict) else lvl
        (remove if lvl in (None, "none") else add).update(m["nav"])
    # menu yang dibuka oleh modul lain yang aktif tidak boleh ikut dicabut
    remove -= add
    return {"add": sorted(add), "remove": sorted(remove)}


def public_catalog() -> List[Dict[str, Any]]:
    """PR-T5 — + `levels_available`, `view_excludes`, `sensitive_actions` per modul."""
    return [{**m, "actions": {r: full_actions(r) for r in m["resources"]},
             "levels_available": levels_available(m["id"]), "view_excludes": view_excludes(m["id"]),
             "sensitive_actions": sensitive_actions_of(m["id"])} for m in MODULE_CATALOG]


#: PR-T5 (PR-UX-30) — aksi berisiko PER AKSI; nilai = kalimat akibat ("Peran ini bisa …"). Hanya memunculkan
#: peringatan di editor peran (ikon di "Atur rinci", kalimat di dialog "Periksa sebelum menyimpan"); izin tidak berubah.
_SENSITIVE_GROUPS: List[Tuple[str, Tuple[Tuple[str, str], ...]]] = [
    ("membuka periode yang sudah ditutup dan mencatat bertanggal mundur",
     (("period", "unlock"), ("period", "backdate"), ("accounting", "reopen"))),
    ("membatalkan jurnal dan menutup buku", (("accounting", "void"), ("accounting", "manage"))),
    ("membayar pemasok dan mencairkan dana",
     (("vendor_bill", "pay"), ("contra_bon", "pay"), ("landed_cost", "pay"), ("cash_advance", "disburse"),
      ("cash_settlement", "pay"))),   # PK-24 — bayar reimburse & terima pengembalian sisa uang muka
    ("membebaskan atau mengubah denda", (("penalty", "waive"), ("penalty", "adjust"))),
    ("membatalkan kwitansi, faktur pajak, atau rencana bayar",
     (("ar_receipt", "void"), ("tax_invoice", "cancel"), ("payment_plan", "void"))),
    ("mengirim barang sebelum lunas dan mengubah pesanan terkunci",
     (("order", "release_unpaid"), ("order", "override"), ("order", "approve_price_edit"), ("order", "approve_cancel"))),
    ("mengelola gaji dan melihat data pribadi karyawan", (("hr", "manage_payroll"), ("hr", "view_pii"))),
    # PK-22 — mengesahkan, menjurnal, membalik, dan membayar gaji (menyiapkan draf `payroll.create` tidak termasuk).
    ("mengesahkan, menjurnal, membalik, dan membayar gaji",
     (("payroll", "approve"), ("payroll", "post"), ("payroll", "void"), ("payroll", "pay"))),
    ("menghapus data induk",
     (("product", "delete"), ("product", "retire"), ("customer", "delete"), ("supplier", "delete"),
      ("warehouse", "delete"), ("uom", "delete"), ("entity", "delete"))),
    ("mengelola akun dan hak akses orang lain",
     (("user", "create"), ("user", "update"), ("user", "delete"), ("permission", "update"))),
    ("mengubah pengaturan perusahaan", (("settings", "manage"),)),
    # KM-T2 — `incentive.view_margin`: kolom margin di Capaian (tabel, telusur, ekspor).
    ("melihat HPP dan margin", (("costing", "view"), ("ai", "view_margin"), ("od_pricing", "view_cost"),
                                ("incentive", "view_margin"), ("nominal", "harga_pokok"))),   # G3-C (M41 b)
    ("menyetujui nilai persediaan, melepas aset, dan mencatat akrual insentif",
     (("inventory", "approve_value"), ("fixed_asset", "dispose"), ("sales_force", "post"))),
    ("mengatur perangkat dan alat sistem", (("rfid_device", "configure"), ("system_tools", "configure"))),
    # KP-T8 — kunci layanan luar (AI, WhatsApp) = rahasia yang dikirim ke pihak luar.
    ("mengisi kunci layanan luar dan koneksi WhatsApp", (("integration", "manage"),)),
    # G2-C1 (M7 b) — melewati aturan dua orang untuk dokumen yang diajukannya sendiri.
    ("memutuskan dokumen yang diajukannya sendiri walau aturan dua orang berlaku",
     tuple(("putus_sendiri", _a) for _a in DEFAULT_PERMISSIONS["admin"].get("putus_sendiri", ()))),
]
SENSITIVE_ACTIONS: Dict[Tuple[str, str], str] = {pair: kalimat for kalimat, pairs in _SENSITIVE_GROUPS
                                                 for pair in pairs}


def sensitive_actions_of(module_id: str) -> Dict[str, Dict[str, str]]:
    out: Dict[str, Dict[str, str]] = {}
    for r in MODULE_BY_ID[module_id]["resources"]:
        for a in full_actions(r):
            if (r, a) in SENSITIVE_ACTIONS:
                out.setdefault(r, {})[a] = SENSITIVE_ACTIONS[(r, a)]
    return out


#: Label manusia untuk sumber daya izin (dipakai "Konfigurasi lanjutan" di editor peran).
RESOURCE_LABEL = {
    "accounting": "Akuntansi & Buku Besar", "gl_mapping": "Pemetaan Akun", "approval": "Matriks Persetujuan", "ar_receipt": "Kwitansi / Uang Masuk (AR)",
    "audit": "Jejak Audit", "budget": "Anggaran", "cash": "Kas & Bank", "cash_advance": "Kasbon / Uang Muka",
    "cash_settlement": "Pertanggungjawaban Kas", "color": "Pustaka Warna", "contra_bon": "Kontrabon",
    "customer": "Pelanggan", "design_request": "Permintaan Desain", "design_ownership": "Kepemilikan Desain (white/customer label)", "document": "Dokumen & Cetak",
    "document_delivery": "Pengiriman Dokumen", "entity": "PT", "esign": "Tanda Tangan Elektronik",   # KP-T9 — dulu "Badan Usaha"
    "finance_amendment": "Amandemen Keuangan", "finance_case": "Kasus Keuangan", "fixed_asset": "Aset Tetap",
    "hr": "SDM / Karyawan", "input_tax": "Faktur Pajak Masukan", "inspection": "Inspeksi & QC",
    "interco": "Transaksi Antar PT (barang)", "interco_finance": "Keuangan Antar PT", "interco_price": "Harga Internal Antar PT", "internal_request": "Permintaan Internal (PIN)",
    "inventory": "Stok & Persediaan", "label": "Label & RFID", "landed_cost": "Landed Cost", "logistics": "Pengiriman & Logistik",
    "makloon": "Mitra Makloon", "makloon_order": "Order Makloon", "order": "Pesanan Penjualan (SO)",
    "makloon_estimate": "Perkiraan Hasil Makloon",   # G5-D — perkiraan hasil jadi dari stok, di mitra, dan PO
    "payment_plan": "Rencana Pembayaran", "payment_variance": "Selisih Pembayaran", "pdf_template": "Template PDF",
    "penalty": "Denda", "period": "Periode & Tutup Buku", "permission": "Peran & Hak Akses", "price_approval": "Persetujuan Harga",
    "pricelist": "Daftar Harga", "process_recipe": "Resep Proses", "product": "Produk & Varian", "product_route": "Rute Produk", "production": "Produksi",
    "purchase_order": "Pesanan Pembelian (PO)", "purchase_requisition": "Permintaan Pembelian (PR)", "purchase_return": "Retur Pembelian",
    "reports": "Laporan", "rfq": "RFQ / Penawaran", "rnd": "Riset & Sample", "sales_return": "Retur Penjualan",
    "sample_order": "Pesanan Sample (SOS)", "scheduler": "Penjadwal Otomatis", "settings": "Pengaturan Sistem", "supplier": "Pemasok",
    "supplier_contract": "Kontrak Pemasok", "supplier_item": "Barang Pemasok", "tax_invoice": "Faktur Pajak Keluaran",
    "template": "Template Dokumen", "transfer": "Transfer Antar Gudang", "uom": "Satuan", "user": "Akun Pengguna",
    "vehicle_log": "Log Kendaraan", "vendor_bill": "Tagihan Supplier", "warehouse": "Gudang", "wms": "Operasi Gudang (WMS)",
    "goods_receipt": "Kedatangan Barang (GRN)",
    "md_quality": "MD Quality (warna & handfeel)", "qc": "QC (4-point & random check)",
    "field_visibility": "Visibilitas Atribut Stok",
    "grade_master": "Master Grade Mutu",
    "od_fulfillment": "Pemenuhan Pesanan Khusus (supplier/makloon)",
    "od_pricing": "Harga Pesanan Khusus (kunci, harga PIC, biaya kontrak)",
    "repair_order": "Perbaikan / Celup Ulang Roll",
    "data_export": "Pusat Export Data",
    # PR-T2
    "sales_force": "Tim Sales: Target, Insentif & Penugasan", "credit_override": "Izin Kredit",   # CR-T3
    "costing": "HPP & Margin Produk", "manager_home": "Beranda Manajer",
    "system_tools": "Kebersihan Data & Alat Sistem", "rfid_device": "Perangkat RFID & Handheld",
    "ai": "Asisten Tanya KN", "ai_template": "Templat Laporan Tanya KN",
    # PR-T5 — label yang belum ada di kamus server (teks dari kamus layar lama `auditLabels.js`).
    "marketing": "Pemasaran",
}

ACTION_LABEL = {
    "view": "Lihat", "create": "Buat", "update": "Ubah", "delete": "Hapus", "approve": "Setujui", "reject": "Tolak",
    "lock": "Kunci harga final", "set_price": "Isi harga (PIC Special Order)",
    "view_cost": "Lihat biaya kontrak, margin & supplier",
    "create_bahan": "Buat PO bahan (greige/PFD/PFP)", "forward": "Teruskan kain ke mitra berikut", "confirm": "Konfirmasi", "cancel": "Batalkan", "print": "Cetak", "export": "Ekspor", "import": "Impor",
    "adjust": "Penyesuaian", "admin": "Administrasi", "approve_count": "Setujui hitung", "approve_value": "Setujui nilai & jurnal pendaftaran awal", "approve_payment": "Setujui bayar", "cutting_config": "Atur kemampuan cutting lokasi", "cutting_receive": "Terima hasil potong (Admin Cutting)",
    "assess": "Nilai", "assign": "Tugaskan", "award": "Tetapkan pemenang", "backdate": "Tanggal mundur", "claim": "Klaim",
    "claim_approve": "Setujui klaim", "complete": "Selesaikan", "configure": "Konfigurasi", "convert": "Konversi",
    "cycle_count": "Stock opname", "decide": "Putuskan", "deliver": "Serahkan / kirim", "disburse": "Cairkan",
    "dispatch": "Dispatch", "dispose": "Lepas aset", "exact_cut": "Potong roll (pas)", "generate": "Generate", "hold": "Hold / tahan", "inspect": "Inspeksi", "invoice": "Buat faktur",
    "issue": "Terbitkan", "manage": "Kelola", "manage_attendance": "Kelola absensi", "manage_bom": "Kelola BOM",
    "manage_org": "Kelola struktur", "manage_payroll": "Kelola payroll", "manage_settings": "Kelola pengaturan", "pay": "Bayar",
    "pegging": "Pegging", "policy": "Atur kebijakan retur", "override": "Override / edit SO", "approve_price_edit": "Setujui ubah harga/diskon",
    "approve_cancel": "Setujui pembatalan & tutup sisa pesanan",
    "propose": "Usulkan", "random_check": "Random check", "receive": "Terima", "release": "Rilis", "reopen": "Buka kembali", "release_hold": "Lepas HOLD desain (PIC Designer)", "paper_check": "Centang print paper per ronde (Designer)", "choose_route": "Pilih jalur pemenuhan (supplier/makloon)", "override_default": "Menyimpang dari sumber default master", "realize": "Realisasi (membuat PR, PO, dan order makloon)", "pic_decide": "Keputusan PIC atas uji ulang gagal", "override_fail": "Override hasil uji gagal (tetap tercatat gagal)", "assess_labdip": "Catat hasil labdip", "assess_handfeel": "Catat hasil handfeel", "assess_proofing": "Catat hasil proofing", "decide_labdip": "Setujui hasil labdip", "decide_handfeel": "Setujui hasil handfeel", "decide_proofing": "Setujui hasil proofing",
    "replace": "Ganti", "report": "Laporan", "resolve": "Selesaikan kasus", "return": "Retur", "run": "Jalankan", "scan": "Scan",
    "send": "Kirim", "settle": "Lunasi", "ship": "Kirim barang", "sign": "Tandatangani", "submit": "Ajukan", "tax": "Pajak",
    "record_cutloss": "Catat qty cacat cutloss (QC)", "split_cutloss": "Proses pemecahan roll cutloss",
    "post_logistics": "Pilih akun & jurnal ongkir retur", "decide_compensation": "Putus nilai cutloss/diskon retur",
    "decide_rolls": "Terima / tolak per roll retur",
    "review_credit_note": "Tinjau nota kredit batal item (koreksi/terbitkan/batalkan)",
    "release_unpaid": "Kirim tanpa lunas (pengecualian termin CBD/DP)",
    "record_loss": "Catat susut/hilang di mitra", "approve_loss": "Setujui susut di atas toleransi",
    "activate": "Aktif / nonaktifkan", "grade": "Lihat grade", "lot": "Lihat LOT", "origin": "Lihat asal lokal/impor",
    "unlock": "Buka kunci", "untagged_override": "Pengecualian roll tanpa tag", "verify": "Verifikasi", "view_pii": "Lihat data pribadi", "void": "Void", "waive": "Bebaskan",
    # Label khusus satu pasangan `<sumber daya>.<aksi>` (didahulukan editor peran atas label aksi umum).
    "cash.configure": "Kelola rekening kas & bank",   # PK-17
    "field_visibility.supplier": "Lihat pemasok barang",   # KODE R-11 — segmen pemasok kode produk & isian pemasok
    # PR-T2 — aksi baru pengganti gerbang nama peran
    "revoke": "Cabut akses perangkat", "view_margin": "Lihat margin & laba kotor",
    "view_stock_value": "Lihat nilai persediaan", "extend_rounds": "Buka ronde di atas batas",
    "retire": "Nonaktifkan / hapus permanen master",
    "treat_cutloss": "Pilih potongan cacat: masuk BS atau dibuang",
    "sales_force.post": "Catat akrual ke buku besar", "sales_force.assign": "Pindahkan pelanggan ke sales lain",
    "rnd.manage_org": "Kelola divisi R&D", "rnd.report": "Laporan penilaian desainer & papan SLA",
    "goods_receipt.configure": "Ganti mode penerimaan", "warehouse.configure": "Ubah struktur & profil gudang",
    "accounting.reopen": "Buka kembali periode & tembus blokir akun sementara",
    "inspection.release": "Lepas / tolak tahanan barang", "od_pricing.unlock": "Buka kunci harga final",
    "system_tools.configure": "Jalankan & kembalikan pembersihan, lepas kunci proses",
    "rfid_device.configure": "Daftarkan & atur perangkat", "ai.manage": "Lihat pemakaian & atur aturan asisten",
    "ai.configure": "Pengaturan teknis asisten & buka riwayat pengguna lain",
    # G2-F (O10-2) — MD/Admin Gudang mencatat progres mitra & janji kirim baru (memperbarui perkiraan tiba).
    "makloon_order.update": "Catat progres & janji kirim mitra",
}
# PK-45 — pesanan tanpa PPN (modul Pesanan Penjualan). CR-T1 — label `manage_credit` dicabut bersama izinnya.
ACTION_LABEL.update({"tax_override": "Buat pesanan tanpa PPN"})
ACTION_LABEL.update({"customer.verify": "Putuskan verifikasi toko (foto depan toko + lokasi)"})   # PLB-T9
# RQC (spec §9) — proses uang retur alur pemeriksaan dua tahap (Finance sebelum QC Rancamalang).
ACTION_LABEL.update({"sales_return.post": "Proses uang retur ke pelanggan (nota kredit, refund, saldo) dan periksa "
                                          "klaim pemasok"})
# CR-T1 — profil kredit pelanggan (modul Uang Masuk, Piutang & Faktur Pajak).
RESOURCE_LABEL["credit_profile"] = "Profil Kredit Pelanggan"
RESOURCE_LABEL["bs"] = "Barang BS"   # BSK
RESOURCE_LABEL["ekatalog"] = "E-katalog"   # G8-A
ACTION_LABEL.update({"ekatalog.view": "Lihat e-katalog, jejak dibuka, dan PDF-nya",
                     "ekatalog.create": "Buat e-katalog dan tautannya untuk pelanggan",
                     "ekatalog.update": "Perbarui isi dan cabut tautan e-katalog"})
ACTION_LABEL.update({"costing.set": "Isi harga pokok roll yang belum berharga"})   # GUDANG-1 (U08)
SENSITIVE_ACTIONS[("costing", "set")] = "menetapkan nilai persediaan dari harga pokok roll"
RESOURCE_LABEL["etalase"] = "Sorotan Etalase"   # gelombang besar G5-B
ACTION_LABEL.update({"etalase.view": "Lihat susunan sorotan etalase",
                     "etalase.update": "Susun, urutkan, dan matikan bagian sorotan etalase"})
# BSK-T4 (spec §12) — aksi berisiko `bs.approve`.
SENSITIVE_ACTIONS[("bs", "approve")] = ("menyetujui penghapusan BS, menerima BS dari PO, dan menurunkan nilai barang — "
                                        "membebankan nilai persediaan")
ACTION_LABEL.update({"credit_profile.view": "Lihat plafon, status kredit & riwayatnya",
                     "credit_profile.update": "Ajukan perubahan kredit",
                     "credit_profile.approve": "Putuskan pengajuan kredit & ubah plafon bawaan PT"})
# AG-T2 — Asisten Keuangan (modul Asisten Tanya KN).
RESOURCE_LABEL["ai_finance"] = "Asisten Keuangan"
ACTION_LABEL.update({"ai_finance.view": "Bertanya soal keuangan lewat Tanya KN",
                     # AG-T3 — kartu tindakan golongan B (uang masuk) lewat asisten
                     "ai_finance.create": "Siapkan dan setujui tindakan",
                     # AG-T5 — kartu tindakan golongan C (uang keluar) dan orang kedua
                     "ai_finance.pay": "Tindakan uang keluar",
                     "ai_finance.post": "Tindakan jurnal",
                     "ai_finance.approve": "Menyetujui sebagai orang kedua"})
# PK-24 (IA-05) — kas kecil: bayar hutang reimburse & terima pengembalian sisa uang muka (modul Kas Kecil).
ACTION_LABEL.update({"cash_settlement.pay": "Bayar reimburse & terima pengembalian sisa uang muka"})
# PK-22 — lima izin penggajian (modul SDM & Penggajian).
RESOURCE_LABEL["payroll"] = "Proses Penggajian"
ACTION_LABEL.update({"payroll.create": "Siapkan: buat, hitung ulang, ajukan, batalkan draf",
                     "payroll.approve": "Sahkan, kembalikan, atau batalkan penggajian yang diajukan",
                     "payroll.post": "Posting jurnal gaji",
                     "payroll.void": "Anulir gaji yang sudah diposting (jurnal dibalik)",
                     "payroll.pay": "Bayar gaji dan setor BPJS/PPh 21"})
# PM-T4 — titipan tunai sales (modul Kas, Bank & Kasus Keuangan).
RESOURCE_LABEL["cash_holding"] = "Titipan Tunai Sales"
ACTION_LABEL.update({"cash_holding.view": "Lihat titipan tunai (milik sendiri; semua bila boleh menerima setoran)",
                     "cash_holding.create": "Ajukan setoran titipan sendiri",
                     "cash_holding.approve": "Terima atau tolak setoran titipan"})
# LB-T1 — Lapor Bayar CBD & DP (modul Uang Masuk, Piutang & Faktur Pajak): melapor, memutus.
# G4-E (N5-1), G8-B — tugas di Kotak Kerja.
RESOURCE_LABEL["task"] = "Tugas & Kotak Kerja"
ACTION_LABEL.update({"task.view": "Buka Kotak Kerja: lihat dan selesaikan tugas saya, tulis di obrolan tugas dan kanal",
                     "task.create": "Buat tugas untuk diri sendiri",
                     "task.assign": "Tugaskan pekerjaan kepada orang lain di PT yang sama",
                     "task.view_team": "Lihat tugas orang lain dalam cakupan data peran (tim / semua)",
                     "task.template_manage": "Kelola tugas berulang (jadwal dan penerima) dan kanal tim"})
RESOURCE_LABEL["payment_report"] = "Lapor Bayar Pelanggan"
ACTION_LABEL.update({"payment_report.create": "Laporkan pelanggan sudah bayar (CBD & DP) dan unggah bukti",
                     "payment_report.decide": "Terima atau tolak laporan bayar lalu catat uang masuk"})
# G1-B (TAX-S) — Setor pajak (modul Uang Masuk, Piutang & Faktur Pajak): lihat, buat draf, posting, batal.
RESOURCE_LABEL["vendor_biaya"] = "Pemasok Non-produk"   # G4-C (VB-1)
RESOURCE_LABEL["expense_bill"] = "Tagihan Biaya"   # G4-C (VB-2)
ACTION_LABEL.update({"expense_bill.view": "Lihat tagihan biaya dan lampirannya",
                     "expense_bill.create": "Buat draf tagihan biaya",
                     "expense_bill.update": "Ubah draf tagihan biaya, lampiran, ajukan, dan batalkan",
                     "expense_bill.approve": "Setujui tagihan biaya yang menunggu persetujuan",
                     "expense_bill.reject": "Tolak tagihan biaya (kembali ke draf beralasan)",
                     "expense_bill.pay": "Bayar tagihan biaya dan kontrabon Hutang Biaya"})
SENSITIVE_ACTIONS[("expense_bill", "pay")] = SENSITIVE_ACTIONS[("vendor_bill", "pay")]   # "membayar pemasok …"
# G5-B (E7 + VB-4) — Uang Muka Pemasok (UMP-) jenis hutang usaha: pemasok produk & mitra makloon. UMP ke pemasok
# non-produk memakai izin `expense_bill.*` (M25 a: izin per jenis hutang).
RESOURCE_LABEL["supplier_prepayment"] = "Uang Muka Pemasok"
ACTION_LABEL.update({"supplier_prepayment.view": "Lihat uang muka pemasok dan lampirannya",
                     "supplier_prepayment.create": "Buat, ubah, ajukan, dan batalkan uang muka pemasok",
                     "supplier_prepayment.approve": "Setujui uang muka pemasok",
                     "supplier_prepayment.reject": "Tolak uang muka pemasok",
                     "supplier_prepayment.pay": "Bayar uang muka pemasok dan catat pengembaliannya"})
SENSITIVE_ACTIONS[("supplier_prepayment", "pay")] = SENSITIVE_ACTIONS[("vendor_bill", "pay")]
ACTION_LABEL.update({"vendor_biaya.view": "Lihat pemasok non-produk (pemasok biaya)",
                     "vendor_biaya.create": "Tambah pemasok non-produk",
                     "vendor_biaya.update": "Ubah pemasok non-produk dan jenis pemasok",
                     "vendor_biaya.delete": "Nonaktifkan pemasok non-produk"})
SENSITIVE_ACTIONS[("vendor_biaya", "delete")] = SENSITIVE_ACTIONS[("supplier", "delete")]   # "menghapus data induk"
RESOURCE_LABEL["tax_remittance"] = "Setor Pajak"
ACTION_LABEL.update({"tax_remittance.view": "Lihat setor pajak dan kewajiban per masa",
                     "tax_remittance.create": "Buat dan ubah draf setor pajak, nomor bukti setor, lampiran",
                     "tax_remittance.post": "Posting setor pajak (kas keluar dan jurnal hutang pajak)",
                     "tax_remittance.void": "Batalkan setor pajak (jurnal dibalik)"})
SENSITIVE_ACTIONS[("tax_remittance", "post")] = "menyetor pajak dari kas/bank dan membatalkan setorannya"
SENSITIVE_ACTIONS[("tax_remittance", "void")] = "menyetor pajak dari kas/bank dan membatalkan setorannya"
# G3-E1 (RB-1) — catat dari mutasi bank (modul Kas, Bank & Kasus Keuangan).
RESOURCE_LABEL["bank_line"] = "Catat dari Mutasi Bank"
ACTION_LABEL.update({"bank_line.post": "Catat biaya, bunga, pendapatan lain, dan prive langsung dari mutasi bank",
                     "bank_line.approve": "Setujui atau tolak pengajuan catat dari mutasi di atas batas"})
SENSITIVE_ACTIONS[("bank_line", "post")] = "membebankan uang yang sudah keluar dari bank ke akun beban atau prive"
SENSITIVE_ACTIONS[("bank_line", "approve")] = "membebankan uang yang sudah keluar dari bank ke akun beban atau prive"
# G5-C (KK-1) — pengeluaran kas kecil berkategori (modul Kas Kecil).
RESOURCE_LABEL["petty_expense"] = "Pengeluaran Kas Kecil"
ACTION_LABEL.update({"petty_expense.view": "Lihat pengeluaran kas kecil",
                     "petty_expense.create": "Catat pengeluaran kas kecil (kas keluar dan jurnal beban kategori)",
                     "petty_expense.approve": "Setujui atau tolak pengeluaran kas kecil di atas batas",
                     "petty_expense.void": "Batalkan draf orang lain dan anulir pengeluaran kas kecil (jurnal dibalik)"})
SENSITIVE_ACTIONS[("petty_expense", "create")] = "mengeluarkan uang kas kecil dan membebankannya ke akun beban"
SENSITIVE_ACTIONS[("petty_expense", "void")] = "mengeluarkan uang kas kecil dan membebankannya ke akun beban"
SENSITIVE_ACTIONS[("petty_expense", "approve")] = "mengeluarkan uang kas kecil dan membebankannya ke akun beban"
# G5-C (KK-1, O7-5) — klaim reimbursement karyawan tanpa uang muka (modul Kas Kecil).
RESOURCE_LABEL["reimbursement"] = "Reimbursement Karyawan"
ACTION_LABEL.update({"reimbursement.view": "Lihat klaim reimbursement (tanpa izin memutus: hanya klaim sendiri)",
                     "reimbursement.create": "Buat dan ajukan klaim reimbursement",
                     "reimbursement.approve": "Setujui atau tolak klaim reimbursement (jurnal beban dan hutang)",
                     "reimbursement.pay": "Bayar hutang reimbursement karyawan dari kas/bank",
                     "reimbursement.void": "Batalkan klaim orang lain dan anulir klaim yang belum dibayar"})
SENSITIVE_ACTIONS[("reimbursement", "approve")] = "mengakui beban dan hutang reimbursement karyawan"
SENSITIVE_ACTIONS[("reimbursement", "pay")] = "membayar reimbursement karyawan dari kas atau bank"
SENSITIVE_ACTIONS[("reimbursement", "void")] = "mengakui beban dan hutang reimbursement karyawan"
# G5-C (BK-1) — Bukti Kas Keluar/Masuk (modul Kas, Bank & Kasus Keuangan; tanpa menu sendiri).
RESOURCE_LABEL["cash_voucher"] = "Bukti Kas (BKK/BKM)"
ACTION_LABEL.update({"cash_voucher.view": "Lihat dan cetak bukti kas keluar/masuk",
                     "cash_voucher.create": "Buat bukti kas per transaksi atau gabungan, juga dari mutasi bank",
                     "cash_voucher.void": "Batalkan bukti kas (transaksinya bebas untuk bukti baru)"})
# G2-E (MK-3, O11-3) — SPK makloon menyimpang dari rantai artikel saat `makloon.rantai_artikel` = "block" (modul Pemasok &
# Makloon, sumber daya `makloon_order`).
ACTION_LABEL.update({"makloon_order.deviate_route": "Menyimpang dari rute artikel (alasan wajib)"})
# CR-T3 — izin kredit (modul Pengawasan Tim Sales & Kredit): melihat, mengajukan, memutus.
ACTION_LABEL.update({"credit_override.view": "Lihat izin kredit & pesanan yang ditolak gerbang kredit",
                     "credit_override.create": "Ajukan izin kredit",
                     "credit_override.approve": "Putuskan izin kredit"})
# KM-T1 — Meja Insentif (modul Kinerja & Insentif).
RESOURCE_LABEL["incentive"] = "Kinerja & Insentif"
ACTION_LABEL.update({"incentive.view": "Lihat", "incentive.configure": "Konfigurasi"})
# KM-T2 — kolom margin di Capaian (tabel, telusur, ekspor).
ACTION_LABEL.update({"incentive.view_margin": "Lihat margin"})
# KM-T3 — Lembar Insentif (dokumen keputusan: penyiap dan pemutus).
ACTION_LABEL.update({"incentive.prepare": "Siapkan lembar insentif", "incentive.approve": "Sahkan lembar insentif"})
# PR-T4 — KPI & komisi sales lain (modul Pesanan Penjualan; dulu daftar nama peran di `_kpi_scope`).
ACTION_LABEL.update({"order.view_sales_kpi": "Lihat KPI & komisi sales lain"})
# G2-B (KB-0) — penanda penerima komisi (modul sakelar).
RESOURCE_LABEL["commission_earner"] = "Penerima komisi penjualan"
ACTION_LABEL.update({"commission_earner.receive": "Menerima komisi penjualan",
                     "order.set_sales_team": "Atur tim sales pesanan"})
# KP-T8 — kunci layanan luar & koneksi WhatsApp (modul Pusat Pengaturan).
RESOURCE_LABEL["integration"] = "Integrasi & Kunci Layanan Luar"
ACTION_LABEL["integration.manage"] = "Kelola"
# PK-30 (IC-10) — harga/PPN antar-PT di luar kontrak (modul Transaksi Antar Badan Usaha; tanpa id menu baru).
ACTION_LABEL.update({"interco.override_terms": "Ubah harga/PPN di luar kontrak"})
# PR-T5 — aksi yang belum berlabel (`set` dari kamus layar lama `auditLabels.js`).
ACTION_LABEL.update({"count": "Hitung", "review": "Tinjau", "close": "Tutup", "set": "Atur"})
#: PR-T2 — label aksi templat laporan Tanya KN = judul templat.
ACTION_LABEL.update({f"ai_template.{t['id']}": t["title"] for t in AI_TEMPLATES})
# PR-T6 (tabel 8, lampiran B §7) — label sehari-hari pengganti singkatan/jargon; dipakai editor peran, ringkasan peran,
# pesan penolakan (`dependencies.denied_message`) dan jejak audit lewat `GET /api/access/labels`.
RESOURCE_LABEL.update({
    "marketing": "Marketing & Sosial Media", "goods_receipt": "Kedatangan Barang",
    "internal_request": "Permintaan Internal Antar PT", "sample_order": "Pesanan Sample",
    "rfq": "Permintaan Penawaran Harga", "landed_cost": "Biaya Masuk Barang", "wms": "Operasi Gudang",
})
ACTION_LABEL.update({
    "close": "Tutup penerimaan", "count": "Hitung fisik", "review": "Periksa hasil hitung",
    "set": "Tetapkan harga internal", "pegging": "Kaitkan stok ke pesanan", "dispatch": "Berangkatkan kiriman",
    "generate": "Buat label", "void": "Batalkan (void)", "override": "Ubah pesanan yang sudah terkunci",
    "hold": "Tahan", "random_check": "Cek acak", "scan": "Pindai", "manage_bom": "Kelola resep produksi",
    "manage_payroll": "Kelola gaji", "release": "Lepas / rilis",
})
for _mid, _lbl in (("warehouse_ops", "Operasi Gudang"), ("rnd", "Pengembangan Produk & Sample"),
                   ("petty_cash", "Kas Kecil (pengajuan dana & pertanggungjawaban)")):
    MODULE_BY_ID[_mid]["label"] = _lbl
del _mid, _lbl

# G2-C1 (M7 b) — label izin memutuskan dokumen sendiri = nama aksi kontrol dua orang (satu kamus dengan tab Kontrol dua
# orang). Dari `kontrol_aksi.py` (data murni), bukan katalog kontrol: katalog itu memuat registry Pusat Pengaturan.
from kontrol_aksi import KONTROL_AKSI as _KONTROL_AKSI  # noqa: E402
RESOURCE_LABEL["putus_sendiri"] = "Memutuskan Dokumen Sendiri"
# G3-C — visibilitas nominal: label aksi = label kelompok (satu kamus dengan `nominal_registry.KELOMPOK`).
from nominal_registry import AKTIF as _NOMINAL_AKTIF, KELOMPOK as _NOMINAL_KELOMPOK  # noqa: E402 — data murni
RESOURCE_LABEL["nominal"] = "Visibilitas Nominal"
ACTION_LABEL.update({f"nominal.{_k}": _NOMINAL_KELOMPOK[_k]["label"] for _k in _NOMINAL_AKTIF})
# G2-C1 Fase 0 (audit 06 F4, W2) — dua izin pengganti gerbang nama peran.
ACTION_LABEL.update({"inventory.override_grade": "Koreksi grade roll tanpa inspeksi",
                     "logistics.view_pickup_code": "Lihat kode ambil sendiri"})
ACTION_LABEL.update({f"putus_sendiri.{_a['aksi']}": _a["label"] for _a in _KONTROL_AKSI})
# ADAPTASI (spec 2026-12-20 mode adaptasi inventory §7) — izin mode adaptasi persediaan (`permissions_config.ADP_IZIN`).
ACTION_LABEL.update({"inventory.manual_in": "Catat Barang Masuk Manual (mode adaptasi)",
                     "inventory.manual_out": "Catat Barang Keluar Manual (mode adaptasi)",
                     "inventory.correct_roll": "Ubah data roll (qty, lot, grade, rak)"})


def clean_permissions(perms: Any) -> Dict[str, List[str]]:
    """Validasi matriks aksi rinci: sumber daya & aksi harus dikenal; aksi apa pun menyiratkan 'view'."""
    if not isinstance(perms, dict):
        raise ValueError("Format izin rinci tidak dikenal.")
    out: Dict[str, List[str]] = {}
    for res, acts in perms.items():
        full = full_actions(res)
        if not full:
            raise ValueError(f"Sumber daya izin “{res}” tidak dikenal.")
        chosen = [a for a in full if a in set(acts or [])]
        bad = [a for a in (acts or []) if a not in full]
        if bad:
            raise ValueError(f"Aksi {bad} tidak berlaku untuk “{RESOURCE_LABEL.get(res, res)}”.")
        if chosen and "view" in full and "view" not in chosen:
            chosen.insert(0, "view")
        if chosen:
            out[res] = chosen
    return out


# ─── RELEVANSI NOTIFIKASI ──────────────────────────────────────────────────────
# `link` notifikasi = layar tujuan. Nilai lama yang bukan id menu dipetakan di sini.
LINK_ALIASES = {
    "approvals": "approval-inbox", "finance": "finance-tower", "pending-so": "orders",
    "design-gallery": "cs-design-gallery", "so": "orders", "po": "purchasing",
}


#: Fase 4 · R5 (26 Okt) — id menu/tab yang SUMBER IZIN layarnya bukan sumber daya modul pembukanya. Tab "Lot &
#: Silsilah" ikut modul Stok & Persediaan (menu peran kustom tetap dari modul itu), tetapi seluruh `/api/lots*` dijaga
#: middleware `field_visibility` (izin `lot`): sales punya `inventory.view` namun tanpa visibilitas LOT, jadi tab
#: tampil lalu berbunyi "Registri LOT tidak tersedia untuk peran Anda". Dengan sumber `field_visibility`,
#: `roles.accessBlocks` menyembunyikannya otomatis bagi peran tanpa izin itu. Catatan: pemeriksa frontend hanya
#: menguji "ada aksi apa pun" pada sumber daya — peran kustom ber-`field_visibility` tanpa `lot` (mis. hanya `grade`)
#: masih melihat tab (lalu 403 jujur dari server); presisi per-aksi butuh perubahan `config/roles.js` (berkas bersama).
VIEW_RESOURCE_OVERRIDES: Dict[str, List[str]] = {
    "inventory-lots": ["field_visibility"],
    # FIX-1 (audit B1b UI-47) — layar Pengiriman (`/api/logistics/*`) dijaga izin `logistics` SAJA; modulnya juga memuat
    # `vehicle_log`, sehingga manajer berizin log kendaraan tanpa `logistics` melihat menunya lalu "Permission ditolak:
    # logistics.view" mentah. Kini menu disembunyikan bila izin `logistics` tidak ada (Log Kendaraan tetap ikut modul).
    "logistics": ["logistics"],
    # KF-T1 — tab Pusat Pengaturan hanya tampil bagi yang bisa MEMBACA isinya: pemegang `settings.view`, atau
    # pemegang izin pengubah kunci di kelompok tab itu (`permission[0]` kunci registry; dijaga tes
    # `tests_mem/test_KFT1_izin_pengaturan.py::U14` terhadap `configGroupViews.js`).
    "settings-config": ["settings"],
    "settings-cfg-finance": ["settings"],
    "settings-cfg-documents": ["settings"],
    "settings-cfg-notify": ["settings"],
    "settings-cfg-system": ["settings"],
    "settings-cfg-approval": ["settings", "rnd"],
    "settings-cfg-rnd": ["settings", "rnd"],
    "settings-cfg-sales": ["settings", "sales_return"],
    "settings-cfg-hr": ["settings", "hr"],
    "settings-cfg-purchasing": ["settings", "makloon"],
    "settings-cfg-warehouse": ["settings", "uom", "inventory", "goods_receipt"],
    # PR-T2 — menu hanya untuk pemegang izinnya (bukan semua pemegang modul Laporan / Penjualan).
    "costing": ["costing"],
    "stock-cost": ["costing"],   # GUDANG-1 — GET /api/finance/harga-pokok = `costing.view`, bukan semua pemegang akuntansi
}
# G7-L6 — tab Tim R&D dibuka izin `rnd` (GET /api/rnd/divisions = `rnd.view`; menempatkan orang = `rnd.manage_org`).
VIEW_RESOURCE_OVERRIDES["settings-rnd-team"] = ["rnd"]
# KF-T6 — tab Kontrol dua orang dibuka izin `settings` (GET /api/kontrol/aturan = `settings.view`).
VIEW_RESOURCE_OVERRIDES["settings-dual-control"] = ["settings"]
# KP-T5 — tab Penomoran Dokumen dibuka izin `settings` (GET /api/doc-numbering = `settings.view`).
VIEW_RESOURCE_OVERRIDES["settings-doc-numbering"] = ["settings"]
# KM-T5 — `incentive-rates` & `incentive-schemes` (MN-T1: sumber izin `sales_force`) dicabut dari menu; tidak ada lagi
# penimpaan sumber izinnya (alias ke Target & Aturan, sumber izin `incentive`).
# KA-9 — tab Skema & Tarif dibuka izin `sales_force` saja (GET /api/incentive-rates/* = `sales_force.view`), bukan semua
# sumber daya modulnya (`credit_override` saja tidak cukup — layarnya hanya akan berisi kalimat izin).
VIEW_RESOURCE_OVERRIDES["incentive-scheme"] = ["sales_force"]
# KF-T2 — kunci `interco_payment.*` (kelompok "antar-entitas") diubah pemegang `entity.update`; aturan KF-T1 (U14): tab
# kelompok itu juga terbuka bagi pemegang izin pengubah kuncinya.
VIEW_RESOURCE_OVERRIDES["settings-cfg-finance"] = ["settings", "entity"]
# PM-T2 — kunci `payment.wajib_cara_bayar_di_pesanan` dan `payment.kode_bayar_awalan` (kelompok "Pembayaran pelanggan")
# diubah pemegang `cash.configure` (kelola rekening & cara bayar); aturan KF-T1 (U14) yang sama.
VIEW_RESOURCE_OVERRIDES["settings-cfg-finance"].append("cash")
# KP-T7 — kunci pengingat/penjadwal (izin `scheduler.configure`) masuk kelompok "notifikasi", "keuangan-dasar",
# "persetujuan", dan "rnd"; aturan KF-T1 (U14): tab kelompok itu juga terbuka bagi pemegang izin pengubah kuncinya.
# G7-L6 — kunci pengingat pindah dari kelompok "persetujuan" ke "pengingat-dokumen" (layar `settings-cfg-documents`).
for _v in ("settings-cfg-notify", "settings-cfg-documents", "settings-cfg-finance", "settings-cfg-rnd"):
    VIEW_RESOURCE_OVERRIDES[_v] = [*VIEW_RESOURCE_OVERRIDES[_v], "scheduler"]
del _v
# PK-36 — kunci `gl.jurnal_manual_akun_kontrol` (kelompok "keuangan-dasar") diubah pemegang `accounting.manage`; aturan
# KF-T1 (U14): tab kelompok itu juga terbuka bagi pemegang izin pengubah kuncinya.
# PK-37 — kunci `periode.kunci_dokumen` (kelompok "Pajak, pembukuan & antar-PT") diubah pemegang `accounting.manage`;
# aturan KF-T1 (U14): tab kelompok itu juga terbuka bagi pemegang izin pengubah kuncinya.
VIEW_RESOURCE_OVERRIDES["settings-cfg-finance"] = [*VIEW_RESOURCE_OVERRIDES["settings-cfg-finance"], "accounting"]
# KP-T8 — kunci `integrations.anthropic.*` (kelompok "sistem") diubah pemegang `integration.manage`; aturan KF-T1 (U14):
# tab kelompok itu juga terbuka bagi pemegang izin pengubah kuncinya.
VIEW_RESOURCE_OVERRIDES["settings-cfg-system"] = [*VIEW_RESOURCE_OVERRIDES["settings-cfg-system"], "integration"]
# AG-T2 — kunci `ai.samarkan_nama` (kelompok "sistem") diubah pemegang `ai.configure`; aturan KF-T1 (U14): tab kelompok
# itu juga terbuka bagi pemegang izin pengubah kuncinya (menu Pengaturan tetap dari modulnya sendiri).
VIEW_RESOURCE_OVERRIDES["settings-cfg-system"] = [*VIEW_RESOURCE_OVERRIDES["settings-cfg-system"], "ai"]
# CR-T1 — kunci `ar.default_credit_limit` (kelompok "Pembayaran pelanggan") diubah pemegang `credit_profile.approve`;
# aturan KF-T1 (U14): tab kelompok itu juga terbuka bagi pemegang izin pengubah kuncinya.
VIEW_RESOURCE_OVERRIDES["settings-cfg-finance"] = [*VIEW_RESOURCE_OVERRIDES["settings-cfg-finance"], "credit_profile"]
# PK-39 — kunci `budget.mode` (kelompok "Pajak, pembukuan & antar-PT") diubah pemegang `budget.configure`; aturan KF-T1
# (U14): tab kelompok itu juga terbuka bagi pemegang izin pengubah kuncinya.
VIEW_RESOURCE_OVERRIDES["settings-cfg-finance"] = [*VIEW_RESOURCE_OVERRIDES["settings-cfg-finance"], "budget"]
# KM-T1 — empat kunci `insentif.*` (kelompok "Penjualan & harga", sub-judul "Komisi sales") diubah pemegang
# `incentive.configure`; aturan KF-T1 (U14): tab kelompok itu juga terbuka bagi pemegang izin pengubah kuncinya.
VIEW_RESOURCE_OVERRIDES["settings-cfg-sales"] = [*VIEW_RESOURCE_OVERRIDES["settings-cfg-sales"], "incentive"]
# PK-26 — kunci `inventory.landed_cost_porsi_terjual` (kelompok "Pembelian, makloon & tagihan pemasok") diubah pemegang
# `accounting.manage`; aturan KF-T1 (U14): tab kelompok itu juga terbuka bagi pemegang izin pengubah kuncinya.
VIEW_RESOURCE_OVERRIDES["settings-cfg-purchasing"] = [*VIEW_RESOURCE_OVERRIDES["settings-cfg-purchasing"], "accounting"]
# BSK (Barang BS, spec §11) — kunci `inventory.bs_*` (kelompok "Stok, alokasi & potong") diubah pemegang
# `accounting.manage`; aturan KF-T1 (U14): tab kelompok itu juga terbuka bagi pemegang izin pengubah kuncinya.
VIEW_RESOURCE_OVERRIDES["settings-cfg-warehouse"] = [*VIEW_RESOURCE_OVERRIDES["settings-cfg-warehouse"], "accounting"]
# CR-T1 — menu Pelanggan (`customers-crm`) kini juga di `nav` modul piutang (tab Kredit di kartu pelanggan), tetapi
# daftarnya tetap menuntut `customer.view` (`GET /api/customers`): sumber izin menu tetap `customer`, supaya pemegang
# izin piutang tanpa izin pelanggan tidak mendapat menu yang langsung menolak.
VIEW_RESOURCE_OVERRIDES["customers-crm"] = ["customer"]
# PK-28 — tab Hutang › GR/IR dibuka izin `vendor_bill` (GET /api/finance/gr-ir = `vendor_bill.view`), bukan seluruh modul
# Hutang Supplier & Kontrabon (pemegang izin kontrabon/landed cost saja tidak mendapat tab yang langsung menolak).
VIEW_RESOURCE_OVERRIDES["gr-ir"] = ["vendor_bill"]
# G2-F — tab Stok & ATP › Stok di Mitra dibuka izin `makloon_order` (GET /api/makloon-wip = `makloon_order.view`), bukan
# seluruh modul Pemasok & Makloon (pemegang izin pemasok/kontrak saja tidak mendapat tab yang langsung menolak).
VIEW_RESOURCE_OVERRIDES["makloon-wip"] = ["makloon_order"]
# BSK-T9 — tab Stok & ATP › Barang BS dibuka izin `bs` (GET /api/bs/stok = `bs.view`).
VIEW_RESOURCE_OVERRIDES["stock-bs"] = ["bs"]
VIEW_RESOURCE_OVERRIDES["ekatalog"] = ["ekatalog"]   # G8-A
VIEW_RESOURCE_OVERRIDES["etalase"] = ["etalase"]     # gelombang besar G5-B
# G5-D — tab Pengadaan › Perkiraan Hasil Jadi dibuka izin `makloon_estimate` (GET /api/makloon-perkiraan); tab Master
# Pembelian › Aturan Hasil Makloon dibuka izin lihat aturan (`makloon.view` ATAU `makloon_order.view`).
VIEW_RESOURCE_OVERRIDES["makloon-estimate"] = ["makloon_estimate"]
VIEW_RESOURCE_OVERRIDES["makloon-yield-rules"] = ["makloon", "makloon_order"]
# S5 (pelatihan 18 Nov) — tab Hutang › Hutang per Pemasok dibuka izin `vendor_bill` (GET /api/vendor-bills/payables/
# by-supplier = `vendor_bill.view`), alasan sama dengan GR/IR.
VIEW_RESOURCE_OVERRIDES["ap-by-supplier"] = ["vendor_bill"]
# PM-T4 — tab Kas & Bank › Titipan Sales dibuka izin `cash_holding` (GET /api/cash-holdings = `cash_holding.view`). Sales
# memegang `cash_holding.view/create` (titipan & setorannya sendiri): tab yang HANYA milik modul "Kas, Bank & Kasus
# Keuangan" (Rekening & Saldo, Transaksi Kas, Rekonsiliasi, Kasus, aturan bank, alasan koreksi) tetap dibuka sumber daya
# modul sebelum unit ini (tanpa `cash_holding`), supaya pemegang titipan saja tidak mendapat tab yang langsung menolak.
# Hub/grup/menu Pengaturan yang dipakai bersama modul lain tidak diubah.
for _v in MODULE_BY_ID["finance_ops"]["nav"]:
    if _v != "cash-holdings" and _v not in VIEW_RESOURCE_OVERRIDES \
            and all(_m["id"] == "finance_ops" for _m in MODULE_CATALOG if _v in _m["nav"]):
        VIEW_RESOURCE_OVERRIDES[_v] = [r for r in MODULE_BY_ID["finance_ops"]["resources"] if r != "cash_holding"]
VIEW_RESOURCE_OVERRIDES["cash-holdings"] = ["cash_holding"]
del _v
# G3-E1 (RB-1) — `bank_line` (catat dari mutasi) masuk modul "Kas, Bank & Kasus Keuangan" SESUDAH tab modul dipetakan di
# atas dan tidak membuka menu sendiri (`RESOURCE_NAV_ONLY` kosong di bawah): tombolnya ada di Rekonsiliasi Bank, yang
# dibuka `cash.view`; pemegang `bank_line` saja tidak mendapat tab yang langsung menolak.
MODULE_BY_ID["finance_ops"]["resources"].append("bank_line")
# Kas & Bank 1 (Tugas 6) — tab Kas & Bank › Pindah Dana dibuka izin `cash` (GET /api/fund-transfers = `cash.view`), bukan
# seluruh modul "Kas, Bank & Kasus Keuangan" (pemegang izin kasus/amandemen saja tidak mendapat tab yang langsung menolak).
VIEW_RESOURCE_OVERRIDES["fund-transfers"] = ["cash"]
# Kas & Bank 3 (Tugas 4b) — tab tersembunyi Kas & Bank › Opname Kas dibuka izin `cash` (GET /api/cash-counts =
# `cash.view`), alasan sama dengan Pindah Dana.
VIEW_RESOURCE_OVERRIDES["cash-counts"] = ["cash"]
#: G1-B (TAX-S) — sumber daya yang hanya membuka SEBAGIAN `nav` modulnya: `tax_remittance` membuka hub Pajak
#: (`tax-hub`) dan tab PPN & PPh (`cs-pajak`, tempat tab Setor pajak) beserta grup jalannya (`keuangan`, `akuntansi`).
#: Menu lain modul "Uang Masuk, Piutang & Faktur Pajak" (piutang, rencana bayar, faktur keluaran, meja, pengaturan, …)
#: tetap dibuka sumber daya yang sama seperti sebelum unit ini, supaya pemegang izin setor pajak saja tidak mendapat
#: menu yang langsung menolak (tujuan sama dengan blok PM-T4; dihitung saat indeks dibentuk, jadi modul yang menambah
#: `nav` kemudian tetap terhitung).
RESOURCE_NAV_ONLY: Dict[str, Tuple[str, ...]] = {"tax_remittance": ("keuangan", "akuntansi", "tax-hub", "cs-pajak"),
                                                 "bank_line": ()}   # G3-E1 — tombol di Rekonsiliasi Bank (`cash.view`)
# G5-C (KK-1) — `petty_expense` masuk modul Kas Kecil dan hanya membuka tab Kas & Bank › Kas Kecil (bagian Pengeluaran)
# beserta grup & hubnya; menu lama modul itu (Pengajuan Dana, LPJ, Kategori Beban, Hutang Reimburse) tetap dibuka sumber
# daya PD/LPJ, supaya pemegang izin pengeluaran saja tidak mendapat menu yang langsung menolak.
MODULE_BY_ID["petty_cash"]["resources"].extend(["petty_expense", "reimbursement"])
MODULE_BY_ID["petty_cash"]["description"] += " Pengeluaran kas kecil berkategori, reimbursement karyawan."
RESOURCE_NAV_ONLY["petty_expense"] = ("keuangan", "cash-bank", "petty-cash")
RESOURCE_NAV_ONLY["reimbursement"] = ("keuangan", "cash-bank", "petty-cash")
# G5-C (BK-1) — `cash_voucher` masuk modul "Kas, Bank & Kasus Keuangan" tanpa membuka menu sendiri (pola `bank_line`): bagian
# Bukti kas di Transaksi Kas dan tombol di Rekonsiliasi Bank dibuka `cash.view`.
MODULE_BY_ID["finance_ops"]["resources"].append("cash_voucher")
RESOURCE_NAV_ONLY["cash_voucher"] = ()


#: PR-T5 — menu yang butuh AKSI tertentu (bukan sekadar "ada aksi apa pun pada sumber daya modulnya"). Dikirim
#: bersama `view_resources` di `GET /api/auth/me` sebagai `view_actions`; `roles.accessBlocks` menyembunyikan menu bila
#: tidak satu pun pasangan dipegang. Syaratnya sama dengan halaman awal meja itu (`role_registry.HOME_CHOICES`).
VIEW_ACTION_REQUIREMENTS: Dict[str, List[Tuple[str, str]]] = {
    # G2-C2 (M43 b) — Meja Admin Sales & Meja Keuangan (+ tab Pantau-nya, R4) = pintu meja dari tabel antrean → izin
    # (`services/desk_queue_access.py`): salah satu izin pekerjaan antreannya. Router meja dan `HOME_CHOICES` membaca
    # himpunan yang sama.
    **{_v: list(_dqa.pintu(_meja)) for _v, _meja in _dqa.DESK_VIEWS.items()},
    "md-desk": [("design_request", "view")],
    "warehouse-admin-desk": [("wms", "view")],
    "sample-admin-desk": [("sample_order", "view")],
    # Kas & Bank 1 (Tugas 6) — Akun per rekening: semua rutenya `accounting.manage` (lihat pun), jadi pemegang Akuntansi
    # tingkat lihat tidak mendapat layar yang langsung menolak.
    "kas-per-rekening": [("accounting", "manage")],
    # Kas & Bank 4 (Tugas 4b) — Pindah saldo uang muka pemasok: semua rutenya `accounting.manage` (pola di atas).
    "uang-muka-pemasok": [("accounting", "manage")],
    # G3-A — tab "Posisi" Beranda Keuangan: id tab = id hub (`finance-tower`), jadi syaratnya ditulis di kunci akses tab
    # (`accessId` di `hubTabs.js`). Layarnya `GET /finance/tower` = `accounting.view`; hub tetap dibuka modul Piutang
    # (Meja Keuangan). Kunci ini bukan id menu (tidak di `nav` modul mana pun) — hanya syarat tab.
    "finance-posisi": [("accounting", "view")],
}

# CR-T5 — Keuangan › Piutang › tab "Kredit & Plafon" (`credit-overrides`) kini daftar kerja kredit enam antrean
# (GET /api/credit-desk = `credit_profile.view`). Id menu pindah dari modul Pelanggan (MN-T1: `customer.view`) ke modul
# piutang `ar` (pemilik `credit_profile`); syarat tampil tab = `credit_profile.view` (sumber izin + aksi). Hub `ar-aging`
# dan grup `keuangan` sudah di `nav` modul `ar`. CR-T3 (digabung) — pemegang `credit_override.view` (modul Pengawasan Tim
# Sales & Kredit) tetap membuka tab ini untuk daftar izin kredit (`GET /api/credit-overrides`), tanpa antrean.
for _m in MODULE_CATALOG:
    if _m["id"] == "customer":
        _m["nav"] = [v for v in _m["nav"] if v != "credit-overrides"]
    elif _m["id"] == "ar" and "credit-overrides" not in _m["nav"]:
        _m["nav"].append("credit-overrides")
del _m
VIEW_RESOURCE_OVERRIDES["credit-overrides"] = ["credit_profile", "credit_override"]
VIEW_ACTION_REQUIREMENTS["credit-overrides"] = [("credit_profile", "view"), ("credit_override", "view")]

# RQC-T13 — tab hub Retur "Kiriman ke Rancamalang" (`return-manifests`: `wms.scan` ATAU `sales_return.update`, izin endpoint
# `routers/return_manifests.py`) dan "Klaim Pemasok" (`return-claims`: `sales_return.view`, `routers/return_claims.py`).
# Kiriman dibuka modul Penjualan (retur) dan Operasi Gudang (WMS); syaratnya menyaring ke dua pasangan izin itu saja.
for _m in MODULE_CATALOG:
    if _m["id"] == "penjualan":
        _m["nav"] += [v for v in ("return-manifests", "return-claims") if v not in _m["nav"]]
    elif _m["id"] == "warehouse_ops" and "return-manifests" not in _m["nav"]:
        _m["nav"].append("return-manifests")
del _m
VIEW_ACTION_REQUIREMENTS["return-manifests"] = [("wms", "scan"), ("sales_return", "update")]
VIEW_ACTION_REQUIREMENTS["return-claims"] = [("sales_return", "view")]


# PY-T4 (PY-11, K-41) — modul "SDM & Penggajian" memuat dua sumber daya (`hr`, `payroll`); Finance bawaan kini memegang
# `payroll.pay` saja. Tanpa syarat ini SELURUH menu modul SDM dianggap "dibuka" izin bayar gaji (`nav_allowed_for_perms`
# bertingkat modul), sehingga menu Karyawan, Kehadiran, Proses Gaji, dst. masuk menu dasar Finance dan tidak lagi
# "bertambah" ketika Admin memberinya akses SDM (PR-T6, `role_registry.nav_added_for`). Layar SDM yang hanya melayani
# sumber daya `hr` butuh salah satu aksi `hr.*`; tab Setoran & Pajak butuh `hr.view` ATAU `payroll.pay` (= izin
# endpoint utamanya). Menu bersama modul lain (`hrd`, `hr-kpi-hub`, `settings-hub`) tidak diberi syarat.
PYT4_HR_SCREENS = ("hr-people", "hr-employees", "hr-org-units", "hr-attendance-hub", "hr-attendance", "hr-leave",
                   "hr-overtime", "hr-live-tracking", "hr-attendance-setup", "hr-payroll-runs", "hr-payslips",
                   "hr-pay-components", "hr-pay-inputs", "hr-holidays", "cs-kpi", "settings-hr",
                   "settings-attendance-devices")
for _v in PYT4_HR_SCREENS:
    VIEW_ACTION_REQUIREMENTS[_v] = [("hr", _a) for _a in full_actions("hr")]
# `settings-cfg-hr` juga dibuka pemegang `settings` (KF-T1, `VIEW_RESOURCE_OVERRIDES`).
VIEW_ACTION_REQUIREMENTS["settings-cfg-hr"] = [("hr", _a) for _a in full_actions("hr")] + \
    [("settings", _a) for _a in full_actions("settings")]
VIEW_ACTION_REQUIREMENTS["hr-payroll-remittances"] = [("hr", "view"), ("payroll", "pay")]
del _v

# KA-9 — modul Pengawasan Tim Sales & Kredit (`sales_force`) membuka grup `hrd`, hub `hr-kpi-hub`, dan tab Skema & Tarif
# hanya lewat sumber daya `sales_force` (GET /api/incentive-rates/* = `sales_force.view`). Sumber daya keduanya,
# `credit_override` (Sales bawaan: lihat & ajukan izin kredit), TIDAK membuka ketiganya — sama dengan keadaan KM-T5
# (`_KMT5_TANPA_HUB`). Tanpa syarat ini Sales bawaan dianggap sudah membuka grup SDM (`nav_allowed_for_perms` bertingkat
# modul), sehingga pratinjau editor peran tidak lagi menyebut SDM sebagai menu tambahan saat Sales diberi akses SDM
# (PR-T6 U4). Syarat = aksi apa pun dari sumber daya modul lain yang membuka menu itu, jadi pemegangnya tidak berubah.
for _v in ("hrd", "hr-kpi-hub", "incentive-scheme"):
    _res = sorted({r for m in MODULE_CATALOG if _v in m["nav"] for r in m["resources"]} - {"credit_override"})
    VIEW_ACTION_REQUIREMENTS[_v] = [(r, a) for r in _res for a in full_actions(r)]
del _v, _res


def view_actions_index() -> Dict[str, List[List[str]]]:
    return {k: [list(p) for p in v] for k, v in VIEW_ACTION_REQUIREMENTS.items()}


def _holds_any(perms: Dict[str, List[str]], pairs: List[Tuple[str, str]]) -> bool:
    return any(a in (perms.get(r) or []) or "*" in (perms.get(r) or []) for r, a in pairs)


def view_resources_index() -> Dict[str, List[str]]:
    """L01 LN-015 — id menu/tab → sumber daya izin modul yang membukanya (untuk menyaring navigasi
    dari izin EFEKTIF, bukan nama peran)."""
    idx: Dict[str, set] = {}
    for m in MODULE_CATALOG:
        for v in m["nav"]:
            idx.setdefault(v, set()).update(r for r in m["resources"]
                                            if r not in RESOURCE_NAV_ONLY or v in RESOURCE_NAV_ONLY[r])   # G1-B
    for v, res in VIEW_RESOURCE_OVERRIDES.items():   # R5 — sumber izin layar yang sebenarnya menggantikan modul
        idx[v] = set(res)
    return {k: sorted(v) for k, v in idx.items()}


def all_nav_ids() -> set:
    return {v for m in MODULE_CATALOG for v in m["nav"]}


def nav_allowed_for_perms(perms: Dict[str, List[str]]) -> List[str]:
    """Semua id menu/tab yang boleh dibuka pemegang izin `perms` (tingkat ≥ Lihat)."""
    allowed = set(ALWAYS_NAV)
    for m in MODULE_CATALOG:
        if level_of(perms, m["id"])["level"] != "none":
            allowed.update(m["nav"])
    allowed -= {v for v, need in VIEW_ACTION_REQUIREMENTS.items() if not _holds_any(perms, need)}   # PR-T5
    return sorted(allowed)


def labels_dictionary() -> Dict[str, Dict[str, str]]:
    """PR-T5 — SATU kamus label (`GET /api/access/labels`): sumber daya, aksi (termasuk label khusus `<sumber daya>.<aksi>`),
    dan label modul pemilik tiap sumber daya. Dipakai editor peran, penerjemah pesan penolakan, dan jejak audit."""
    return {"resources": dict(RESOURCE_LABEL), "actions": dict(ACTION_LABEL),
            "modules": {r: m["label"] for m in MODULE_CATALOG for r in m["resources"]}}


def module_label_of(resource: str) -> str:
    """Label modul pemilik sebuah sumber daya izin (untuk pesan Z6 "Minta Admin menambahkan akses '…'")."""
    for m in MODULE_CATALOG:
        if resource in m["resources"]:
            return m["label"]
    return resource


def module_of_link(link: str) -> str:
    target = LINK_ALIASES.get(link or "", link or "")
    for m in MODULE_CATALOG:
        if target in m["nav"]:
            return m["id"]
    return ""


# GRG (spec greige keluar per yard §6.3) — setujui kiriman bahan makloon di luar toleransi (modul Pemasok & Makloon,
# sumber daya `makloon_order`; dibaca saat dipakai lewat `ACTION_LABEL`/`labels_dictionary`).
ACTION_LABEL.update({"makloon_order.approve_issue_deviation": "Setujui kirim bahan di luar toleransi"})

# Gelombang besar G5-A — modul "Dasbor Penjualan" (`/api/penjualan/*`).
RESOURCE_LABEL["sales_dashboard"] = "Dasbor Penjualan"
ACTION_LABEL.update({"sales_dashboard.view": "Lihat angka penjualan (menurut cakupan data perannya)",
                     "sales_dashboard.export": "Unduh laporan penjualan (Excel dan PDF)"})
