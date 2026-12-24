// Tinjauan akhir G3 (gelombang perbaikan IZIN, NOMINAL & MEJA) — layar untuk peran yang nominalnya tersamar.
//   C-1 — tombol "Faktur (PPN)" di rincian SO mencetak lewat `/pdf/render/invoice/{id}` (mesin registri yang menyamarkan
//         nominal per pembaca), bukan `documents/generate|preview` (mesin lama yang mencetak harga utuh); tombol tampil
//         bagi pemegang `document.print` (izin yang sama dengan server).
//   I-2 — Jejak Dokumen: simpul bernominal tersamar ("••••") menulis "Rp ••••" (bukan hilang) dan tetap bisa dibuka.
//   I-4 — ubah pesanan: harga tersamar → isian harga "Rp ••••" (tidak bisa diubah), diskon terkunci, qty tetap bisa
//         diubah; penanda tidak pernah masuk ke baris yang dikirim.
//   I-5 — ringkasan "Sebelum masuk gudang" (rincian SO, HP sales, meja): total harga normal & total bila disetujui
//         menulis "Rp ••••", bukan "Rp 0" palsu dari `formatCurrency(NaN)`.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { OrderDetailPanel } from "../orders/OrderDetailPanel";
import { useAppActions } from "../../hooks/useAppActions";
import TraceGraph from "../documents/trace/TraceGraph";
import { hasAmount } from "../documents/trace/traceApi";
import BarisPesananUbah from "../orders/perubahan/BarisPesananUbah";   // G6-B — pengganti editor baris lama
import OrderReleaseSummary from "../orders/OrderReleaseSummary";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: () => Promise.resolve({ data: {} }),
    defaults: { headers: { common: {} } },
  },
  API: "/api",
  setActiveEntity: () => {}, setAuthToken: () => {}, setLocationScope: () => {},
}));
jest.mock("../../components/KNSelect", () => {
  const M = ({ value, onValueChange, options = [], "data-testid": tid }) => (
    <select data-testid={tid} value={value ?? ""} onChange={(e) => onValueChange(e.target.value)}>
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: M, KNSelect: M };
});
jest.mock("../documents/ProcessTimeline", () => () => null);
jest.mock("../documents/DocumentActionsBar", () => () => null);
jest.mock("../documents/RelatedDocsPanel", () => () => null);
jest.mock("../documents/trace/DocRefsPanel", () => () => null);
jest.mock("../finance/payments/SoPaymentPanel", () => () => null);
jest.mock("../orders/DispatchPaymentGatePanel", () => () => null);
jest.mock("../orders/PodProgressNote", () => () => null);
jest.mock("../orders/SoApprovalsPanel", () => () => null);
jest.mock("../orders/OrderFulfillmentBadges", () => () => null);
jest.mock("../orders/OrderIntercoSupplyPanel", () => () => null);
jest.mock("../orders/OrderTransferLinks", () => () => null);
jest.mock("../orders/RestockPanel", () => () => null);
jest.mock("../finance/amendments/AmendmentTrailPanel", () => () => null);
jest.mock("../orders/OrderFeedbackPanel", () => () => null);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await act(async () => {});
  return host;
}
beforeEach(() => {
  mockGet.mockImplementation(() => Promise.resolve({ data: [] }));
  mockPost.mockImplementation(() => Promise.resolve({ data: {} }));
});
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = [];
  document.body.innerHTML = "";
});

const MASK = "••••";
const SO = {
  id: "so_fx", number: "KSC/SO-FX", customer_name: "Toko FX", status: "confirmed", entity_id: "ent_ksc",
  payment_status: "unpaid", items: [{ product_id: "p1", product_name: "Kain A", sku: "A", quantity: 10, unit: "yard",
    price: MASK, subtotal: MASK }], total_amount: MASK, net_subtotal: MASK, grand_total: MASK, ppn_amount: MASK,
  is_pkp: false, created_at: "2026-11-29T03:00:00Z", _nominal_hidden: ["harga_jual"],
};

test("C-1 — tombol Faktur (PPN) hanya untuk pemegang document.print dan memanggil cetak jenis invoice", async () => {
  const onGen = jest.fn();
  const tanpa = { role: "x", permissions: { order: ["view"] } };
  let host = await mount(<OrderDetailPanel order={SO} user={tanpa} embedded onGenerateDocument={onGen} />);
  expect(host.querySelector(`[data-testid="generate-invoice-button-${SO.id}"]`)).toBeNull();
  const dengan = { role: "x", permissions: { order: ["view"], document: ["print"] } };
  host = await mount(<OrderDetailPanel order={SO} user={dengan} embedded onGenerateDocument={onGen} />);
  const btn = host.querySelector(`[data-testid="generate-invoice-button-${SO.id}"]`);
  expect(btn).not.toBeNull();
  await act(async () => { btn.click(); });
  expect(onGen).toHaveBeenCalledWith("invoice", SO.id);
});

function Harness({ onReady }) {
  const noop = () => {};
  const state = new Proxy({ user: null, token: "", data: {}, cart: [], entities: [], selectedEntity: "ent_ksc" }, {
    get: (t, k) => (k in t ? t[k] : noop),
  });
  onReady(useAppActions(state));
  return null;
}

