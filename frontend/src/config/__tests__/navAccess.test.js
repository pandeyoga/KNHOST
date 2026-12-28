// FE-03 (review 2026-10-20) — menu peran kustom mengikuti katalog modul + struktur menu terbaru.
// Fixture dihasilkan dari backend (`backend/tests/fe03_access_fixture.py`); tes backend
// `test_fe03_access_catalog.py` menjaga fixture tetap sama dengan katalog.
import fixture from "./fixtures/access_nav_fixture.json";
import { buildNavGroups, hubTabsForRole, resolveDeepLinkTarget } from "../navigationConfig";
import { registerDynamicRoles, setPreviewRoleNav } from "../roles";

const menu = (role) => {
  const out = {};
  for (const g of buildNavGroups(role, { showComingSoon: false })) {
    const items = g.type === "group" ? g.items : [g];
    out[g.groupId || g.id] = Object.fromEntries(items.map((it) => [it.id, it.hub ? hubTabsForRole(it.hub, role).map((t) => t.view) : []]));
  }
  return out;
};

beforeAll(() => {
  registerDynamicRoles([...fixture,
    { id: "cr_interco_hide_akuntansi", label: "x", custom: true, base_role: "",
      nav: { add: fixture.find((r) => r.id === "cr_interco").nav.add, remove: ["akuntansi"] } }]);
});

// MN-T1 — Antar-PT pindah dari Akuntansi & Pajak ke grup Keuangan: induknya kini `keuangan` (katalog modul `interco`).
test("Interco penuh: induk Keuangan muncul dengan transaksi Interco + Retur Antar-PT saja", () => {
  const m = menu("cr_interco");
  expect(Object.keys(m.keuangan)).toEqual(["interco-transactions"]);
  expect(m.akuntansi).toBeUndefined();
  expect(m["returns-hub"]["returns-hub"]).toEqual(["interco-returns"]);   // tab retur pelanggan/supplier tidak ikut
  expect(m.pembelian).toBeUndefined();                                     // hub Hutang tanpa tab = tidak jadi pintu mati
});

// MN-T1 — Buka Periode & Posting Gagal kini tab di hub Tutup Buku; Aset Tetap pindah ke Akuntansi & Pajak; modul ini juga
// membuka Beranda Keuangan › Posisi & Analisis dan Kas & Bank › Kas Kecil (chip Hutang reimburse = accounting.view).
test("Akuntansi penuh: Buku Besar, Tutup Buku (Buka Periode, Posting Gagal), Laporan, Aset Tetap", () => {
  const m = menu("cr_accounting");
  expect(Object.keys(m.akuntansi)).toEqual(["ledger", "closing", "fin-reports", "fixed-assets"]);
  expect(m.akuntansi.closing).toEqual(["closing", "period-unlock", "posting-failures"]);
  // G4-B T5 (keputusan pemilik B12) — modul Akuntansi membuka alat Akun per Rekening dari Buku Besar (tanpa Kas & Bank).
  // G6-A (VB-3) — + Jurnal Berulang (templat jurnal berulang, `accounting.view`).
  expect(m.akuntansi.ledger).toEqual(["general-ledger", "chart-of-accounts", "recurring-journals"]);
  expect(m.akuntansi["tax-hub"]).toBeUndefined();
  // G2-C2 (12-IZ-01, M43 b) — pintu Meja Keuangan = memegang salah satu izin antreannya; modul Akuntansi memegang izin
  // antrean Meja Keuangan, jadi Meja Keuangan (antrean + Pantau) ikut terbuka di hub Beranda Keuangan.
  expect(m.keuangan).toEqual({ "finance-tower": ["finance-desk", "finance-desk-pantau", "finance-tower", "bi-finance"],
    "cash-bank": ["petty-cash"] });
  expect(m["kas-aset"]).toBeUndefined();
});

test("Operasi Gudang penuh: tab Barang Masuk/Keluar & hub RFID; antrean QC di menu Kualitas", () => {
  const m = menu("cr_warehouse_ops");
  expect(m.gudang["wms-operations"]).toEqual(expect.arrayContaining(["operations", "goods-receipts", "wms-outbound"]));
  expect(m.gudang["wms-operations"]).not.toContain("qc-inspection");   // 23 Okt — pindah ke menu Kualitas
  expect(m["quality-hub"]["quality-hub"]).toEqual(["qc-inspection"]);
  expect(m.gudang["rfid-hub"].length).toBeGreaterThan(0);
});

