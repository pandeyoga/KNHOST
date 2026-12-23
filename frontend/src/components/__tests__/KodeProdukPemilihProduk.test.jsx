// KODE (22 Des, Task 3) — pemilih produk mencari lewat server (`GET /api/products?q=`): kode lama yang sama persis
// menemukan produk berkode baru dan baris itu diberi tanda "ditemukan lewat kode lama". Kecocokan kategori tetap.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ProductSelect from "../ProductSelect";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../ProductColorChip", () => () => null);
jest.mock("../SupersedeHint", () => () => null);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const BARU = { id: "p1", sku: "KF-WV26000001-L-ABC-001", name: "Rayon Navy", category: "Woven", stage: "finished", base_unit: "meter" };
const LAIN = { id: "p2", sku: "KF-KN26000001-L-ABC-001", name: "Kaos Putih", category: "Knitting", stage: "finished", base_unit: "meter" };

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const tunggu = async (ms = 0) => { for (let i = 0; i < 6; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, ms)); }); };
const ketik = async (value) => {
  const el = q("product-select-search");
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
};
let akar = [];
afterEach(async () => {
  for (const r of akar) await act(async () => { r.unmount(); });
  akar = [];
  document.body.innerHTML = "";
  mockGet.mockReset();
});
async function buka() {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  akar.push(root);
  await act(async () => { root.render(<ProductSelect onSelect={() => {}} />); });
  await act(async () => { q("product-select-trigger").click(); });
  await tunggu();
}

test("kode lama → produk berkode baru dari server, bertanda 'ditemukan lewat kode lama'", async () => {
  mockGet.mockImplementation((url, cfg) => Promise.resolve({ data: cfg?.params?.q
    ? [{ ...BARU, kode_lama: ["KNWVN0012-L-NVY"], ditemukan_lewat: "kode_lama" }] : [BARU, LAIN] }));
  await buka();
  expect(q("product-select-item-p1")).not.toBeNull();
  expect(q("product-select-item-p2")).not.toBeNull();
  await ketik("knwvn0012-l-nvy");
  await tunggu(120);
  expect(mockGet).toHaveBeenCalledWith("/api/products", { params: { q: "knwvn0012-l-nvy" } });
  expect(q("product-select-item-p2")).toBeNull();
  const tanda = q("product-select-kode-lama-p1");
  expect(tanda.textContent).toContain("ditemukan lewat kode lama");
  expect(tanda.textContent).toContain("KNWVN0012-L-NVY");
  expect(tanda.textContent).toContain(BARU.sku);
});

test("cari biasa: hasil server tanpa tanda; kecocokan kategori dari daftar tetap tampil", async () => {
  mockGet.mockImplementation((url, cfg) => Promise.resolve({ data: cfg?.params?.q === "knit" ? [] : [BARU, LAIN] }));
  await buka();
  await ketik("knit");
  await tunggu(120);
  expect(q("product-select-item-p2")).not.toBeNull();   // kategori "Knitting"
  expect(q("product-select-item-p1")).toBeNull();
  expect(q("product-select-kode-lama-p2")).toBeNull();
});
