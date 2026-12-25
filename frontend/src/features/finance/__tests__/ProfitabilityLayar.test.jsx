/** G5-D — Profitabilitas pada data besar: satu rincian per permintaan, halaman berikutnya diambil saat dibuka, estimasi dan pencocokan menyusul. */
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ProfitabilityView from "../ProfitabilityView";
import { setAccessContext } from "../../../config/roles";

const mockGet = jest.fn();
jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: (...a) => mockGet(...a), defaults: { headers: { common: {} } } } }));
jest.mock("../../../components/EntityScopeBanner", () => ({ __esModule: true, default: () => null, useScopeMeta: () => null, scopeFileTag: () => "uji" }));
jest.mock("../../../components/DateRangeFilter", () => () => null);
jest.mock("../../costing/CostingView", () => () => null);
jest.mock("../../../components/FilterSelect", () => ({ options, onChange, testId }) => (
  <div>{options.map((o) => <button key={o.key} type="button" data-testid={`${testId}-${o.key}`} onClick={() => onChange(o.key)}>{o.label}</button>)}</div>));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const N = 1200;
const baris = (d, i) => ({ key: `${d}-${i}`, name: `${d} ${i}`, revenue: 1000 + i, cogs_base: 10, cogs_landed: 0, cogs: 10, margin: N - i, margin_pct: 9, qty: 1, qty_by_unit: { kg: 1 } });
const realisasi = ({ dimensi, mulai }) => ({ totals: { revenue: 777000, margin: 5, orders: 3 }, monthly: [], dimensi, mulai, jumlah: N, teratas: [baris(dimensi, 0)],
  rows: Array.from({ length: Math.min(500, N - mulai) }, (_, k) => baris(dimensi, mulai + k)) });
const LAIN = { estimate: { totals: { revenue: 9000000 } }, reconciliation: [{ key: "margin", label: "Marjin kotor layar ini", amount: 5 }, { key: "gross_profit_pl", label: "Laba kotor menurut Laba-Rugi", amount: 5 }] };
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const minta = (bagian) => mockGet.mock.calls.map(([, c]) => c.params).filter((p) => p.bagian === bagian);
async function settle() { for (let i = 0; i < 6; i += 1) await act(async () => {}); }
const klik = async (id) => { await act(async () => { q(id).dispatchEvent(new MouseEvent("click", { bubbles: true })); }); await settle(); };
let root;
async function pasang(lain) {
  mockGet.mockImplementation((_u, c) => (c.params.bagian === "pelengkap" ? lain() : Promise.resolve({ data: realisasi(c.params) })));
  const host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<ProfitabilityView selectedEntity="ent_uji" />); });
  await settle();
}
beforeEach(() => { window.HTMLElement.prototype.scrollIntoView = jest.fn(); setAccessContext({ role: "manager", permissions: { accounting: ["view"], costing: ["view"] } }); });
afterEach(async () => { await act(async () => root.unmount()); document.body.innerHTML = ""; mockGet.mockReset(); setAccessContext(null); });

test("tabel tampil sebelum estimasi dan pencocokan selesai; yang belum ada ditulis sedang dihitung", async () => {
  let selesai;
  await pasang(() => new Promise((r) => { selesai = r; }));
  expect(q("prof-row-by_product-0")).not.toBeNull();
  expect(q("prof-kpi-revenue-sub").textContent).toContain("sedang dihitung");
  expect(q("prof-reconciliation-loading")).not.toBeNull();
  await act(async () => { selesai({ data: LAIN }); });
  await settle();
  expect(q("prof-kpi-revenue-sub").textContent).not.toContain("sedang dihitung");
  expect(q("prof-reconciliation-table").textContent).toContain("Laba kotor menurut Laba-Rugi");
});

test("halaman di dalam 500 baris pertama tanpa permintaan baru; sesudahnya diambil dari server", async () => {
  await pasang(() => Promise.resolve({ data: LAIN }));
  await klik("prof-pager-next");
  expect(q("prof-row-by_product-25")).not.toBeNull();
  expect(minta("realisasi")).toHaveLength(1);
  await klik("prof-pager-last");
  expect(minta("realisasi").at(-1).mulai).toBe(1000);
  expect(q("prof-row-by_product-1199")).not.toBeNull();
  expect(q("prof-row-by_product-1174")).toBeNull();
});

test("ganti rincian: halaman kembali ke awal, hanya rincian itu yang diminta, pencocokan tidak dihitung ulang", async () => {
  await pasang(() => Promise.resolve({ data: LAIN }));
  await klik("prof-pager-last");
  await klik("prof-dim-by_customer");
  expect(minta("realisasi").at(-1)).toMatchObject({ dimensi: "by_customer", mulai: 0 });
  expect(q("prof-row-by_customer-0")).not.toBeNull();
  expect(q("prof-row-by_product-0")).toBeNull();
  expect(minta("pelengkap")).toHaveLength(1);
});

test("pelengkap gagal: tabel tetap, ada pesan dan tombol coba lagi", async () => {
  await pasang(() => Promise.reject(new Error("putus")));
  expect(q("prof-row-by_product-0")).not.toBeNull();
  expect(q("prof-kpi-revenue-sub").textContent).toContain("belum termuat");
  mockGet.mockImplementation((_u, c) => Promise.resolve({ data: c.params.bagian === "pelengkap" ? LAIN : realisasi(c.params) }));
  await klik("prof-lain-error-retry");
  expect(q("prof-lain-error")).toBeNull();
  expect(q("prof-reconciliation-table")).not.toBeNull();
});
