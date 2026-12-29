// Pesanan tunai yang sudah dikirim tetapi belum dibayar: ikut Umur Piutang dan daftar tagih, ditandai supaya tidak tercampur dengan yang bertempo.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import { AppNavProvider } from "../../context/AppNavContext";
import ARAgingView from "../finance/ARAgingView";
import ARAgingDetail from "../finance/ARAgingDetail";
import CollectionWorklist from "../crm/CollectionWorklist";
import { setAccessContext } from "../../config/roles";

beforeAll(() => setAccessContext({ role: "admin" }));
afterAll(() => setAccessContext(null));
const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } } },
  API: "/api", setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../components/AskKnButton", () => ({ __esModule: true, AskKnButton: () => null, PENDING_KEY: "kn_tanya_pending" }));
jest.mock("../finance/payments/PenaltyPanel", () => () => null);
jest.mock("../../components/StoreCreditBadge", () => () => null);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const isi = (id) => String(q(id)?.textContent || "").replace(/\s+/g, " ").trim();
let root;
async function pasang(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => root.render(
    <EntityScopeProvider selectedEntity="ent_ksc" entities={[{ id: "ent_ksc", legal_name: "PT A", short_name: "A" }]}>
      <AppNavProvider role="admin" onNavigateTo={() => {}} onOpenDocument={() => {}}>{el}</AppNavProvider>
    </EntityScopeProvider>));
  for (let i = 0; i < 8; i += 1) await act(async () => {});
}
afterEach(async () => { await act(async () => root.unmount()); document.body.innerHTML = ""; });

const USER = { role: "admin", permissions: { ar_receipt: ["view", "create"], penalty: ["issue"], accounting: ["view"], order: ["view"] } };
const nol = { current: 0, b1_30: 0, b31_60: 0, b61_90: 0, b90_plus: 0, denda: 0, penalty_actual: 0, penalty_docs: 0 };
const TOKO = [{ ...nol, customer_id: "c1", customer_name: "Toko Tunai", outstanding: 150000, b1_30: 150000, overdue: 150000, tunai: 50000, orders: 2, credit_status: "active", oldest_days: 6 },
  { ...nol, customer_id: "c2", customer_name: "Toko Tempo", outstanding: 80000, current: 80000, overdue: 0, tunai: 0, orders: 1, credit_status: "active", oldest_days: 0 }];

test("Umur Piutang: bagian tunai disebut di jumlah dan di barisnya; toko tanpa tunai tidak diberi tulisan", async () => {
  mockGet.mockResolvedValue({ data: { customers: TOKO, totals: { ...nol, total: 230000, overdue: 150000, tunai: 50000, customers: 2, orders: 3 }, config: {}, reconciliation: { difference: 0 },
    bucket_labels: [{ key: "current", label: "Belum jatuh tempo" }, { key: "b1_30", label: "1–30 hari" }] } });
  await pasang(<ARAgingView currentUser={USER} selectedEntity="ent_ksc" />);
  expect(isi("ar-kpi-total")).toContain("termasuk tunai Rp 50.000");
  expect(isi("ar-aging-tunai-c1")).toBe("tunai Rp 50.000");
  expect(q("ar-aging-tunai-c2")).toBeNull();
});

test("Rincian pelanggan dan daftar tagih: pesanannya bertanda tunai", async () => {
  const it = (id, tunai) => ({ order_id: id, order_number: id.toUpperCase(), outstanding: 50000, ar_ledger: 50000, exposure: 0, grand_total: 50000, paid_total: 0, due_date: "2026-12-23",
    days_late: 6, overdue: true, lines: [], penalties: [], tunai });
  await pasang(<ARAgingDetail customerId="c1" detail={{ customer_name: "Toko", totals: { total: 100000 }, items: [it("o1", true), it("o2", false)], penalties: [] }} currentUser={USER}
    selectedEntity="ent_ksc" onPay={() => {}} onRefresh={() => {}} />);
  expect(isi("ar-detail-tunai-o1")).toBe("(tunai)");
  expect(q("ar-detail-tunai-o2")).toBeNull();
  await act(async () => root.unmount());
  mockGet.mockImplementation((u) => Promise.resolve({ data: String(u).includes("collection-reminders") ? [
    { order_id: "o1", order_number: "O1", customer_id: "c1", customer_name: "Toko", outstanding: 50000, overdue_amount: 50000, overdue: true, days_late: 6, due_date: "2026-12-23", tunai: true },
    { order_id: "o3", order_number: "O3", customer_id: "c1", customer_name: "Toko", outstanding: 10000, overdue_amount: 10000, overdue: true, days_late: 1, due_date: "2026-12-28", tunai: true, dalam_jeda: true },
    { order_id: "o2", order_number: "O2", customer_id: "c1", customer_name: "Toko", outstanding: 70000, overdue_amount: 0, overdue: false, days_late: -3, due_date: "2027-01-01", tunai: false }] : [] }));
  await pasang(<CollectionWorklist currentUser={USER} selectedEntity="ent_ksc" />);
  expect(isi("collection-tunai-o1")).toBe("(tunai)");
  expect(q("collection-tunai-o2")).toBeNull();
  expect(isi("collection-jeda-o3")).toBe("Belum waktunya");
  expect(isi("collection-need-reminder")).toContain("1");       // o1 saja: o3 masih dalam jeda, o2 belum jatuh tempo
});
