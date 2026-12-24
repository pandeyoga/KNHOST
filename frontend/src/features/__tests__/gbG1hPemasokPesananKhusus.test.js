// G1-H — PR barang pesanan khusus di layar pembelian: alasan memilih pemasok ikut terkirim dari ketiga pintu (baris ini, seluruh PR,
// gabungan), dan peringatannya terbaca di jendela yang masih terbuka, bukan hanya di halaman di belakangnya.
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
    <select data-testid={id} value={value} onChange={(e) => onValueChange(e.target.value)}>
      <option value="" />{options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  ),
}));
jest.mock("../documents/DocumentActionsBar", () => ({ __esModule: true, default: () => null }));
jest.mock("../../components/SiteSelect", () => ({ __esModule: true, default: () => null }));
jest.mock("../../components/LineFilter", () => () => null);
jest.mock("../../components/ExportMenu", () => () => null);

import { EntityScopeProvider } from "../../context/EntityScopeContext";
import DetailPanel from "../purchasing/PurchaseRequisitionDetailPanel";
import PurchaseRequisitions from "../purchasing/PurchaseRequisitions";
import { MergeModal } from "../purchasing/PrMergePanel";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
let roots = [];
const tunggu = async () => { for (let i = 0; i < 5; i += 1) await act(async () => { await Promise.resolve(); }); };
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
  const kelas = el.tagName === "SELECT" ? window.HTMLSelectElement : window.HTMLInputElement;
  await act(async () => {
    Object.getOwnPropertyDescriptor(kelas.prototype, "value").set.call(el, nilai);
    el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
  });
};
const PEMASOK = [{ id: "s1", name: "Pemenang" }, { id: "s2", name: "Pemasok Lain" }];
const pr = (lain = {}) => ({
  id: "pr1", number: "PR-1", status: "approved", source: "special_order", warehouse_id: "w1", total_est_amount: 100,
  items: [{ line_no: 1, product_id: "p1", sku: "K-1", product_name: "Kain", quantity: 100, unit: "yard", fulfillment_mode: "purchase" }], ...lain,
});
const INGAT = "Kain: Pemasok Lain bukan pemenang sample (Pemenang).";
const terkirim = (jalur) => mockApi.post.mock.calls.find((c) => c[0].endsWith(jalur))?.[1];

beforeEach(() => {
  window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
  mockApi.get.mockResolvedValue({ data: {
    lines: [{ line_no: 1, product_id: "p1", product_name: "Kain", quantity: 100, unit: "yard", fulfillment_mode: "purchase", remaining_qty: 100, realizations: [] }], summary: {} } });
  mockApi.post.mockResolvedValue({ data: { po: { po_number: "PO-9" }, prs: [], warnings: [INGAT] } });
});
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = []; document.body.innerHTML = ""; jest.clearAllMocks();
});

const rincian = (p, onChanged = jest.fn()) => mount(<DetailPanel pr={p} canApprove suppliers={PEMASOK} warehouses={[]} onBack={() => {}} onChanged={onChanged} reload={() => {}} />);

test("jadikan PO: alasan pemasok lain terkirim dan peringatannya tampil di jendela rincian", async () => {
  const kabar = jest.fn();
  await rincian(pr(), kabar);
  expect(q("pr-supplier-warnings")).toBeNull();
  await klik("pr-action-convert");
  await isi("pr-convert-supplier", "s2");
  await isi("pr-convert-supplier-reason", " pemenang kehabisan benang ");
  await klik("pr-convert-confirm");
  expect(terkirim("/convert-to-po")).toMatchObject({ supplier_id: "s2", supplier_reason: "pemenang kehabisan benang" });
  expect(q("pr-supplier-warnings").textContent).toContain(INGAT);
  expect(kabar.mock.calls[0][0]).toBe(`PO-9 dibuat. Perhatikan: ${INGAT}`);
});

test("PO dari baris pemenuhan: alasan dan peringatan yang sama", async () => {
  await rincian(pr());
  await klik("pr-realize-po-open");
  await isi("pr-realize-supplier", "s2");
  await isi("pr-realize-supplier-reason", "pemenang kehabisan benang");
  await klik("pr-realize-confirm");
  expect(terkirim("/realize-po")).toMatchObject({ supplier_id: "s2", supplier_reason: "pemenang kehabisan benang" });
  expect(q("pr-supplier-warnings").textContent).toContain(INGAT);
});

test("gabung permintaan: alasan diminta bila salah satunya dari pesanan khusus, termasuk PR manual yang tertaut", async () => {
  const selesai = jest.fn();
  await mount(<MergeModal prs={[pr({ source: "manual" }), pr({ id: "pr2", number: "PR-2", source: "manual", special_order_ids: ["od1"] })]} suppliers={PEMASOK} onClose={() => {}} onDone={selesai} />);
  await isi("pr-merge-supplier", "s2");
  await isi("pr-merge-supplier-reason", "pemenang kehabisan benang");
  await klik("pr-merge-submit");
  expect(terkirim("/realize-many")).toMatchObject({ supplier_id: "s2", supplier_reason: "pemenang kehabisan benang" });
  expect(selesai).toHaveBeenCalled();
});

test("permintaan biasa tidak menanyakan alasan pemasok", async () => {
  await rincian(pr({ source: "manual" }));
  await klik("pr-action-convert");
  expect(q("pr-convert-supplier-reason")).toBeNull();
});

test.each([["komputer", 1366], ["HP", 390]])("menggabungkan permintaan bisa dari daftar di %s", async (_, lebar) => {
  const lama = window.innerWidth;
  window.innerWidth = lebar;
  window.matchMedia = () => ({ matches: lebar < 640, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} });
  const isiDaftar = [pr(), pr({ id: "pr2", number: "PR-2" }), pr({ id: "pr3", number: "PR-3", status: "pending_approval" })];
  mockApi.get.mockImplementation((u) => Promise.resolve({ data: u.endsWith("/merge-suggestions") ? { groups: [] }
    : u.endsWith("/purchase-requisitions") ? { items: isiDaftar, total: 3, page: 1, page_size: 20, has_more: false, by_status: { approved: 2, pending_approval: 1 } } : [] }));
  await mount(<EntityScopeProvider selectedEntity="ent_ksc" entities={[{ id: "ent_ksc", short_name: "KSC" }]}>
    <PurchaseRequisitions currentUser={{ permissions: { purchase_order: ["create"] } }} selectedEntity="ent_ksc" /></EntityScopeProvider>);
  expect(document.body.querySelector(".rt-card") !== null).toBe(lebar < 640);
  expect(q("pr-pick-pr3")).toBeNull();   // belum disetujui
  await klik("pr-pick-pr1");
  expect(q("pr-detail")).toBeNull();     // mencentang tidak ikut membuka rinciannya
  await klik("pr-pick-pr2");
  await klik("pr-merge-open");
  expect(q("pr-merge-supplier-reason")).not.toBeNull();
  window.innerWidth = lama;
});
