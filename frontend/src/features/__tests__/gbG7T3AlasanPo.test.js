// G7-T3 — PO yang diketik, direvisi, ditarik dari kontrak, atau lahir dari RFQ: alasan membeli lebih dan alasan memilih pemasok yang
// bukan pemenang sample ditanyakan sesudah server memintanya, lalu ikut terkirim pada percobaan berikutnya.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockApi = { get: jest.fn(), post: jest.fn() };
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockApi.get(...a), post: (...a) => mockApi.post(...a), defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../../components/KNSelect", () => ({
  __esModule: true,
  default: ({ options = [], value, onValueChange, "data-testid": id }) => (
    <select data-testid={id} value={value ?? ""} onChange={(e) => onValueChange(e.target.value)}>
      <option value="" />{options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  ),
}));
jest.mock("../../services/confirmService", () => ({ __esModule: true, askConfirm: () => Promise.resolve(true), askReason: () => Promise.resolve("x") }));
jest.mock("../documents/DocumentActionsBar", () => ({ __esModule: true, default: () => null }));
jest.mock("../../components/LineFilter", () => () => null);
jest.mock("../../components/ExportMenu", () => () => null);
jest.mock("../purchasing/makloon/MakloonWizard", () => () => null);
jest.mock("../admin/po/POListTable", () => ({ onOpen }) => <button type="button" data-testid="buka-po" onClick={() => onOpen("po1")} />);
jest.mock("../admin/po/POCreateMenu", () => ({ onPick }) => <button type="button" data-testid="buat-po" onClick={() => onPick("finished")} />);
jest.mock("../admin/po/PODetailPanel", () => () => null);
jest.mock("../admin/po/POCompactPanel", () => ({ po, onAmend }) => <button type="button" data-testid="revisi-po" onClick={() => onAmend(po)} />);
jest.mock("../admin/po/POCreateForm", () => (p) => (
  <div>
    <button type="button" data-testid="isi-po" onClick={() => p.setFormData({ ...p.formData, supplier_id: "s1", supplier_name: "S", warehouse_id: "w1", ship_to_site_id: "l1",
      items: [{ product_id: "p1", quantity: 100, unit: "yard", price: 1 }] })} />
    <p data-testid="po-form-error">{p.error}</p>{p.alasan}
    <button type="button" data-testid="simpan-po" onClick={p.onSubmit} />
  </div>
));

import PurchaseOrderManagement from "../admin/PurchaseOrderManagement";
import CallOffModal from "../purchasing/CallOffModal";
import RFQDetailPanel from "../purchasing/RFQDetailPanel";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
Element.prototype.scrollIntoView = () => {};   // jsdom tidak punya
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
let roots = [];
const tunggu = async () => { for (let i = 0; i < 8; i += 1) await act(async () => { await Promise.resolve(); }); };
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await tunggu();
}
const klik = async (id) => { await act(async () => { q(id).click(); }); await tunggu(); };
const isi = async (id, nilai) => {
  const el = q(id);
  await act(async () => {
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set.call(el, nilai);
    el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
  });
};
const tolak = (code, message) => ({ response: { status: 409, data: { detail: { code, message } } } });
const LEBIH = tolak("LEBIH_KEBUTUHAN", "OD-1 · Kain: pembeliannya lebih 100 yard.");
const PEMASOK = tolak("BUKAN_PEMENANG", "OD-1 · Kain: CV Lain bukan pemenang sample.");
const terkirim = (jalur) => mockApi.post.mock.calls.filter((c) => c[0].endsWith(jalur)).map((c) => c[1]);
const PO = { id: "po1", po_number: "PO-1", version: 1, status: "pending", supplier_id: "s1", supplier_name: "S", expected_delivery_date: "2027-01-10",
  items: [{ product_id: "p1", sku: "A", product_name: "Kain", quantity: 10, unit: "yard", price: 1000 }] };
const RFQ = { id: "r1", rfq_number: "RFQ-1", status: "open", items: [{ line_id: "L1", sku: "A", product_name: "Kain", quantity: 100, unit: "yard" }],
  suppliers: [{ supplier_id: "s1", supplier_name: "S", quote_status: "quoted", total: 100, lines: [{ line_id: "L1", price: 1 }] }] };
