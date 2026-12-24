// G4-A (Kartu Bagian 1, Tugas 4) — kartu pelanggan, bagian "Pesanan & Surat Jalan": pertama & bawaan, barang langsung
// tampil, Semua | Terbuka + halaman di server, izin per blok, kolom uang tetap (penanda "Rp ••••"), Riwayat Lain tanpa
// chip Pesanan, tabel ≤ 7 kolom dengan barang di td[colspan], galat satu blok tidak mengosongkan blok lain.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import { AppNavProvider, useAppNav } from "../../context/AppNavContext";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } } },
  API: "/api", setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../components/KNSelect", () => {
  const S = (p) => (
    <select data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onValueChange && p.onValueChange(e.target.value)}>
      <option value="" />
      {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: S, KNSelect: S };
});
jest.mock("../../components/KNDatePicker", () => ({ __esModule: true, default: () => null, formatDateId: (v) => String(v || "") }));
jest.mock("../../components/AskKnButton", () => ({ __esModule: true, AskKnButton: () => null, PENDING_KEY: "x" }));
jest.mock("../documents/DocumentActionsBar", () => (p) => <span data-testid={`dab-${p.docType}-${p.sourceId}`} />);
jest.mock("../finance/payments/PenaltyPanel", () => () => <div data-testid="stub-penalty-panel" />);

/* eslint-disable import/first */
import Customer360Panel from "../crm/Customer360Panel";
/* eslint-enable import/first */

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 10) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let roots = [];
const ENT = [{ id: "ent_ksc", short_name: "Sukacita" }, { id: "ent_kanda", short_name: "Kanda" }];
function Probe() {
  const nav = useAppNav();
  return <span data-testid="probe-preview">{nav.docPreview ? `${nav.docPreview.docType}:${nav.docPreview.docId}` : ""}</span>;
}
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => {
    root.render(<AppNavProvider role="admin"><EntityScopeProvider selectedEntity="ent_ksc" entities={ENT} canSwitch>{el}<Probe /></EntityScopeProvider></AppNavProvider>);
  });
  await flush();
}
async function click(el) { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); await flush(); }
async function pick(el, value) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await flush();
}
const MASK = "••••";
const nbsp = (s) => String(s || "").replace(/ /g, " ");
const ITEM = { product_id: "p1", product_name: "Kain Katun", sku: "KTN", quantity: 10, unit: "yard", price: 25000,
  discount_percent: 0, discount_amount: 0, subtotal: 250000, shipped_qty: 4, shipped_unit: "yard" };
const ORDER = { id: "so1", number: "SO-0001", entity_id: "ent_ksc", created_at: "2026-11-20T00:00:00Z", sales_name: "Ani",
  team: [{ name: "Ani", role: "pic", split_pct: 60 }, { name: "Budi", role: "member", split_pct: 40 }], status: "confirmed",
  payment_status: "partial", grand_total: 250000, paid: 100000, outstanding: 150000, is_open: true, peran_tagih: "",
  items: [ITEM], items_more: 5 };
const SJ = { key: "ent_ksc|SJ-01", head_id: "shp1", entity_id: "ent_ksc", shipment_no: "SJ-01", seq: 2, date: "2026-11-21",
  order_id: "so1", order_number: "SO-0001", warehouse_name: "Gudang Soreang", status: "dispatched", stage: "",
  stage_label: "Belum diangkut", shipment_ids: ["shp1"], qty_rolls: 3, billed_amount: 100000,
  items: [{ product_id: "p1", product_name: "Kain Katun", sku: "KTN", qty: 4, unit: "yard", rolls: 3, price: 25000, price_note: "" }],
  items_more: 0 };
const env = (items, total = items.length, page = 1) => ({ items, total, page, page_size: 10, has_more: page * 10 < total });
const C360 = (sec) => ({ id: "c1", name: "Toko C", entity_id: "ent_ksc", sections_allowed: sec, credit: null,
  order_history: [{ id: "so1", number: "SO-0001" }], document_history: [], special_price_history: [], sample_history: [],
  collection_followups: [], stats: {} });
