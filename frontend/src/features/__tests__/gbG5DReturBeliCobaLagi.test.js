// G5-D — Retur Beli: bila data barang gagal dibaca, cukup tombol "Coba lagi"; PO dan barangnya tidak dipilih ulang dan
// isian yang sudah diketik tetap ada.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import PurchaseReturns from "../purchasing/PurchaseReturns";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), delete: () => Promise.resolve({ data: {} }),
    defaults: { headers: { common: {} } } },
  API: "/api", setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../components/KNSelect", () => {
  const M = ({ value, onValueChange, options = [], "data-testid": tid }) => (
    <select data-testid={tid} value={value ?? ""} onChange={(e) => onValueChange(e.target.value)}>
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: M, KNSelect: M };
});
jest.mock("../../components/ProductSelect", () => {
  const M = ({ valueName, triggerTestId }) => <span data-testid={triggerTestId}>{valueName}</span>;
  return { __esModule: true, default: M, ProductSelect: M };
});
jest.mock("../../components/LineFilter", () => () => null);
jest.mock("../../components/ExportMenu", () => () => null);
jest.mock("../purchasing/RollPickerModal", () => () => null);
jest.mock("../documents/DocumentActionsBar", () => () => null);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const PO = { id: "po_1", po_number: "PO-00077", supplier_id: "sup_1", warehouse_id: "wh_1", total_amount: 1000, status: "received",
  items: [{ product_id: "p1", quantity: 10, price: 1000 }, { product_id: "p2", quantity: 5, price: 2000 }] };
const BARANG = { p1: { id: "p1", sku: "KN-1", name: "Katun Satu", base_unit: "yard" }, p2: { id: "p2", sku: "KN-2", name: "Katun Dua", base_unit: "kg" } };
const USER = { name: "Admin", permissions: { purchase_return: ["view", "create"] } };
const ENTS = [{ id: "ent_ksc", legal_name: "PT Uji", short_name: "Uji" }];
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 8) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let root;
let jawabBarang;   // giliran jawaban server untuk /products: larik barang, atau galat
async function click(el) { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); await flush(); }
async function isi(id, v) {
  const el = q(id);
  await act(async () => {
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set.call(el, v);
    el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
  });
  await flush();
}
async function buka() {
  mockGet.mockImplementation((url) => {
    if (url.endsWith("/products")) {
      const j = jawabBarang.shift();
      return j instanceof Error ? Promise.reject(j) : Promise.resolve({ data: { items: j || [], total: (j || []).length } });
    }
    const data = url.endsWith("/purchase-orders") ? [PO] : url.endsWith("/suppliers") ? [{ id: "sup_1", code: "S1", name: "Pemasok" }]
      : url.endsWith("/warehouses") ? [{ id: "wh_1", code: "G1", name: "Gudang" }] : url.endsWith("/purchase-returns") ? { items: [], total: 0 } : [];
    return Promise.resolve({ data });
  });
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<EntityScopeProvider selectedEntity="ent_ksc" entities={ENTS}><PurchaseReturns currentUser={USER} selectedEntity="ent_ksc" /></EntityScopeProvider>); });
  await flush();
  await click(q("create-return-button"));
  await isi("return-supplier-select", "sup_1");
}
afterEach(async () => { await act(async () => { root.unmount(); }); mockGet.mockReset(); mockPost.mockReset(); document.body.innerHTML = ""; });

test("barang pada PO gagal dibaca: Coba lagi mengisi PO itu tanpa memilih ulang", async () => {
  jawabBarang = [new Error("putus"), [BARANG.p1, BARANG.p2]];
  await buka();
  await isi("return-reason-input", "dua roll cacat");
  await isi("return-po-select", "po_1");
  expect(q("return-barang-error").textContent).toContain("PO-00077");
  expect(q("return-item-qty-1")).toBeNull();                       // belum terisi setengah jalan
  await click(q("return-barang-error-retry"));
  expect(q("return-barang-error")).toBeNull();
  expect(q("return-po-select").value).toBe("po_1");
  expect(q("return-item-product-1").textContent).toContain("Katun Dua");
  expect(q("return-reason-input").value).toBe("dua roll cacat");
});

test("satu barang belum terbaca saat disimpan: Coba lagi membacanya, jumlah yang diketik tetap", async () => {
  jawabBarang = [[BARANG.p1], new Error("putus"), [BARANG.p2]];
  await buka();
  await isi("return-po-select", "po_1");
  expect(q("return-barang-error")).not.toBeNull();
  await isi("return-item-qty-1", "3");
  await click(q("submit-return-button"));
  expect(mockPost).not.toHaveBeenCalled();                         // satuannya tidak ditebak
  expect(document.body.textContent).not.toContain("pilih ulang");
  await click(q("return-barang-error-retry"));
  expect(q("return-barang-error")).toBeNull();
  expect(q("return-item-qty-1").value).toBe("3");
  mockPost.mockResolvedValue({ data: { id: "r1", number: "PRET-1", status: "draft" } });
  await click(q("submit-return-button"));
  expect(mockPost.mock.calls[0][1].items).toEqual([expect.objectContaining({ product_id: "p2", quantity: 3, unit: "kg" })]);
});

test("server tidak mengirim barangnya: Coba lagi tetap menanyakan barang itu", async () => {
  jawabBarang = [[BARANG.p1], [], [BARANG.p2]];
  await buka();
  await isi("return-po-select", "po_1");
  await isi("return-item-qty-1", "3");
  await click(q("submit-return-button"));
  await click(q("return-barang-error-retry"));
  expect(q("return-item-product-1").textContent).toContain("Katun Dua");
});
