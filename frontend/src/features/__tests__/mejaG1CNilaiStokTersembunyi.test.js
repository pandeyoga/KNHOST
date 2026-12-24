// G1-C T2 (07-G1) — Analitik Stok untuk peran tanpa izin harga pokok: server membuang nilai persediaan
// (`summary.value_hidden`), layar tidak menulis "Rp 0": kartu nilai bertanda "—", kolom Nilai dan dua grafik Rp tidak digambar.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import StockAnalyticsView from "../inventory/StockAnalyticsView";

jest.mock("../../services/apiClient", () => {
  const fn = { get: jest.fn(), post: jest.fn() };
  return { __esModule: true, default: fn, API: "/api" };
});
jest.mock("../../components/KNSelect", () => ({ value, onValueChange, options = [], "data-testid": tid }) => (
  <select data-testid={tid} value={value} onChange={(e) => onValueChange(e.target.value)}>
    <option value="" />
    {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>
));
jest.mock("recharts", () => {
  const Box = ({ children }) => <div>{children}</div>;
  return { ResponsiveContainer: Box, PieChart: Box, Pie: Box, Cell: () => null, BarChart: Box, Bar: () => null,
    XAxis: () => null, YAxis: () => null, CartesianGrid: () => null, Tooltip: () => null };
});
const axios = require("../../services/apiClient").default;

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (host, id) => host.querySelector(`[data-testid="${id}"]`);
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => { root.render(el); });
  for (let i = 0; i < 3; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
  return { host, root };
}
afterEach(() => { jest.clearAllMocks(); document.body.innerHTML = ""; });

const BASE = {
  thresholds: { velocity_window_days: 90, trend_window_days: 30, best_seller_pct: 20, slow_moving_pct: 20,
    new_sku_age_days: 90, coverage_cap_days: 365, trend_band_pct: 10 },
  method: { basis: "moving_average_so", rank_groups: [{ unit: "yard", ranked: 1 }],
    class_labels: { best: "Best seller", normal: "Normal", slow: "Slow moving", dead: "Tidak bergerak", new: "Baru" } },
};
const ROW = { product_id: "p1", sku: "Y1", product_name: "Kain uji", unit: "yard", classification: "normal", on_hand_qty: 100,
  stock_out: false, ma_daily: 1, ma_trend_daily: 1, trend: "stabil", percentile: 50, rank_group_size: 1, sold_qty_window: 90,
  days_of_supply: 100, days_since_sale: 1, warehouses: ["Jakarta"] };

test("07-G1 nilai disembunyikan server: tanpa kolom Nilai, tanpa grafik Rp, kartu nilai bertanda strip", async () => {
  axios.get.mockImplementation((url) => Promise.resolve({ data: url === "/api/inventory/stock-analytics"
    ? { ...BASE, summary: { sku_count: 1, stock_out_skus: 0, value_hidden: true, aging_buckets: [{ bucket: "0-30", qty: 100 }],
      by_class: { best: { count: 0 }, normal: { count: 1, qty: 100 }, slow: { count: 0 }, dead: { count: 0 }, new: { count: 0 } } },
      rows: [ROW] } : [] }));
  const { host, root } = await mount(<StockAnalyticsView selectedEntity="ent_ksc" />);
  const kartu = q(host, "sa-kpi-total-value").textContent;
  expect(kartu).toMatch(/—/);
  expect(kartu).not.toMatch(/Rp/);
  expect(q(host, "sa-kelas").textContent).not.toMatch(/Nilai/);   // G7-L7: grafik nilai per kelas menjadi kolom tabel kelas
  expect(q(host, "sa-umur")).toBeNull();
  expect(Array.from(host.querySelectorAll("th")).map((t) => t.textContent)).not.toContain("Nilai");
  expect(host.textContent).not.toMatch(/Rp\s?0/);
  expect(q(host, "sa-row-p1")).not.toBeNull();   // kelas, qty, umur tetap tampil
  await act(async () => { root.unmount(); });
});

test("07-G1 pemegang izin harga pokok tetap melihat kolom Nilai dan grafik", async () => {
  axios.get.mockImplementation((url) => Promise.resolve({ data: url === "/api/inventory/stock-analytics"
    ? { ...BASE, summary: { sku_count: 1, total_on_hand_value: 5e6, total_landed_value: 0, stock_out_skus: 0,
      aging_buckets: [{ bucket: "0-30", qty: 100, value: 5e6 }],
      by_class: { best: { count: 0, value: 0 }, normal: { count: 1, value: 5e6 }, slow: { count: 0, value: 0 },
        dead: { count: 0, value: 0 }, new: { count: 0, value: 0 } } },
      rows: [{ ...ROW, value: 5e6 }] } : [] }));
  const { host, root } = await mount(<StockAnalyticsView selectedEntity="ent_ksc" />);
  expect(q(host, "sa-kelas").textContent).toMatch(/Nilai/);
  expect(q(host, "sa-umur")).not.toBeNull();
  expect(Array.from(host.querySelectorAll("th")).map((t) => t.textContent)).toContain("Nilai");
  await act(async () => { root.unmount(); });
});
