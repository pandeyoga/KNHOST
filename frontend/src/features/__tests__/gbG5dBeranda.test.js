// G5-D — beranda diminta bertahap: angka utama tampil tanpa menunggu grafik/stok, angka yang belum datang tidak ditulis
// sebagai nol, dan grafik yang gagal dimuat tidak disebut "belum ada komisi".
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ConfirmHost from "../../components/ConfirmHost";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import { AppNavProvider } from "../../context/AppNavContext";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } } },
  API: "/api",
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));

/* eslint-disable import/first */
import SalesHome from "../home/SalesHome";
import MobileSalesHome from "../sales/mobile/MobileSalesHome";
/* eslint-enable import/first */

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!window.matchMedia) window.matchMedia = () => ({ matches: false, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {} });

const UTAMA = { period: "2026-12", incentive_mode: "auto", commission: { mtd_accrual: 111000, projection_month_end: 0, breakdown: [] },
  target: { amount: 5000000, achievement_pct: 12 }, kpi: { total_sales: 7654321, orders_count: 4, total_collected: 222000, collection_rate: 0.1,
    ar_outstanding: 333000, customers_count: 9 }, history: [], customers: [], collections: [], recent_orders: [], waiting_boards: [] };
let root;
const kendali = () => { const k = {}; k.janji = new Promise((ya, tidak) => { k.ya = ya; k.tidak = tidak; }); return k; };
const tunggu = async () => { for (let i = 0; i < 8; i += 1) await act(async () => {}); };
const teks = () => document.body.textContent;

async function buka(el) {
  const utama = kendali(), riwayat = kendali();
  mockGet.mockImplementation((url, c) => {
    if (!url.includes("/home/sales")) return Promise.resolve({ data: [] });
    return c?.params?.bagian === "riwayat" ? riwayat.janji : utama.janji;
  });
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => {
    root.render(<AppNavProvider role="sales"><EntityScopeProvider selectedEntity="ent_ksc" entities={[]} canSwitch={false}>{el}<ConfirmHost /></EntityScopeProvider></AppNavProvider>);
  });
  await tunggu();
  return { utama, riwayat };
}
afterEach(async () => { await act(async () => { root.unmount(); }); mockGet.mockReset(); document.body.innerHTML = ""; });

describe.each([
  ["komputer", () => <SalesHome token="t" user={{ role: "sales" }} onNavigate={() => {}} />],
  ["HP", () => <MobileSalesHome user={{ role: "sales", id: "u1", name: "S" }} onOpenSub={() => {}} onOpenTab={() => {}} />],
])("Beranda Sales di %s", (nama, layar) => {
  test("angka utama tampil selagi grafik dihitung; grafik gagal disebut belum bisa dimuat", async () => {
    const { utama, riwayat } = await buka(layar());
    if (nama === "HP") expect(teks()).not.toMatch(/Rp\s?0|0 pesanan|0 baru|0% tertagih/);
    await act(async () => { utama.ya({ data: UTAMA }); });
    await tunggu();
    expect(teks()).toContain("7.654.321");
    expect(teks()).not.toMatch(/Belum ada (komisi|tren)/i);
    await act(async () => { riwayat.tidak(new Error("putus")); });
    await tunggu();
    expect(teks()).toContain("7.654.321");
    expect(teks()).toContain("Grafik belum bisa dimuat");
    expect(teks()).not.toMatch(/Belum ada (komisi dalam 6|tren)/i);
  });
});
