// G3-C T11 — layar "Rp ••••" (permintaan pemilik 29 Nov: nominal disamarkan, kolom tetap ada; M36). Server mengirim
// penanda "••••" untuk angka kelompok nominal yang tidak dipegang pembaca; layar tidak boleh menulis "Rp 0"/"NaN",
// tidak menghitung ulang harga × qty, dan tidak menawarkan urut "Nilai terbesar" untuk antrean tersamar.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import DeskQueueCard from "../sales_admin/DeskQueueCard";
import OrderPreviewCard from "../sales_admin/OrderPreviewCard";
import SalesOrderPreview from "../documents/preview/bodies/SalesOrderPreview";
import RoleSummaryPanel from "../settings/entities/RoleSummaryPanel";
import { NOMINAL_MASK, formatCompactIDR, formatCurrency, isMasked, sumMoney } from "../../utils/formatters";
import { docDpp, docGrandTotal } from "../../utils/taxBreakdown";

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
beforeEach(() => { mockGet.mockImplementation(() => Promise.resolve({ data: {} })); });
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = ""; sessionStorage.clear();
});
const ENT = (el) => <EntityScopeProvider selectedEntity="ent_ksc" entities={[{ id: "ent_ksc", short_name: "KSC" }]}>{el}</EntityScopeProvider>;
const tanpaAngkaPalsu = (s) => { expect(s).not.toMatch(/Rp\s?0(?![\d.])/); expect(s).not.toMatch(/NaN/); };

test("formatter uang menulis 'Rp ••••' untuk penanda; angka biasa tetap", () => {
  expect(formatCurrency(NOMINAL_MASK)).toBe("Rp ••••");
  expect(formatCurrency(1250000)).toMatch(/1\.250\.000/);
  expect(formatCompactIDR(NOMINAL_MASK, { rp: true })).toBe("Rp ••••");
  expect(isMasked("••••") && isMasked("Rp ••••") && !isMasked(0)).toBe(true);
  expect(sumMoney([1, 2, 3])).toBe(6);
  expect(sumMoney([1, NOMINAL_MASK])).toBe(NOMINAL_MASK);   // satu tersamar → total tersamar (M36 b)
  expect(docGrandTotal({ grand_total: NOMINAL_MASK })).toBe(NOMINAL_MASK);
  expect(docDpp({ grand_total: NOMINAL_MASK, ppn_amount: NOMINAL_MASK })).toBe(NOMINAL_MASK);
  expect(docGrandTotal({ grand_total: 5 })).toBe(5);
});

const barisSO = (i) => ({ ref_type: "sales_order", ref_id: `so${i}`, number: `SO-${i}`, title: `Toko ${i}`,
  subtitle: "Bandung · Sales A · siap dilepas", value: NOMINAL_MASK, age_days: i, entity_id: "ent_ksc",
  action: "Periksa & lepas", action_kind: "open" });

test("kartu meja tersamar: nilai & total 'Rp ••••', tanpa 'Rp 0', urut 'Nilai terbesar' tidak ditawarkan", async () => {
  await mount(ENT(<DeskQueueCard testPrefix="a" queue={{ id: "perlu_verifikasi", label: "Perlu diperiksa", count: 2,
    value_kind: "money", value_label: "Total", total_value: NOMINAL_MASK, value_masked: true, oldest_age_days: 2,
    rows: [barisSO(1), barisSO(2)] }} />));
  expect(teks(q("a-total-perlu_verifikasi"))).toBe("Rp ••••");
  expect(teks(q("a-value-so1"))).toBe("Rp ••••");
  tanpaAngkaPalsu(document.body.textContent);
  const urut = q("a-filter")?.querySelector("select[aria-label], select") || document.body.querySelector("select");
  const opsi = [...document.body.querySelectorAll("option")].map((o) => o.textContent);
  expect(opsi).not.toContain("Nilai terbesar");
  expect(urut).toBeTruthy();
});

test("kartu meja berharga tetap menawarkan urut nilai (perilaku hari ini)", async () => {
  await mount(ENT(<DeskQueueCard testPrefix="b" queue={{ id: "perlu_verifikasi", label: "Perlu diperiksa", count: 2,
    value_kind: "money", total_value: 3000, oldest_age_days: 2,
    rows: [{ ...barisSO(1), value: 1000 }, { ...barisSO(2), value: 2000 }] }} />));
  const opsi = [...document.body.querySelectorAll("option")].map((o) => o.textContent);
  expect(opsi).toContain("Nilai terbesar");
});

test("pratinjau SO tersamar: tidak menghitung harga × qty, sisa & total 'Rp ••••', qty & diskon % tetap", async () => {
  const doc = { number: "SO-9", status: "approved", payment_status: "partial", customer_name: "Toko A",
    grand_total: NOMINAL_MASK, total_amount: NOMINAL_MASK, ppn_amount: NOMINAL_MASK, discount_total: NOMINAL_MASK,
    paid_total: NOMINAL_MASK, _nominal_hidden: ["harga_jual"],
    items: [{ product_name: "Kain A", quantity: 10, unit: "yard", price: NOMINAL_MASK, discount_percent: 5 }] };
  await mount(ENT(<SalesOrderPreview doc={doc} currentUser={{ permissions: {} }} />));
  const t = document.body.textContent;
  tanpaAngkaPalsu(t);
  expect(t).toMatch(/10 yard/);
  expect(t).toMatch(/5%/);
  expect((t.match(/Rp ••••/g) || []).length).toBeGreaterThanOrEqual(4);
});

test("kartu pratinjau verifikasi tersamar: baris total tetap ada, tanpa 'Rp 0'", async () => {
  const preview = { number: "SO-9", customer_name: "Toko A", created_at: "2026-11-29T00:00:00+00:00",
    items: [{ product_id: "p1", product_name: "Kain A", sku: "KA", quantity: 4, unit: "yard", price: NOMINAL_MASK,
      line_total: NOMINAL_MASK, stock_ok: true, discount_percent: 0 }],
    totals: { gross_subtotal: NOMINAL_MASK, discount_total: NOMINAL_MASK, net_subtotal: NOMINAL_MASK,
      ppn_amount: NOMINAL_MASK, grand_total: NOMINAL_MASK, ppn_rate: 11, is_pkp: true } };
  await mount(ENT(<OrderPreviewCard preview={preview} testPrefix="v" />));
  tanpaAngkaPalsu(document.body.textContent);
  expect(teks(q("v-grand-total"))).toBe("Rp ••••");
  expect(teks(q("v-gross"))).toMatch(/Rp ••••/);
});

test("ringkasan peran menyebut kelompok tersamar & izin setujui yang tidak berlaku tanpa izin lihat (M39 b)", async () => {
  const summary = { home: { label: "Meja" }, data_scope: { label: "Semua" }, cross_entity: false, modules: [{ id: "x" }],
    risky: [], approvals: [], kategori: { label: "-" }, follows_base: [],
    nominal: { tersamar: ["Lihat harga jual & nilai penjualan"],
      tidak_berlaku: ["“Setujui” di Pesanan Penjualan (SO) tidak berlaku tanpa “Lihat harga jual & nilai penjualan” (Visibilitas Nominal)."] } };
  await mount(<RoleSummaryPanel summary={summary} />);
  expect(teks(q("role-summary-nominal"))).toMatch(/Rp ••••.*harga jual/);
  expect(teks(q("role-summary-nominal-warn"))).toMatch(/Setujui.*Visibilitas Nominal/);
});