const jawab = { "/purchase-orders/po1": PO, "/rfqs/r1": RFQ, "/rfqs/r1/compare": { suppliers: [], price_map: {}, lowest_per_line: {} },
  "/purchase-orders": { items: [PO], total: 1 }, "/purchase-orders/status-counts": { by_status: {}, total: 0 }, "/settings/effective": {} };

beforeEach(() => {
  window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} });
  mockApi.get.mockImplementation((url) => Promise.resolve({ data: jawab[url.replace("/api", "")] ?? [] }));
  mockApi.post.mockResolvedValue({ data: { ...PO, warnings: ["OD-1 · Kain: lebih 100 yard dari kebutuhan pesanan. Alasan: cadangan."] } });
});
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = []; document.body.innerHTML = ""; jest.resetAllMocks();
});

test("PO diketik: kedua alasan ditanyakan bergantian, terkirim bersama, lalu peringatannya terbaca", async () => {
  mockApi.post.mockRejectedValueOnce(PEMASOK).mockRejectedValueOnce(LEBIH);
  await mount(<PurchaseOrderManagement user={{ role: "admin", permissions: { purchase_order: ["view", "create", "update"] } }} selectedEntity="ent_ksc" />);
  await klik("buat-po");
  await klik("isi-po");
  await klik("simpan-po");
  expect(q("po-supplier-reason").textContent).toContain("bukan pemenang sample");
  expect(q("po-over-reason")).toBeNull();
  await isi("po-supplier-reason-isi", "pemenang kehabisan benang");
  await klik("simpan-po");
  expect(q("po-over-reason").textContent).toContain("lebih 100 yard");
  await isi("po-over-reason-isi", " cadangan ");
  await klik("simpan-po");
  expect(terkirim("/purchase-orders").map((b) => [b.supplier_reason, b.over_reason])).toEqual([["", ""], ["pemenang kehabisan benang", ""], ["pemenang kehabisan benang", "cadangan"]]);
  expect(document.body.textContent).toContain("lebih 100 yard dari kebutuhan pesanan. Alasan: cadangan.");
});

test("revisi PO: penolakannya tampil di jendela revisi dan alasannya ikut terkirim", async () => {
  mockApi.post.mockRejectedValueOnce(LEBIH);
  await mount(<PurchaseOrderManagement user={{ role: "admin", permissions: { purchase_order: ["view", "create", "update"] } }} selectedEntity="ent_ksc" />);
  await klik("buka-po");
  await klik("revisi-po");
  await isi("po-amend-reason", "tambah jumlah");
  await klik("po-amend-submit");
  expect(q("po-amend-modal").textContent).toContain("Isi alasan membeli lebih");
  await isi("po-amend-over-reason-isi", "cadangan");
  await klik("po-amend-submit");
  expect(terkirim("/amend").map((b) => b.over_reason)).toEqual(["", "cadangan"]);
  expect(q("po-amend-modal")).toBeNull();
});

test("penarikan dari kontrak dan pemenang RFQ: isian yang sama", async () => {
  mockApi.post.mockRejectedValueOnce(LEBIH);
  const jadi = jest.fn();
  await mount(<CallOffModal open blanket={{ id: "bk1", po_number: "KTR-1", supplier_name: "S", value_remaining: 1000, contract_items: [{ product_id: "p1", sku: "A", contract_price: 1, remaining_qty: 500, unit: "yard" }] }}
    onClose={() => {}} onCreated={jadi} />);
  await isi("calloff-qty-p1", "100");
  await klik("calloff-submit");
  await isi("calloff-over-reason-isi", "cadangan");
  await klik("calloff-submit");
  expect(terkirim("/call-off").map((b) => b.over_reason)).toEqual(["", "cadangan"]);
  expect(jadi).toHaveBeenCalled();
  mockApi.post.mockReset();
  mockApi.post.mockRejectedValueOnce(LEBIH).mockResolvedValue({ data: {} });
  await mount(<RFQDetailPanel rfqId="r1" currentUser={{ permissions: { rfq: ["view", "update", "approve", "award"] } }} onClose={() => {}} />);
  await isi("rfq-award-full-select", "s1");
  await klik("rfq-award-submit");
  await isi("rfq-award-over-reason-isi", "cadangan");
  await klik("rfq-award-submit");
  expect(terkirim("/award").map((b) => b.over_reason)).toEqual(["", "cadangan"]);
});
