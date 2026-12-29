// Fase 3 · P1 — UJI JANGKAUAN PERAN berbaseline (rencana fase 3 §0 & §1.1).
//
// Penggabungan layar duplikat (P2–P8) TIDAK boleh membuat peran bawaan kehilangan layar, dan TIDAK boleh diam-diam
// membuka layar baru. Baseline `fixtures/role_reach_baseline.json` dibuat dari konfigurasi SEBELUM fase 3 (HEAD
// b2c092e): untuk tiap peran, setiap id alamat (`?view=<id>`: view tab, id menu/hub, beranda, nama lama) → layar
// tempat ia mendarat. JANGAN membuat ulang baseline dari konfigurasi baru — itu menghapus bukti.
//
// Aturan:
//  1. Setiap id yang dulu sampai MASIH sampai, ke layar yang sama atau ke layar utama alias-nya (registri alias).
//  2. Tidak ada layar tujuan BARU untuk sebuah peran, kecuali tercatat di ROLE_REACH_ADDITIONS (tabel §6 rencana
//     fase 3 — diisi P8/P2 saat aktivasi, satu baris per keputusan).
import baseline from "./fixtures/role_reach_baseline.json";
import { HUB_TABS, NAV_STRUCTURE, ROLE_HOME_REGISTRY, resolveDeepLinkTarget } from "../navigationConfig";
import { ROLE_IDS } from "../roles";
import { aliasTarget, listAliases } from "../viewAliases";

/** Penambahan jangkauan yang SAH: { peran: ["view", …] } + alasan di komentar (rujuk D-xx / §6). */
// Fase 3 · P2 (P16-K1) — layar Pengaturan per domain = Pusat Pengaturan yang DIKUNCI ke kelompok registrinya (fungsi
// yang sudah dimiliki admin/manajer lewat `settings-config`, kini juga di menu domainnya) + Koreksi Harga (dulu tab
// Pusat Pengaturan; manajer: pratinjau dampak saja, server product.view).
const P2_SETTINGS_VIEWS = [
  "settings-cfg-approval", "settings-cfg-sales", "settings-cfg-warehouse", "settings-cfg-purchasing",
  "settings-cfg-finance", "settings-cfg-hr", "settings-cfg-rnd", "settings-cfg-documents", "settings-cfg-notify",
  "settings-cfg-system", "price-corrections",
];
// Fase 3 · P8 (D-23) — tab tersembunyi Master Pembelian › "Harga Internal Antar-PT" (`supplier-internal-prices`, peran =
// peran Kontrak; layar = InternalPricesView). Id layar BARU untuk fungsi yang dulu ada di Kontrak (tab Harga Internal +
// "Isi massal"). Gudang tidak mendapatkannya: menu Master Pembelian memang tertutup untuk gudang (tanpa saudara tab).
const P8_SUPPLIER_INTERNAL = ["supplier-internal-prices"];
// KF-T6 — tab Pengaturan › Persetujuan › Kontrol dua orang (baca `settings.view`; ubah `settings.manage`).
const KFT6_DUAL_CONTROL = ["settings-dual-control"];
// MN-T1 — id layar BARU untuk layar yang SUDAH ADA: empat sub-tab CRM & Pelanggan kini tab hub sendiri (komponen sama;
// dulu terjangkau sebagai isi `customers-crm`): Penagihan & Penerimaan, Kredit & Plafon (Keuangan › Piutang), Kinerja
// Sales, Skema (Arsip) (SDM › Kinerja & Insentif). Peran mendapatkannya sesuai kolom "Peran bawaan" tabel MN-T1.
// KP-T5 — tab Pengaturan › Dokumen & Notifikasi › Penomoran Dokumen (baca `settings.view`; ubah `settings.manage`).
const KPT5_DOC_NUMBERING = ["settings-doc-numbering"];
const MNT1_CRM_TABS = ["collection-worklist", "credit-overrides", "sales-performance", "incentive-schemes"];
// PK-28 (IV-03) — layar BARU Keuangan › Hutang › GR/IR (Diterima Belum Ditagih): admin, manajer, Finance (vendor_bill.view).
const PK28_GRIR = ["gr-ir"];
// PK-22 (FY-07) — layar BARU SDM › Penggajian › Setoran Kewajiban (tab ketiga hub Penggajian): admin, manajer.
const PK22_SETORAN = ["hr-payroll-remittances"];
// KM-T1 — layar BARU SDM › Kinerja & Insentif › Target & Aturan (Meja Insentif; `incentive.view`): admin, manajer, Finance.
const KMT1_TARGET_ATURAN = ["incentive-setup", "incentive-rules"];   // G7-L5 — aturan punya tab sendiri, izin sama
// KM-T2 — layar BARU SDM › Kinerja & Insentif › Capaian (Meja Insentif; `incentive.view`): admin, manajer, Finance.
const KMT2_CAPAIAN = ["incentive-capaian"];
// KM-T3 — layar BARU SDM › Kinerja & Insentif › Lembar Insentif (penyiap `incentive.prepare`: admin, manajer, Finance,
// Admin Sales; pemutus `incentive.approve`: admin, manajer).
const KMT3_LEMBAR = ["incentive-sheets"];
// PY-T1 (K-37) — layar BARU SDM › Penggajian › Komponen & Masukan (tab hub Penggajian): admin, manajer.
const PYT1_KOMPONEN = ["hr-pay-components", "hr-pay-inputs"];   // G7-L5 — masukan bulanan punya tab sendiri, izin sama
// PM-T4 (K-36) — layar BARU Keuangan › Kas & Bank › Titipan Sales (setoran titipan tunai; `cash_holding.approve`): admin,
// manajer, Finance.
const PMT4_TITIPAN = ["cash-holdings"];
// PY-T4 (K-41) — Finance mendapat SDM › Penggajian › Setoran & Pajak (`payroll.pay`: bayar gaji, setor BPJS/PPh 21);
// tab lain hub Penggajian tetap admin & manajer.
const PYT4_SETORAN_FINANCE = ["hr-payroll-remittances"];
// K-SDM-01 (pemilik 17 Nov 2026: "SDM/HR itu dipegang finance juga") — Finance mendapat layar SDM yang SUDAH ADA:
// Karyawan, Presensi, Cuti & Izin, Lembur, Proses Gaji (+ alias Cari slip), Komponen & Masukan, dan Pengaturan › SDM
// (Aturan SDM & Penggajian, Shift & Lokasi Absen, Kalender Libur). Izin `permissions_config.KSDM01_DEFAULT_PAIRS`.
const KSDM01_SDM_FINANCE = ["hr-employees", "hr-attendance", "hr-leave", "hr-overtime", "hr-payroll-runs",
  "hr-pay-components", "hr-pay-inputs", "settings-cfg-hr", "hr-attendance-setup", "hr-holidays"];
