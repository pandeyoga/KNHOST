// G5-B putaran 1 (butir 2; ruling pemimpin) — pelunasan "dipotong uang muka" di rincian tagihan: tampil sebagai potongan
// (bukan kode metode mentah), tombol Batalkan mengikuti, dialognya menyebut jurnal potongan dibalik dan uang muka kembali
// tersedia (bukan "kas dianulir"); kirim satu permintaan ber-Idempotency-Key ke pintu batal pembayaran tagihan.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockPost = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: () => Promise.resolve({ data: {} }), post: (...a) => mockPost(...a), patch: () => Promise.resolve({ data: {} }),
    put: () => Promise.resolve({ data: {} }), delete: () => Promise.resolve({ data: {} }),
    defaults: { headers: { common: {} } },
  },
  API: "/api",
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
const mockAskReason = jest.fn();
jest.mock("../../../services/confirmService", () => ({
  __esModule: true,
  askReason: (...a) => mockAskReason(...a), askConfirm: jest.fn(async () => true), askText: jest.fn(),
  askChoice: jest.fn(), REASON_MIN_LENGTH: 5, default: {},
}));

/* eslint-disable import/first */
import VendorBillPayments, { batalBayarTeks, potonganUangMuka } from "../VendorBillPayments";
/* eslint-enable import/first */

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 8) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await flush();
}
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = []; document.body.innerHTML = "";
  mockPost.mockReset(); mockAskReason.mockReset();
});

const POT = { id: "pay_x_um", amount: 600000, method: "uang_muka:deduction", cash_txn_id: "", cash_txn_number: "",
  notes: "Dipotong uang muka KSC/UMP-00001", pemakaian_id: "ump_x" };
const TF = { id: "pay_tf", amount: 100000, method: "transfer", cash_txn_number: "KSC/CASH-8" };

test("pembantu: potongan uang muka dikenali dan dialognya menyebut uang muka kembali tersedia", () => {
  expect(potonganUangMuka(POT)).toBe(true);
  expect(potonganUangMuka(TF)).toBe(false);
  const t = batalBayarTeks(POT);
  expect(t.title).toMatch(/^Batalkan potongan uang muka/);
  expect(t.message).toMatch(/uang muka kembali tersedia/);
  expect(t.message).not.toMatch(/Kas .* dianulir/);
  expect(batalBayarTeks(TF).message).toMatch(/Kas KSC\/CASH-8 dianulir/);
});

test("rincian tagihan: baris potongan tampil 'Dipotong uang muka', Batalkan mengirim satu permintaan ber-kunci", async () => {
  mockAskReason.mockResolvedValue("salah potong uang muka");
  mockPost.mockResolvedValue({ data: { id: "vb1", payments: [{ ...POT, voided: true }] } });
  const onAction = jest.fn();
  await mount(<VendorBillPayments bill={{ id: "vb1", payments: [POT, TF] }} canVoid onAction={onAction} />);
  expect(q("vb-payment-pay_x_um").textContent).toMatch(/Dipotong uang muka KSC\/UMP-00001/);
  expect(q("vb-payment-pay_x_um").textContent).not.toMatch(/Dipotong uang muka · Dipotong uang muka/);   // tanpa frasa ganda
  expect(q("vb-payment-pay_x_um").textContent).not.toMatch(/uang_muka:deduction/);
  await act(async () => { q("vb-payment-void-pay_x_um").click(); });
  await flush();
  const dialog = mockAskReason.mock.calls[0][0];
  expect(dialog.title.replace(/\s/g, " ")).toBe("Batalkan potongan uang muka Rp 600.000?");
  expect(dialog.confirmLabel).toBe("Batalkan potongan");
  expect(mockPost).toHaveBeenCalledTimes(1);
  const [url, body, cfg] = mockPost.mock.calls[0];
  expect(url).toBe("/api/vendor-bills/vb1/payments/pay_x_um/void");
  expect(body).toEqual({ notes: "salah potong uang muka" });
  expect(cfg.headers["Idempotency-Key"]).toBeTruthy();
  expect(onAction).toHaveBeenCalledWith("payment_void", expect.anything());
});
