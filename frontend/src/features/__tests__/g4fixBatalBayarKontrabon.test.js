// Perbaikan tinjauan akhir G4 (kursi uang) X-1 — batal pembayaran yang berasal dari KONTRABON dilakukan di tingkat
// kontrabon (semua fakturnya terbuka lagi), bukan per tagihan:
//  · rincian tagihan: entri "Pelunasan lewat kontrabon" tanpa tombol Batalkan, berpetunjuk "Batalkan lewat kontrabon …";
//  · rincian kontrabon: tombol Batalkan per pembayaran bagi pemegang izin bayar per jenis (Hutang Biaya + expense_bill.pay),
//    alasan wajib, satu permintaan ber-Idempotency-Key ke `POST /contra-bons/{id}/payments/{pid}/void`.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import { AppNavProvider } from "../../context/AppNavContext";

const mockGet = jest.fn();
const mockPost = jest.fn();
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
const mockAskReason = jest.fn();
jest.mock("../../services/confirmService", () => ({
  __esModule: true,
  askReason: (...a) => mockAskReason(...a), askConfirm: jest.fn(async () => true), askText: jest.fn(),
  askChoice: jest.fn(), REASON_MIN_LENGTH: 5, default: {},
}));
jest.mock("../../components/AskKnButton", () => ({ __esModule: true, AskKnButton: () => null, PENDING_KEY: "x" }));
jest.mock("../documents/DocumentActionsBar", () => () => null);
jest.mock("../documents/trace/DocRefsPanel", () => () => null);

/* eslint-disable import/first */
import VendorBillPayments, { dariKontrabon } from "../purchasing/VendorBillPayments";
import ContraBonDetailPanel from "../purchasing/contrabon/ContraBonDetailPanel";
/* eslint-enable import/first */

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const ENT = [{ id: "ent_ksc", short_name: "Sukacita", legal_name: "PT Kain Suka Cita" }];
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 8) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => {
    root.render(
      <AppNavProvider role="admin">
        <EntityScopeProvider selectedEntity="ent_ksc" entities={ENT} canSwitch>{el}</EntityScopeProvider>
      </AppNavProvider>);
  });
  await flush();
}
const klik = async (el) => { await act(async () => { el.click(); }); await flush(); };
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = []; document.body.innerHTML = "";
});
beforeEach(() => {
  mockGet.mockImplementation(() => Promise.resolve({ data: {} }));
  mockPost.mockReset(); mockAskReason.mockReset();
});

const BAYAR_CB = { id: "cbp_1", amount: 1400000, method: "transfer", cash_txn_id: "cash_1", cash_txn_number: "KSC/CASH-7",
  paid_at: "2026-11-30", paid_by: "Rina", allocations: [{ bill_id: "vb1", bill_number: "VB-1", amount: 700000 },
    { bill_id: "vb2", bill_number: "VB-2", amount: 700000 }] };
const CB = (over = {}) => ({ id: "cb1", number: "KSC/CB-1", status: "paid", status_label: "Sudah dibayar",
  supplier_name: "Sewa X1", entity_id: "ent_ksc", ap_ledger: "biaya", bills: [], deductions: [], decisions: [],
  payments: [BAYAR_CB], timeline: [],
  totals: { bills_total: 1400000, deductions_total: 0, net_payable: 1400000, paid_total: 1400000, outstanding: 0 },
  ...over });

test("rincian tagihan: pelunasan lewat kontrabon tanpa tombol Batalkan; pembayaran langsung tetap bisa", async () => {
  const bill = { id: "vb1", payments: [
    { id: "p_cb", amount: 700000, method: "kontrabon", cash_txn_number: "KSC/CASH-7", contra_bon_id: "cb1",
      contra_bon_number: "KSC/CB-1" },
    { id: "p_ded", amount: 50000, method: "kontrabon:deduction", contra_bon_id: "cb1", contra_bon_number: "KSC/CB-1" },
    { id: "p_tf", amount: 100000, method: "transfer", cash_txn_number: "KSC/CASH-8" }] };
  await mount(<VendorBillPayments bill={bill} canVoid onAction={() => {}} />);
  expect(q("vb-payment-void-p_cb")).toBeNull();
  expect(q("vb-payment-void-p_ded")).toBeNull();
  expect(q("vb-payment-via-cb-p_cb").textContent).toBe("Batalkan lewat kontrabon KSC/CB-1");
  expect(q("vb-payment-void-p_tf")).not.toBeNull();
  expect(dariKontrabon({ method: "kontrabon" })).toBe(true);
  expect(dariKontrabon({ method: "transfer" })).toBe(false);
});

test("rincian kontrabon: Batalkan pembayaran → alasan wajib, satu permintaan ber-kunci ke pintu kontrabon", async () => {
  mockAskReason.mockResolvedValue("salah rekening bayar");
  mockPost.mockResolvedValue({ data: CB({ status: "approved", payments: [{ ...BAYAR_CB, voided: true,
    void_reason: "salah rekening bayar", voided_by: "Budi" }] }) });
  const onChanged = jest.fn();
  const user = { id: "u1", role: "finance", permissions: { contra_bon: ["view", "pay"], expense_bill: ["view", "pay"] } };
  await mount(<ContraBonDetailPanel cb={CB()} meta={{}} currentUser={user} onClose={() => {}} onChanged={onChanged}
    onNotify={() => {}} onError={() => {}} />);
  await klik(q("cb-payment-void-cbp_1"));
  const tanya = mockAskReason.mock.calls[0][0];
  expect(tanya).toMatchObject({ reasonRequired: true, reasonMinLength: 5, testId: "cb-payment-void-confirm" });
  expect(tanya.message).toContain("VB-1, VB-2");
  expect(mockPost).toHaveBeenCalledTimes(1);
  const [url, body, cfg] = mockPost.mock.calls[0];
  expect(url).toBe("/api/contra-bons/cb1/payments/cbp_1/void");
  expect(body).toEqual({ note: "salah rekening bayar" });
  expect(cfg.headers["Idempotency-Key"]).toMatch(/^cbpayvoid-/);
  expect(onChanged).toHaveBeenCalled();
});

test("rincian kontrabon Hutang Biaya: tanpa expense_bill.pay tidak ada tombol; pembayaran batal tampil dicoret", async () => {
  const user = { id: "u2", role: "finance", permissions: { contra_bon: ["view", "pay"] } };
  await mount(<ContraBonDetailPanel cb={CB()} meta={{}} currentUser={user} onClose={() => {}} onChanged={() => {}} />);
  expect(q("cb-payment-void-cbp_1")).toBeNull();
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = []; document.body.innerHTML = "";
  const batal = CB({ status: "approved", payments: [{ ...BAYAR_CB, voided: true, void_reason: "salah rekening bayar",
    voided_by: "Budi" }] });
  await mount(<ContraBonDetailPanel cb={batal} meta={{}} currentUser={{ ...user, permissions: { contra_bon: ["*"],
    expense_bill: ["*"] } }} onClose={() => {}} onChanged={() => {}} />);
  expect(q("cb-payment-voided-cbp_1")).not.toBeNull();
  expect(q("cb-payment-void-reason-cbp_1").textContent).toBe("salah rekening bayar · Budi");
  expect(q("cb-payment-void-cbp_1")).toBeNull();
});