// PY-T3 — layar BARU Pengaturan › SDM › Kalender Libur (tab hub SDM; lihat `hr.view`, ubah `hr.manage_attendance`): admin, manajer.
const PYT3_LIBUR = ["hr-holidays"];
// KP-T9 — id layar BARU untuk bagian layar yang SUDAH ADA: layar wadah Badan Usaha & Akses, Perangkat, dan Penjadwal &
// Notifikasi dibuka satu bagian per tab hub (komponen sama, prop `only`). `settings-pt-profile` = tujuan alias
// `entities-access` (sudah di baseline). Manajer: Peran & Hak Akses / Cek Peran hanya tampil menurut rancangan menu — izin
// server (tanpa `permission`) menyembunyikannya (serverAccessReach.test.js); Perangkat RFID tetap khusus admin.
const KPT9_PART_TABS = ["settings-pt-readiness", "settings-accounts", "settings-role-check", "settings-attendance-devices",
  "settings-whatsapp"];
// S5 (pelatihan keuangan 18 Nov, permintaan pemilik "hutang piutang per pihak") — layar BARU Keuangan › Hutang › Hutang
// per Pemasok (`vendor_bill.view`; bayar = `vendor_bill.pay`/`contra_bon.pay`): admin, manajer, Finance.
const S5_HUTANG_PEMASOK = ["ap-by-supplier"];
// Meja gelombang 1 (R4, spek 2026-11-25 §5.1) — layar BARU Keuangan › Beranda Keuangan › Pantau: tab Pantau Meja Keuangan
// (kartu retur internal + Pelacak SO, dulu di atas antreannya) sebagai tab hub saudara: admin, manajer (Finance mewarisi).
const MEJA1_PANTAU_KEUANGAN = ["finance-desk-pantau"];
// Kas & Bank 1 (Tugas 6) — layar BARU Keuangan › Kas & Bank › Pindah Dana (`cash.*`) dan tab tersembunyi Akun per rekening
// (alat pindah saldo, `accounting.manage`; dibuka dari Rekening & Saldo): admin, manajer (Finance mewarisi manajer).
const KB1_KAS_BANK = ["fund-transfers", "kas-per-rekening"];
// Kas & Bank 3 (Tugas 4b) — tab tersembunyi BARU Keuangan › Kas & Bank › Opname Kas (`cash.*`; dibuka dari Rekening & Saldo,
// Meja Keuangan, Pusat Persetujuan): admin, manajer (Finance mewarisi manajer).
const KB3_OPNAME = ["cash-counts"];
// Kas & Bank 4 (Tugas 4b) — tab tersembunyi BARU Keuangan › Kas & Bank › Pindah saldo uang muka pemasok (`accounting.manage`;
// dibuka dari Kas Kecil › Uang muka terbuka, Pusat Persetujuan, Posting Gagal): admin, manajer (Finance mewarisi manajer).
const KB4_UANG_MUKA = ["uang-muka-pemasok"];
// G5-D (MK-5, tambahan pemilik 3 + O12-2) — tab BARU Gudang › Stok & ATP › Perkiraan Hasil Jadi (`makloon_estimate.view`;
// HPP disamarkan tanpa nominal harga pokok): admin, manajer (Finance mewarisi), sales (+ Admin Sales), gudang (+ Admin
// Gudang), MD; dan tab BARU Pembelian › Master Pembelian › Aturan Hasil Makloon (lihat `makloon.view`/`makloon_order.view`,
// ubah `makloon.configure`): admin, manajer (hub Master Pembelian hanya admin & manajer).
const G5D_PERKIRAAN = ["makloon-estimate"];
const G5D_ATURAN = ["makloon-yield-rules"];
// G2-F (tambahan pemilik 4, 29 Nov) — tab BARU Gudang › Stok & ATP › Stok di Mitra (`makloon_order.view`; nilai butuh
// `costing.view`): admin, manajer (Finance mewarisi), gudang (+ Admin Gudang mewarisi), MD (hub Stok & ATP hanya tab ini).
const G2F_STOK_MITRA = ["makloon-wip"];
// G4-E (N2-b, 29 Nov) — tab BARU Penjualan › Pesanan › Penjualan Saya (`order.view`; retur + `sales_return.view`): admin, manajer
// (Finance mewarisi), sales (Admin Sales mewarisi sales). Admin Sample mencabutnya (sama dengan Keep & Pending).
const G4E_PENJUALAN_SAYA = ["my-sales"];
// G5-A — menu BARU Penjualan › Dasbor Penjualan (`sales_dashboard.view`; menggantikan tab "Dasbor & Analitik" di Pesanan):
// admin, manajer (Finance mewarisi), sales (Admin Sales mewarisi sales). Sales hanya melihat bagian penjualannya (server).
const G5A_DASBOR = ["sales-dashboard"];
// G8-A — tab BARU Penjualan › Pelanggan › E-katalog (`ekatalog.view`; sales hanya katalognya sendiri): admin, manajer (Finance
// mewarisi), sales (Admin Sales mewarisi sales). Admin Sample tidak memegang izinnya dan mencabut tabnya.
const G8A_EKATALOG = ["ekatalog"];
// G5-B — menu BARU Penjualan › Sorotan Etalase (`etalase.view`): admin, manajer (Finance mewarisi), dan MD.
const G5B_ETALASE = ["etalase"];
// G4-C (VB-1, F2/F3) — tab BARU Keuangan › Hutang › Vendor Non-produk (`vendor_biaya.view`): admin, manajer, Finance.
const G4C_VENDOR_BIAYA = ["expense-vendors"];
// G6-A (VB-3) — tab BARU Keuangan › Hutang › Tagihan Berulang (`expense_bill.view`) dan Akuntansi › Buku Besar › Jurnal
// Berulang (`accounting.view`): admin, manajer (Finance mewarisi).
const G6A_BERULANG = ["recurring-bills", "recurring-journals"];
// PLB-T12 (pelanggan/toko Tahap 2, spec §6.8) — tab BARU CRM & Pelanggan › Pergerakan Pelanggan (`customer.view`; sales
// hanya cakupannya sendiri): admin, manajer (Finance mewarisi), sales (Admin Sales mewarisi sales).
const PLB12_PERGERAKAN = ["customers-movement"];
// BSK-T9 — tab BARU Gudang › Stok & ATP › Barang BS (`bs.view`; nilai butuh `costing.view`): admin, manajer (Finance mewarisi),
// gudang (+ Admin Gudang mewarisi), sales (+ Admin Sales mewarisi) — peran tab di hubTabs.
const BSK9_BARANG_BS = ["stock-bs"];
// STOK-1 (W10, 29 Des) — tab BARU Gudang › Stok Barang › Roll: daftar roll yang pindah dari Operasi Gudang, pembacanya sama (admin, manajer, gudang + Admin Gudang).
const STOK1_ROLL = ["stock-rolls"];
// RQC-T13 — tab BARU hub Retur: Kiriman ke Rancamalang (`wms.scan` / `sales_return.update`: admin, manajer, sales, Admin Sales,
// gudang + Admin Gudang) dan Klaim Pemasok (`sales_return.view`: admin, manajer, sales, Admin Sales; Finance mewarisi manajer).
const RQC13_KIRIMAN = ["return-manifests"];
const RQC13_KLAIM = ["return-claims"];
// G7-L6 — Tim R&D (penempatan orang ke divisi) jadi tab sendiri; dulu bagian "tim" di bawah Aturan R&D & Desain.
const G7L6_TIM_RND = ["settings-rnd-team"];
// G7-L5 — tab Pajak › Pencocokan PPN (dulu tab di dalam Faktur Keluaran, `tax_invoice.view`): pemegang Faktur Keluaran.
const G7L5_PENCOCOKAN = ["tax-output-recon"];
// G7-L1 — Kunjungan Sales untuk Admin Sales: layar yang sudah ada, kini cukup `customer.view` (dulu butuh izin SDM).
const G7L1_KUNJUNGAN = ["hr-visits"];
// G7-L1 — Prospek dan Interaksi: dulu tab di dalam layar Pelanggan (`customers-crm`), kini tab hub sendiri; pemegangnya sama.
const G7L1_CRM = ["crm-leads", "crm-interactions"];
// GUDANG-1 (U08) — tab BARU Akuntansi › Buku Besar › Harga Pokok Stok (`costing.view`): admin, manajer (Finance mewarisi).
const GUDANG1_HARGA_POKOK = ["stock-cost"];
export const ROLE_REACH_ADDITIONS = {
  admin: [...STOK1_ROLL, ...P2_SETTINGS_VIEWS, ...P8_SUPPLIER_INTERNAL, ...KFT6_DUAL_CONTROL, ...KPT5_DOC_NUMBERING, ...MNT1_CRM_TABS,
    ...KPT9_PART_TABS, ...PK28_GRIR, ...PK22_SETORAN, ...KMT1_TARGET_ATURAN, ...KMT2_CAPAIAN, ...PYT1_KOMPONEN, ...PMT4_TITIPAN, ...PYT3_LIBUR,
    ...KMT3_LEMBAR, ...S5_HUTANG_PEMASOK, ...MEJA1_PANTAU_KEUANGAN, ...KB1_KAS_BANK, ...KB3_OPNAME, ...KB4_UANG_MUKA,
    ...G2F_STOK_MITRA, ...G4E_PENJUALAN_SAYA, ...G5A_DASBOR, ...G8A_EKATALOG, ...G5B_ETALASE, ...G5D_PERKIRAAN, ...G5D_ATURAN, ...G4C_VENDOR_BIAYA, ...G6A_BERULANG, ...GUDANG1_HARGA_POKOK,
    ...PLB12_PERGERAKAN, ...BSK9_BARANG_BS, ...RQC13_KIRIMAN, ...RQC13_KLAIM, ...G7L6_TIM_RND, ...G7L5_PENCOCOKAN, ...G7L1_CRM],
  manager: [...STOK1_ROLL, ...P2_SETTINGS_VIEWS, ...P8_SUPPLIER_INTERNAL, ...KFT6_DUAL_CONTROL, ...KPT5_DOC_NUMBERING, ...MNT1_CRM_TABS,
    ...KPT9_PART_TABS, ...PK28_GRIR, ...PK22_SETORAN, ...KMT1_TARGET_ATURAN, ...KMT2_CAPAIAN, ...PYT1_KOMPONEN, ...PMT4_TITIPAN, ...PYT3_LIBUR,
    ...KMT3_LEMBAR, ...S5_HUTANG_PEMASOK, ...MEJA1_PANTAU_KEUANGAN, ...KB1_KAS_BANK, ...KB3_OPNAME, ...KB4_UANG_MUKA,
    ...G2F_STOK_MITRA, ...G4E_PENJUALAN_SAYA, ...G5A_DASBOR, ...G8A_EKATALOG, ...G5B_ETALASE, ...G5D_PERKIRAAN, ...G5D_ATURAN, ...G4C_VENDOR_BIAYA, ...G6A_BERULANG, ...GUDANG1_HARGA_POKOK,
    ...PLB12_PERGERAKAN, ...BSK9_BARANG_BS, ...RQC13_KIRIMAN, ...RQC13_KLAIM, ...G7L6_TIM_RND, ...G7L5_PENCOCOKAN, ...G7L1_CRM,
    "finance-desk",       // MN-T1 — Beranda Keuangan › Perlu Tindakan (Meja Finance; manajer memegang payment_variance.decide)
    "approval-rules",     // D-04 — manajer membaca aturan (dulu lewat Master per Badan Usaha), tulis tetap settings.manage
    "pdf-templates",      // D-01 — tab "Kop & tata letak dasar" (dulu Master per BU kind document-templates); Desainer PDF tetap admin
    "settings-devices",   // D-29 — tab Mesin absen (dulu Shift & Geofence › Perangkat); KP-T9: kini settings-attendance-devices
    // FIX-1 (K-B1-07, keputusan 9 Nov — audit B1 UI-20/B1b UI-57) — manajer mendapat menu RFID (baca) termasuk
    // Monitor Gerbang (operasional gate U300). Sapu RFID di Stock Opname tetap tertutup (D-15).
    "cs-rfid-lokasi", "cs-rfid-tags", "cs-rfid-gate",
  ],
  // Fase 3 · P8 (D-22) — Kinerja Mitra Makloon: gudang dulu melihat skor mitra di Klaim Selisih Makloon. Admin Gudang
  // mewarisi menu gudang (ROLE_NAV inherit "warehouse"), jadi ikut — bukan keputusan terpisah.
  // FIX-4 (K-B4-07 · K-B3b-04, 9 Nov) — petugas gudang boleh mengunduh daftar gudang; unduhan > 50.000 baris
  // menjadi job yang diambil di Pusat Export (dataset dibatasi daftar putih gudang di server).
  warehouse: [...STOK1_ROLL, "makloon-claim-recap", "export-center", ...G2F_STOK_MITRA, ...G5D_PERKIRAAN, ...BSK9_BARANG_BS, ...RQC13_KIRIMAN],
  warehouse_admin: [...STOK1_ROLL, "makloon-claim-recap", ...G2F_STOK_MITRA, ...G5D_PERKIRAAN, ...BSK9_BARANG_BS, ...RQC13_KIRIMAN],
  // MN-T1 (IA-06) — "Kasus Keuangan" mencantumkan sales (izin finance_case.view/create) tetapi grup induknya hanya admin &
  // manajer → sales tidak pernah melihatnya; kini grup Keuangan memuat sales. + Penagihan & Penerimaan dan Kinerja Sales
  // (dulu sub-tab CRM; Admin Sales mewarisi menu sales).
  // MP-T4a (K-66, pemilik 16 Nov) — MD mencatat kain diteruskan langsung mitra → mitra (`makloon_order.forward`) dan
  // MP-T5c (K-77) MD membeli bahan: tab Pembelian › Order Makloon untuk MD (layar sudah ada; izin baca sudah dipegang).
  // PP-08 (A13, pemilik 28 Des) — MD mendapat menu Harga per PT: satu-satunya tempat mengganti harga jual (`pricelist.manage` sudah dipegangnya).
  // STOK-1 (W10) — MD melihat layar Stok (di komputer dulu hanya Stok di Mitra; di HP sudah ada).
  md: ["inventory-board", "pricelist", "makloon-orders", ...G2F_STOK_MITRA, ...G5D_PERKIRAAN, ...G5B_ETALASE],
  sales: ["finance-cases", "collection-worklist", "sales-performance", ...G7L1_CRM, ...G4E_PENJUALAN_SAYA, ...G5A_DASBOR, ...G8A_EKATALOG, ...G5D_PERKIRAAN,
    ...PLB12_PERGERAKAN, ...BSK9_BARANG_BS, ...RQC13_KIRIMAN, ...RQC13_KLAIM],
  sales_admin: ["finance-cases", "collection-worklist", "sales-performance", ...G7L1_KUNJUNGAN, ...G7L1_CRM, ...KMT3_LEMBAR, ...G4E_PENJUALAN_SAYA, ...G5A_DASBOR, ...G8A_EKATALOG,
    ...G5D_PERKIRAAN, ...PLB12_PERGERAKAN, ...BSK9_BARANG_BS, ...RQC13_KIRIMAN, ...RQC13_KLAIM],
  // MN-T1 — menu Finance mengikuti izin bawaannya (UX-17): Rekening & Saldo dan Rekonsiliasi (K-09: ya; izin `cash`),
  // Kas Kecil (izin `cash_advance` sudah dipegang), Buku Besar lihat saja (K-09; `accounting.view`), Hutang lihat &
  // bayar (K-17), Analisis/BI Keuangan (`accounting.view`), Pemetaan Akun (IA-06; `gl_mapping.view/update`), dan dua tab
  // Piutang yang dulu sub-tab CRM (Penagihan & Penerimaan; Kredit & Plafon tanpa hak memutus).
  finance: ["bank-accounts", "bank-reconciliation", "petty-cash", "general-ledger", "chart-of-accounts",
    "vendor-bills", "contra-bons", "bi-finance", "gl-account-mappings", "collection-worklist", "credit-overrides",
    ...PK28_GRIR, ...KMT1_TARGET_ATURAN, ...KMT2_CAPAIAN, ...PMT4_TITIPAN, ...PYT4_SETORAN_FINANCE, ...KMT3_LEMBAR,
    ...KSDM01_SDM_FINANCE, ...S5_HUTANG_PEMASOK, ...G7L5_PENCOCOKAN],
};
// G4-E (N5-1, 29 Nov) — layar BARU Tugas Saya (`todo-tasks`): `task.view/create` bawaan SEMUA peran bawaan. G8-B — dilebur ke Kotak
// Kerja (`my-desk`), jadi `my-desk` kini milik semua peran bawaan dan `todo-tasks` alias ke sana.
for (const r of ["admin", "manager", "sales", "sales_admin", "finance", "md", "warehouse", "warehouse_admin", "designer", "driver",
  "sample_admin", "md_quality", "qc"]) {
  ROLE_REACH_ADDITIONS[r] = [...(ROLE_REACH_ADDITIONS[r] || []), "todo-tasks", "my-desk"];
}
/** K-FIN-01 (pemilik 17 Nov 2026 malam: "untuk sekarang finance juga memiliki akses yang sama dengan manager dan jangan
 *  dipisah") — peran yang jangkauannya BOLEH bertambah sebesar seluruh jangkauan peran lain (dihitung, bukan daftar:
 *  layar baru Manajer ikut). `ROLE_NAV.finance.inherit = "manager"`. Uji `kfin01FinanceSetaraManajer.test.js` menjaga
 *  arah sebaliknya (semua layar Manajer sampai untuk Finance). */
