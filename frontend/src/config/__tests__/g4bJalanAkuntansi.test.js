// G4-B T5 (keputusan pemilik B12, 29 Nov: "Peran kustom ber-Akuntansi tanpa Kas & Bank tidak sampai ke tab 'Akun per
// rekening' — beri jalan dari menu Akuntansi? Ya") — tab "Akun per Rekening" di Akuntansi & Pajak › Buku Besar (view yang
// SAMA `kas-per-rekening`; syarat server tetap `accounting.manage`, `access_modules.VIEW_ACTION_REQUIREMENTS`). Dibuka dari
// Buku Besar, bilah tab Buku Besar yang tampil; dibuka dari Kas & Bank (tab tersembunyi), bilah Kas & Bank menyorot
// Rekening & Saldo seperti dulu (`hubForView(view, role, menu aktif)`).
import builtin from "./fixtures/access_builtin_fixture.json";
import navFixture from "./fixtures/access_nav_fixture.json";
import { HUB_TABS, hubForView, hubTabsForRole, resolveActiveNavId, resolveDeepLinkTarget } from "../navigationConfig";
import { registerDynamicRoles, setAccessContext } from "../roles";

const ROLE = "cr_accounting";   // fixture backend: modul Akuntansi saja (tanpa Kas & Bank), peran tanpa acuan
const AKUNTANSI_KELOLA = { accounting: ["view", "create", "void", "manage"], period: ["view"], gl_mapping: ["view"] };
const login = (role, permissions) => setAccessContext({
  role, permissions, view_resources: builtin.view_resources, hidden_views: [], view_actions: builtin.view_actions,
});

beforeAll(() => { registerDynamicRoles(navFixture); });
afterEach(() => setAccessContext(null));

test("tab Akun per Rekening ada di Buku Besar dan tetap tab tersembunyi di Kas & Bank", () => {
  expect(HUB_TABS.ledger.map((t) => t.view)).toEqual(["general-ledger", "chart-of-accounts", "kas-per-rekening",
    "recurring-journals"]);   // G6-A (VB-3) — + Jurnal Berulang
  expect(HUB_TABS.ledger.find((t) => t.view === "kas-per-rekening")).toMatchObject({ label: "Akun per Rekening" });
  expect(HUB_TABS["cash-bank"].find((t) => t.view === "kas-per-rekening")).toMatchObject({ hidden: true, aliasOf: "bank-accounts" });
});

test("peran Akuntansi (kelola) tanpa Kas & Bank: jalan dari menu Akuntansi › Buku Besar", () => {
  login(ROLE, AKUNTANSI_KELOLA);
  expect(hubTabsForRole("ledger", ROLE).map((t) => t.view)).toEqual(["general-ledger", "chart-of-accounts", "kas-per-rekening",
    "recurring-journals"]);   // G6-A — Jurnal Berulang (`accounting.view`)
  expect(hubTabsForRole("cash-bank", ROLE).map((t) => t.view)).not.toContain("bank-accounts");   // tanpa Rekening & Saldo
  expect(resolveDeepLinkTarget("kas-per-rekening", ROLE)).toMatchObject({ navId: "ledger", view: "kas-per-rekening" });
  const hub = hubForView("kas-per-rekening", ROLE, "ledger");
  expect(hub).toMatchObject({ hubId: "ledger", activeTab: "kas-per-rekening" });
  expect(hub.tabs.map((t) => t.view)).toContain("kas-per-rekening");
});

test("tanpa izin kelola akuntansi: tab tidak tampil dan layar tidak bisa dituju", () => {
  login(ROLE, { accounting: ["view"], period: ["view"] });
  expect(hubTabsForRole("ledger", ROLE).map((t) => t.view)).toEqual(["general-ledger", "chart-of-accounts",
    "recurring-journals"]);   // G6-A — Jurnal Berulang butuh `accounting.view` saja
  expect(resolveDeepLinkTarget("kas-per-rekening", ROLE)).toBeNull();
});

test("Admin: dari Kas & Bank tetap bilah Kas & Bank (sorot Rekening & Saldo); dari Buku Besar bilah Buku Besar", () => {
  expect(hubForView("kas-per-rekening", "admin", "cash-bank")).toMatchObject({ hubId: "cash-bank", activeTab: "bank-accounts" });
  expect(hubForView("kas-per-rekening", "admin", "ledger")).toMatchObject({ hubId: "ledger", activeTab: "kas-per-rekening" });
  expect(hubForView("kas-per-rekening", "admin")).toMatchObject({ hubId: "cash-bank" });   // tanpa menu aktif: hub utama
  // Sorotan menu mengikuti menu yang sedang dibuka bila view ada di keduanya.
  expect(resolveActiveNavId("kas-per-rekening", "ledger", "admin")).toBe("ledger");
  expect(resolveActiveNavId("kas-per-rekening", "cash-bank", "admin")).toBe("cash-bank");
});

test("view lain yang hanya ada di satu hub tidak berubah", () => {
  expect(hubForView("general-ledger", "admin", "cash-bank")).toMatchObject({ hubId: "ledger", activeTab: "general-ledger" });
  expect(hubForView("bank-accounts", "admin", "ledger")).toMatchObject({ hubId: "cash-bank", activeTab: "bank-accounts" });
});
