// PP-07 — harga di form retur beli datang dari server (tanpa PPN), yang diketik orang tidak ditimpa, dan yang belum diketahui diisi orangnya.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import PurchaseReturns from "../purchasing/PurchaseReturns";

const mockGet = jest.fn(); const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api", setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), delete: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } } } }));
jest.mock("../../components/KNSelect", () => {
  const M = ({ value, onValueChange, options = [], "data-testid": tid }) => (
    <select data-testid={tid} value={value ?? ""} onChange={(e) => onValueChange(e.target.value)}>{options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>);
  return { __esModule: true, default: M, KNSelect: M };
});
jest.mock("../../components/ProductSelect", () => { const M = ({ valueName, triggerTestId }) => <span data-testid={triggerTestId}>{valueName}</span>; return { __esModule: true, default: M, ProductSelect: M }; });
jest.mock("../../components/LineFilter", () => () => null);
jest.mock("../../components/ExportMenu", () => () => null);
jest.mock("../purchasing/RollPickerModal", () => () => null);
jest.mock("../documents/DocumentActionsBar", () => () => null);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

// PO lama 111.000 sudah termasuk PPN, diskon 10%: harga returnya 90.000 per yard, bukan 111.000.
const PO = { id: "po_1", po_number: "PO-77", supplier_id: "sup_1", warehouse_id: "wh_1", total_amount: 1000, items: [{ product_id: "p1", quantity: 10, price: 111000 }, { product_id: "p2", quantity: 5, price: 0 }] };
const BARANG = [{ id: "p1", sku: "KN-1", name: "Katun Satu", base_unit: "yard" }, { id: "p2", sku: "KN-2", name: "Katun Dua", base_unit: "yard" }];
const HARGA = { p1: { price: 90000, source: "po", note: "Harga di PO-77, tanpa PPN" }, p2: { price: 0, source: "", note: "Harga beli KN-2 belum ada di PO mana pun. Isi harganya, atau minta Pembelian yang mengisinya." } };
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const flush = async (n = 10) => { for (let i = 0; i < n; i += 1) await act(async () => {}); };
const klik = async (id) => { await act(async () => { q(id).dispatchEvent(new MouseEvent("click", { bubbles: true })); }); await flush(); };
const isi = async (id, v) => {
  const el = q(id);
  await act(async () => { Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set.call(el, v); el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true })); });
  await flush();
};
let root;
beforeEach(() => {
  window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} });
  mockGet.mockImplementation((u, c) => Promise.resolve({ data: u.endsWith("/purchase-returns/price") ? HARGA[c.params.product_id] : u.endsWith("/products") ? { items: BARANG, total: 2 } : u.endsWith("/purchase-orders") ? [PO]
    : u.endsWith("/suppliers") ? [{ id: "sup_1", code: "S1", name: "Pemasok" }] : u.endsWith("/warehouses") ? [{ id: "wh_1", code: "G1", name: "Gudang" }] : u.endsWith("/purchase-returns") ? { items: [], total: 0 } : [] }));
  mockPost.mockResolvedValue({ data: { id: "r1", number: "PRET-1", status: "pending_approval" } });
});
afterEach(async () => { await act(async () => { root.unmount(); }); document.body.innerHTML = ""; jest.clearAllMocks(); });

test("harga PO asalnya dari server; yang belum ada disebut dan diisi orangnya; hanya ketikan yang dikirim", async () => {
  const host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<EntityScopeProvider selectedEntity="ent_ksc" entities={[{ id: "ent_ksc", legal_name: "PT Uji", short_name: "Uji" }]}>
    <PurchaseReturns currentUser={{ name: "Admin", permissions: { purchase_return: ["view", "create"] } }} selectedEntity="ent_ksc" /></EntityScopeProvider>); });
  await flush();
  await klik("create-return-button");
  await isi("return-supplier-select", "sup_1");
  await isi("return-po-select", "po_1");
  expect([q("return-item-price-0").value.replace(/\D/g, ""), q("return-item-price-1").value]).toEqual(["90000", ""]);
  expect(q("return-item-price-note-0").textContent).toContain("tanpa PPN");
  expect(q("return-item-price-note-1").textContent).toContain("belum ada");
  await isi("return-item-price-1", "42000");
  await isi("return-item-qty-0", "4");
  await isi("return-item-qty-1", "2");
  await klik("submit-return-button");
  expect(mockPost.mock.calls[0][1].items.map((i) => [i.product_id, i.price])).toEqual([["p1", 0], ["p2", 42000]]);
});