test("QC kustom: menu Kualitas (antrean QC & SPK), tanpa Operasi Gudang", () => {
  const m = menu("cr_qc");
  expect(m["quality-hub"]["quality-hub"]).toEqual(["qc-inspection", "inspections"]);
  expect(m.gudang).toBeUndefined();
});

test("23 Okt — peran mutu bawaan bekerja di menu Kualitas (antrean & SPK)", () => {
  expect(menu("qc")["quality-hub"]["quality-hub"]).toEqual(["qc-inspection", "inspections"]);
  expect(menu("md_quality")["quality-hub"]["quality-hub"]).toEqual(["inspections"]);
  expect(menu("md")["quality-hub"]["quality-hub"]).toEqual(["inspections"]);
  expect(menu("warehouse")["quality-hub"]["quality-hub"]).toEqual(["qc-inspection", "inspections"]);
  expect(menu("sales")["quality-hub"]).toBeUndefined();
});

test("Turunan Manager tanpa Akuntansi: menu akuntansi dicabut, sisanya tetap", () => {
  const m = menu("cr_manager_no_accounting");
  ["closing", "period-unlock"].forEach((id) => expect((m.akuntansi || {})[id]).toBeUndefined());
  // GUDANG-1 (U08) — Buku Besar hanya memuat Harga Pokok Stok (modul HPP & Margin); jurnal dan bagan akun tetap tercabut.
  expect(m.akuntansi.ledger).toEqual(["stock-cost"]);
  // Fase 3 · P8 (D-11) — Margin & HPP (modul Laporan) kini tab katalog di Laporan › Profitabilitas: menu Laporan hanya
  // memuat Profitabilitas; laporan keuangan lain tetap tercabut bersama modul Akuntansi.
  expect(m.akuntansi["fin-reports"]).toEqual(["profitability"]);
  expect(m.keuangan["interco-transactions"]).toBeDefined();   // MN-T1 — Antar-PT di grup Keuangan
});

// Fase 3 · P8 — "Pengaturan" kini GRUP berisi kelompok (P16-K1): peran kustom mendapat kelompok dari modul domainnya.
// PR-T5 — modul Admin dipecah lima (Akun, Peran, Badan Usaha, Pusat Pengaturan, Penjadwal); id lama `admin` = alias kelimanya.
// Template Dokumen pindah ke modul Dokumen; Perangkat tetap milik Operasi Gudang, SDM, dan Perangkat (PR-T2).
// KP-T9 — sembilan hub: Badan Usaha & Akses dipecah (Perusahaan (PT) · Pengguna & Hak Akses), Master Data & Notifikasi &
// Penjadwal hilang (tabnya pindah ke Perusahaan (PT), Sistem, Dokumen & Notifikasi).
test("Pengaturan untuk peran kustom: modul Admin = kelompok umum; tanpa kebijakan domain", () => {
  const s = menu("cr_settings_admin")["settings-hub"];
  expect(s["settings-company"]).toEqual(["settings-pt-profile", "settings-pt-readiness", "entity-masters"]);
  expect(s["settings-access"]).toEqual(["settings-accounts", "permission-matrix", "settings-role-check"]);
  expect(s["settings-approval"]).toEqual(["approval-rules", "settings-cfg-approval", "settings-dual-control"]);   // KF-T6
  // KF-T4 — "Aturan Dokumen" & "Penerima Notifikasi" kini sub-judul di Persetujuan (alias viewAliases); PR-T5 —
  // Template Dokumen milik modul Dokumen → tidak ikut modul Pusat Pengaturan/Penjadwal. KP-T5 — Penomoran Dokumen milik
  // modul Pusat Pengaturan; KP-T9 — Pengingat Otomatis & WhatsApp milik modul Penjadwal.
  // G7-L6 — Aturan Pengingat & Dokumen kembali jadi tab sendiri di Dokumen & Notifikasi.
  expect(s["settings-documents"]).toEqual(["scheduler", "settings-whatsapp", "settings-doc-numbering", "settings-cfg-documents"]);
  expect(s["settings-system"]).toEqual(["admin", "domain-registry", "settings-cfg-system", "settings-config"]);   // tanpa Perangkat RFID
  ["settings-sales", "settings-finance", "settings-hr", "settings-masters", "settings-notify"].forEach((id) => expect(s[id]).toBeUndefined());
});

