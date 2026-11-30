// Tinjauan G3 (putaran terakhir) — layar untuk nominal tersamar ("••••"):
//   · ReceivePaymentModal: tombol "Terima pembayaran" mengikuti izin EFEKTIF (`ar_receipt.create` kini berprasyarat lihat
//     harga jual — `/auth/me` tidak memuatnya untuk peran tanpa harga jual); bila tetap terbuka, kotak nominal kosong
//     (dulu "NaN" dari Σ sisa "••••"), bukan "••••";
//   · CapaianSourcesPanel `teksPilihanDokumen`: "jumlah Rp •••• · rata-rata Rp ••••" (dulu "Rp 0");
//   · ARReceiptsHistory `receiptStatus`: kwitansi tunai bernominal tersamar tetap berlabel "Tunai";
//   · HP sales peringkat: penjualan tersamar → "#n dari N sales · penjualan Rp ••••" (dulu "Belum ada penjualan").
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ConfirmHost from "../../components/ConfirmHost";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import { AppNavProvider } from "../../context/AppNavContext";

const mockGet = jest.fn();
const mockPost = jest.fn();
const mockAssess = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: () => Promise.resolve({ data: {} }),
    put: () => Promise.resolve({ data: {} }), delete: () => Promise.resolve({ data: {} }),
    defaults: { headers: { common: {} } },
  },
  API: "/api",
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../components/KNSelect", () => {
  const S = (p) => (
    <select data-testid={p["data-testid"]} value={p.value || ""} disabled={p.disabled}
      onChange={(e) => p.onValueChange && p.onValueChange(e.target.value)}>
      <option value="" />
      {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: S, KNSelect: S };
});
jest.mock("../../components/KNDatePicker", () => ({
  __esModule: true,
  default: (p) => <input data-testid={p["data-testid"]} value={p.value || ""} disabled={p.disabled}
    onChange={(e) => p.onChange?.(e.target.value)} />,
  formatDateId: (v) => String(v || ""),
  KNDatePicker: () => null,
}));
jest.mock("../finance/payments/paymentApi", () => ({
  assessVariance: (...a) => mockAssess(...a),
  directionMeta: () => ({ label: "", bg: "", fg: "" }), varianceMeta: () => Promise.resolve({ reasons: [] }),
}));
jest.mock("../documents/trace/traceDeepLink", () => ({ openTrace: () => {}, TRACE_EVENT: "kn:trace" }));
jest.mock("../../components/AskKnButton", () => ({ __esModule: true, AskKnButton: () => null, PENDING_KEY: "x" }));
jest.mock("../incentive/MyIncentiveCard", () => ({ __esModule: true, default: () => null, bulanIni: () => "2026-11" }));

/* eslint-disable import/first */
import ReceivePaymentModal from "../finance/payments/ReceivePaymentModal";
import CollectionWorklist from "../crm/CollectionWorklist";
import MobileCollectionTargets from "../sales/mobile/MobileCollectionTargets";
import { teksPilihanDokumen, kunciDokumen } from "../incentive/CapaianSourcesPanel";
import { receiptStatus } from "../crm/ARReceiptsHistory";
import { invalidatePaymentMethods } from "../../config/paymentMethods";
import { NOMINAL_MASK } from "../../utils/formatters";
/* eslint-enable import/first */

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const MASK = NOMINAL_MASK;
const ENT = [{ id: "ent_ksc", short_name: "Sukacita", legal_name: "PT Kain Suka Cita" }];
const M = (code, name, need = "bank") => ({ code, name, needs_account: need, needs_reference: need === "bank", needs_due_date: false });
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 10) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => {
    root.render(
      <AppNavProvider role="finance">
        <EntityScopeProvider selectedEntity="ent_ksc" entities={ENT} canSwitch={false}>{el}<ConfirmHost /></EntityScopeProvider>
      </AppNavProvider>);
  });
  await flush();
  return host;
}
const TERTUTUP = [{ order_id: "so1", number: "SO-1", outstanding: MASK, due_now: MASK },
  { order_id: "so2", number: "SO-2", outstanding: MASK }];
