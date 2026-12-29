// TAMPILAN-2 (pemilik 28 Des: U04, U06, U11) — layar yang pindah menu. Dijaga: siapa yang dulu boleh membukanya tetap boleh, tidak ada
// yang mendapat layar baru, alamat lamanya mendarat di menu barunya, dan hub yang terbuka karena pindahan tidak membawa tab lain.
// Tabel sebelum dan sesudah per peran: docs/kartu/TAMPILAN-2.md.
import builtin from "./fixtures/access_builtin_fixture.json";
import {
  aturMenuTersembunyi, breadcrumbFor, buildNavGroups, buildPaletteEntries, hubForView, hubTabsForRole, resolveActiveNavId, resolveDeepLinkTarget,
} from "../navigationConfig";
import { ROLE_IDS, registerDynamicRoles, setAccessContext } from "../roles";

const BAWAAN = ROLE_IDS.filter((r) => !String(r).startsWith("cr_") && r !== "__preview");
const masuk = (role, hidden = []) => setAccessContext({ role, permissions: builtin.permissions[role] || {}, view_resources: builtin.view_resources,
  hidden_views: hidden, view_actions: builtin.view_actions });
const tab = (hub, role) => hubTabsForRole(hub, role).map((t) => t.view);
const item = (role, id) => buildNavGroups(role, { showComingSoon: false }).flatMap((g) => (g.type === "group" ? g.items : [g])).find((i) => i.id === id);
afterEach(() => { setAccessContext(null); aturMenuTersembunyi({}); });

const PINDAH = [
  // [layar, menu baru, peran yang boleh membukanya sebelum dan sesudah pindah]
  ["makloon-claims", "returns-hub", ["admin", "manager", "finance", "warehouse", "warehouse_admin"]],
  ["makloon-claim-recap", "master-pembelian", ["admin", "manager", "finance", "md", "warehouse", "warehouse_admin"]],
  ["landed-cost", "accounts-payable", ["admin", "manager", "finance"]],
  ["makloon-estimate", "sourcing", ["admin", "manager", "finance", "sales", "sales_admin", "md", "warehouse", "warehouse_admin"]],
  ["return-claims", "returns-hub", ["admin", "manager", "finance", "sales", "sales_admin"]],
];

test.each(PINDAH)("%s di menu %s untuk peran yang sama, dengan izin server", (view, menu, peran) => {
  const boleh = BAWAAN.filter((r) => { masuk(r); return resolveDeepLinkTarget(view, r)?.view === view; });
  expect(boleh.sort()).toEqual([...peran].sort());
  peran.forEach((r) => {
    masuk(r);
    expect([r, resolveDeepLinkTarget(view, r).navId]).toEqual([r, menu]);
    expect([r, resolveActiveNavId(view, "", r)]).toEqual([r, menu]);
    expect([r, Boolean(item(r, menu))]).toEqual([r, true]);
    expect([r, buildPaletteEntries(r).some((e) => e.view === view && !e.aliasOf)]).toEqual([r, true]);   // tetap ada di pencarian menu
  });
});

test("hub yang terbuka karena pindahan tidak membawa tab lain", () => {
  masuk("warehouse");
  expect(tab("master-pembelian", "warehouse")).toEqual(["makloon-claim-recap"]);
  ["supplier-contracts", "supplier-items", "supplier-internal-prices", "suppliers", "landed-cost"].forEach((v) => expect([v, resolveDeepLinkTarget(v, "warehouse")]).toEqual([v, null]));
  masuk("sales");
  expect(tab("sourcing", "sales")).toEqual(["makloon-estimate"]);
  expect(item("sales", "purchase-orders")).toBeUndefined();
});