test("C-1 — generateDocument membuka /pdf/render (mesin registri), tidak lagi documents/generate|preview", async () => {
  const open = jest.spyOn(window, "open").mockImplementation(() => null);
  let actions = null;
  await mount(<Harness onReady={(a) => { actions = a; }} />);
  await act(async () => { await actions.generateDocument("invoice", "so_fx"); });
  expect(open).toHaveBeenCalledTimes(1);
  const url = open.mock.calls[0][0];
  expect(url).toBe("/api/pdf/render/invoice/so_fx?format=html&download=false");
  expect(url).not.toMatch(/documents\/(preview|generate)/);
  expect(mockPost.mock.calls.map((c) => c[0]).filter((u) => /documents\/generate/.test(u))).toEqual([]);
  open.mockRestore();
});

test("I-2 — Jejak: simpul SO bernilai tersamar menulis 'Rp ••••' dan tombol bukanya hidup", async () => {
  const n = { key: "sales_order:so_fx", doc_type: "sales_order", doc_id: "so_fx", number: "SO-FX", label: "Pesanan",
    title: "Toko FX", status: "approved", date: "2026-11-29", entity_id: "ent_ksc", order: 30, level: 0,
    link: { view: "orders", focus_type: "sales_order", focus_id: "so_fx" }, pdf_doc_type: "sales_order",
    amount: MASK, _nominal_hidden: ["harga_jual"], is_anchor: true };
  const onOpen = jest.fn();
  const host = await mount(<TraceGraph trace={{ anchor: n, nodes: [n], edges: [],
    groups: [{ doc_type: "sales_order", label: "Pesanan", order: 30, docs: [n] }] }} onAnchor={() => {}} onOpen={onOpen} />);
  const card = host.querySelector('[data-testid="trace-node-so_fx"]');
  expect(card.textContent).toContain("Rp ••••");
  expect(card.textContent).not.toMatch(/Rp\s?0(?![\d.])|NaN/);
  const buka = host.querySelector('[data-testid="trace-open-so_fx"]');
  expect(buka.disabled).toBe(false);
  expect(hasAmount({ amount: MASK }) && hasAmount({ amount: 5 }) && !hasAmount({ amount: 0 })).toBe(true);
});

test("I-4 — ubah pesanan: harga tersamar terkunci 'Rp ••••', qty tetap bisa diubah tanpa mengirim penanda", async () => {
  let lines = {};
  const setLines = (f) => { lines = typeof f === "function" ? f(lines) : f; };
  const items = [{ product_id: "p1", product_name: "Kain A", sku: "A", quantity: 10, unit: "yard", price: MASK,
    discount_percent: 0 }];
  const host = await mount(<BarisPesananUbah items={items} baris={lines} setBaris={setLines} tambah={[]} setTambah={() => {}} can={{ price: true, line_discount: true }} />);
  const harga = host.querySelector('[data-testid="ubah-harga-p1"]');
  expect(harga.tagName).not.toBe("INPUT");
  expect(harga.textContent).toBe("Rp ••••");
  expect(host.querySelector('[data-testid="ubah-diskon-p1"]').disabled).toBe(true);
  expect(host.querySelector('[data-testid="ubah-harga-tersamar"]').textContent).toMatch(/Harga disembunyikan/);
  const qty = host.querySelector('[data-testid="ubah-jumlah-p1"]');
  expect(qty.disabled).toBe(false);
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
  await act(async () => { setter.call(qty, "12"); qty.dispatchEvent(new Event("input", { bubbles: true })); });
  expect(lines).toEqual({ p1: { quantity: "12" } });
  expect(JSON.stringify(lines)).not.toContain(MASK);
  // harga terlihat (pemegang izin) → isian harga tetap bisa diubah
  const host2 = await mount(<BarisPesananUbah items={[{ ...items[0], price: 111043 }]} baris={{}} setBaris={() => {}}
    tambah={[]} setTambah={() => {}} can={{ price: true, line_discount: true }} />);
  expect(host2.querySelector('[data-testid="ubah-harga-p1"]').tagName).toBe("INPUT");
});

const tanpaAngkaPalsu = (txt) => { expect(txt).not.toMatch(/Rp\s?0(?![\d.])/); expect(txt).not.toMatch(/NaN/); };

test("I-5 — ringkasan sebelum gudang: SO tersamar + harga khusus terbuka → dua total 'Rp ••••', bukan 'Rp 0'", async () => {
  const order = { id: "so_i5", number: "SO-I5", status: "waiting_approval", order_type: "regular", customer_name: "Toko",
    total_amount: MASK, grand_total: MASK, items: [{ product_id: "p1", product_name: "Batik", quantity: 500, unit: "yard",
      price: MASK }], release: { requested: true, by: "Rina" },
    pending_approvals: [{ id: "a1", type: "special_price", status: "pending", product_id: "p1", product_name: "Batik",
      normal_price: MASK, requested_price: MASK }] };
  const host = await mount(<OrderReleaseSummary order={order} />);
  const normal = host.querySelector('[data-testid="order-release-total-normal"]').textContent;
  const minta = host.querySelector('[data-testid="order-release-total-requested"]').textContent;
  expect(normal).toBe("Rp ••••");
  expect(minta).toBe("Rp ••••");
  const harga = host.querySelector('[data-testid="order-release-prices"]').textContent;
  expect(harga).toMatch(/Normal Rp ••••.*diminta Rp ••••/);
  tanpaAngkaPalsu(harga);
});