test("Pengaturan untuk peran kustom domain: SDM, Akuntansi, Operasi Gudang", () => {
  const hr = menu("cr_hr")["settings-hub"];
  // KP-T9 — Mesin Absen kini tab Pengaturan › SDM; modul SDM tidak lagi membuka hub Sistem (Perangkat RFID).
  // PY-T3 — + Kalender Libur (modul SDM; `nav` hr-holidays).
  expect(hr["settings-hr"]).toEqual(["settings-cfg-hr", "hr-attendance-setup", "settings-attendance-devices", "hr-holidays"]);
  expect(hr["settings-system"]).toBeUndefined();
  expect(menu("cr_accounting")["settings-hub"]["settings-finance"]).toEqual(["settings-cfg-finance", "gl-account-mappings",
    "kas-per-rekening", "uang-muka-pemasok"]);   // G7-L4 — alat pindah saldo (accounting.manage)
  const wh = menu("cr_warehouse_ops")["settings-hub"];
  expect(wh["settings-warehouse"]).toEqual(["settings-cfg-warehouse", "settings-receiving-ocr"]);   // PR-T5 — tab di luar katalog
  expect(wh["settings-system"]).toEqual(["settings-devices"]);              // KP-T9 — tab Perangkat RFID (alias cs-rfid-devices)
  expect(menu("cr_interco")["settings-hub"]).toBeUndefined();
});

test("D-11: modul Laporan membuka Profitabilitas (tab katalog) — tanpa laporan keuangan lain", () => {
  const m = menu("cr_reports");
  expect(m.akuntansi).toEqual({ "fin-reports": ["profitability"] });
  expect(m.analytics.analytics).toEqual(["reports", "cs-bi-hrd"]);            // tab Margin & HPP sudah dicabut
  // Alamat/notifikasi lama `costing` → layar utama + preset (palet & deep link menelusuri grup Akuntansi dari katalog).
  expect(resolveDeepLinkTarget("costing", "cr_reports")).toMatchObject({ view: "profitability", preset: { tab: "katalog" } });
  expect(resolveDeepLinkTarget("costing", "cr_interco")).toBeNull();
  expect(resolveDeepLinkTarget("interco-transactions", "cr_interco")).toMatchObject({ view: "interco-transactions" });
});

test("Induk yang disembunyikan eksplisit tetap tertutup walau anaknya sah", () => {
  expect(menu("cr_interco_hide_akuntansi").akuntansi).toBeUndefined();
});

test("Pratinjau editor peran = menu akun nyata", () => {
  for (const r of fixture) {
    setPreviewRoleNav({ inherit: r.base_role || null, add: r.nav.add, remove: r.nav.remove });
    expect(menu("__preview")).toEqual(menu(r.id));
  }
  setPreviewRoleNav(null);
});

test("Peran bawaan tidak mendapat grup baru dari aturan anak; pintu hub tanpa tab hilang", () => {
  // MN-T1 (IA-06) — grup Keuangan kini SENGAJA memuat sales (rancangan `roles` grup): hanya Piutang (Penagihan, Kasus)
  // dan Kas & Bank (Kas Kecil); hub tanpa tab sales (Beranda Keuangan, Hutang) tidak menjadi pintu mati.
  expect(menu("sales").keuangan).toEqual({ "ar-aging": ["collection-worklist", "finance-cases"], "cash-bank": ["petty-cash"] });
  expect(menu("sales_admin")["meja-peran"]).toBeUndefined();
  ["md_quality", "sample_admin"].forEach((r) => expect((menu(r).gudang || {})["wms-operations"]).toBeUndefined());
  // UAT 24 Okt (P7) — MD hanya mendapat tab Perbaikan di Operasi Gudang (repair / celup ulang roll).
  expect(menu("md").gudang["wms-operations"]).toEqual(["repair-orders"]);
  expect(menu("admin").keuangan["interco-transactions"]).toBeDefined();   // MN-T1
});
