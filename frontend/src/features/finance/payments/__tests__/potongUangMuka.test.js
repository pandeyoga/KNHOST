// G5-B T5 (E7) — form Bayar pemasok: uang muka pemasok diusulkan sebagai potongan, kas = sisa − potongan, potongan
// diturunkan wajib beralasan, bayar dengan potongan saja tanpa rekening, konfirmasi menyebut potongan & nomornya.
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
import PaySupplierModal, { cekPotongan } from "../PaySupplierModal";
import { invalidatePaymentMethods } from "../../../../config/paymentMethods";
/* eslint-enable import/first */

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const ENT = [{ id: "ent_ksc", short_name: "Sukacita", legal_name: "PT Kain Suka Cita" }];
const REK = { id: "rek_a", name: "BCA Operasional", bank_name: "BCA", account_number: "777", is_default: true };
const MET = [{ code: "transfer", name: "Transfer bank", needs_account: "bank", needs_reference: true, needs_due_date: false }];
const UM = { aktif: true, ledger: "usaha", tersedia: 2000000, ruang: 1500000, usulan: 1500000,
  sumber: [{ jenis: "ump", id: "ump_1", nomor: "KSC/UMP-00001", total: 2000000, dipakai: 0, sisa: 2000000 }] };
const nb = (s) => String(s || "").replace(/[  ]/g, " ");
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 10) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => {
    root.render(<EntityScopeProvider selectedEntity="ent_ksc" entities={ENT} canSwitch>{el}<ConfirmHost /></EntityScopeProvider>);
  });
  await flush();
}
async function click(el) { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); await flush(); }
async function type(el, value) {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
  await act(async () => { setter.call(el, value); el.dispatchEvent(new Event("input", { bubbles: true })); });
  await flush(3);
}
function route(um = UM) {
  const map = { "/payment-methods": MET, "/ap-payments/accounts": [REK], "/ap-payments/pending": null,
    "/supplier-prepayments/tersedia": um,
    "/vendor-bills/vb1": { id: "vb1", bill_number: "VB-1", supplier_name: "Pabrik S", entity_id: "ent_ksc", status: "posted",
      financials: { outstanding: 1500000 }, payment_tolerance: 0 } };
  mockGet.mockImplementation((url) => {
    const key = Object.keys(map).sort((a, b) => b.length - a.length).find((k) => url.includes(k));
    return Promise.resolve({ data: key ? map[key] : [] });
  });
}
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = [];
  [mockGet, mockPost].forEach((m) => m.mockReset());
  invalidatePaymentMethods();
  document.body.innerHTML = "";
});

test("cekPotongan — usulan = min(tersedia, sisa hutang), berapa pun kasnya; turun → alasan; lebih → blok; mati → usulan 0", () => {
  const base = { um: UM, outstanding: 1500000 };
  expect(cekPotongan({ ...base, amount: 0, potongan: 1500000 })).toEqual(
    { usulan: 1500000, batas: 1500000, perluAlasan: false, blok: "" });
  // PP-13 — kas 500.000 menyisakan 1.000.000 dari usulan 1.500.000: yang 500.000 dilewati, jadi butuh alasan.
  expect(cekPotongan({ ...base, amount: 500000, potongan: 1000000 }).blok).toBe("Tulis alasan potongan uang muka diturunkan.");
  expect(cekPotongan({ ...base, amount: 500000, potongan: 1000000, alasan: "sebagian tunai" }).blok).toBe("");
  expect(cekPotongan({ ...base, amount: 500000, potongan: 200000 }).perluAlasan).toBe(true);
  expect(cekPotongan({ ...base, amount: 500000, potongan: 200000 }).blok).toBe("Tulis alasan potongan uang muka diturunkan.");
  expect(cekPotongan({ ...base, amount: 500000, potongan: 200000, alasan: "DP untuk order lain" }).blok).toBe("");
  expect(nb(cekPotongan({ ...base, amount: 500000, potongan: 1200000 }).blok)).toMatch(/melebihi yang bisa dipakai \(Rp 1\.000\.000\)/);
  expect(cekPotongan({ ...base, um: { ...UM, aktif: false }, amount: 0, potongan: 0 }).usulan).toBe(0);
  expect(cekPotongan({ um: null, outstanding: 1, amount: 0, potongan: 0 }).blok).toBe("");
});

test("form — potongan diusulkan, kas 0 tanpa rekening, konfirmasi menyebut potongan & nomor UMP, isian terkirim", async () => {
  route();
  mockPost.mockResolvedValue({ data: { id: "vb1", status: "paid", payments: [], potongan_uang_muka: { nominal: 1500000 } } });
  const onPaid = jest.fn();
  await mount(<PaySupplierModal target={{ type: "vendor_bill", id: "vb1" }} onClose={() => {}} onPaid={onPaid} />);
  expect(q("pay-supplier-advance-amount").value).toBe("1500000");
  expect(q("pay-supplier-amount").value).toBe("0");
  expect(nb(q("pay-supplier-advance").textContent)).toMatch(/Rp 2\.000\.000 \(KSC\/UMP-00001\)/);
  expect(q("pay-supplier-submit").disabled).toBe(false);   // kas 0 → rekening tidak wajib
  await click(q("pay-supplier-submit"));
  expect(nb(q("pay-supplier-confirm-message").textContent))
    .toMatch(/^Lunasi Rp 1\.500\.000 tagihan VB-1 dari uang muka Pabrik S di Sukacita \(tanpa kas keluar\)\? Dipotong uang muka Rp 1\.500\.000 \(KSC\/UMP-00001\)\./);
  await click(q("pay-supplier-confirm-confirm"));
  const bayar = mockPost.mock.calls.filter(([u]) => u === "/api/vendor-bills/vb1/pay");
  expect(bayar).toHaveLength(1);
  expect(bayar[0][1]).toEqual(expect.objectContaining({ amount: 0, potongan_uang_muka: 1500000, alasan_potongan: "" }));
  expect(nb(onPaid.mock.calls[0][1])).toMatch(/dibayar Rp 0 \+ dipotong uang muka Rp 1\.500\.000 — LUNAS\./);
});

test("form — potongan diturunkan wajib beralasan; tanpa uang muka bagiannya tidak tampil dan isian tidak dikirim", async () => {
  route();
  mockPost.mockResolvedValue({ data: { id: "vb1", status: "posted", payments: [] } });
  await mount(<PaySupplierModal target={{ type: "vendor_bill", id: "vb1" }} onClose={() => {}} onPaid={() => {}} />);
  await type(q("pay-supplier-advance-amount"), "500000");
  expect(q("pay-supplier-submit").disabled).toBe(true);
  expect(q("pay-supplier-reason").textContent).toBe("Tulis alasan potongan uang muka diturunkan.");
  await type(q("pay-supplier-advance-reason"), "sisa DP untuk order lain");
  // kas 0 + potongan 500.000 → masih bisa (bayar sebagian dari uang muka)
  expect(q("pay-supplier-submit").disabled).toBe(false);
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = [];
  document.body.innerHTML = "";

  route({ aktif: true, tersedia: 0, ruang: 1500000, usulan: 0, sumber: [] });
  await mount(<PaySupplierModal target={{ type: "vendor_bill", id: "vb1" }} onClose={() => {}} onPaid={() => {}} />);
  expect(q("pay-supplier-advance")).toBeNull();
  expect(q("pay-supplier-amount").value).toBe("1500000");
});
