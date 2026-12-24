// G4-C T3 (VB-1) — Keuangan › Hutang › Pemasok Non-produk: daftar berhalaman dari `/expense-vendors`, tombol "Tambah
// vendor" hanya untuk izin `vendor_biaya.create`, keterangan "Dipakai semua PT; tagihannya per PT", pop-up tambah
// mengirim POST; Pembelian › Supplier meminta `jenis=produk`.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ExpenseVendorsView from "../ExpenseVendorsView";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: () => Promise.resolve({ data: {} }),
    put: () => Promise.resolve({ data: {} }), delete: () => Promise.resolve({ data: {} }),
    defaults: { headers: { common: {} } },
  },
  API: "/api",
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const VENDOR = { id: "sup_atk", code: "SUP-00042", name: "Toko ATK Sentosa", goods_type: "ATK", npwp: "",
  default_expense_account_code: "6-4100", payment_term_code: "NET30", status: "active", vendor_kind: "non_produk" };
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 12) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await flush();
}
const pengguna = (perms) => ({ id: "u1", role: "finance", permissions: perms });

beforeEach(() => {
  jest.useFakeTimers({ doNotFake: ["queueMicrotask", "nextTick", "setImmediate"] });
  mockGet.mockImplementation((url) => Promise.resolve({
    data: url.endsWith("/expense-vendors/meta") ? { akun_beban: [{ code: "6-4100", name: "Beban ATK" }] }
      : url.endsWith("/payment-terms") ? [] : url.includes("/expense-vendors/") ? VENDOR
        : { items: [VENDOR], total: 1, page: 1, page_size: 20 } }));
  mockPost.mockImplementation(() => Promise.resolve({ data: { ...VENDOR, id: "sup_baru", code: "SUP-00043" } }));
});
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = [];
  document.body.innerHTML = "";
  jest.useRealTimers();
});

async function tunggu() { await act(async () => { jest.advanceTimersByTime(400); }); await flush(); }

test("daftar memuat /expense-vendors berhalaman dan menampilkan vendor", async () => {
  await mount(<ExpenseVendorsView currentUser={pengguna({ vendor_biaya: ["view"] })} />);
  await tunggu();
  const panggil = mockGet.mock.calls.find(([u]) => u === "/api/expense-vendors");
  expect(panggil).toBeTruthy();
  expect(panggil[1].params).toMatchObject({ status: "active", page: 1 });
  expect(q("expense-vendor-row-sup_atk").textContent).toContain("Toko ATK Sentosa");
  expect(q("expense-vendors-header-help")).not.toBeNull();   // "Dipakai semua PT; tagihannya per PT." di tombol ?
});

test("tombol Tambah pemasok hanya dengan izin vendor_biaya.create", async () => {
  await mount(<ExpenseVendorsView currentUser={pengguna({ vendor_biaya: ["view"] })} />);
  await tunggu();
  expect(q("expense-vendor-add")).toBeNull();
});

test("tambah vendor lewat pop-up baku mengirim POST /expense-vendors", async () => {
  await mount(<ExpenseVendorsView currentUser={pengguna({ vendor_biaya: ["view", "create"] })} />);
  await tunggu();
  await act(async () => { q("expense-vendor-add").click(); });
  await flush();
  expect(q("expense-vendor-form")).not.toBeNull();
  const nama = q("expense-vendor-name");
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
  await act(async () => { setter.call(nama, "Listrik Kota"); nama.dispatchEvent(new Event("input", { bubbles: true })); });
  await act(async () => { q("expense-vendor-save").click(); });
  await flush();
  expect(mockPost).toHaveBeenCalledWith("/api/expense-vendors", expect.objectContaining({ name: "Listrik Kota" }));
});