function routeGet(extra = {}) {
  const map = {
    "/payment-methods": [M("transfer", "Transfer bank"), M("cash", "Tunai", "kas")],
    "/ar-receipts/deposit": { deposit_balance: 0 },
    "/ar-receipts/open-orders": TERTUTUP,
    "/bank-accounts/receiving": [],
    "/settings/effective": {}, "/cash-holdings/me/summary": {},
    ...extra,
  };
  mockGet.mockImplementation((url) => {
    const key = Object.keys(map).sort((a, b) => b.length - a.length).find((k) => url.includes(k));
    return Promise.resolve({ data: key ? map[key] : [] });
  });
}
beforeEach(() => { mockAssess.mockResolvedValue({ direction: "none", needs_decision: false }); });
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = [];
  [mockGet, mockPost, mockAssess].forEach((m) => m.mockReset());
  invalidatePaymentMethods();
  document.body.innerHTML = "";
});

test("ReceivePaymentModal — sisa tersamar: kotak nominal kosong (bukan NaN/••••), juga dari baris pesanan", async () => {
  routeGet();
  await mount(<ReceivePaymentModal customerId="c1" customerName="Toko" onClose={() => {}} onDone={() => {}} />);
  expect(q("ar-receipt-amount").value).toBe("");
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = []; document.body.innerHTML = "";
  routeGet();
  await mount(<ReceivePaymentModal customerId="c1" customerName="Toko" preselectOrderId="so1" onClose={() => {}} onDone={() => {}} />);
  const kotak = q("ar-receipt-amount");
  if (kotak) expect(kotak.value).toBe("");
  expect(document.body.textContent).not.toMatch(/NaN/);
});

const BARIS = [{ order_id: "so1", order_number: "SO-1", customer_id: "c1", customer_name: "Toko A", outstanding: MASK,
  due_date: "2026-11-01", days_late: 3, overdue: true, sales_name: "Ayu", entity_id: "ent_ksc" }];

test("CollectionWorklist — tombol terima pembayaran mengikuti izin efektif ar_receipt.create", async () => {
  routeGet({ "/collection-reminders": BARIS, "/ar-receipts": { items: [], total: 0 } });
  await mount(<CollectionWorklist currentUser={{ role: "x", permissions: { order: ["view"], ar_receipt: ["view"] } }}
    selectedEntity="ent_ksc" />);
  expect(q("collection-row-so1")).not.toBeNull();
  expect(q("collection-pay-so1")).toBeNull();
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = []; document.body.innerHTML = "";
  routeGet({ "/collection-reminders": BARIS, "/ar-receipts": { items: [], total: 0 } });
  await mount(<CollectionWorklist currentUser={{ role: "x", permissions: { order: ["view"], ar_receipt: ["view", "create"] } }}
    selectedEntity="ent_ksc" />);
  expect(q("collection-pay-so1")).not.toBeNull();
});

test("CapaianSourcesPanel & ARReceiptsHistory — nilai tersamar", () => {
  const items = [{ doc_type: "shipment", doc_id: "a", so_id: "s", source_kind: "x", amount: MASK },
    { doc_type: "shipment", doc_id: "b", so_id: "s", source_kind: "x", amount: MASK }];
  expect(teksPilihanDokumen(items, new Set(items.map(kunciDokumen))))
    .toBe("2 dokumen dipilih · jumlah Rp •••• · rata-rata Rp ••••");
  expect(teksPilihanDokumen([{ ...items[0], amount: 1000 }, { ...items[1], amount: 3000 }], new Set(items.map(kunciDokumen))))
    .toMatch(/jumlah Rp\s?4\.000 · rata-rata Rp\s?2\.000/);
  expect(receiptStatus({ amount: MASK, method: "cash" }, (m) => m === "cash").label).toBe("Tunai");
});

test("HP sales — peringkat dengan penjualan tersamar tidak menulis 'Belum ada penjualan'", async () => {
  routeGet({ "/sales/my-rank": { period: "2026-11", rank: 2, total: 5, total_sales: MASK } });
  await mount(<MobileCollectionTargets selectedEntity="ent_ksc" initialTab="targets" />);
  const t = q("m-targets-rank-value");
  expect(t).not.toBeNull();
  expect(t.textContent).toBe("#2 dari 5 sales · penjualan Rp ••••");
});
