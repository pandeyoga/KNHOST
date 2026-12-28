// PP-07 — memilih pemenang: penawaran yang dilihat ikut dikirim, yang lewat masa berlakunya dipastikan dulu, dan alasan yang diminta server ada isiannya.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockApi = { get: jest.fn(), post: jest.fn() };
jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api",
  default: { get: (...a) => mockApi.get(...a), post: (...a) => mockApi.post(...a), defaults: { headers: { common: {} } } } }));
jest.mock("../../components/KNSelect", () => ({ __esModule: true, default: ({ options = [], value, onValueChange, "data-testid": id }) => (
  <select data-testid={id} value={value} onChange={(e) => onValueChange(e.target.value)}><option value="" />{options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>) }));
jest.mock("../../services/confirmService", () => ({ __esModule: true, askConfirm: () => Promise.resolve(true) }));
jest.mock("../documents/DocumentActionsBar", () => ({ __esModule: true, default: () => null }));

import RFQDetailPanel from "../purchasing/RFQDetailPanel";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const tunggu = async () => { for (let i = 0; i < 8; i += 1) await act(async () => { await Promise.resolve(); }); };
const klik = async (id) => { await act(async () => { q(id).click(); }); await tunggu(); };
const isi = async (id, v) => {
  const el = q(id); const K = el.tagName === "SELECT" ? window.HTMLSelectElement : window.HTMLInputElement;
  await act(async () => { Object.getOwnPropertyDescriptor(K.prototype, "value").set.call(el, v); el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true })); });
  await tunggu();
};
const RFQ = { id: "r1", rfq_number: "RFQ-1", status: "open", items: [{ line_id: "L1", product_id: "p1", sku: "K-1", product_name: "Kain", quantity: 10, unit: "yard" }],
  suppliers: [{ supplier_id: "s1", supplier_name: "Pemasok", quote_status: "quoted", quoted_at: "2026-12-01T00:00:00Z", valid_until: "2026-01-01", lines: [{ line_id: "L1", price: 1000 }] }] };
const tolak = (code, message) => ({ response: { status: 409, data: { detail: { code, message } } } });
const kiriman = () => mockApi.post.mock.calls.filter((c) => c[0].endsWith("/award")).map((c) => c[1]);
let akar;
beforeEach(async () => {
  window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} });
  mockApi.get.mockImplementation((u) => Promise.resolve({ data: u.endsWith("/compare") ? { suppliers: [], price_map: {}, lowest_per_line: {} } : u.includes("/rfqs/r1") ? RFQ : [] }));
  mockApi.post.mockResolvedValue({ data: { pos: [] } });
  const host = document.createElement("div"); document.body.appendChild(host); akar = createRoot(host);
  await act(async () => { akar.render(<RFQDetailPanel rfqId="r1" currentUser={{ permissions: { rfq: ["view", "update", "approve", "award"] } }} onClose={() => {}} />); });
  await tunggu();
  await isi("rfq-award-full-select", "s1");
});
afterEach(async () => { await act(async () => { akar.unmount(); }); document.body.innerHTML = ""; jest.clearAllMocks(); });

test("penawaran lewat masa berlakunya: disebut di daftar, dipastikan dulu, baru dikirim", async () => {
  expect(q("rfq-valid-s1").textContent).toContain("sudah lewat");
  mockApi.post.mockRejectedValueOnce(tolak("PENAWARAN_LEWAT", "Penawaran Pemasok hanya berlaku sampai 2026-01-01."));
  await klik("rfq-award-submit");
  expect(kiriman()[0]).toMatchObject({ full_supplier_id: "s1", seen: { s1: "2026-12-01T00:00:00Z" } });
  expect(kiriman()[0].accept_expired).toBeUndefined();
  expect(q("rfq-award-expired").textContent).toContain("2026-01-01");
  await klik("rfq-award-expired-ok");
  expect(kiriman()[1].accept_expired).toBe(true);
});

test("penawaran diubah orang lain: dimuat ulang", async () => {
  const n = mockApi.get.mock.calls.length;
  mockApi.post.mockRejectedValueOnce(tolak("PENAWARAN_BERUBAH", "Penawaran Pemasok baru saja diubah Ani."));
  await klik("rfq-award-submit");
  expect(mockApi.get.mock.calls.length).toBeGreaterThan(n);
  expect(document.body.textContent).toContain("baru saja diubah Ani");
});

test("barang yang biasanya dimakloon: alasannya diisi di sini; penawaran lama yang tidak menyebut PPN ditanyakan", async () => {
  mockApi.post.mockRejectedValueOnce(tolak("ALASAN_JALUR", "rute utama K-1 adalah makloon"));
  await klik("rfq-award-submit");
  await isi("rfq-award-route-reason-isi", "makloon penuh");
  await isi("rfq-award-price-incl", "yes");
  await klik("rfq-award-submit");
  expect(kiriman()[1]).toMatchObject({ route_reason: "makloon penuh", price_includes_ppn: true });
});

test("penawaran menyebut harganya sudah termasuk PPN atau belum, dan ikut tersimpan", async () => {
  await klik("rfq-quote-btn-s1");
  await klik("rfq-quote-save");
  expect(document.body.textContent).toContain("sudah termasuk PPN atau belum");
  expect(mockApi.post).not.toHaveBeenCalled();
  await isi("rfq-quote-price-incl", "yes");
  await klik("rfq-quote-save");
  expect(mockApi.post.mock.calls[0]).toMatchObject(["/api/rfqs/r1/quote", { supplier_id: "s1", price_includes_ppn: true, lines: [{ line_id: "L1", price: 1000 }] }]);
});
