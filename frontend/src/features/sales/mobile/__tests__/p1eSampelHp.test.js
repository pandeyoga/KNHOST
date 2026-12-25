// P1-E butir 6 — HP sales: "Buat sample" membawa jenisnya sampai katalog (S-15), kirim bukti pesanan dari kartunya (S-17).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import MobileCatalog from "../MobileCatalog";
import MobileOrders from "../MobileOrders";

jest.mock("../../../../services/apiClient", () => ({ __esModule: true, default: { get: async (u) => ({ data: String(u).includes("/pdf/doc-types") ? [{ doc_type: "sales_order", module: "order", esignable: true }] : [] }), post: async () => ({ data: {} }), defaults: { headers: { common: {} } } }, API: "/api" }));
jest.mock("../MobileOrderJourney", () => () => null);
jest.mock("../MobilePendingQueue", () => () => null);
jest.mock("../../../orders/DispatchPaymentGatePanel", () => () => null);
jest.mock("../../ekatalog/TombolEkatalog", () => () => null);
const mockBarang = { id: "p1", name: "Fine Summercotton 3 Hitam", base_unit: "yard" };
jest.mock("../../../pos/PosHighlightStrips", () => ({ PosRecommended: () => null, DeretanEtalase: ({ onAdd }) => (
  <button type="button" data-testid="stub-tambah" onClick={() => onAdd(mockBarang, 1, "yard")}>Tambah</button>) }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
let root;
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(el); });
  await act(async () => {});
}
afterEach(async () => { await act(async () => root.unmount()); document.body.innerHTML = ""; });

const katalog = (p) => <MobileCatalog data={{ products: [] }} cart={[]} entityId="ent_ksc" onAdd={p.onAdd} {...p} />;

test("Buat sample → tombol Tambah di katalog memasukkan sample; pitanya bisa dibatalkan", async () => {
  const onAdd = jest.fn(); const batal = jest.fn();
  await mount(katalog({ onAdd, sampel: true, onAkhiriSampel: batal }));
  await act(async () => { q("stub-tambah").click(); });
  expect(onAdd).toHaveBeenCalledWith(mockBarang, 0, "yard", { is_sample: true });
  await act(async () => { q("mobile-catalog-sampel-batal").click(); });
  expect(batal).toHaveBeenCalledTimes(1);
});

test("katalog biasa: Tambah tetap barang ecer, tanpa pita sample", async () => {
  const onAdd = jest.fn();
  await mount(katalog({ onAdd }));
  await act(async () => { q("stub-tambah").click(); });
  expect(onAdd).toHaveBeenCalledWith(mockBarang, 1, "yard");
  expect(q("mobile-catalog-sampel")).toBeNull();
});

test("kartu pesanan HP sales punya tombol cetak dan kirim WhatsApp", async () => {
  const user = { role: "sales", name: "Ayu", permissions: { order: ["view", "create"], document: ["view", "print"], document_delivery: ["send"] } };
  const order = { id: "so1", number: "KSC/SO-1", entity_id: "ent_ksc", status: "reserved", customer_id: "c1", customer_name: "Toko", payment_status: "unpaid",
    items: [{ product_id: "p1", product_name: "Ceruty", quantity: 50, price: 20000 }], pending_approvals: [] };
  await mount(<MobileOrders orders={[order]} role="sales" user={user} focusId="so1" />);
  for (const id of ["doc-act-preview", "doc-act-download", "doc-act-wa"]) expect(q(id)).not.toBeNull();
  expect(q("doc-act-esign")).toBeNull();
});
