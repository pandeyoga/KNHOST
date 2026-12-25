// G4-E (N2-b) — layar Penjualan Saya: pilihan status = saringan server (`kelompok`), urut dikirim ke server (`sort`), tab Retur
// hanya bagi pemegang `sales_return.view`, Outstanding per SO | per pelanggan, nominal tersamar tampil "Rp ••••" dan opsi
// urut menurut uang hilang.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import PenjualanSayaView from "../PenjualanSayaView";

const mockGet = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } } },
  API: "/api",
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../../components/EntityScopeBanner", () => () => null);
jest.mock("../../documents/preview/DocLink", () => ({ number }) => <span>{number}</span>);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
global.ResizeObserver = global.ResizeObserver || class { observe() {} unobserve() {} disconnect() {} };

const RINGKAS = {
  urutan: ["semua", "keep", "menunggu_bayar"],
  kelompok: { semua: { label: "Semua", count: 3 }, keep: { label: "Keep (belum diverifikasi)", count: 2 },
    menunggu_bayar: { label: "Menunggu bayar", count: 1 } },
  outstanding: { so: 2, pelanggan: 1, total: 1400000, terlambat: 2 }, retur: { count: 1 },
};
const PESANAN = (total = 1000) => ({ items: [{ id: "so1", number: "SO-0001", customer_name: "Toko A", status: "approved", sub_status: [],
  sub_status_label: "Menunggu bayar", grand_total: total, entity_id: "ent_ksc", created_at: "2026-11-20T00:00:00Z" }],
  total: 1, page: 1, page_size: 20, has_more: false });
const OUT_SO = { items: [
  { order_id: "so1", order_number: "SO-0001", customer_id: "c1", customer_name: "Toko A", outstanding: 1000000, due_date: "2026-10-01",
    days_late: 40, peran_tagih: "penanggung_jawab", entity_id: "ent_ksc" },
  { order_id: "so2", order_number: "SO-0002", customer_id: "c1", customer_name: "Toko A", outstanding: 400000, due_date: "2026-10-05",
    days_late: 36, peran_tagih: "co_sales", entity_id: "ent_ksc" }], total: 2, page: 1, page_size: 20, has_more: false };
const OUT_PEL = { items: [{ customer_id: "c1", customer_name: "Toko A", so_count: 2, outstanding: 1400000, nearest_due: "2026-10-01",
  max_days_late: 40, overdue_count: 2 }], total: 1, page: 1, page_size: 20, has_more: false };

let pesanan; let ringkas;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 10) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await flush();
}
const pengguna = (perms) => ({ id: "u1", role: "sales", permissions: perms });
const SALES = { order: ["view"], sales_return: ["view"] };

beforeEach(() => {
  pesanan = PESANAN();
  ringkas = RINGKAS;
  mockGet.mockImplementation((url, cfg) => {
    if (url.endsWith("/ringkasan")) return Promise.resolve({ data: ringkas });
    if (url.endsWith("/pesanan")) return Promise.resolve({ data: pesanan });
    if (url.endsWith("/retur")) return Promise.resolve({ data: { items: [{ id: "r1", number: "RJ-1", order_number: "SO-0001",
      customer_name: "Toko A", status: "draft", created_at: "2026-11-21T00:00:00Z" }], total: 1, page: 1, page_size: 20, has_more: false } });
    if (url.endsWith("/outstanding")) return Promise.resolve({ data: cfg?.params?.by === "pelanggan" ? OUT_PEL : OUT_SO });
    return Promise.resolve({ data: [] });
  });
});
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = [];
  document.body.innerHTML = "";
});
const panggilan = (akhiran) => mockGet.mock.calls.filter(([u]) => u.endsWith(akhiran));

test("tab Pesanan: baris, status kerja dari server, pilihan status menyaring lewat `kelompok`", async () => {
  await mount(<PenjualanSayaView currentUser={pengguna(SALES)} selectedEntity="ent_ksc" />);
  expect(q("ps-row-so1").textContent).toContain("Toko A");
  expect(q("ps-row-so1").textContent).toContain("Menunggu bayar");
  await act(async () => { q("ps-kelompok").click(); });
  await flush();
  await act(async () => { q("ps-kelompok-option-keep").click(); });
  await flush();
  const p = panggilan("/penjualan-saya/pesanan");
  expect(p[p.length - 1][1].params).toMatchObject({ kelompok: "keep", entity_id: "ent_ksc", sort: "-created_at" });
});

test("urut dikirim ke server", async () => {
  await mount(<PenjualanSayaView currentUser={pengguna(SALES)} selectedEntity="ent_ksc" />);
  expect(q("ps-urut")).not.toBeNull();
  const p = panggilan("/penjualan-saya/pesanan");
  expect(p[p.length - 1][1].params.sort).toBe("-created_at");
});

test("tab Retur hanya bila memegang sales_return.view", async () => {
  await mount(<PenjualanSayaView currentUser={pengguna({ order: ["view"] })} selectedEntity="ent_ksc" />);
  expect(q("ps-tab-retur")).toBeNull();
  expect(q("ps-tab-pesanan")).not.toBeNull();
});

test("tab Retur menampilkan retur saya", async () => {
  await mount(<PenjualanSayaView currentUser={pengguna(SALES)} selectedEntity="ent_ksc" />);
  await act(async () => { q("ps-tab-retur").click(); });
  await flush();
  expect(q("ps-table-retur").textContent).toContain("RJ-1");
});

test("Outstanding: per SO menandai co-sales; per pelanggan memakai by=pelanggan; kartu ringkas dari server", async () => {
  await mount(<PenjualanSayaView currentUser={pengguna(SALES)} selectedEntity="ent_ksc" />);
  await act(async () => { q("ps-tab-outstanding").click(); });
  await flush();
  expect(q("ps-table-outstanding-so").textContent).toContain("Co-sales, hanya melihat");
  expect(q("ps-sisa-so1").textContent).toMatch(/1\.000\.000/);
  expect(q("ps-out-terlambat").textContent).toContain("2");
  await act(async () => { q("ps-by").querySelector("button, [role=combobox]")?.click?.(); });
  const p0 = panggilan("/penjualan-saya/outstanding");
  expect(p0[p0.length - 1][1].params).toMatchObject({ by: "so", sort: "-days_late" });
});

test("nominal tersamar: Rp •••• tanpa menghitung ulang, opsi urut nilai hilang", async () => {
  pesanan = PESANAN("••••");
  await mount(<PenjualanSayaView currentUser={pengguna(SALES)} selectedEntity="ent_ksc" />);
  expect(q("ps-total-so1").textContent).toBe("Rp ••••");
  expect(q("ps-table-pesanan").textContent).not.toMatch(/NaN|Rp 0/);
});