export const ROLE_REACH_SAME_AS = { finance: "manager" };
/** Id MENU/HUB yang kini mendarat di tab pertama LAIN di hub yang sama (urutan/isi tab baru), sementara layar lamanya tetap
 *  terjangkau (diperiksa): { peran: { id: "view baru" } } + alasan.
 *  · MN-T1 — SDM › Kinerja & Insentif: tab pertama kini Kinerja Sales (urutan tabel MN-T1); KPI Karyawan tetap tab hub.
 *  · MN-T1 — Kas & Bank untuk Finance: kini memuat Rekening & Saldo (K-09) sebagai tab pertama; Transaksi Kas tetap.
 *  · KM-T2 — SDM › Kinerja & Insentif: tab pertama kini Capaian (spesifikasi KM-T2 "Layar"); Kinerja Sales tetap tab hub.
 *  · U-17 — Keuangan › Hutang: tab pertama kini Per Pemasok, kembaran Piutang › Per Pelanggan; Tagihan tetap tab hub. */
export const ROLE_REACH_RELANDED = {
  admin: { "hr-kpi-hub": "incentive-capaian", "accounts-payable": "ap-by-supplier" },
  manager: { "hr-kpi-hub": "incentive-capaian", "accounts-payable": "ap-by-supplier" },
  // K-FIN-01 — hub yang dulu hanya berisi satu tab Finance kini mendarat di tab pertama Manajer; tab lamanya tetap.
  finance: { "cash-bank": "bank-accounts", "products-pricing": "md-products", "wms-operations": "operations" },
};
/** Pencabutan jangkauan yang SAH (layar yang server-nya menolak peran itu): { peran: ["id", …] } + alasan. */
// FIX-1 dulu mencabut "Meja Saya" dari Admin Gudang & Admin Sales karena server menolak kedua peran; G8-B mengembalikannya sebagai
// Kotak Kerja (`/api/kerja/kotak` melayani semua peran), jadi tidak ada pencabutan yang tersisa.
export const ROLE_REACH_REMOVALS = {};

