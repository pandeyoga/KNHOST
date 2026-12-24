// G1-I (X1-08) — form Bayar pemasok mengikuti tanggal bayar: uang muka yang baru dibayar sesudah tanggal itu tidak
// diusulkan sebagai potongan dan disebut di form; kas bawaan ikut, kas yang diketik sendiri tidak diubah.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ConfirmHost from "../../../../components/ConfirmHost";
import { EntityScopeProvider } from "../../../../context/EntityScopeContext";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: () => Promise.resolve({ data: {} }),
    put: () => Promise.resolve({ data: {} }), delete: () => Promise.resolve({ data: {} }),
    defaults: { headers: { common: {} } },
  },
  API: "/api",
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../../../components/KNSelect", () => {
  const S = (p) => (
    <select data-testid={p["data-testid"]} value={p.value || ""} disabled={p.disabled}
      onChange={(e) => p.onValueChange && p.onValueChange(e.target.value)}>
      <option value="" />
      {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: S, KNSelect: S };
});
jest.mock("../../../../components/KNDatePicker", () => ({
  __esModule: true,
  default: (p) => <input data-testid={p["data-testid"]} value={p.value || ""} disabled={p.disabled}
    onChange={(e) => p.onChange?.(e.target.value)} />,
  formatDateId: (v) => String(v || ""),
}));

/* eslint-disable import/first */
import PaySupplierModal from "../PaySupplierModal";
import { invalidatePaymentMethods } from "../../../../config/paymentMethods";
/* eslint-enable import/first */

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const ENT = [{ id: "ent_ksc", short_name: "Sukacita", legal_name: "PT Kain Suka Cita" }];
const REK = { id: "rek_a", name: "BCA Operasional", bank_name: "BCA", account_number: "777", is_default: true };
const MET = [{ code: "transfer", name: "Transfer bank", needs_account: "bank", needs_reference: true, needs_due_date: false }];
const ADA = { aktif: true, ledger: "usaha", tersedia: 1000000, sumber: [{ id: "ump_1", nomor: "KSC/UMP-1", sisa: 1000000 }], belum_berlaku: [] };
const BELUM = { aktif: true, ledger: "usaha", tersedia: 0, sumber: [], belum_berlaku: [{ nomor: "KSC/UMP-1", tanggal: "2026-11-23", sisa: 1000000 }] };
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 10) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let root;
async function type(el, value) {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
  await act(async () => { setter.call(el, value); el.dispatchEvent(new Event("input", { bubbles: true })); });
  await flush();
}
beforeEach(async () => {
  mockGet.mockImplementation((url, cfg) => {
    if (url.includes("/supplier-prepayments/tersedia")) return Promise.resolve({ data: cfg.params.tanggal < "2026-11-23" ? BELUM : ADA });
    if (url.includes("/vendor-bills/vb1")) return Promise.resolve({ data: { id: "vb1", bill_number: "VB-1", supplier_name: "Pabrik S",
      entity_id: "ent_ksc", status: "posted", financials: { outstanding: 1500000 }, payment_tolerance: 0 } });
    if (url.includes("/payment-methods")) return Promise.resolve({ data: MET });
    if (url.includes("/ap-payments/accounts")) return Promise.resolve({ data: [REK] });
    return Promise.resolve({ data: url.includes("/ap-payments/pending") ? null : [] });
  });
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => {
    root.render(<EntityScopeProvider selectedEntity="ent_ksc" entities={ENT} canSwitch>
      <PaySupplierModal target={{ type: "vendor_bill", id: "vb1" }} onClose={() => {}} onPaid={() => {}} /><ConfirmHost /></EntityScopeProvider>);
  });
  await flush();
});
afterEach(async () => { await act(async () => { root.unmount(); }); invalidatePaymentMethods(); document.body.innerHTML = ""; });

test("tanggal bayar sebelum uang mukanya → tidak dipotong, disebut nomornya, kas = sisa penuh; kembali → dipotong lagi", async () => {
  expect([q("pay-supplier-advance-amount").value, q("pay-supplier-amount").value]).toEqual(["1000000", "500000"]);
  expect(q("pay-supplier-advance-nanti")).toBeNull();
  await type(q("pay-supplier-date"), "2026-10-05");
  expect(q("pay-supplier-advance")).toBeNull();
  expect(q("pay-supplier-advance-nanti").textContent).toContain("KSC/UMP-1");
  expect(q("pay-supplier-amount").value).toBe("1500000");
  await type(q("pay-supplier-date"), "2026-11-23");
  expect([q("pay-supplier-advance-amount").value, q("pay-supplier-amount").value]).toEqual(["1000000", "500000"]);
});

test("kas yang diketik sendiri tidak berubah saat tanggal diganti; potongan mengisi sisanya", async () => {
  await type(q("pay-supplier-amount"), "900000");
  await type(q("pay-supplier-date"), "2026-10-05");
  expect(q("pay-supplier-amount").value).toBe("900000");
  await type(q("pay-supplier-date"), "2026-11-25");
  expect([q("pay-supplier-amount").value, q("pay-supplier-advance-amount").value]).toEqual(["900000", "600000"]);
});
