// G1-C T8 (12-CC-02/03 sisi layar) — nilai kosong bukan "Rp 0", antrean tanpa total tidak menulis total, HP tanpa ubin
// "Nilai antrean" (menjumlah total SO + piutang SO yang sama + retur + perkiraan + lintas PT = angka dobel).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import DeskQueueCard from "../sales_admin/DeskQueueCard";
import MobileSalesAdminDesk from "../sales/mobile/MobileSalesAdminDesk";

const { layarSempit } = require("../../../jest/meja");
const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: () => Promise.resolve({ data: {} }), patch: () => Promise.resolve({ data: {} }),
    defaults: { headers: { common: {} } } },
  API: "/api",
  setActiveEntity: () => {}, setAuthToken: () => {},
}));
jest.mock("../../hooks/use-toast", () => ({ __esModule: true, toast: () => {} }));
jest.mock("../../components/KNSelect", () => {
  const M = ({ value, onValueChange, options = [], "data-testid": tid }) => (
    <select data-testid={tid} value={value ?? ""} onChange={(e) => onValueChange(e.target.value)}>
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>);
  return { __esModule: true, default: M, KNSelect: M };
});
jest.mock("../sales_admin/VerifyOrderDialog", () => () => null);
jest.mock("../sales_admin/FulfillmentDecisionDialog", () => () => null);
jest.mock("../sales_admin/KeepPendingPanel", () => () => null);

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = (el) => (el ? el.textContent.replace(/\s+/g, " ").trim() : "");
let roots = [];
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(el); }); await act(async () => {}); await act(async () => {});
}
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = ""; mockGet.mockReset(); sessionStorage.clear();
});

const baris = (i, value) => ({ ref_type: "price_approval", ref_id: `pa${i}`, number: `PA-${i}`, title: `Toko ${i}`, value, age_days: i,
  entity_id: "ent_ksc", action: "Putuskan", action_kind: "open" });
const ENT = (el) => <EntityScopeProvider selectedEntity="ent_ksc" entities={[{ id: "ent_ksc", short_name: "KSC" }]}>{el}</EntityScopeProvider>;

test("CC-02 antrean tanpa total (total_value null): kepala kartu tidak menulis total; antrean berjumlah tetap menulis", async () => {
  const dasar = { count: 2, value_kind: "money", value_label: "Nilai", oldest_age_days: 2, rows: [baris(1, 90000), baris(2, 4500)] };
  await mount(ENT(<>
    <DeskQueueCard testPrefix="a" queue={{ ...dasar, id: "hk", label: "Harga khusus", total_value: null }} />
    <DeskQueueCard testPrefix="b" queue={{ ...dasar, id: "so", label: "Pesanan", total_value: 94500 }} />
  </>));
  expect(q("a-total-hk")).toBeNull();
  expect(teks(q("b-total-so"))).toMatch(/94\.500/);
  expect(teks(q("a-value-pa1"))).toMatch(/90\.000/);   // nilai per baris tetap
});

test("CC-03 nilai baris kosong (null) tidak ditulis 'Rp 0'; nol sungguhan tetap ditulis", async () => {
  await mount(ENT(<DeskQueueCard testPrefix="a" queue={{ id: "q", label: "Q", count: 3, value_kind: "money", total_value: 0,
    oldest_age_days: 0, rows: [baris(1, null), baris(2, undefined), baris(3, 0)] }} />));
  expect(teks(q("a-value-pa1"))).toBe("");
  expect(teks(q("a-value-pa2"))).toBe("");
  expect(teks(q("a-value-pa3"))).toMatch(/Rp\s?0/);
});

test("CC-02 HP: tanpa ubin angka; jumlah, umur, dan nilai ada di barisnya; total antrean null tidak ditulis", async () => {
  mockGet.mockImplementation(() => Promise.resolve({ data: { not_my_desk: [], totals: { open_items: 2 }, queues: [
    { id: "harga_khusus", label: "Harga khusus", count: 2, value_kind: "money", total_value: null, oldest_age_days: 2, rows: [baris(1, 90000), baris(2, null)] },
    { id: "so_acc", label: "Pesanan", count: 1, value_kind: "money", total_value: 5000, oldest_age_days: 1, rows: [baris(3, 5000)] },
  ] } }));
  layarSempit();
  await mount(<MobileSalesAdminDesk selectedEntity="ent_ksc" currentUser={{ permissions: {} }} />);
  layarSempit(false);
  expect(document.body.querySelectorAll('[data-testid*="desk-metric-"]')).toHaveLength(0);
  expect(document.body.textContent).not.toMatch(/Nilai antrean/);
  const kartuHk = teks(q("desk-queue-harga_khusus"));
  expect(kartuHk).toMatch(/2 hari/);
  expect(kartuHk).not.toMatch(/Rp/);                       // total null → tidak ditulis (bukan "Rp 0")
  expect(teks(q("desk-queue-so_acc"))).toMatch(/5\.000/);
});
