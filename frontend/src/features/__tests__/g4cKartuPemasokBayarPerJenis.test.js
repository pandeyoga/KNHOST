// G4-C susulan gabung (M25 × G4-A kartu pihak) — tombol Bayar di baris kartu pemasok per JENIS hutang: tagihan/kontrabon
// Hutang Biaya butuh `expense_bill.pay` (pintu server per jenis, R1 I7-1); tagihan pemasok produk tetap `vendor_bill.pay`.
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
  const S = (p) => <select data-testid={p["data-testid"]} value={p.value || ""} onChange={() => {}} />;
  return { __esModule: true, default: S, KNSelect: S };
});
jest.mock("../documents/RecordDetailModal", () => () => null);
jest.mock("../purchasing/SupplierPriceList", () => () => null);
jest.mock("../purchasing/SupplierScorecard", () => () => null);
jest.mock("../finance/payments/PaySupplierModal", () => () => null);

/* eslint-disable import/first */
import Supplier360Panel from "../purchasing/Supplier360Panel";
/* eslint-enable import/first */

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 10) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
async function click(el) { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); await flush(); }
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
const env = (items) => ({ items, total: items.length, page: 1, page_size: 10, has_more: false });
const bill = (id, extra = {}) => ({ id, bill_number: id.toUpperCase(), status: "posted", bill_date: "2026-11-01",
  due_date: "2026-12-01", entity_id: "ent_ksc", financials: { grand_total: 100000, outstanding: 100000 }, items: [],
  items_more: 0, ...extra });
const cb = (id, extra = {}) => ({ id, number: id.toUpperCase(), status: "scheduled_payment", status_label: "Dijadwalkan bayar",
  entity_id: "ent_ksc", created_at: "2026-11-05", totals: { net_payable: 100000, outstanding: 100000 }, bills: [], ...extra });
const SEC = ["ringkasan", "tagihan", "kontrabon", "pembayaran", "lainnya"];
beforeEach(() => {
  mockGet.mockImplementation((url) => {
    if (url.endsWith("/suppliers/s1/360")) {
      return Promise.resolve({ data: { id: "s1", name: "Pemasok S", code: "S1", entity_id: "ent_ksc", status: "active",
        sections_allowed: SEC, counts: { tagihan: 3, kontrabon: 2, pembayaran: 0 }, payables: null, documents: [],
        price_history: [], purchase_orders: [], returns: [] } });
    }
    if (url.includes("/card/tagihan")) {
      return Promise.resolve({ data: env([bill("vbu"), bill("vbe", { bill_type: "expense", ap_ledger: "biaya" }),
        bill("vbk", { ap_ledger: "biaya" })]) });
    }
    if (url.includes("/card/kontrabon")) return Promise.resolve({ data: env([cb("cbu"), cb("cbb", { ap_ledger: "biaya" })]) });
    return Promise.resolve({ data: env([]) });
  });
});
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = [];
  document.body.innerHTML = "";
});
const panel = (perms) => <Supplier360Panel variant="card" supplierId="s1" currentUser={{ id: "u1", role: "x", permissions: perms }}
  selectedEntity="ent_ksc" />;
const ada = (ids) => ids.map((id) => Boolean(q(`supplier-360-pay-${id}`)));

test("vendor_bill.pay saja: Bayar hanya di tagihan & kontrabon Hutang Usaha", async () => {
  await mount(panel({ supplier: ["view"], vendor_bill: ["view", "pay"], contra_bon: ["view", "pay"] }));
  expect(ada(["vbu", "vbe", "vbk"])).toEqual([true, false, false]);
  await click(q("supplier-360-tab-kontrabon"));
  expect(ada(["cbu", "cbb"])).toEqual([true, false]);
});

test("expense_bill.pay saja: Bayar hanya di tagihan & kontrabon Hutang Biaya", async () => {
  await mount(panel({ supplier: ["view"], expense_bill: ["view", "pay"], contra_bon: ["view", "pay"] }));
  expect(ada(["vbu", "vbe", "vbk"])).toEqual([false, true, true]);
  await click(q("supplier-360-tab-kontrabon"));
  expect(ada(["cbu", "cbb"])).toEqual([true, true]);
});
