// G4-A (Kartu Bagian 1, Tugas 5) — riwayat kartu pelanggan: jadwal tagihan Semua | Terbuka + halaman; denda & kasus
// lewat pintu kartu berhalaman; rekening koran bawaan 12 bulan + dropdown rentang.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { AppNavProvider } from "../../context/AppNavContext";
import { EntityScopeProvider } from "../../context/EntityScopeContext";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } } },
  API: "/api", setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../components/KNSelect", () => {
  const S = (p) => (
    <select data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onValueChange && p.onValueChange(e.target.value)}>
      <option value="" />
      {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: S, KNSelect: S };
});
jest.mock("../../components/KNDatePicker", () => ({
  __esModule: true,
  default: (p) => <input data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onChange?.(e.target.value)} />,
  formatDateId: (v) => String(v || ""),
}));
jest.mock("../../utils/formatters", () => ({ ...jest.requireActual("../../utils/formatters"), todayWib: () => "2026-11-29" }));
jest.mock("../finance/payments/PenaltyPanel", () => (p) => (
  <div data-testid="stub-penalty-panel">{(p.rows || []).map((r) => <span key={r.id} data-testid={`stub-penalty-${r.id}`}>{r.number}</span>)}
    <button type="button" className="link-button" data-testid="stub-penalty-changed" onClick={() => p.onChanged?.()}>x</button></div>));

/* eslint-disable import/first */
import { rentangRekening } from "../crm/statementRange";
import CustomerStatementTab from "../crm/CustomerStatementTab";
import CustomerBillingTab from "../crm/CustomerBillingTab";
import { CustomerCasesSection } from "../crm/CustomerCardSections";
/* eslint-enable import/first */

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 10) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => {
    root.render(<AppNavProvider role="admin"><EntityScopeProvider selectedEntity="ent_ksc" entities={[{ id: "ent_ksc", short_name: "Sukacita" }]} canSwitch>{el}</EntityScopeProvider></AppNavProvider>);
  });
  await flush();
}
async function click(el) { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); await flush(); }
async function pick(el, value) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await flush();
}
async function type(el, value) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await flush(3);
}
const panggil = (part) => mockGet.mock.calls.filter(([u]) => u.includes(part));
const STMT = { customer: { id: "c1" }, entity: { id: "ent_ksc", legal_name: "PT Kain Suka Cita" }, from: "2025-12-01",
  to: "2026-11-29", opening_balance: 0, closing_balance: 0, rows: [], note: "", penalties: { opening_balance: 0, rows: [], closing_balance: 0 } };
const CUST = { id: "c1", name: "Toko", entity_id: "ent_ksc" };
const user = (perms) => ({ id: "u1", role: "x", permissions: perms });
const SCHED = (cfg) => ({ items: [{ order_id: "so1", order_number: "SO-1", seq: cfg?.params?.page || 1, line_id: "l1",
  kind_label: "Surat jalan", amount: 100, paid_amount: 0, outstanding: 100, days_late: 0, due_date: "2026-12-01" }],
  total: 23, page: cfg?.params?.page || 1, page_size: 10, totals: { amount: 2300, paid_amount: 0, outstanding: 2300 } });

beforeEach(() => {
  window.sessionStorage.clear();
  mockGet.mockImplementation((url, cfg) => {
    if (url.includes("/statement")) return Promise.resolve({ data: STMT });
    if (url.includes("/billing-schedule")) return Promise.resolve({ data: SCHED(cfg) });
    if (url.includes("/card/penalties")) return Promise.resolve({ data: { items: [{ id: "pen1", number: "DN-1" }], total: 12,
      page: cfg?.params?.page || 1, page_size: 10, has_more: (cfg?.params?.page || 1) < 2 } });
    if (url.includes("/card/cases")) return Promise.resolve({ data: { items: [{ id: "ks1", number: "KS-1", status: "open",
      case_type_label: "Lebih bayar", amount: 5000 }], total: 1, page: 1, page_size: 10, has_more: false } });
    return Promise.resolve({ data: {} });
  });
});
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = [];
  document.body.innerHTML = "";
});

test("rentangRekening: bulan ini · 3 bulan · 12 bulan · tahun ini · sejak awal", () => {
  const h = "2026-11-29";
  expect(rentangRekening("bulan_ini", h)).toEqual({ from: "2026-11-01", to: h });
  expect(rentangRekening("3_bulan", h)).toEqual({ from: "2026-09-01", to: h });
  expect(rentangRekening("12_bulan", h)).toEqual({ from: "2025-12-01", to: h });
  expect(rentangRekening("tahun_ini", h)).toEqual({ from: "2026-01-01", to: h });
  expect(rentangRekening("sejak_awal", h)).toEqual({ from: "2000-01-01", to: h });
  expect(rentangRekening("3_bulan", "2026-03-31")).toEqual({ from: "2026-01-01", to: "2026-03-31" });
  expect(rentangRekening("12_bulan", "2026-01-15")).toEqual({ from: "2025-02-01", to: "2026-01-15" });
});