test("melebur: dua layar satu tab bagi yang boleh keduanya, tab sendiri bagi yang hanya boleh satu", () => {
  masuk("manager");
  expect(tab("returns-hub", "manager")).toEqual(["returns", "return-manifests", "return-claims", "interco-returns", "purchase-returns"]);
  expect(hubForView("makloon-claims", "manager")).toMatchObject({ hubId: "returns-hub", activeTab: "return-claims" });
  expect(breadcrumbFor("makloon-claims", "returns-hub", "manager")).toEqual(["Retur", "Klaim Pemasok & Mitra", "Klaim Selisih Makloon"]);
  expect(tab("master-pembelian", "manager")).not.toContain("makloon-claim-recap");
  expect(hubForView("makloon-claim-recap", "manager").activeTab).toBe("makloons");
  masuk("warehouse");
  expect(tab("returns-hub", "warehouse")).toContain("makloon-claims");
  expect(hubForView("makloon-claims", "warehouse").activeTab).toBe("makloon-claims");
  masuk("md");
  expect(tab("master-pembelian", "md")).toEqual(["suppliers", "makloon-claim-recap"]);
});

test("PRODUK-1: Produk & Harga paling banyak tujuh tab bagi peran mana pun; Koreksi Harga membuka Harga per PT (PP-09)", () => {
  const boleh = BAWAAN.filter((r) => { masuk(r); return Boolean(resolveDeepLinkTarget("price-corrections", r)); });
  expect(boleh.sort()).toEqual(["admin", "finance", "manager"]);
  BAWAAN.forEach((r) => { masuk(r); expect([r, tab("products-pricing", r).length <= 7]).toEqual([r, true]); });
  boleh.forEach((r) => {
    masuk(r);
    expect([r, tab("products-pricing", r).includes("price-corrections")]).toEqual([r, false]);
    expect(hubForView("price-corrections", r)).toMatchObject({ hubId: "products-pricing", activeTab: "pricelist" });
    expect(breadcrumbFor("price-corrections", "products-pricing", r).slice(-2)).toEqual(["Harga per PT", "Koreksi Harga"]);
    expect(buildPaletteEntries(r).some((e) => e.view === "price-corrections" && !e.aliasOf)).toBe(true);
  });
  // Peran kustom yang hanya boleh produk tidak mendapat pintu harga lewat alamat lama.
  registerDynamicRoles([{ id: "cr_produk", label: "Uji PRODUK-1", custom: true, base_role: "", nav: { add: ["md-products", "price-corrections"], remove: [] } }]);
  setAccessContext({ role: "cr_produk", permissions: { product: ["view", "update"] }, view_resources: builtin.view_resources, view_actions: builtin.view_actions, hidden_views: [] });
  expect(tab("products-pricing", "cr_produk")).toEqual(["md-products"]);
  expect(tab("products-pricing", "cr_produk")).not.toContain("pricelist");
  masuk("md");
  expect(tab("products-pricing", "md")).toContain("pricelist");   // PP-08 (A13): MD mengganti harga di Harga per PT
  registerDynamicRoles([]);
});

test("menu lama yang disembunyikan Admin untuk sebuah peran tidak membuka lagi layar yang dipindah", () => {
  masuk("warehouse", ["purchase-orders", "stock-atp"]);
  ["makloon-claims", "makloon-claim-recap", "makloon-estimate"].forEach((v) => expect([v, resolveDeepLinkTarget(v, "warehouse")]).toEqual([v, null]));
});

test("U04: menu produksi sendiri tersembunyi secara bawaan; alamatnya tetap; pengaturan menampilkannya", () => {
  ["admin", "manager", "warehouse"].forEach((r) => {
    masuk(r);
    aturMenuTersembunyi(undefined);
    expect([r, item(r, "production")]).toEqual([r, undefined]);
    expect([r, resolveDeepLinkTarget("production", r)?.view]).toEqual([r, "production"]);
    expect(buildPaletteEntries(r).find((e) => e.view === "production")).toMatchObject({ tersembunyi: true });
    aturMenuTersembunyi({ menu_produksi_sendiri: true });
    expect([r, item(r, "production")?.id]).toEqual([r, "production"]);
  });
  masuk("sales");
  expect(resolveDeepLinkTarget("production", "sales")).toBeNull();
});
