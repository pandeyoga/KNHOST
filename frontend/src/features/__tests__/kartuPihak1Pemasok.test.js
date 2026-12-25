// G4-A (Kartu Bagian 1, Tugas 6) — kartu pemasok: barang di baris tagihan/PO/retur tanpa klik, faktur di bawah
// kontrabon, Penerimaan (GRN), daftar berhalaman di server, chip dari `counts`, Bayar dari baris memuat ulang daftar.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { AppNavProvider, useAppNav } from "../../context/AppNavContext";
import { EntityScopeProvider } from "../../context/EntityScopeContext";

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
jest.mock("../documents/RecordDetailModal", () => () => null);
jest.mock("../purchasing/SupplierPriceList", () => () => null);
jest.mock("../purchasing/SupplierScorecard", () => () => null);
jest.mock("../finance/payments/PaySupplierModal", () => (p) => (
  <button type="button" className="link-button" data-testid="stub-pay-done" onClick={() => p.onPaid?.({}, "Dibayar.")}>bayar</button>));

/* eslint-disable import/first */
import Supplier360Panel from "../purchasing/Supplier360Panel";
import { kirimMuatUlang } from "../../utils/refreshSignal";
/* eslint-enable import/first */

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const norm = (s) => String(s || "").replace(/\s+/g, " ").trim();
async function flush(n = 10) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let roots = [];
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
    root.render(<AppNavProvider role="admin"><EntityScopeProvider selectedEntity="ent_ksc" entities={[{ id: "ent_ksc", short_name: "Sukacita" }]} canSwitch>{el}<Probe /></EntityScopeProvider></AppNavProvider>);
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
const env = (items, total = items.length, page = 1) => ({ items, total, page, page_size: 10, has_more: page * 10 < total });
const BILL = { id: "vb1", bill_number: "VB-1", status: "posted", bill_date: "2026-11-01", due_date: "2026-12-01", entity_id: "ent_ksc",
  financials: { grand_total: 150000, outstanding: 150000 }, items_more: 0,
  items: [{ product_name: "Katun A", sku: "KA-01", billed_qty: 10, unit: "meter", price: 15000, line_total: 150000 }] };
const CB = { id: "cb1", number: "KB-1", status: "scheduled_payment", status_label: "Dijadwalkan bayar", entity_id: "ent_ksc",
  created_at: "2026-11-05", totals: { net_payable: 100000, outstanding: 100000 },
  bills: [{ bill_id: "vb1", bill_number: "VB-1", bill_date: "2026-11-01", applied_amount: 100000 }] };
const PO = { id: "po1", po_number: "PO-1", status: "approved", payment_status: "unpaid", entity_id: "ent_ksc", total_amount: 200000,
  created_at: "2026-10-01", items: [{ product_name: "Benang", quantity: 5, unit: "kg", price: 40000, subtotal: 200000 }], items_more: 0 };
const RET = { id: "pr1", debit_note_number: "ND-1", status: "approved", entity_id: "ent_ksc", total_amount: 30000, po_number: "PO-1",
  created_at: "2026-11-02", items: [{ product_name: "Rayon B", sku: "RB-02", quantity: 3, unit: "roll", price: 10000, subtotal: 30000 }], items_more: 0 };
const LCV = { id: "lc1", voucher_number: "LCV-1", status: "posted", entity_id: "ent_ksc", created_at: "2026-11-03",
  financials: { outstanding: 0, total_cost: 250000 } };
const GRN = { id: "g1", number: "GRN-1", entity_id: "ent_ksc", created_at: "2026-11-04", status: "counting", dn_number: "DN-77",
  warehouse_name: "Gudang A", po_numbers: ["PO-1"], lines: [{ product_name: "Kain A", sku: "KA", qty: 120.5, unit: "yard", rolls: 3 }],
  lines_more: 0 };
const ALL = ["ringkasan", "tagihan", "kontrabon", "pembayaran", "retur", "po_biaya", "penerimaan", "lainnya"];
const SUP = (sec = ALL, counts = { tagihan: 12, kontrabon: 1, pembayaran: 1, retur: 1, po: 1, biaya_masuk: 1, penerimaan: 1 }) => ({
  id: "s1", name: "Pemasok S", code: "S1", entity_id: "ent_ksc", status: "active", sections_allowed: sec, counts,
  payables: null, documents: [], price_history: [], purchase_orders: [], returns: [] });
