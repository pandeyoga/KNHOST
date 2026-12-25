// G3-A putaran 6 — PDF yang belum sempat dibuat (server sedang membuat PDF lain) memberi kalimat dari server di setiap layar
// pencetaknya. Jawabannya datang sebagai berkas (blob), jadi dulu kalimatnya hilang: tertulis kalimat umum, atau tidak ada.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockGet = jest.fn();
const mockPost = jest.fn(() => Promise.resolve({ data: {} }));
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } },
  API: "/api", setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../hooks/useBlobUrl", () => ({ __esModule: true, downloadFile: (url) => mockGet(url), default: () => ({}), useBlobUrl: () => ({}) }));
jest.mock("../../components/KNSelect", () => ({ __esModule: true, default: () => null, KNSelect: () => null }));
jest.mock("../../components/KNDatePicker", () => ({ __esModule: true, default: () => null }));

/* eslint-disable import/first */
import CustomerStatementTab from "../crm/CustomerStatementTab";
import SupplierStatementTab from "../purchasing/SupplierStatementTab";
import SampleWorkOrderBox from "../rnd/SampleWorkOrderBox";
import TraceGraph from "../documents/trace/TraceGraph";
import WhatsAppModal from "../documents/WhatsAppModal";
import DaftarAmbil from "../logistics/rencana/DaftarAmbil";
import { setAccessContext } from "../../config/roles";
/* eslint-enable import/first */

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
const PESAN = "Server masih membuat PDF lain, jadi PDF ini belum sempat dibuat. Coba lagi beberapa menit lagi.";
const RK = { rows: [], opening_balance: 0, closing_balance: 0, from: "2026-01-01", to: "2026-11-30", penalties: { rows: [], opening_balance: 0, closing_balance: 0 } };
const penuh = () => Promise.reject({ response: { status: 503, data: new Blob([JSON.stringify({ detail: PESAN })], { type: "application/json" }) } });
const jalur = (peta) => mockGet.mockImplementation((url) => {
  if (/\.pdf$|\/pdf\/render\//.test(url)) return penuh();
  const k = Object.keys(peta).find((x) => url.includes(x));
  return Promise.resolve({ data: k ? peta[k] : {} });
});
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const tunggu = async () => { for (let i = 0; i < 6; i += 1) await act(async () => { await new Promise((r) => { setTimeout(r, 0); }); }); };
let roots = [];
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(el); }); await tunggu();
}
async function klik(id) { await act(async () => { q(id).click(); }); await tunggu(); }
afterEach(async () => { for (const r of roots) await act(async () => { r.unmount(); }); roots = []; document.body.innerHTML = ""; mockGet.mockReset(); });
const CETAK = { permissions: { document: ["print"], customer: ["view"], supplier: ["view"] } };

test("rekening koran pelanggan dan pemasok menampilkan kalimat server", async () => {
  jalur({ "/statement": RK });
  await mount(<CustomerStatementTab customer={{ id: "c1", entity_id: "ent_ksc" }} currentUser={CETAK} selectedEntity="ent_ksc" />);
  await klik("customer-statement-pdf");
  expect(document.body.textContent).toContain(PESAN);
  document.body.innerHTML = "";
  await mount(<SupplierStatementTab supplier={{ id: "s1", entity_id: "ent_ksc" }} currentUser={CETAK} selectedEntity="ent_ksc" />);
  await klik("supplier-statement-pdf");
  expect(document.body.textContent).toContain(PESAN);
});

test("surat perintah sample dan unduhan di jejak dokumen menampilkan kalimat server", async () => {
  jalur({});
  const galat = jest.fn();
  await mount(<SampleWorkOrderBox sample={{ id: "sp1", participants: [{ supplier_id: "s1", supplier_name: "Pemasok" }] }} onError={galat} />);
  await klik("sample-wo-print-s1");
  expect(galat).toHaveBeenCalledWith(PESAN);
  const node = { key: "a", doc_id: "d1", doc_type: "sales_order", number: "SO-1", label: "Pesanan", pdf_doc_type: "sales_order", link: {} };
  await mount(<TraceGraph trace={{ nodes: [node], edges: [], groups: [{ doc_type: "sales_order", label: "Pesanan", docs: [node] }] }} onAnchor={() => {}} onOpen={() => {}} />);
  await klik("trace-pdf-download-d1");
  expect(q("trace-pdf-galat-d1").textContent).toBe(PESAN);
});

test("kiriman WhatsApp otomatis yang gagal dicetak tertulis sebabnya di riwayat", async () => {
  jalur({ "/deliveries/sales_order/so1": { deliveries: [{ id: "w1", to: "62811", status: "failed", error: PESAN, sent_at: "2026-12-25T01:00:00", attachment_name: "" }] } });
  await mount(<WhatsAppModal open onClose={() => {}} doc={{ doc_type: "sales_order", source_id: "so1", label: "Pesanan", number: "SO-1" }} />);
  expect(q("wa-history-error-w1").textContent).toBe(PESAN);
});

test("daftar ambil barang menampilkan kalimat server", async () => {
  setAccessContext({ role: "sopir_uji", permissions: { document: ["print"], logistics: ["view", "manage"] }, view_resources: {} });
  mockPost.mockImplementation((url) => {
    if (url.endsWith("/picking-list/cetak")) return penuh();
    if (url.endsWith("/picking-list")) return Promise.resolve({ data: { orders: [{ id: "so1", number: "SO-1" }], lain: 0, warehouses: [{ warehouse_id: "w1", warehouse_name: "Gudang", picked_count: 0, roll_count: 0, rolls: [], tanpa_roll: [] }] } });
    return Promise.resolve({ data: { orders: [], rows: [] } });
  });
  await mount(<DaftarAmbil kiriman={[{ order_id: "so1" }]} onClose={() => {}} />);
  await klik("daftar-ambil-cetak");
  expect(q("daftar-ambil-galat").textContent).toContain(PESAN);
});
