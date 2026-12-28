/**
 * hubTabs.js — TAB per HUB (Restrukturisasi IA — Opsi A).
 *
 * Satu menu = satu proses bisnis; variasi/langkahnya menjadi TAB (bar sekunder di
 * atas view). `view` = activeView yang dirender AppViewRouter (komponen TIDAK
 * berubah, deep-link lama tetap hidup). `roles` = siapa yang boleh melihat tab itu.
 *
 * DIPISAH dari `navStructure.js` (S#FASE-F) karena keduanya sama-sama registri DATA
 * yang terus bertambah setiap ada menu baru; digabung membuat satu berkas terus
 * melewati panduan panjang berkas tanpa alasan struktural.
 * SSOT tetap satu: `navigationConfig.js` me-re-export dari sini.
 *
 * `lebur: "<view tab lain di hub ini>"` (U06, 28 Des) = layar ini dibuka dari dalam tab itu, jadi tabnya sendiri tidak tampil
 * bagi peran yang boleh membuka keduanya. Peran yang hanya boleh membuka layar ini tetap melihatnya sebagai tab.
 * `inheritsHiddenFrom` pada tab yang dipindah = hub lamanya: peran yang menunya sudah disembunyikan Admin tidak mendadak melihatnya lagi.
 */
export const HUB_TABS = {
  "approval-inbox": [
    { view: "approval-inbox",    label: "Inbox Persetujuan",     roles: ["manager", "admin"] },
    // Fase 3 · P8 (D-06) — "Persetujuan Saya" kini tab "Matriks divisi" di dalam Pusat Persetujuan (alias `my-approvals`
    // → {tab:"matrix"} di viewAliases.js; rute cadangan tetap). Tab hub-nya dicabut.
    { view: "price-approvals",   label: "Pengajuan Harga Khusus",   roles: ["admin", "sales", "manager"] },
    { view: "purchase-approval", label: "Persetujuan Pembelian",    roles: ["admin", "manager"] },
  ],
  "sales-orders": [
    { view: "orders",            label: "Pesanan (SO)",          roles: ["admin", "sales", "manager"] },
    // UAT 24 Okt (P13.3) — Keep & Pending dulu hanya kartu di Beranda; sales melihat SO MILIKNYA saja (server).
    // G4-E (N2-b) — pesanan, retur, dan outstanding milik sendiri dalam satu layar (server: order.view; retur: + sales_return.view).
    { view: "my-sales",         label: "Penjualan Saya",        roles: ["admin", "sales", "manager"] },
    { view: "keep-pending",      label: "Keep & Pending",        roles: ["admin", "sales", "manager"] },
    { view: "amendments",        label: "Koreksi & Amandemen",   roles: ["admin", "sales", "manager"] },
    // L08 — "Retur & Barang Sisa" PINDAH ke menu tunggal "Retur" (hub returns-hub).
    // FASE E-7 (E7d) — jalur yang dulu buntu: papan stok bilang "tersedia di badan
    // usaha lain", tetapi seluruh menu Antar Entitas 403 untuk sales. Di sini sales
    // MENGAJUKAN, admin/manajer MENINDAK (jadi transaksi antar-PT G-6).
    { view: "internal-requests", label: "Permintaan Internal (PIN)", roles: ["admin", "sales", "manager"] },
  ],
  "customers-crm": [
    { view: "customers-crm",     label: "Pelanggan",             roles: ["admin", "sales", "manager"] },
    // G7-L1 — Prospek dan Interaksi dulu tab kedua di dalam layar Pelanggan; kini satu lapis tab, izin tetap `customer.view`.
    { view: "crm-leads",         label: "Prospek",               roles: ["admin", "sales", "manager"], inheritsHiddenFrom: "customers-crm" },
    { view: "crm-interactions",  label: "Interaksi",             roles: ["admin", "sales", "manager"], inheritsHiddenFrom: "customers-crm" },
    { view: "hr-visits",         label: "Kunjungan Sales",       roles: ["admin", "sales", "manager"] },
    // G7-L1 — impor/ekspor massal & nonaktifkan pelanggan dibuka dari menu "Impor dan ekspor" di layar Pelanggan; alamatnya tetap.
    { view: "customers-master",  label: "Impor dan ekspor",      roles: ["admin"], hidden: true, aliasOf: "customers-crm" },
    // PLB-T12 (spec §6.8) — pergerakan toko per sales: ringkasan, daftar toko, riwayat pindah (+ CSV).
    { view: "customers-movement", label: "Pergerakan Pelanggan",  roles: ["admin", "sales", "manager"] },
    // G8-A — katalog untuk pelanggan: tautan dan PDF, dengan jejak dibuka.
    { view: "ekatalog",          label: "E-katalog",             roles: ["admin", "sales", "manager"] },
  ],
  "products-pricing": [
    { view: "md-products",       label: "Produk & Varian",       roles: ["admin", "manager", "sales"] },
    // product-templates remains a routed alias; one visible master-data entry point.
    { view: "md-categories",     label: "Kategori",              roles: ["admin", "manager"] },
    { view: "color-library",     label: "Pustaka Warna",         roles: ["admin", "manager"] },
    { view: "md-uoms",           label: "Satuan & Konversi",     roles: ["admin", "manager"] },
    // Harga: dua lapis dalam SATU tempat — harga per PT lalu harga khusus pelanggan.
    { view: "pricelist",         label: "Harga per PT",          roles: ["admin", "manager"] },
    { view: "cs-price-list",     label: "Harga per Pelanggan",   roles: ["admin", "manager", "sales"] },
    { view: "internal-prices",   label: "Harga Internal Antar-PT", roles: ["admin"] },
    // Fase 3 · P2 (P16-K1) — Koreksi Harga & Daftar Dampak (dulu tab di Pusat Pengaturan). Manajer: pratinjau dampak
    // (server: product.view); menerapkan tetap product.update.
    // PRODUK-1 (28 Des, INV-UI-13) — dibuka dari Harga per PT (tombol "Koreksi harga"), jadi tabnya tidak tampil bagi yang boleh membuka
    // keduanya; peran yang hanya punya izin produk tetap mendapat tabnya sendiri. Hub ini paling banyak tujuh tab.
    { view: "price-corrections", label: "Koreksi Harga",         roles: ["admin", "manager"], lebur: "pricelist" },
  ],
  "sourcing": [
    { view: "reorder",               label: "Saran Beli",        roles: ["admin", "manager"] },
    { view: "purchase-requisitions", label: "Permintaan Pembelian", roles: ["admin", "manager", "warehouse"] },
    { view: "rfq",                   label: "RFQ / Penawaran",   roles: ["admin", "manager", "warehouse"] },
    // U11 (28 Des) — dari Gudang › Stok & ATP: dipakai bagian pembelian dan MD sebelum memesan bahan. G5-D (N12, O12-2): perkiraan
    // dari stok, kain di mitra, dan PO bahan. Server `makloon_estimate.view`; HPP disamarkan tanpa izin nominal harga pokok.
    { view: "makloon-estimate",      label: "Perkiraan Hasil Jadi", roles: ["admin", "warehouse", "manager", "sales", "md"], inheritsHiddenFrom: "stock-atp" },
  ],
  "purchase-orders": [
    // MP-T5c (K-77) — MD membeli bahan greige/PFD/PFP (izin `purchase_order.create_bahan`; server membatasi tahap).
    { view: "purchasing",        label: "Pesanan Pembelian (PO)", roles: ["admin", "manager", "finance", "md"] },
    // G7-L2 — Papan PO per Lini (FASE P) digabung ke Pesanan Pembelian: saringan lini & tahap di daftar, tahap pengerjaan di
    // jendela PO. Alamat lamanya = alias `po-board` di viewAliases.js.
    { view: "blanket-po",        label: "Kontrak Pembelian",     roles: ["admin", "manager"] },
    // MP-T4a (K-66) — MD mencatat kain diteruskan antar-mitra (izin `makloon_order.forward`).
    { view: "makloon-orders",    label: "Order Makloon",         roles: ["admin", "manager", "warehouse", "sales", "md"] },
    // U06 (28 Des) — Kinerja Mitra → Master Pembelian, Klaim Selisih Makloon → Retur, Biaya Masuk → Keuangan › Hutang.
  ],
  "master-pembelian": [
    { view: "suppliers",         label: "Pemasok",    roles: ["admin", "manager"] },
    { view: "makloons",          label: "Mitra Makloon",         roles: ["admin", "manager"] },
    // U06 (28 Des) — dari Pesanan Pembelian: rekap semua mitra, dibuka dari daftar mitra. Finance memegangnya lewat warisan
    // Manajer; MD dan Gudang tidak punya daftar mitra, jadi bagi mereka tetap tab. D-22: tanpa izin rekap (403) tampil skor saja.
    { view: "makloon-claim-recap", label: "Kinerja Mitra Makloon", roles: ["admin", "manager", "finance", "md", "warehouse"], lebur: "makloons", inheritsHiddenFrom: "purchase-orders" },
    // `warehouse` dicabut dari Kontrak Harga, Barang Pemasok, dan Harga Internal (28 Des): hub ini dulu tertutup untuk Gudang, jadi
    // tab itu tidak pernah terjangkau; sejak Kinerja Mitra di sini hubnya terbuka, dan harga pemasok tidak ikut terbuka.
    { view: "supplier-contracts", label: "Kontrak Harga", roles: ["admin", "manager"] },
    { view: "supplier-items",    label: "Barang Pemasok",       roles: ["admin", "manager"] },
    // Fase 3 · P8 (D-25) — nama diperjelas (beda dengan Produksi Sendiri di Gudang).
    { view: "process-recipes",   label: "Resep Makloon",  roles: ["admin", "manager"] },
    // G5-D (MK-5; tambahan pemilik 3) — susut/sisa/hasil per tahap × artikel × mitra, bertanggal (6 tab tampak).
    // Server: lihat `makloon.view`/`makloon_order.view`, ubah `makloon.configure`.
    { view: "makloon-yield-rules", label: "Aturan Hasil Makloon", roles: ["admin", "manager"] },
    // Fase 3 · P8 (D-23) — Harga Internal Antar-PT untuk peran Kontrak yang tak punya tab Produk & Harga › Harga
    // Internal (tautan "Isi massal"/"Harga Internal" di Kontrak). Layar sama (`InternalPricesView`); izin tulis dari
    // server (`interco_price`).
    { view: "supplier-internal-prices", label: "Harga Internal Antar-PT", roles: ["admin", "manager"], hidden: true, aliasOf: "supplier-contracts" },
  ],
  // MN-T1 — Keuangan › Hutang (dulu Pembelian › Hutang Pemasok). Finance lewat ROLE_NAV (K-17: lihat & bayar).
  "accounts-payable": [
    // U-17 (pemilik, 27 Des: "hutang dan piutang hakekatnya identik, hanya beda cash in dan cash out") — kedua hub dibuka
    // dari daftar per pihak dengan susunan sama (kartu angka, bilah, kolom umur, tombol bayar), lalu dokumennya.
    // S5 (pelatihan 18 Nov, permintaan pemilik "hutang piutang per pihak") — hutang dikelompokkan per pemasok + bayar
    // satu/beberapa tagihan (pasangan Piutang › Per Pelanggan). Finance di `roles` langsung (lihat & bayar, K-17).
    { view: "ap-by-supplier",    label: "Per Pemasok",           roles: ["admin", "manager", "finance"] },
    { view: "vendor-bills",      label: "Tagihan",               roles: ["admin", "manager"] },
    // FASE G-7 — kontrabon: satu siklus tukar faktur = satu tanda terima + satu
    // pembayaran. Gudang ikut MELIHAT karena tab "GR Belum Ditagih" adalah pekerjaan
    // mereka (barang sudah diterima tapi faktur supplier belum datang).
    { view: "contra-bons",       label: "Kontrabon",             roles: ["admin", "manager", "warehouse"] },
    // PK-28 (IV-03) — sisa GR/IR per PO + umur + kliring. Finance lewat ROLE_NAV (lihat; kliring butuh accounting.manage).
    { view: "gr-ir",             label: "Barang Belum Ditagih", roles: ["admin", "manager"] },
    // G6-A (VB-3) — templat tagihan biaya berulang (sewa, listrik, jasa rutin): draf lahir tiap bulan. Server:
    // `expense_bill.view`. Tab ke-6 hub ini (batas L3 — fitur berikutnya di hub Hutang berupa chip).
    { view: "recurring-bills",   label: "Tagihan Berulang",       roles: ["admin", "manager", "finance"] },
    // G4-C (VB-1, F2/F3) — pemasok non-produk (pemasok biaya) dikelola Keuangan (`vendor_biaya.view`). `roles` = peran
    // bawaan pemegang izin bawaannya (pola tab lain di hub ini; tanpa `roles` model menu statik menampilkannya ke SEMUA
    // peran bawaan, mis. Gudang); peran kustom lewat modul "Pemasok Non-produk & Tagihan Biaya", dan sumber izin layar tetap
    // menyembunyikannya bila izin dicabut.
    { view: "expense-vendors",   label: "Pemasok Non-produk",     roles: ["admin", "manager", "finance"] },
    // U06 (28 Des) — kembali dari Pembelian › Pesanan Pembelian (view sama): ongkos angkut, bea, dan asuransi atas barang PO.
    // Tab ke-7 = batas INV-UI-13; fitur berikutnya di hub ini berupa saringan, bukan tab.
    { view: "landed-cost",       label: "Biaya Masuk",            roles: ["admin", "manager"], inheritsHiddenFrom: "purchase-orders" },
  ],
  // L08 LN-080 — menu Retur terpadu: semua arah retur di satu tempat (tiap tab = layar aslinya).
  "returns-hub": [
    // F-11-layar (keputusan pemilik 2026-10-21) — Gudang menscan terima/kirim/tiba & QC memeriksa:
    // server memberi mereka daftar approved/inspecting tanpa field uang (bukan `sales_return.view`).
    // 23 Okt — Admin Sales = pemutus bawaan terima/tolak per roll (`sales_return.decide_rolls`).
    // UAT 23 Okt — + MD & MD Quality: cutloss (catat qty cacat, pecah roll) dikerjakan di detail retur.
    { view: "returns",           label: "Retur Pelanggan",       roles: ["admin", "sales", "sales_admin", "manager", "warehouse", "qc", "md", "md_quality"] },
    // RQC-T13 — alur retur dua tahap: kiriman roll ke Rancamalang (`wms.scan` / `sales_return.update`) dan draf klaim ke
    // pemasok/makloon (`sales_return.view`). Syarat izin untuk peran kustom: `VIEW_ACTION_REQUIREMENTS` di access_modules.py.
    { view: "return-manifests",  label: "Kiriman ke Rancamalang", roles: ["admin", "manager", "sales", "sales_admin", "warehouse"] },
    { view: "return-claims",     label: "Klaim Pemasok & Mitra", roles: ["admin", "manager", "sales", "sales_admin", "finance"] },
    // U06 (28 Des) — dari Pesanan Pembelian: klaim atas selisih hasil makloon, satu tempat dengan klaim barang cacat (pilihan jenis di
    // bilahnya). Gudang tidak punya klaim pemasok, jadi baginya tetap tab.
    { view: "makloon-claims",    label: "Klaim Selisih Makloon", roles: ["admin", "manager", "warehouse"], lebur: "return-claims", inheritsHiddenFrom: "purchase-orders" },
    { view: "interco-returns",   label: "Retur Antar-PT",        roles: ["admin", "manager", "warehouse", "finance", "sales_admin"] },
    { view: "purchase-returns",  label: "Retur ke Supplier (Nota Debit)", roles: ["admin", "manager", "warehouse"] },
    // Fase 3 · P2 (P16-K1) — "Kebijakan Retur" pindah ke Pengaturan › Penjualan (view id sama).
  ],
  // FASE F — R&D: hulu rantai (spesifikasi → labdip/proofing → kontrak).
  // warehouse ikut melihat karena dialah yang mengeluarkan bahan sample (PS-19).
  // CATATAN IA (PS-18): "Desain & Pattern" DIPINDAH ke hub `designer-hub` supaya
  // urusan desainer tidak lagi bercampur dengan proses R&D.
  "rnd-hub": [
    // "Spesifikasi Produk" DIKONSOLIDASIKAN ke form Permintaan Sample (bagian 3) & panel
    // "Master data" di rincian sample — tab terpisah dihapus (permintaan pemilik 2026-09).
    // UAT 24 Okt (P4.1, permintaan pemilik) — DUA PINTU: produk baru (handfeel → labdip → produk) & uji ulang SKU.
    { view: "rnd-samples", label: "Sample R&D",  roles: ["admin", "manager", "sales", "warehouse", "md", "sales_admin"] },
    { view: "rnd-revalidation", label: "Uji Ulang", roles: ["admin", "manager", "sales", "warehouse", "md", "sales_admin"] },
    // 23 Okt — tab tetap TIDAK tampil (keputusan pemilik di atas), tetapi alamatnya hidup kembali sebagai alias
    // tersembunyi: antrean "Spesifikasi produk menunggu ACC" (dasbor/Pusat Persetujuan Manajer) & Jejak Dokumen
    // menautkan ke `rnd-specs` — dulu tautan itu melempar pengguna ke Beranda.
    { view: "rnd-specs", label: "Spesifikasi Barang", roles: ["admin", "manager", "sales", "md", "sales_admin"], hidden: true, aliasOf: "rnd-samples" },
    // Fase 3 · P8 (D-24b, keputusan pemilik 26 Okt) — tab Labdip/Handfeel/Proofing dicabut: galeri per jenis = mode
    // Galeri + chip jenis di Sample R&D (alias `rnd-labdip` dkk. → `rnd-samples` {mode:"gallery", type}).
    { view: "rnd-reports", label: "Laporan R&D",        roles: ["admin", "manager"] },
  ],
  // MARKETING — sosial media & kalender konten.
  "marketing-hub": [
    { view: "mkt-calendar",  label: "Kalender Konten", roles: ["admin", "manager", "designer", "sales", "sales_admin"] },
    { view: "mkt-analytics", label: "Dasbor & Performa", roles: ["admin", "manager", "designer", "sales", "sales_admin"] },
    { view: "mkt-campaigns", label: "Kampanye",        roles: ["admin", "manager", "designer", "sales", "sales_admin"] },
    { view: "mkt-accounts",  label: "Akun Sosmed",     roles: ["admin", "manager", "designer", "sales", "sales_admin"] },
  ],
  // PS-18 — hub DESAINER (terpisah dari R&D): orang + karyanya.
  "designer-hub": [
    // FASE D — papan pekerjaan desain (penugasan · tenggat · keputusan). Ditaruh
    // PALING DEPAN karena inilah pintu kerja harian peran `designer`.
    { view: "design-requests",   label: "Permintaan Desain",  roles: ["admin", "manager", "designer"] },
    { view: "designer-kpi",      label: "KPI Desainer",       roles: ["admin", "manager"] },
    { view: "rnd-designs",       label: "Desain & Pattern",   roles: ["admin", "manager", "designer"] },
    // Fase 3 · P8 (D-09) — Galeri Desain (Showcase) = mode Galeri di Desain & Pattern (alias `cs-design-gallery`).
  ],
  "wms-operations": [
    { view: "operations",        label: "Stok, Transfer & Opname", roles: ["admin", "warehouse", "manager", "sales"] },
    // 2026-10 — Barang Masuk & Barang Keluar SATU LEVEL (dulu Barang Keluar tab di dalam Operasi WMS).
    { view: "goods-receipts",    label: "Barang Masuk",          roles: ["admin", "warehouse", "manager", "warehouse_admin", "finance"] },
    { view: "wms-outbound",      label: "Barang Keluar",         roles: ["admin", "warehouse", "manager", "sales"] },
    // Trial 22 Okt (F1) — operasi potong (sample/catalogue + potong roll SO) DIPISAH dari Barang Keluar (order biasa).
    { view: "wms-cutting",       label: "Cutting",               roles: ["admin", "warehouse", "manager", "warehouse_admin"] },
    // UAT 24 Okt (P7) — roll cacat / warna meleset diperbaiki, dicelup ulang, atau di-finishing ulang lalu kembali ke stok.
    { view: "repair-orders",     label: "Perbaikan",             roles: ["admin", "warehouse", "manager", "warehouse_admin", "md", "finance"] },   // P1-A: Finance membuat dan mencocokkan tagihan mitranya
    // 2026-10 (T5.2) — Transfer Antar-PT kini sub-tab di "Stok, Transfer & Opname" › Transfer.
    { view: "interco-transfers", label: "Transfer Antar-PT", roles: ["admin", "warehouse", "manager"], hidden: true, aliasOf: "operations" },
    // M30 (pemilik 16 Nov) — menu "Eskalasi Gudang" dihapus; layar keputusannya dibuka dari kartu "Perlu keputusan"
    // di Meja Saya (tab tersembunyi supaya tautan kartu tetap terbuka bagi peran yang berhak).
    { view: "escalations",       label: "Keputusan Eskalasi",    roles: ["admin", "warehouse", "manager"], hidden: true },
  ],
  // 23 Okt (IA, keputusan pemilik) — KUALITAS menu tersendiri (pola SAP QM / Odoo Quality): satu rumah untuk antrean
  // QC kedatangan & SPK inspeksi SEMUA sumber (penerimaan PO, makloon, retur pelanggan/supplier, random check).
  // Dulu tab "QC & Inspeksi" di Operasi Gudang dengan sub-tab di dalamnya (tab-dalam-tab).
  "quality-hub": [
    { view: "qc-inspection",     label: "Antrean QC Kedatangan", roles: ["admin", "warehouse", "manager"] },
    { view: "inspections",       label: "SPK Inspeksi",          roles: ["admin", "warehouse", "manager"] },
  ],
  // T-37 (28 Des) — nama tab memakai kata sehari-hari (dulu Status Stok & ATP, Stok Multi-Bucket, Lot & Silsilah); alamatnya tetap.
  "stock-atp": [
    { view: "inventory-board",   label: "Stok Tersedia",         roles: ["admin", "warehouse", "manager", "sales"] },
    { view: "stock-buckets",     label: "Stok per Keadaan",      roles: ["admin", "warehouse", "manager"] },
    { view: "inventory-lots",    label: "Lot & Asal Barang",     roles: ["admin", "warehouse", "manager", "sales"] },
    // G2-F (tambahan pemilik 4, 29 Nov) — kain/benang yang sedang di mitra makloon: per mitra × SPK × tahap, umur,
    // tenggat, progres, nilai. Server `makloon_order.view` (nilai: `costing.view`); MD ikut (izin bawaan view + update).
    { view: "makloon-wip",       label: "Stok di Mitra",         roles: ["admin", "warehouse", "manager", "md"] },
    // BSK-T9 — BS (barang sortir): stok per roll/karung, terima karung, turunkan ke BS. Server `bs.view`; nilai `costing.view`.
    { view: "stock-bs",          label: "Barang BS",             roles: ["admin", "warehouse", "manager", "sales"] },
  ],
  "cash-bank": [
    { view: "bank-accounts",     label: "Rekening & Saldo",      roles: ["admin", "manager"] },
    { view: "cash-management",   label: "Transaksi Kas",         roles: ["admin", "manager"] },
    { view: "bank-reconciliation", label: "Rekonsiliasi",        roles: ["admin", "manager"] },
    // MN-T1 — Kas Kecil (dulu hub Kas & Aset › Kas Kecil, 3 tab) = satu tab pembungkus ber-chip (PettyCashView):
    // Pengajuan dana · Pertanggungjawaban · Hutang reimburse. Id lama = alias (viewAliases.js) + rute cadangan.
    { view: "petty-cash",        label: "Kas Kecil",             roles: ["admin", "manager", "sales"] },
    // PM-T4 — tunai yang diterima sales dan dipegang sampai disetor (setoran diterima kasir/Finance di sini).
    { view: "cash-holdings",     label: "Titipan Sales",         roles: ["admin", "manager", "finance"] },
    // Kas & Bank 1 (Tugas 6) — pindah uang antar rekening satu PT (setor tunai, isi kas kecil, antar bank): `cash.*`.
    { view: "fund-transfers",    label: "Pindah Dana",           roles: ["admin", "manager", "finance"] },
    // G7-L4 — alat sekali pakai "Akun per Rekening" (`kas-per-rekening`) dan "Uang Muka Pemasok" (`uang-muka-pemasok`) pindah
    // ke Pengaturan › Keuangan & Pajak. Alamatnya sama: tautan dari Rekening & Saldo, Kas Kecil, antrean persetujuan, dan
    // Posting Gagal tetap membukanya.
    // Kas & Bank 3 (Tugas 4b) — opname kas (hitung fisik rekening tunai, selisih disetujui orang kedua; `cash.*`). Tab
    // TERSEMBUNYI (batas enam tab L3): dibuka dari kartu rekening tunai di Rekening & Saldo, Meja Keuangan ("Opname kas
    // jatuh tempo"), Pusat Persetujuan, notifikasi; bilah tab menyorot Rekening & Saldo.
    { view: "cash-counts",       label: "Opname Kas",            roles: ["admin", "manager", "finance"], hidden: true, aliasOf: "bank-accounts" },
  ],
  "tax-hub": [
    { view: "tax-invoices",      label: "Faktur Keluaran",       roles: ["admin", "manager"] },
    { view: "input-tax",         label: "Faktur Masukan",        roles: ["admin", "manager"] },
    // G7-L5 — pencocokan PPN keluaran per masa (dulu tab di dalam Faktur Keluaran); tersembunyi bila Faktur Keluaran disembunyikan.
    { view: "tax-output-recon",  label: "Pencocokan PPN",        roles: ["admin", "manager"], inheritsHiddenFrom: "tax-invoices" },
    { view: "cs-pajak",          label: "PPN & PPh",             roles: ["admin", "manager"] },
  ],
  "ledger": [
    { view: "general-ledger",    label: "Jurnal",                roles: ["admin", "manager"] },
    { view: "chart-of-accounts", label: "Bagan Akun",            roles: ["admin", "manager"] },
    // G6-A (VB-3) — templat jurnal berulang (akrual, beban dibayar di muka — M19): draf usulan jurnal tiap bulan.
    // Server: `accounting.view` (buat/ubah `accounting.create`).
    { view: "recurring-journals", label: "Jurnal Berulang",      roles: ["admin", "manager", "finance"] },
    // GUDANG-1 (U08) — harga pokok roll yang belum diisi, per PT. Server: `costing.view` (mengisi `costing.set`).
    { view: "stock-cost",        label: "Harga Pokok Stok",      roles: ["admin", "manager", "finance"] },
  ],
  "fin-reports": [
    { view: "financial-statements", label: "Laba-Rugi, Neraca & Arus Kas", roles: ["admin", "manager"] },
    { view: "profitability",        label: "Profitabilitas",                roles: ["admin", "manager"] },
    { view: "cashflow-forecast",    label: "Proyeksi Kas",                  roles: ["admin", "manager"] },
    { view: "budget",               label: "Anggaran",                      roles: ["admin", "manager"] },
    { view: "consolidation",        label: "Konsolidasi",                   roles: ["admin", "manager"] },
  ],
  "hr-people": [
    { view: "hr-employees",      label: "Karyawan",              roles: ["admin", "manager"] },
    { view: "hr-org-units",      label: "Struktur Organisasi",   roles: ["admin", "manager"] },
  ],
  "hr-attendance-hub": [
    { view: "hr-attendance",       label: "Presensi",            roles: ["admin", "manager"] },
    { view: "hr-leave",            label: "Cuti & Izin",         roles: ["admin", "manager"] },
    { view: "hr-overtime",         label: "Lembur",              roles: ["admin", "manager"] },
    { view: "hr-live-tracking",    label: "Lacak Lapangan",      roles: ["admin", "manager"] },
  ],
  "hr-payroll-hub": [
    { view: "hr-payroll-runs",   label: "Proses Gaji",           roles: ["admin", "manager"] },
    // PY-T1 (PY-14) — tab "Slip Gaji" (tabel yang sama dengan rincian proses) dihapus: panel "Cari slip" di Proses Gaji;
    // id lama `hr-payslips` = alias (viewAliases.js).
    // PK-22 (FY-07) — setoran hutang BPJS & PPh 21 (izin bayar `payroll.pay`; lihat `hr.view`).
    // PY-T4 (PY-11, K-41) — "Setoran & Pajak": Gaji siap dibayar (antrean + pop-up Bayar + daftar transfer), setoran
    // BPJS & PPh 21 setahun; Finance (izin `payroll.pay`, tanpa `hr.view`) hanya melihat tab ini di hub Penggajian.
    { view: "hr-payroll-remittances", label: "Setoran & Pajak", roles: ["admin", "manager", "finance"] },
    // PY-T1 (K-37) — komponen gaji per PT + antrean masukan (lihat `hr.view`; ubah komponen `hr.manage_payroll`;
    // masukan `payroll.create` / sahkan & batal `payroll.approve`).
    { view: "hr-pay-components", label: "Komponen Gaji", roles: ["admin", "manager"] },
    // G7-L5 — antrean masukan bulanan (bonus, THR, potongan) dipisah dari daftar komponen; izin lihat sama.
    { view: "hr-pay-inputs",     label: "Masukan Bulanan", roles: ["admin", "manager"], inheritsHiddenFrom: "hr-pay-components" },
    // FASE G-0 — "Setup Penggajian" DIHAPUS. Semua aturan BPJS/PPh21/lembur kini
    // hanya ada di Pusat Pengaturan (kelompok "SDM & Penggajian"). Manager tetap
    // berwenang mengubahnya lewat izin hr.manage_payroll — tidak ada wewenang hilang.
  ],
  // MN-T1 — SDM › Kinerja & Insentif: Kinerja Sales & Skema (dulu sub-tab CRM) + Target & Aturan (dulu Pengaturan ›
  // Penjualan › Komisi & Insentif) + KPI Karyawan. KM-T5 — tiga tab lama dicabut: "Kinerja Sales" (`sales-performance`
  // → alias Capaian; sales melihat kartu "Capaian & Insentif Saya" di Beranda, Profil Saya, HP), "Komisi Otomatis"
  // (`incentive-rates`) dan "Skema (Arsip)" (`incentive-schemes`) → alias Target & Aturan, bagian "Komisi otomatis
  // (cara lama)" (hanya PT yang belum beralih ke Lembar Insentif). KA-9 — bagian itu kini tab "Skema & Tarif"
  // (`incentive-scheme`); kedua id lama menjadi aliasnya. Lihat `viewAliases.js`.
  "hr-kpi-hub": [
    // KM-T2 — Meja Insentif › Capaian: angka dasar insentif per sales per PT (hanya baca; `incentive.view`, margin
    // `incentive.view_margin`). Tab pertama hub (spesifikasi KM-T2 "Layar").
    { view: "incentive-capaian", label: "Capaian",               roles: ["admin", "manager", "finance"] },
    // KM-T3 — Meja Insentif › Lembar Insentif: dokumen keputusan (nominal diketik, angka dasar dipotret). Penyiap
    // `incentive.prepare` (admin · manajer · Finance · Admin Sales), pemutus `incentive.approve` (admin · manajer).
    { view: "incentive-sheets",  label: "Lembar Insentif",       roles: ["admin", "manager", "finance", "sales_admin"] },
    // KA-9 — Skema & Tarif: sumber insentif PT, tarif komisi Kategori → Artikel → Varian, pengali harga & capaian, batas
    // margin, akrual bulanan, simulasi (dulu bagian "Komisi otomatis (cara lama)" di Target & Aturan). Lihat
    // `sales_force.view` (katalog akses: modul Pengawasan Tim Sales & Kredit); alias `incentive-rates`/`incentive-schemes`.
    { view: "incentive-scheme",  label: "Skema & Tarif",         roles: ["admin", "manager", "finance"] },
    // KM-T1 — Meja Insentif: target per PT per jenis periode, komponen, definisi angka, pencocokan (`incentive.*`).
    // G7-L5 — target per sales dipisah dari aturannya (komponen, definisi angka, pencocokan); izin lihat sama.
    { view: "incentive-setup",   label: "Target Sales",          roles: ["admin", "manager", "finance"] },
    { view: "incentive-rules",   label: "Aturan Insentif",       roles: ["admin", "manager", "finance"], inheritsHiddenFrom: "incentive-setup" },
    { view: "cs-kpi",            label: "KPI Karyawan",          roles: ["admin", "manager"] },
  ],
  "analytics": [
    { view: "reports",           label: "Ringkasan",              roles: ["admin", "manager"] },
    // Fase 3 · P8 (D-11) — Margin & HPP = tab "Margin katalog" di Akuntansi & Pajak › Laporan › Profitabilitas & Margin
    // (alias `costing` → `profitability` {tab:"katalog"}).
    { view: "cs-bi-hrd",         label: "BI SDM",                roles: ["admin", "manager"] },
    // 2026-10 — dipindah dari grup Gudang: semua analitik di satu hub.
    { view: "cs-stock-analytics", label: "Analitik Stok",         roles: ["admin", "manager", "warehouse_admin"] },
  ],
  // FASE G-4 — Pusat Dokumen menjadi hub: daftar dokumen + Jejak Dokumen (relasi surat).
  "document-center": [
    { view: "document-center", label: "Daftar Dokumen",  roles: ["admin", "sales", "manager", "warehouse"] },
    { view: "doc-trace",       label: "Jejak Dokumen",   roles: ["admin", "sales", "manager", "warehouse"] },
    // G7-L7 — tab "Cetak PDF & Label" (`documents`) dilebur ke Daftar Dokumen: menu Lainnya › Buat label produk (alias viewAliases).
  ],
  // IA 2026-10 (B11) — dua dasbor keuangan dalam satu pintu. MN-T1 — "Beranda Keuangan": + Meja Keuangan sebagai tab
  // pertama "Meja Keuangan" (dulu menu lepas & butir Meja Peran). Finance lewat ROLE_NAV.
  "finance-tower": [
    { view: "finance-desk",      label: "Meja Keuangan",         roles: ["admin", "manager"] },
    // Meja gelombang 1 (R4) — tab Pantau Meja Keuangan (Pelacak SO, retur internal) sebagai tab hub saudara: meja yang
    // sudah menjadi tab hub tidak boleh punya tab Antrean/Pantau sendiri (tingkat ketiga, INV-UI-14).
    { view: "finance-desk-pantau", label: "Pantau",              roles: ["admin", "manager"] },
    // G3-A — id tab = id hub, jadi tab ini dulu ikut terbuka bersama hub (modul Piutang) walau layarnya menuntut
    // `accounting.view` (GET /finance/tower). `accessId` = syarat akses tab sendiri (`view_actions` server).
    { view: "finance-tower",     label: "Posisi",                roles: ["admin", "manager"], accessId: "finance-posisi" },
    { view: "bi-finance",        label: "Analisis",              roles: ["admin", "manager"] },
  ],
  // MN-T1 — Keuangan › Piutang (dulu satu layar + 4 entri Keuangan + 2 sub-tab CRM). Menagih = sales juga.
  "ar-aging": [
    { view: "ar-aging",          label: "Per Pelanggan",         roles: ["admin", "manager"] },
    { view: "collection-worklist", label: "Penagihan & Penerimaan", roles: ["admin", "manager", "sales"] },
    { view: "payment-plans",     label: "Rencana & Denda",       roles: ["admin", "manager"] },
    // Pembungkus Uang Muka Pelanggan + Saldo Kredit (CustomerCreditView); id lama = alias + rute cadangan.
    { view: "customer-credit",   label: "Titipan & Saldo Pelanggan", roles: ["admin", "manager"] },
    // CR-T5 — daftar kerja kredit enam antrean (`CreditDeskView`): tampil = `credit_profile.view` (katalog akses,
    // modul `ar`); tombol memutus = `credit_override.approve` / `credit_profile.approve`.
    { view: "credit-overrides",  label: "Kredit & Plafon",       roles: ["admin", "manager"] },
    // FASE G-9 — sales boleh MELAPOR & memantau (finance_case: view+create), tidak menutup kasus uang.
    { view: "finance-cases",     label: "Kasus",                 roles: ["admin", "manager", "sales"] },
  ],
  // MN-T1 — Akuntansi & Pajak › Tutup Buku (dulu tiga entri terpisah).
  "closing": [
    { view: "closing",           label: "Daftar Periksa & Tutup", roles: ["admin", "manager"] },
    { view: "period-unlock",     label: "Buka Periode",          roles: ["admin", "manager"] },
    { view: "posting-failures",  label: "Posting Gagal",         roles: ["admin", "manager"] },
  ],
  // IA 2026-10 (D1) — RFID jadi satu hub di grup Gudang (dulu grup sendiri, 4 menu).
  "rfid-hub": [
    // FIX-1 (K-B1-07 diputuskan) — manajer diberi menu RFID (baca; aksi dijaga izin server).
    { view: "cs-rfid-lokasi",    label: "Lokasi RFID",           roles: ["admin", "warehouse", "manager"] },
    { view: "cs-rfid-tags",      label: "Tag RFID",              roles: ["admin", "warehouse", "manager"] },
    { view: "cs-rfid-gate",      label: "Monitor Gerbang",       roles: ["admin", "warehouse", "manager"] },
  ],
  // ── PENGATURAN — KP-T9 (K-46): SEMBILAN hub berurutan menurut cara mengisi PT baru — PT → orang → persetujuan → aturan
  // per bagian → dokumen → sistem. Dulu (fase 3 · P2, P16-K1) 12 hub dengan tiga hub ber-tab tunggal dan enam layar wadah
  // ber-tab-dalam. Editor lama TETAP memakai view id-nya (deep link, notifikasi, katalog akses); hub yang hilang
  // (`settings-purchasing`, `settings-rnd`, `settings-masters`, `settings-notify`) = alias legacy (viewAliases.js).
  // Bagian layar wadah yang dinaikkan menjadi tab hub (`settings-pt-*`, `settings-accounts`, `settings-role-check`,
  // `settings-attendance-devices`, `settings-whatsapp`) merender komponen yang sama dengan prop `only` (AppViewRouter) dan
  // membawa `inheritsHiddenFrom`: tersembunyi bila id wadah lamanya ada di `hidden_views` peran (navigationConfig).
  // `roles` tiap tab = `roles` tab/bagian lamanya. `settings-config` = riwayat, kesehatan, kunci proses &
  // kebersihan data (Q6) — WAJIB di menu (audit_config_wiring).
  "settings-company": [
    // Bagian "Badan Usaha" dan "Kesiapan" layar Badan Usaha & Akses (`entities-access` = alias ke Profil PT).
    { view: "settings-pt-profile",   label: "Profil PT",     roles: ["admin", "manager"], inheritsHiddenFrom: "entities-access" },
    { view: "settings-pt-readiness", label: "Kesiapan PT",   roles: ["admin", "manager"], inheritsHiddenFrom: "entities-access" },
    // master BERLAPIS global → PT; jenis yang punya rumah domain tampil sebagai TAUTAN (D-01..D-04). Dulu hub Master Data.
    { view: "entity-masters",        label: "Master per PT", roles: ["admin", "manager"] },
  ],
  "settings-access": [
    // Bagian "Akun & Akses", "Peran & Hak Akses" (dulu juga alias tersembunyi `permission-matrix`), "Cek Peran".
    { view: "settings-accounts",   label: "Akun",              roles: ["admin", "manager"], inheritsHiddenFrom: "entities-access" },
    { view: "permission-matrix",   label: "Peran & Hak Akses", roles: ["admin", "manager"], inheritsHiddenFrom: "entities-access" },
    { view: "settings-role-check", label: "Cek Peran",         roles: ["admin", "manager"], inheritsHiddenFrom: "entities-access" },
    // G7-L6 — penempatan orang ke divisi R&D (dulu di bawah R&D & Desain); menulis tetap `rnd.manage_org`.
    { view: "settings-rnd-team",   label: "Tim R&D",           roles: ["admin", "manager"], inheritsHiddenFrom: "settings-cfg-rnd" },
  ],
  "settings-approval": [
    // D-04 — manajer membaca aturan (dulu lewat Master per PT); tombol ubah hanya bagi izin settings.manage.
    { view: "approval-rules",    label: "Aturan Persetujuan",    roles: ["admin", "manager"] },
    // G7-L6 — tab "Persetujuan R&D" (`rnd-divisions`) digabung ke Aturan Persetujuan (alias viewAliases).
    // Semua aturan yang memutuskan perlu-tidaknya persetujuan; pengingat & dokumen pindah ke Dokumen & Notifikasi.
    { view: "settings-cfg-approval", label: "Kapan Perlu Persetujuan", roles: ["admin", "manager"] },
    // KF-T6 — satu tabel aturan "pengaju tidak boleh memutuskan sendiri" per PT (GET /api/kontrol/aturan).
    { view: "settings-dual-control", label: "Kontrol dua orang", roles: ["admin", "manager"] },
  ],
  "settings-sales": [
    { view: "settings-cfg-sales", label: "Aturan Penjualan",     roles: ["admin", "manager"] },
    // MN-T1 — "Komisi & Insentif" pindah ke SDM › Kinerja & Insentif › Target & Aturan (view sama).
    // P16-K1 — dipindah dari hub Retur (sales_admin tetap lewat ROLE_NAV `return-policies` + `settings-sales`).
    { view: "return-policies",   label: "Kebijakan Retur",       roles: ["admin", "manager"] },
    { view: "amendment-reasons", label: "Alasan Koreksi",        roles: ["admin", "manager"] },
  ],
  "settings-warehouse": [
    { view: "settings-cfg-warehouse", label: "Aturan Gudang & Mutu", roles: ["admin", "manager"] },
    // 2026-10 — Profil SJ · Sample Uji OCR · Biaya OCR · Mode Penerimaan (dulu tab di Barang Masuk).
    { view: "settings-receiving-ocr", label: "Penerimaan Barang", roles: ["admin", "manager", "warehouse_admin"] },
    { view: "grade-master",      label: "Grade Mutu",            roles: ["admin", "manager", "md", "sales_admin", "warehouse_admin", "md_quality", "qc"] },
    // KP-T9 — dulu hub ber-tab tunggal Pembelian & Produksi dan R&D (`settings-purchasing`, `settings-rnd` = alias).
    { view: "settings-cfg-purchasing", label: "Aturan Pembelian & Makloon", roles: ["admin", "manager"] },
    // Aturan R&D (kelompok registri `rnd`); penempatan tim di Pengguna & Hak Akses › Tim R&D.
    { view: "settings-cfg-rnd",  label: "R&D & Desain",          roles: ["admin", "manager"] },
  ],
  "settings-finance": [
    { view: "settings-cfg-finance", label: "Aturan Keuangan & Pajak", roles: ["admin", "manager"] },
    { view: "gl-account-mappings", label: "Pemetaan Akun",       roles: ["admin", "manager", "finance"] },
    // D-02 — satu editor kategori (lapis global → PT + pemilih akun COA).
    { view: "expense-categories", label: "Kategori Beban",        roles: ["admin", "manager"] },
    { view: "bank-recon-rules",  label: "Bank",                  roles: ["admin", "manager"] },
    // G7-L4 — dua alat pindah saldo sekali per PT (Kas & Bank 1 Tugas 6; Kas & Bank 4 Tugas 4b), dulu di Kas & Bank dan Buku
    // Besar. Syarat server tetap `accounting.manage` (`VIEW_ACTION_REQUIREMENTS`), jadi peran Akuntansi tanpa Kas & Bank
    // tetap sampai ke sini (keputusan pemilik B12).
    { view: "kas-per-rekening",  label: "Akun per Rekening",     roles: ["admin", "manager", "finance"] },
    { view: "uang-muka-pemasok", label: "Uang Muka Pemasok",     roles: ["admin", "manager", "finance"] },
  ],
  "settings-hr": [
    { view: "settings-cfg-hr",   label: "Aturan SDM & Penggajian", roles: ["admin", "manager"] },
    { view: "hr-attendance-setup", label: "Shift & Lokasi Absen", roles: ["admin", "manager"] },
    // Bagian "Mesin absen" layar Perangkat (D-29). Juga ikut tersembunyi bila Shift & Lokasi Absen disembunyikan — gerbang
    // bagian itu di layar lama (`DevicesView`) memakai id `hr-attendance-setup`.
    { view: "settings-attendance-devices", label: "Mesin Absen", roles: ["admin", "manager"], inheritsHiddenFrom: ["settings-devices", "hr-attendance-setup"] },
    // PY-T3 — hari libur PT (jenis hari lembur, hari kerja untuk prorata & potongan); diisi pemilik, tanpa isi awal.
    { view: "hr-holidays", label: "Kalender Libur", roles: ["admin", "manager"] },
  ],
  "settings-documents": [
    // D-01 — Template PDF + Template Dokumen Dasar digabung (alias `doc-templates-basic` → tab "dasar").
    // Tab "Desainer PDF" di dalam layar tetap khusus admin; hak tulis dijaga server (izin `template`).
    { view: "pdf-templates",     label: "Template Dokumen",      roles: ["admin", "manager"] },
    // KP-T9 — bagian "Job Terjadwal" + "Riwayat Eksekusi" layar Penjadwal & Notifikasi (dulu hub `settings-notify`).
    { view: "scheduler",         label: "Pengingat Otomatis",    roles: ["admin", "manager"] },
    { view: "settings-whatsapp", label: "WhatsApp",              roles: ["admin", "manager"], inheritsHiddenFrom: "scheduler" },
    // KP-T5 — format nomor dokumen per jenis per PT (GET /api/doc-numbering = settings.view; ubah settings.manage).
    { view: "settings-doc-numbering", label: "Penomoran Dokumen", roles: ["admin", "manager"] },
    // G7-L6 — kelompok registri "Pengingat & dokumen" (dulu menumpang di Persetujuan).
    { view: "settings-cfg-documents", label: "Aturan Pengingat & Dokumen", roles: ["admin", "manager"], inheritsHiddenFrom: "settings-cfg-approval" },
  ],
  "settings-system": [
    { view: "admin",             label: "Integrasi & Audit",     roles: ["admin"] },
    // Bagian "RFID" layar Perangkat (D-29; alias `cs-rfid-devices`). Khusus admin seperti bagian RFID dulu (gerbang
    // `roleCanSee(["admin"], role, "cs-rfid-devices")`); peran kustom lewat modul Operasi Gudang / Perangkat.
    { view: "settings-devices",  label: "Perangkat RFID",        roles: ["admin"], inheritsHiddenFrom: "cs-rfid-devices" },
    { view: "domain-registry",   label: "Kamus Aturan Kain",     roles: ["admin", "manager"] },
    { view: "client-dataset-import", label: "Impor Data Awal",   roles: ["admin"] },
    { view: "settings-cfg-system", label: "AI & Tampilan",       roles: ["admin", "manager"] },
    // Q6 — riwayat, kesehatan, kunci proses, kebersihan data, dan daftar semua pengaturan. G7-L6 — mencarinya lewat
    // kotak cari di atas semua halaman Pengaturan (`features/settings/cari/PengaturanCari.jsx`), jadi tab ini bernama isinya.
    { view: "settings-config",   label: "Riwayat & Kesehatan", roles: ["admin", "manager"] },
  ],
};