function universe() {
  const ids = new Set(baseline.universe);
  Object.values(HUB_TABS).flat().forEach((t) => ids.add(t.view));
  NAV_STRUCTURE.forEach((e) => {
    if (e.type === "standalone") { ids.add(e.id); if (e.view) ids.add(e.view); if (e.hub) ids.add(e.hub); }
    else {
      ids.add(e.groupId);
      (e.items || []).forEach((i) => { if (i.type === "heading") return; ids.add(i.id); if (i.view) ids.add(i.view); if (i.hub) ids.add(i.hub); });
    }
  });
  Object.values(ROLE_HOME_REGISTRY).forEach((h) => { ids.add(h.view); ids.add(h.navId); });
  listAliases().forEach((a) => ids.add(a.from));
  return [...ids].filter(Boolean).sort();
}

const BUILTIN = ROLE_IDS.filter((r) => !String(r).startsWith("cr_") && r !== "__preview");

test("baseline mencakup semua peran bawaan (peran bawaan baru = baseline baru yang disengaja)", () => {
  expect(BUILTIN.filter((r) => !baseline.roles[r])).toEqual([]);
});

test("bukti-merah: mencabut peran dari sebuah tab TERDETEKSI sebagai jangkauan hilang", () => {
  const tab = HUB_TABS["sales-orders"].find((t) => t.view === "keep-pending");
  const roles = tab.roles;
  tab.roles = ["admin"];
  try {
    expect(baseline.roles.sales["keep-pending"]).toBe("keep-pending");
    expect(resolveDeepLinkTarget("keep-pending", "sales")).toBeNull();
  } finally { tab.roles = roles; }
  expect(resolveDeepLinkTarget("keep-pending", "sales")).toMatchObject({ view: "keep-pending" });
});

