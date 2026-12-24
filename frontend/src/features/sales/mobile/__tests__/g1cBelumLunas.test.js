// G1-C — "Belum lunas" di HP = sisa piutang resmi pelanggan: pesanan batal tidak ikut, pesanan tunai ditulis terpisah
// dan tetap bisa dicatat bayar, pesanan PT lain tidak dijumlahkan ke angka PT ini.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { MobileCustomerDetail } from "../MobileCustomers";
import { pisahTagihan, sisaPesanan } from "../tagihanPelanggan";

const mockGet = jest.fn();
jest.mock("../../../../services/apiClient", () => ({
  __esModule: true, API: "/api", default: { get: (...a) => mockGet(...a), defaults: { headers: { common: {} } } },
}));
jest.mock("../MobileArReceipt", () => () => null);
jest.mock("../MobileCustomerForm", () => () => null);
jest.mock("../MobileSalesFlows", () => ({
  CustomerAddressSheet: () => null, CustomerContactBar: () => null, CustomerCreditCard: () => null,
  CustomerFollowupSheet: () => null, outcomeLabel: (x) => x,
}));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const T = "2026-12-20T00:00:00Z";
const RIWAYAT = [
  { id: "batal", number: "SO-1", status: "cancelled", payment_status: "unpaid", grand_total: 13388820, paid: 0, outstanding: 0,
    is_open: false, is_receivable: false, entity_id: "a", created_at: T },
  { id: "hidup", number: "SO-2", status: "approved", payment_status: "partial", grand_total: 7000000, paid: 305590,
    outstanding: 6694410, is_open: true, is_receivable: true, entity_id: "a", created_at: T },
  { id: "tunai", number: "SO-3", status: "approved", payment_status: "unpaid", grand_total: 900, paid: 0, outstanding: 900,
    is_open: true, is_receivable: false, entity_id: "a", created_at: T },
  { id: "lain", number: "SO-4", status: "approved", payment_status: "unpaid", grand_total: 50, paid: 0, outstanding: 50,
    is_open: true, is_receivable: true, entity_id: "b", created_at: T },
];
let root;
async function buka(d) {
  mockGet.mockResolvedValue({ data: { order_history: RIWAYAT, payments: [], sample_history: [], entity_id: "a", ...d } });
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<MobileCustomerDetail customer={{ id: "c1", name: "Toko", entity_id: "a" }} user={{ permissions: {} }} onBack={() => {}} />); });
  await act(async () => {});
}
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
afterEach(async () => { await act(async () => root?.unmount()); document.body.innerHTML = ""; });

test("angka Belum lunas = piutang resmi, bukan total pesanan termasuk yang batal", async () => {
  await buka({ credit: { ar_outstanding: 6694410, ar_ledger: 0, exposure: 6694410, max_overdue_days: 12 } });
  const t = q("m-customer-outstanding").textContent;
  expect(t).toMatch(/Belum lunasRp\s?6\.694\.410/);
  expect(t).toContain("1 pesanan · lewat tempo 12 hari");
  expect(q("m-customer-cash-open").textContent).toMatch(/900/);
  expect(q("m-customer-other-pt").textContent).toContain("1 pesanan");
  expect(q("m-customer-ar-batal")).toBeNull();
  expect(q("m-customer-ar-hidup").textContent).toMatch(/sisa Rp\s?6\.694\.410/);
  expect(q("m-customer-ar-tunai")).not.toBeNull();
  expect(q("m-customer-receipt-btn").disabled).toBe(false);
});

test("hanya pesanan batal → tidak ada tagihan dan tombol Catat bayar mati", async () => {
  await buka({ order_history: [RIWAYAT[0]], credit: { ar_outstanding: 0 } });
  expect(q("m-customer-ar-empty")).not.toBeNull();
  expect(q("m-customer-receipt-btn").disabled).toBe(true);
});

test("jawaban lama tanpa kolom sisa tetap terbaca", () => {
  const lama = [{ id: "x", grand_total: 10, paid: 4, payment_status: "partial" }, { id: "y", grand_total: 5, paid: 5 }];
  expect(pisahTagihan(lama).piutang.map((o) => o.id)).toEqual(["x"]);
  expect(sisaPesanan(lama[0])).toBe(6);
});