const panggil = (part) => mockGet.mock.calls.filter(([u]) => u.includes(part));
const FULL = { supplier: ["view"], vendor_bill: ["view", "pay"], contra_bon: ["view", "pay"], purchase_order: ["view"],
  purchase_return: ["view"], landed_cost: ["view"], goods_receipt: ["view"] };
const user = (perms) => ({ id: "u1", role: "x", permissions: perms });
function routes(sup = SUP()) {
  mockGet.mockImplementation((url, cfg) => {
    const page = cfg?.params?.page || 1;
    if (url.endsWith("/suppliers/s1/360")) return Promise.resolve({ data: sup });
    if (url.includes("/card/tagihan")) return Promise.resolve({ data: env([{ ...BILL, id: `vb${page}` }], 12, page) });
    if (url.includes("/card/kontrabon")) return Promise.resolve({ data: env([CB]) });
    if (url.includes("/card/pembayaran")) return Promise.resolve({ data: env([{ id: "pay1", bill_id: "vb1", bill_number: "VB-1",
      entity_id: "ent_ksc", amount: "••••", method: "transfer", paid_at: "2026-11-10", cash_txn_number: "KAS-1" }]) });
    if (url.includes("/card/po")) return Promise.resolve({ data: env([PO]) });
    if (url.includes("/card/retur")) return Promise.resolve({ data: env([RET]) });
    if (url.includes("/card/biaya_masuk")) return Promise.resolve({ data: env([LCV]) });
    if (url.includes("/card/penerimaan")) return Promise.resolve({ data: env([GRN]) });
    return Promise.resolve({ data: [] });
  });
}
beforeEach(() => { window.sessionStorage.clear(); routes(); });
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = [];
  document.body.innerHTML = "";
});
const panel = (perms = FULL) => <Supplier360Panel variant="card" supplierId="s1" currentUser={user(perms)} selectedEntity="ent_ksc" />;

test("tagihan: barang di bawah baris tanpa klik (5 kolom); nomor membuka pratinjau", async () => {
  await mount(panel());
  const t = q("supplier-360-bill-items-vb1-lines-lines");
  expect([...t.querySelectorAll("th")].map((x) => norm(x.textContent))).toEqual(["Barang", "SKU", "Ditagih", "Harga", "Jumlah"]);
  const cells = [...t.querySelectorAll("tbody td")].map((x) => norm(x.textContent));
  expect(cells[0]).toBe("Katun A");
  expect(cells[2]).toContain("10");
  expect(cells[4]).toMatch(/150\.000/);
  await click(q("supplier-360-bill-doc-vb1"));
  expect(q("probe-preview").textContent).toBe("vendor_bill:vb1");
  expect(q("supplier-360-bill-vb1").querySelectorAll(":scope > td").length).toBe(8);   // tujuh kolom dan kolom aksi
});

test("kontrabon: faktur yang dipegang tampil di bawah baris; Bayar pada 'Dijadwalkan bayar'", async () => {
  await mount(panel());
  await click(q("supplier-360-tab-kontrabon"));
  const t = q("supplier-360-cb-bills-cb1");
  expect(norm(t.textContent)).toContain("VB-1");
  expect(norm(t.textContent)).toMatch(/100\.000/);
  expect(q("supplier-360-cb-bill-cb1-vb1")).toBeTruthy();
  expect(q("supplier-360-pay-cb1")).toBeTruthy();
});

test("kontrabon tersamar (PK-17, tinjauan akhir G4 Kartu I-1) → Rp •••• di Bersih/Sisa/Nilai faktur, tanpa Bayar", async () => {
  const M = "••••";
  mockGet.mockImplementation((url) => {
    if (url.endsWith("/suppliers/s1/360")) return Promise.resolve({ data: SUP(["kontrabon", "lainnya"]) });
    if (url.includes("/card/kontrabon")) return Promise.resolve({ data: env([{ ...CB, amount_hidden: true,
      totals: { net_payable: M, outstanding: M }, bills: [{ ...CB.bills[0], applied_amount: M }] }]) });
    return Promise.resolve({ data: [] });
  });
  await mount(panel({ supplier: ["view"], contra_bon: ["view", "pay"] }));
  await click(q("supplier-360-tab-kontrabon"));
  const row = norm(q("supplier-360-cb-cb1").textContent);
  expect(row).toContain("Rp ••••");
  expect(row).not.toMatch(/Rp\s*0\b/);
  expect(norm(q("supplier-360-cb-bills-cb1").textContent)).toContain("Rp ••••");
  expect(q("supplier-360-pay-cb1")).toBeNull();
});