function routes(map) {
  mockGet.mockImplementation((url, cfg) => {
    const key = Object.keys(map).sort((a, b) => b.length - a.length).find((k) => url.includes(k));
    const v = key ? map[key] : {};
    if (typeof v === "function") return v(cfg, url);
    return Promise.resolve({ data: v });
  });
}
const panggil = (part) => mockGet.mock.calls.filter(([u]) => u.includes(part));
const user = (perms) => ({ id: "u1", role: "x", permissions: perms });
const ADMIN = { customer: ["view"], order: ["view"], wms: ["view"], payment_plan: ["view"], document: ["view", "print"] };

beforeEach(() => {
  window.sessionStorage.clear();
  routes({ "/customers/c1/360": C360(["pesanan_sj", "tagihan", "riwayat"]), "/card/orders": env([ORDER], 15),
    "/card/shipments": env([SJ]), "/billing-schedule": env([]), "/pdf/doc-types": [] });
});
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = [];
  document.body.innerHTML = "";
});
const panel = (perms = ADMIN) => <Customer360Panel variant="card" customerId="c1" currentUser={user(perms)} selectedEntity="ent_ksc" salesUsers={[]} onBack={() => {}} />;

test("Pesanan & Surat Jalan pertama dan aktif saat kartu dibuka", async () => {
  await mount(panel());
  const chips = [...document.querySelectorAll("[data-testid^='customer-360-tab-']")].map((b) => b.textContent);
  expect(chips[0]).toBe("Pesanan & Surat Jalan");
  expect(q("customer-card-orders")).toBeTruthy();
  expect(q("customer-card-shipments")).toBeTruthy();
  const [, cfg] = panggil("/card/orders")[0];
  expect(cfg.params).toMatchObject({ entity_id: "ent_ksc", state: "all", page: 1, page_size: 10 });
});

test("barang tampil tanpa klik; tim sales; '+5 barang lagi' membuka pratinjau pesanan", async () => {
  await mount(panel({ ...ADMIN, order: ["view"] }));
  const baris = q("customer-card-order-items-so1");
  expect(baris.textContent).toContain("Kain Katun");
  expect(baris.textContent).toContain("KTN");
  expect(nbsp(baris.textContent)).toContain("Rp 25.000");
  expect(q("customer-card-order-so1").textContent).toContain("Budi");
  expect(q("customer-card-order-so1").textContent).toContain("40%");
  await click(q("customer-card-order-items-so1-lines-more"));
  expect(q("probe-preview").textContent).toBe("sales_order:so1");
});

test("Terbuka → state=open; halaman berikutnya → page=2", async () => {
  await mount(panel());
  await pick(q("customer-card-orders-tampil"), "open");
  expect(panggil("/card/orders").pop()[1].params).toMatchObject({ state: "open", page: 1 });
  await click(q("customer-card-orders-pager-next"));
  expect(panggil("/card/orders").pop()[1].params).toMatchObject({ state: "open", page: 2 });
  expect(panggil("/card/shipments").pop()[1].params.state).toBe("all");   // saringan per blok
});

test("hanya wms.view: tanpa GET /card/orders; SJ tetap berkolom Harga pesanan & Nilai tagihan berisi Rp ••••", async () => {
  routes({ "/customers/c1/360": C360(["pesanan_sj"]), "/card/shipments": env([{ ...SJ, billed_amount: MASK,
    items: [{ ...SJ.items[0], price: MASK }] }]), "/pdf/doc-types": [] });
  await mount(panel({ customer: ["view"], wms: ["view"] }));
  expect(panggil("/card/orders")).toHaveLength(0);
  expect(q("customer-card-orders")).toBeNull();
  const tbl = q("customer-card-shipments-table");
  expect(tbl.querySelector("thead").textContent).toContain("Nilai tagihan");
  expect(nbsp(q("customer-card-shipment-billed-shp1").textContent)).toBe("Rp ••••");
  expect(q("customer-card-shipment-items-shp1").textContent).toContain("Harga pesanan");
  expect(nbsp(q("customer-card-shipment-items-shp1").textContent)).toContain("Rp ••••");
  expect(q("customer-card-shipment-seq-shp1").textContent).toBe("Pengiriman ke-2");
  expect(q("dab-shipment-shp1")).toBeTruthy();      // cetak per muatan lewat bilah dokumen baku
});