describe.each(BUILTIN)("peran %s", (role) => {
  test("setiap alamat yang dulu sampai, masih sampai ke layar yang sama / layar utama aliasnya", () => {
    const lost = [];
    const removed = new Set(ROLE_REACH_REMOVALS[role] || []);
    const relanded = ROLE_REACH_RELANDED[role] || {};
    for (const [id, view] of Object.entries(baseline.roles[role] || {})) {
      if (removed.has(id)) continue;
      const t = resolveDeepLinkTarget(id, role);
      if (relanded[id]) {   // MN-T1 — mendarat di tab baru yang tercatat, DAN layar lamanya tetap terjangkau
        if (t?.view !== relanded[id] || resolveDeepLinkTarget(view, role)?.view !== view) lost.push(`${id} → ${t?.view} (tercatat ${relanded[id]}; ${view} tetap?)`);
        continue;
      }
      const ok = new Set([view, aliasTarget(view), aliasTarget(id)]);
      if (!t) lost.push(`${id} → (tidak sampai; dulu ${view})`);
      else if (!ok.has(t.view)) lost.push(`${id} → ${t.view} (dulu ${view})`);
    }
    expect(lost).toEqual([]);
  });

  test("tidak ada layar tujuan BARU selain penambahan tercatat", () => {
    const before = new Set(Object.values(baseline.roles[role] || {}).map(aliasTarget));
    const allowed = new Set(ROLE_REACH_ADDITIONS[role] || []);
    const peer = ROLE_REACH_SAME_AS[role];   // K-FIN-01
    if (peer) for (const id of universe()) { const t = resolveDeepLinkTarget(id, peer); if (t) allowed.add(t.view); }
    const extra = [];
    for (const id of universe()) {
      const t = resolveDeepLinkTarget(id, role);
      if (t && !before.has(t.view) && !allowed.has(t.view)) extra.push(`${id} → ${t.view}`);
    }
    expect(extra).toEqual([]);
  });
});