test("rekening koran memuat bawaan 12 bulan (from=2025-12-01)", async () => {
  await mount(<CustomerStatementTab customer={CUST} currentUser={user({ credit_profile: ["view"] })} selectedEntity="ent_ksc" />);
  const [, cfg] = panggil("/statement")[0];
  expect(cfg.params).toMatchObject({ entity_id: "ent_ksc", from: "2025-12-01", to: "2026-11-29" });
  expect(q("customer-statement-range").value).toBe("12_bulan");
});

test("pilih rentang memuat ulang; ubah tanggal → Tanggal pilihan + Tampilkan", async () => {
  await mount(<CustomerStatementTab customer={CUST} currentUser={user({ credit_profile: ["view"] })} selectedEntity="ent_ksc" />);
  await pick(q("customer-statement-range"), "sejak_awal");
  expect(panggil("/statement").pop()[1].params).toMatchObject({ from: "2000-01-01", to: "2026-11-29" });
  const n = panggil("/statement").length;
  await type(q("customer-statement-from"), "2026-05-05");
  expect(q("customer-statement-range").value).toBe("custom");
  expect([...q("customer-statement-range").options].map((o) => o.textContent)).toContain("Tanggal pilihan");
  expect(panggil("/statement")).toHaveLength(n);   // belum dimuat sampai "Tampilkan"
  await click(q("customer-statement-show"));
  expect(panggil("/statement").pop()[1].params).toMatchObject({ from: "2026-05-05" });
});

test("jadwal tagihan: bawaan status=all page_size=10; Terbuka → status=open; halaman berikutnya", async () => {
  await mount(<CustomerBillingTab customer={CUST} currentUser={user({ payment_plan: ["view"] })} selectedEntity="ent_ksc" show="schedule" />);
  expect(panggil("/billing-schedule")[0][1].params).toMatchObject({ entity_id: "ent_ksc", status: "all", page: 1, page_size: 10 });
  expect(q("customer-billing-count").textContent).toBe("23 tagihan");
  expect(q("customer-billing-sisa").textContent.replace(/ /g, " ")).toContain("Rp 2.300");
  await pick(q("customer-billing-tampil"), "open");
  expect(panggil("/billing-schedule").pop()[1].params).toMatchObject({ status: "open", page: 1 });
  await click(q("customer-billing-pager-next"));
  expect(panggil("/billing-schedule").pop()[1].params).toMatchObject({ status: "open", page: 2 });
  expect(q("customer-billing-row-so1-2")).toBeTruthy();
});

test("denda & kasus lewat /card/penalties|cases dengan state + halaman; aksi denda memuat ulang", async () => {
  await mount(<>
    <CustomerBillingTab customer={CUST} currentUser={user({ penalty: ["view"] })} selectedEntity="ent_ksc" show="penalty" />
    <CustomerCasesSection customerId="c1" selectedEntity="ent_ksc" />
  </>);
  expect(panggil("/penalties").every(([u]) => u === "/api/customers/c1/card/penalties")).toBe(true);
  expect(panggil("/card/penalties")[0][1].params).toMatchObject({ entity_id: "ent_ksc", state: "all", page: 1, page_size: 10 });
  expect(q("stub-penalty-pen1")).toBeTruthy();
  await pick(q("customer-card-penalties-tampil"), "open");
  expect(panggil("/card/penalties").pop()[1].params.state).toBe("open");
  await click(q("customer-card-penalties-pager-next"));
  expect(panggil("/card/penalties").pop()[1].params.page).toBe(2);
  const n = panggil("/card/penalties").length;
  await click(q("stub-penalty-changed"));
  expect(panggil("/card/penalties").length).toBe(n + 1);
  expect(panggil("/card/cases")[0][1].params).toMatchObject({ state: "all", page: 1, page_size: 10 });
  expect(q("customer-card-case-ks1")).toBeTruthy();
  expect(panggil("/finance-cases")).toHaveLength(0);
});

test("penalty.view tanpa finance_case.view → tanpa GET /card/cases (bagian Denda & Kasus)", async () => {
  const { default: Customer360Panel } = await import("../crm/Customer360Panel");
  mockGet.mockImplementation((url, cfg) => {
    if (url.includes("/360")) return Promise.resolve({ data: { id: "c1", name: "Toko", entity_id: "ent_ksc", sections_allowed: ["denda_kasus"],
      order_history: [], document_history: [], special_price_history: [], sample_history: [], collection_followups: [], stats: {} } });
    if (url.includes("/card/penalties")) return Promise.resolve({ data: { items: [], total: 0, page: 1, page_size: 10, has_more: false } });
    return Promise.resolve({ data: {} });
  });
  await mount(<Customer360Panel variant="card" customerId="c1" currentUser={user({ customer: ["view"], penalty: ["view"] })}
    selectedEntity="ent_ksc" salesUsers={[]} onBack={() => {}} />);
  expect(panggil("/card/penalties").length).toBeGreaterThan(0);
  expect(panggil("/card/cases")).toHaveLength(0);
});
