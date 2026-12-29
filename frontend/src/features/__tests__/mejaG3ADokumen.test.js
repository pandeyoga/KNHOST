// G3-A T7 — pemanggil bar dokumen lama meneruskan `currentUser`. Tanpa `currentUser`, `DocumentActionsBar` memakai mode
// "pemanggil lama" (semua tombol cetak/WA tampil; server yang menolak). Tiga pemanggil ini dulu tidak meneruskannya:
// Perjalanan Pesanan (Faktur Komersial) dan rincian Retur Pembelian. Picking list Barang Keluar mencetak lewat tombolnya sendiri dengan izin yang sama.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import OrderJourneyPanel from "../orders/OrderJourneyPanel";
import PickingListRinci from "../wms/outbound/PickingListRinci";
import { setAccessContext } from "../../config/roles";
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

const PL = { order_id: "so1", rencana_id: "rk1", warehouse_id: "w1", gudang: "Gudang Woven", order_number: "SO-1", customer_name: "Toko P", status: "belum_diambil", status_label: "Belum diambil", cara: "kirim", jalur: { cara: "langsung" },
  roll: { total: 1, diambil: 0, dibawa: 0, tiba: 0 }, barang: [], bawaan: [], aksi: { bawa: null }, rolls: [{ roll_id: "r1", roll_no: "RL-1", product_name: "Katun", panjang: 50, satuan: "yard", keadaan: "belum_diambil" }] };
beforeEach(() => {
  mockGet.mockImplementation((u) => {
    const url = String(u);
    if (url.includes("/journey")) {
      return Promise.resolve({ data: { steps: [], commercial_invoice: { available: true, number: "INV-1" }, progress: {} } });
    }
    if (url.includes("/picking-list/")) return Promise.resolve({ data: PL });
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

test("picking list Barang Keluar: tombol Cetak hanya untuk yang boleh mencetak dokumen", async () => {
  setAccessContext({ role: "cr_gudang", permissions: { wms: ["view"], document: ["view"] } });
  const tanpa = await mount(<PickingListRinci baris={PL} user={USER} />);
  expect(tanpa.querySelector('[data-testid="pl-roll"]')).not.toBeNull();
  expect(tanpa.querySelector('[data-testid="pl-cetak"]')).toBeNull();
  setAccessContext({ role: "cr_gudang", permissions: { wms: ["view"], document: ["view", "print"] } });
  const boleh = await mount(<PickingListRinci baris={PL} user={USER} />);
  expect(boleh.querySelector('[data-testid="pl-cetak"]')).not.toBeNull();
  setAccessContext(null);
});

test("rincian Retur Pembelian meneruskan currentUser ke bar dokumen retur", async () => {
  const ret = { id: "pr1", number: "RB-1", entity_id: "ent_ksc", status: "draft", items: [], supplier_id: "s1" };
  await mount(<ReturnDetailPanel ret={ret} supName={() => "Pemasok"} onClose={() => {}} onChanged={() => {}}
    currentUser={USER} />);
  const bar = barUntuk("purchase_return");
  expect(bar.length).toBeGreaterThan(0);
  expect(bar.every((p) => p.currentUser === USER)).toBe(true);
});
