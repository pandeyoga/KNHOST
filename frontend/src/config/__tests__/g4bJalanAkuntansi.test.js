// G4-B T5 (keputusan pemilik B12, 29 Nov: "Peran kustom ber-Akuntansi tanpa Kas & Bank tidak sampai ke tab 'Akun per
// rekening' — beri jalan dari menu Akuntansi? Ya"). G7-L4 — alat sekali pakai itu kini satu tempat: Pengaturan › Keuangan &
// Pajak › Akun per Rekening (view yang SAMA `kas-per-rekening`; syarat server tetap `accounting.manage`,
// `access_modules.VIEW_ACTION_REQUIREMENTS`). Yang dijaga: peran Akuntansi tanpa Kas & Bank tetap sampai ke sana, dan tautan
// lama (Rekening & Saldo, antrean persetujuan, Posting Gagal) membuka tempat barunya.
import builtin from "./fixtures/access_builtin_fixture.json";
import navFixture from "./fixtures/access_nav_fixture.json";
import { HUB_TABS, hubForView, hubTabsForRole, resolveActiveNavId, resolveDeepLinkTarget } from "../navigationConfig";
import { registerDynamicRoles, setAccessContext } from "../roles";

const ROLE = "cr_accounting";   // fixture backend: modul Akuntansi saja (tanpa Kas & Bank), peran tanpa acuan
const AKUNTANSI_KELOLA = { accounting: ["view", "create", "void", "manage"], period: ["view"], gl_mapping: ["view"] };
const login = (role, permissions) => setAccessContext({
  role, permissions, view_resources: builtin.view_resources, hidden_views: [], view_actions: builtin.view_actions,
});
const views = (tabs) => tabs.map((t) => t.view);

beforeAll(() => { registerDynamicRoles(navFixture); });
afterEach(() => setAccessContext(null));

test("Akun per Rekening dan Uang Muka Pemasok hanya di Pengaturan › Keuangan & Pajak", () => {
  expect(views(HUB_TABS.ledger)).toEqual(["general-ledger", "chart-of-accounts", "recurring-journals", "stock-cost"]);   // G6-A — + Jurnal Berulang · GUDANG-1 — + Harga Pokok Stok
  for (const id of ["kas-per-rekening", "uang-muka-pemasok"]) {
    expect(Object.keys(HUB_TABS).filter((h) => views(HUB_TABS[h]).includes(id))).toEqual(["settings-finance"]);
  }
});

test("peran Akuntansi (kelola) tanpa Kas & Bank: tetap sampai ke alatnya", () => {
  login(ROLE, AKUNTANSI_KELOLA);
  expect(views(hubTabsForRole("cash-bank", ROLE))).not.toContain("bank-accounts");   // tanpa Rekening & Saldo
  expect(views(hubTabsForRole("settings-finance", ROLE))).toEqual(expect.arrayContaining(["kas-per-rekening", "uang-muka-pemasok"]));
  for (const id of ["kas-per-rekening", "uang-muka-pemasok"]) {
    expect(resolveDeepLinkTarget(id, ROLE)).toMatchObject({ navId: "settings-finance", view: id });
    expect(hubForView(id, ROLE)).toMatchObject({ hubId: "settings-finance", activeTab: id });
  }
});

test("tanpa izin kelola akuntansi: tab tidak tampil dan layar tidak bisa dituju", () => {
  login(ROLE, { accounting: ["view"], period: ["view"] });
  expect(views(hubTabsForRole("ledger", ROLE))).toEqual(["general-ledger", "chart-of-accounts", "recurring-journals"]);
  expect(views(hubTabsForRole("settings-finance", ROLE))).not.toContain("kas-per-rekening");
  expect(resolveDeepLinkTarget("kas-per-rekening", ROLE)).toBeNull();
  expect(resolveDeepLinkTarget("uang-muka-pemasok", ROLE)).toBeNull();
});

test("Admin: tautan lama dari Kas & Bank atau Buku Besar membuka tempat barunya, sorotan menu ikut", () => {
  for (const menu of ["cash-bank", "ledger", undefined]) {
    expect(hubForView("kas-per-rekening", "admin", menu)).toMatchObject({ hubId: "settings-finance", activeTab: "kas-per-rekening" });
  }
  expect(resolveActiveNavId("kas-per-rekening", "cash-bank", "admin")).toBe("settings-finance");
});

test("view lain yang hanya ada di satu hub tidak berubah", () => {
  expect(hubForView("general-ledger", "admin", "cash-bank")).toMatchObject({ hubId: "ledger", activeTab: "general-ledger" });
  expect(hubForView("bank-accounts", "admin", "ledger")).toMatchObject({ hubId: "cash-bank", activeTab: "bank-accounts" });
});
