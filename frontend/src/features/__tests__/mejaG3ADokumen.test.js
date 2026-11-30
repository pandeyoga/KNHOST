// G3-A T7 — pemanggil bar dokumen lama meneruskan `currentUser`. Tanpa `currentUser`, `DocumentActionsBar` memakai mode
// "pemanggil lama" (semua tombol cetak/WA tampil; server yang menolak). Tiga pemanggil ini dulu tidak meneruskannya:
// Perjalanan Pesanan (Faktur Komersial), daftar ambil Barang Keluar (Surat Pengambilan Barang), rincian Retur Pembelian.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import OrderJourneyPanel from "../orders/OrderJourneyPanel";
import PickListPanel from "../wms/PickListPanel";
import ReturnDetailPanel from "../purchasing/ReturnDetailPanel";

const mockBar = jest.fn();
jest.mock("../documents/DocumentActionsBar", () => (props) => { mockBar(props); return null; });
const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } } },
  API: "/api",
}));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
let roots = [];
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(el); });
  for (let i = 0; i < 4; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
  return host;
}
const USER = { id: "u_g3a", role: "cr_gudang", permissions: { wms: ["view"], document: ["view"] } };

beforeEach(() => {
  mockGet.mockImplementation((u) => {
    const url = String(u);
    if (url.includes("/journey")) {
      return Promise.resolve({ data: { steps: [], commercial_invoice: { available: true, number: "INV-1" }, progress: {} } });
    }
    if (url.includes("/pick-list")) return Promise.resolve({ data: { rolls: [], pending_cuts: [], unit: "yard" } });
    return Promise.resolve({ data: {} });
  });
});
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = ""; mockBar.mockReset();
});

const barUntuk = (docType) => mockBar.mock.calls.map(([p]) => p).filter((p) => p.docType === docType);

test("Perjalanan Pesanan meneruskan currentUser ke bar Faktur Komersial", async () => {
  await mount(<OrderJourneyPanel orderId="so1" orderNumber="SO-1" currentUser={USER} />);
  const bar = barUntuk("invoice");
  expect(bar.length).toBeGreaterThan(0);
  expect(bar.every((p) => p.currentUser === USER)).toBe(true);
});

test("daftar ambil Barang Keluar meneruskan currentUser ke bar Surat Pengambilan Barang", async () => {
  await mount(<PickListPanel task={{ id: "t1", order_id: "so1", order_number: "SO-1" }} onPick={() => {}} currentUser={USER} />);
  const bar = barUntuk("picking_list");
  expect(bar.length).toBeGreaterThan(0);
  expect(bar.every((p) => p.currentUser === USER)).toBe(true);
});

test("rincian Retur Pembelian meneruskan currentUser ke bar dokumen retur", async () => {
  const ret = { id: "pr1", number: "RB-1", entity_id: "ent_ksc", status: "draft", items: [], supplier_id: "s1" };
  await mount(<ReturnDetailPanel ret={ret} supName={() => "Pemasok"} onClose={() => {}} onChanged={() => {}}
    currentUser={USER} />);
  const bar = barUntuk("purchase_return");
  expect(bar.length).toBeGreaterThan(0);
  expect(bar.every((p) => p.currentUser === USER)).toBe(true);
});
