// Tinjauan G3 (putaran susulan 2) — layar yang rusak sesudah respons baru tersamar ("••••", `Number("••••")` = NaN):
//   · CapaianView `angka()` menulis "NaN" untuk `sisa_piutang`/`lewat_tempo` tersamar (sel, baris total, selisih) → "Rp ••••";
//   · MobileCollectionTargets menjumlah `Number(r.outstanding)` → KPI "Rp 0" → `sumMoney` ("Rp ••••");
//   · isian janji bayar (HP & CollectionWorklist) dulu terisi "••••" → kosong, pengguna mengetik nominal janji;
//   · Meja Kredit "Menunggu keputusan" izin kredit tersamar menulis "—" → "Rp ••••".
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { angka, selisihPembanding } from "../incentive/CapaianView";
import MobileCollectionTargets from "../sales/mobile/MobileCollectionTargets";
import { WorklistFollowup } from "../crm/CollectionWorklist";
import { QueueTable } from "../finance/creditDeskParts";
import { NOMINAL_MASK } from "../../utils/formatters";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: () => Promise.resolve({ data: {} }), patch: () => Promise.resolve({ data: {} }),
    defaults: { headers: { common: {} } } },
  API: "/api",
  setActiveEntity: () => {}, setAuthToken: () => {},
}));
jest.mock("../../components/KNSelect", () => {
  const M = ({ value, onValueChange, options = [], "data-testid": tid }) => (
    <select data-testid={tid} value={value ?? ""} onChange={(e) => onValueChange(e.target.value)}>
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>);
  return { __esModule: true, default: M, KNSelect: M };
});
jest.mock("../../components/KNDatePicker", () => ({ __esModule: true, default: () => null, KNDatePicker: () => null }));
jest.mock("../incentive/MyIncentiveCard", () => ({ __esModule: true, default: () => null, bulanIni: () => "2026-11" }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const MASK = NOMINAL_MASK;
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  for (let i = 0; i < 4; i += 1) await act(async () => {});
  return host;
}
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const tanpaAngkaPalsu = (txt) => { expect(txt).not.toMatch(/Rp\s?0(?![\d.])/); expect(txt).not.toMatch(/NaN/); };
beforeEach(() => { mockGet.mockImplementation(() => Promise.resolve({ data: [] })); });
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = [];
  document.body.innerHTML = "";
});

test("CapaianView — angka() & selisih untuk nilai tersamar: 'Rp ••••', bukan 'NaN' / '+Rp 0'", () => {
  expect(angka(MASK)).toBe("Rp ••••");
  expect(angka(1000000)).toBe("1.000.000");
  expect(angka(null)).toBe("—");
  expect(selisihPembanding(MASK, 5, "Okt 2026")).toEqual({ angka: "Rp ••••", dari: "dari Okt 2026" });
  expect(selisihPembanding(10, MASK, "Okt 2026").angka).toBe("Rp ••••");
});

const BARIS = [{ order_id: "so1", order_number: "SO-1", customer_id: "c1", customer_name: "Toko A", outstanding: MASK, overdue_amount: MASK,
  due_date: "2026-11-01", days_late: 3, overdue: true, sales_name: "Ayu", entity_id: "ent_ksc" }];

test("MobileCollectionTargets — KPI tagihan & lewat tempo tersamar 'Rp ••••'; janji bayar tidak terisi penanda", async () => {
  mockGet.mockImplementation((url) => Promise.resolve({ data: String(url).includes("/collection-reminders") ? BARIS : [] }));
  await mount(<MobileCollectionTargets selectedEntity="ent_ksc" initialTab="collection" />);
  expect(q("m-collection-total").textContent).toContain("Rp ••••");
  expect(q("m-collection-overdue").textContent).toContain("Rp ••••");
  tanpaAngkaPalsu(q("m-collection-total").textContent + q("m-collection-overdue").textContent);
  await act(async () => { q("m-collection-followup-so1").click(); });
  const sel = q("m-collection-fu-outcome");
  await act(async () => { sel.value = "promised"; sel.dispatchEvent(new Event("change", { bubbles: true })); });
  const nominal = q("m-collection-fu-promise-amount");
  expect(nominal).not.toBeNull();
  expect(nominal.value).toBe("");
});

test("CollectionWorklist — tindak lanjut: nominal janji tidak terisi '••••'", async () => {
  await mount(<WorklistFollowup row={BARIS[0]} onClose={() => {}} onDone={() => {}} />);
  const sel = document.body.querySelector("select");
  await act(async () => { sel.value = "promised"; sel.dispatchEvent(new Event("change", { bubbles: true })); });
  const inputs = Array.from(document.body.querySelectorAll("input"));
  expect(inputs.some((i) => i.value === MASK || i.value.includes("•"))).toBe(false);
});

test("Meja Kredit — izin kredit tersamar di 'Menunggu keputusan' menulis 'Rp ••••', bukan '—'", async () => {
  const ctx = { canApproveOverride: false, canApproveProfile: false, combined: false, ptName: () => "", openCustomer: () => {} };
  await mount(<QueueTable queue="menunggu_keputusan" ctx={ctx} rows={[{ id: "co1", kind: "izin_kredit",
    customer_name: "Toko A", entity_id: "ent_ksc", amount: MASK, requested_by: "Ayu", age_days: 1, summary: "x" }]} />);
  const row = q("credit-desk-row-co1");
  expect(row.textContent).toContain("••••");   // satuan Rp di kepala kolom (G7-L4)
  tanpaAngkaPalsu(row.textContent);
});