test("PO & retur berbarang; biaya masuk berhalaman tanpa Tampilkan; pembayaran tersamar → Rp ••••", async () => {
  await mount(panel());
  await click(q("supplier-360-tab-po_biaya"));
  expect(norm(q("supplier-360-po-items-po1").textContent)).toContain("Benang");
  expect(q("supplier-360-landed-lc1")).toBeTruthy();
  expect(q("supplier-360-landed-tampil")).toBeNull();
  expect(q("supplier-360-po-tampil")).toBeTruthy();
  await click(q("supplier-360-tab-retur"));
  expect(norm(q("supplier-360-return-items-pr1").textContent)).toMatch(/Rayon B.*3 roll/);
  await click(q("supplier-360-tab-pembayaran"));
  expect(q("supplier-360-payments-tampil")).toBeNull();
  expect(norm(q("supplier-360-payment-pay1").textContent)).toContain("Rp ••••");
});

test("Penerimaan: enam kolom + barang (jumlah diterima, satuan, roll)", async () => {
  await mount(panel());
  await click(q("supplier-360-tab-penerimaan"));
  const heads = [...q("supplier-360-receipts-table").querySelector("thead").querySelectorAll("th")].map((x) => norm(x.textContent));
  expect(heads).toEqual(["Nomor", "Tanggal", "Surat jalan pemasok", "Gudang", "PO", "Status", "Aksi"]);
  const row = norm(q("supplier-360-receipt-g1").textContent);
  expect(row).toContain("DN-77");
  expect(row).toContain("Gudang A");
  expect(row).toContain("PO-1");
  expect(row).toContain("Sedang dihitung");
  const items = norm(q("supplier-360-receipt-items-g1").textContent);
  expect(items).toMatch(/Kain A.*120,5.*yard.*3/);
});

test("Terbuka → state=open; halaman 2 → page=2", async () => {
  await mount(panel());
  expect(panggil("/card/tagihan")[0][1].params).toMatchObject({ state: "all", page: 1, page_size: 10 });
  await pick(q("supplier-360-bills-tampil"), "open");
  expect(panggil("/card/tagihan").pop()[1].params).toMatchObject({ state: "open", page: 1 });
  await click(q("supplier-360-bills-pager-next"));
  expect(panggil("/card/tagihan").pop()[1].params).toMatchObject({ state: "open", page: 2 });
  expect(q("supplier-360-bill-vb2")).toBeTruthy();
});

test("chip memakai counts", async () => {
  await mount(panel());
  expect(norm(q("supplier-360-tab-tagihan").textContent)).toContain("12");
  expect(norm(q("supplier-360-tab-po_biaya").textContent)).toContain("2");   // PO 1 + biaya masuk 1
});

test("Bayar dari baris → daftar dimuat ulang + kepala dimuat ulang", async () => {
  await mount(panel());
  const nTagihan = panggil("/card/tagihan").length;
  const n360 = panggil("/suppliers/s1/360").length;
  await click(q("supplier-360-pay-vb1"));
  await click(q("stub-pay-done"));
  await act(async () => { kirimMuatUlang(); });   // P1-E (K-3): sesudah uang tersimpan `perubahanUang` mengirim SATU sinyal
  expect(panggil("/card/tagihan").length).toBe(nTagihan + 1);
  expect(panggil("/suppliers/s1/360").length).toBe(n360 + 1);
});

test("tanpa goods_receipt.view & purchase_order.view → Penerimaan tak tampil, tanpa GET /card/penerimaan", async () => {
  routes(SUP(["tagihan", "lainnya"]));
  await mount(panel({ supplier: ["view"], vendor_bill: ["view"] }));
  expect(q("supplier-360-tab-penerimaan")).toBeNull();
  expect(panggil("/card/penerimaan")).toHaveLength(0);
  expect(panggil("/card/po")).toHaveLength(0);
});
