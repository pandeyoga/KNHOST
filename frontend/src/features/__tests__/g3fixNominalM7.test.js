// Tinjauan akhir G3 (M-7) — layar pesanan & ponsel sales untuk peran yang nominalnya tersamar: "Rp ••••", bukan hilang,
// bukan "Rp 0", bukan NaN. Server mengirim penanda "••••" (`nominal_registry.MASK`); `Number("••••")` = NaN.
//   PaymentBadge (sisa tagihan) · CancelOrderDialog (pemberitahuan sudah dibayar) · CreditOverrideModal dari
//   OrderCreditHold (nilai pesanan) · MobileCustomerDetail (tagihan terbuka & total belum lunas) · CustomerFollowupSheet.
// Putaran susulan (M36 d): CollectionWorklist — sisa per pesanan tersamar → KPI total "Rp ••••", bukan "Rp 0" dari NaN.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import PaymentBadge from "../../components/PaymentBadge";
import CancelOrderDialog from "../orders/CancelOrderDialog";
import CreditOverrideModal from "../crm/CreditOverrideModal";
import { MobileCustomerDetail } from "../sales/mobile/MobileCustomers";
import { CustomerFollowupSheet } from "../sales/mobile/MobileSalesFlows";
import { diffMoney, NOMINAL_MASK } from "../../utils/formatters";
import CollectionWorklist from "../crm/CollectionWorklist";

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
jest.mock("../documents/trace/traceDeepLink", () => ({ openTrace: () => {}, TRACE_EVENT: "kn:trace" }));
jest.mock("../../components/AskKnButton", () => ({ __esModule: true, AskKnButton: () => null, PENDING_KEY: "x" }));
jest.mock("../../components/KNDatePicker", () => ({ __esModule: true, default: () => null, KNDatePicker: () => null }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const MASK = NOMINAL_MASK;
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await act(async () => {});
  await act(async () => {});
  return host;
}
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const tanpaAngkaPalsu = (txt) => { expect(txt).not.toMatch(/Rp\s?0(?![\d.])/); expect(txt).not.toMatch(/NaN/); };
beforeEach(() => { mockGet.mockImplementation(() => Promise.resolve({ data: {} })); });
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = [];
  document.body.innerHTML = "";
});

test("diffMoney: satu tersamar → penanda; angka biasa → selisih", () => {
  expect(diffMoney(MASK, 5)).toBe(MASK);
  expect(diffMoney(10, MASK)).toBe(MASK);
  expect(diffMoney(10, 4)).toBe(6);
});

test("M-7 PaymentBadge — bayar sebagian tersamar menulis 'sisa Rp ••••'", async () => {
  const host = await mount(<PaymentBadge showRemaining order={{ payment_status: "partial", paid_total: MASK,
    grand_total: MASK }} />);
  expect(host.textContent).toContain("Bayar Sebagian");
  expect(host.textContent).toContain("sisa Rp ••••");
  tanpaAngkaPalsu(host.textContent);
  const utuh = await mount(<PaymentBadge showRemaining order={{ payment_status: "partial", paid_total: 400, grand_total: 1000 }} />);
  expect(utuh.textContent).toMatch(/sisa Rp\s?600/);
});

test("M-7 CancelOrderDialog — pesanan sudah dibayar (tersamar) tetap memberi tahu, nominal 'Rp ••••'", async () => {
  mockGet.mockImplementation(() => Promise.resolve({ data: { needs_approval: false } }));
  await mount(<CancelOrderDialog order={{ id: "so1", number: "SO-1", payment_status: "partial", paid_total: MASK }}
    onClose={() => {}} onDone={() => {}} />);
  const note = q("cancel-order-paid-note");
  expect(note).not.toBeNull();
  expect(note.textContent).toContain("sudah dibayar Rp ••••");
  tanpaAngkaPalsu(note.textContent);
});

test("M-7 CreditOverrideModal — nilai pesanan tersamar ditulis 'Rp ••••', isian tidak diisi otomatis", async () => {
  mockGet.mockImplementation(() => Promise.resolve({ data: [] }));
  await mount(<CreditOverrideModal open customer={{ id: "c1", name: "Toko" }} amount={MASK}
    order={{ id: "so1", number: "SO-1" }} onClose={() => {}} onSaved={() => {}} />);
  expect(q("credit-override-amount-masked").textContent).toContain("Rp ••••");
  expect(q("credit-override-amount").value).toBe("");
});

test("M-7 MobileCustomerDetail — tagihan terbuka tersamar tetap terdaftar, total & sisa 'Rp ••••'", async () => {
  mockGet.mockImplementation((url) => Promise.resolve({ data: String(url).includes("/360") ? {
    order_history: [{ id: "so1", number: "SO-1", payment_status: "partial", grand_total: MASK, paid: MASK,
      created_at: "2026-11-20T00:00:00Z" },
    { id: "so2", number: "SO-2", payment_status: "paid", grand_total: MASK, paid: MASK, created_at: "2026-11-19T00:00:00Z" }],
    payments: [], sample_history: [] } : {} }));
  await mount(<MobileCustomerDetail customer={{ id: "c1", name: "Toko M7" }} onBack={() => {}} user={{ permissions: {} }} />);
  expect(q("m-customer-ar-empty")).toBeNull();
  expect(q("m-customer-ar-so1").textContent).toContain("sisa Rp ••••");
  expect(q("m-customer-ar-so2")).toBeNull();                      // lunas (status) tidak ikut
  const out = q("m-customer-outstanding").textContent;
  expect(out).toContain("Rp ••••");
  expect(out).toContain("1 pesanan");
  tanpaAngkaPalsu(out);
});

test("M-7 CustomerFollowupSheet — pilihan pesanan menulis 'sisa Rp ••••'", async () => {
  await mount(<CustomerFollowupSheet customer={{ id: "c1", name: "Toko" }} onClose={() => {}} onSaved={() => {}}
    orders={[{ id: "so1", number: "SO-1", grand_total: MASK, paid: MASK }]} />);
  const opt = Array.from(document.body.querySelectorAll('[data-testid="m-followup-order"] option')).map((o) => o.textContent);
  expect(opt).toContain("SO-1 · sisa Rp ••••");
  tanpaAngkaPalsu(opt.join(" "));
});

test("M36 d CollectionWorklist — sisa per pesanan tersamar: KPI total & lewat tempo 'Rp ••••'", async () => {
  mockGet.mockImplementation((url) => Promise.resolve({ data: String(url).includes("/collection-reminders") ? [
    { order_id: "so1", order_number: "SO-1", customer_id: "c1", customer_name: "Toko A", outstanding: MASK, overdue_amount: MASK,
      due_date: "2026-11-01", days_late: 3, overdue: true, sales_name: "Ayu", entity_id: "ent_ksc" }]
    : { items: [], total: 0 } }));
  await mount(<CollectionWorklist currentUser={{ role: "x", permissions: { order: ["view"] } }} selectedEntity="ent_ksc" />);
  expect(q("collection-total").textContent).toContain("Rp ••••");
  expect(q("collection-overdue").textContent).toContain("Rp ••••");
  tanpaAngkaPalsu(q("collection-total").textContent + q("collection-overdue").textContent);
});