test("nominal tersamar: kolom Total & Sisa tetap ada berisi Rp ••••", async () => {
  routes({ "/customers/c1/360": C360(["pesanan_sj"]), "/card/orders": env([{ ...ORDER, grand_total: MASK, paid: MASK,
    outstanding: MASK, items: [{ ...ITEM, price: MASK, subtotal: MASK }] }]), "/card/shipments": env([]), "/pdf/doc-types": [] });
  await mount(panel({ customer: ["view"], order: ["view"] }));
  const head = q("customer-card-orders-table").querySelector("thead").textContent;
  expect(head).toContain("Total");
  expect(head).toContain("Sisa");
  expect(nbsp(q("customer-card-order-sisa-so1").textContent)).toBe("Rp ••••");
  expect(nbsp(q("customer-card-order-items-so1").textContent)).toContain("Rp ••••");
  expect(nbsp(q("customer-card-order-items-so1").textContent)).not.toContain("NaN");
});

test("Rekap Pengiriman per pesanan hanya bila sudah ada kiriman", async () => {
  routes({ "/customers/c1/360": C360(["pesanan_sj"]), "/card/orders": env([ORDER, { ...ORDER, id: "so2", number: "SO-0002",
    items: [{ ...ITEM, shipped_qty: 0 }] }]), "/card/shipments": env([]), "/pdf/doc-types": [] });
  await mount(panel());
  expect(q("dab-delivery_note-so1")).toBeTruthy();
  expect(q("dab-delivery_note-so2")).toBeNull();
});

test("Riwayat Lain tanpa chip Pesanan", async () => {
  await mount(panel());
  await click(q("customer-360-tab-riwayat"));
  const chips = [...document.querySelectorAll("[data-testid^='customer-360-hist-']")].map((b) => b.getAttribute("data-testid"));
  expect(chips).not.toContain("customer-360-hist-orders");
  expect(chips).toContain("customer-360-hist-documents");
});

test("tabel dokumen ≤ 7 kolom, barang di td[colspan] (halaman 686 px tanpa gulir mendatar)", async () => {
  await mount(panel());
  for (const t of ["customer-card-orders-table", "customer-card-shipments-table"]) {
    expect(q(t).querySelectorAll(":scope > thead > tr > th").length).toBeLessThanOrEqual(7);
  }
  // G5-C — tanggal dan pembayaran turun ke baris kedua: 5 dan 6 kolom. Barang tetap selebar tabelnya.
  for (const [t, b] of [["customer-card-orders-table", "customer-card-order-items-so1"], ["customer-card-shipments-table", "customer-card-shipment-items-shp1"]]) {
    expect(Number(q(b).querySelector("td").getAttribute("colspan"))).toBe(q(t).querySelectorAll(":scope > thead > tr > th").length);
  }
});

test("galat satu blok tidak mengosongkan blok lain", async () => {
  routes({ "/customers/c1/360": C360(["pesanan_sj"]), "/card/orders": () => Promise.reject({ response: { data: { detail: "gagal" } } }),
    "/card/shipments": env([SJ]), "/pdf/doc-types": [] });
  await mount(panel());
  expect(q("customer-card-orders-error")).toBeTruthy();
  expect(q("customer-card-shipment-shp1")).toBeTruthy();
});

test("Semua PT: label PT di baris; tanpa entity_id di permintaan", async () => {
  await mount(<Customer360Panel variant="card" customerId="c1" currentUser={user(ADMIN)} selectedEntity="all" salesUsers={[]} onBack={() => {}} />);
  expect(panggil("/card/orders").pop()[1].params.entity_id).toBeUndefined();
  expect(q("customer-card-order-so1").textContent).toContain("PT Sukacita");
});

test("PLG-AKHIR (M2): Riwayat Lain menyebut semua pesanan yang tidak dihitung, bukan hanya batal", async () => {
  routes({ "/customers/c1/360": { ...C360(["riwayat"]), stats: { total_orders: 2, lifetime_value: 150000, cancelled_orders: 5 } },
    "/pdf/doc-types": [] });
  await mount(panel());   // G5-C — bagian pertama (di sini satu-satunya) sudah terbuka; menekannya melipatnya
  const teks = nbsp(q("customer-360-ltv").textContent);
  expect(teks).toContain("5 pesanan tidak dihitung (batal/draf/sampel/pengganti)");
  expect(teks).not.toContain("batal tidak dihitung");
});
