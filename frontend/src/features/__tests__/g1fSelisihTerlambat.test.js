/**
 * G1-F (tinjauan P1) — kwitansi ditekan ulang di form yang SAMA sesudah jaringan putus tetap satu niat, juga bila hitungan
 * selisih bayar baru datang sesudah kiriman pertama. Kejadiannya di jaringan lambat: kiriman pertama tanpa keputusan
 * selisih → putus → hitungan selisih tiba → tekan lagi → dulu diminta memutus selisih, isinya berubah, kuncinya baru, dan
 * server mencatat kwitansi kedua.
 */
import { act } from "react";
import { createRoot } from "react-dom/client";
import ConfirmHost from "../../components/ConfirmHost";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import ReceivePaymentModal from "../finance/payments/ReceivePaymentModal";
import { invalidatePaymentMethods } from "../../config/paymentMethods";

const mockGet = jest.fn(); const mockPost = jest.fn(); const mockHitung = jest.fn();
jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api", setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } } }));
jest.mock("../../components/KNSelect", () => ({ __esModule: true, default: () => null, KNSelect: () => null }));
jest.mock("../../components/KNDatePicker", () => ({ __esModule: true, default: () => null, formatDateId: (v) => String(v || "") }));
jest.mock("../finance/payments/paymentApi", () => ({ assessVariance: (...a) => mockHitung(...a), directionMeta: () => ({ label: "Kurang bayar", bg: "", fg: "" }),
  varianceMeta: () => Promise.resolve({ reasons: [] }), varianceKindMeta: () => ({ label: "", bg: "", fg: "" }) }));
jest.mock("../finance/payments/PaymentVarianceDialog", () => ({ __esModule: true, default: () => <div data-testid="dialog-selisih" /> }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const tunggu = (ms = 0) => act(async () => { await new Promise((r) => { setTimeout(r, ms); }); });
const klik = async (el) => { await act(async () => { el.click(); }); await tunggu(); await tunggu(); };
const PESANAN = { order_id: "so1", number: "KSC/SO-1", outstanding: 1500000, receiving_account_id: "rek_a" };
const REK = { id: "rek_a", name: "BCA Penerimaan", bank_name: "BCA", account_number: "123", holder_name: "PT Kain", is_default: true };
const SELISIH = { needs_decision: true, direction: "under", variance: 100000 };
let akar; let selesai;
beforeEach(async () => {
  sessionStorage.clear(); mockPost.mockReset(); invalidatePaymentMethods();
  mockGet.mockImplementation((url) => Promise.resolve({ data: url.includes("/payment-methods") ? [{ code: "transfer", name: "Transfer bank", needs_account: "bank" }]
    : url.includes("/open-orders") ? [PESANAN] : url.includes("/receiving") ? [REK] : {} }));
  mockHitung.mockImplementation(() => new Promise((r) => { selesai = r; }));   // hitungan selisih menggantung sampai dilepas
  const host = document.createElement("div"); document.body.appendChild(host); akar = createRoot(host);
  await act(async () => akar.render(<EntityScopeProvider selectedEntity="ent_ksc" entities={[{ id: "ent_ksc", short_name: "KSC" }]} canSwitch>
    <ReceivePaymentModal customerId="c1" customerName="Toko Maju" preselectOrderId="so1" onClose={() => {}} onDone={() => {}} /><ConfirmHost /></EntityScopeProvider>));
  await tunggu(520);   // lewat jeda hitung selisih; jawabannya belum datang
});
afterEach(async () => { await act(async () => akar.unmount()); document.body.innerHTML = ""; });
const kirim = async (galat) => { mockPost.mockRejectedValueOnce(galat); await klik(q("ar-receipt-submit")); await klik(q("ar-receipt-confirm-confirm")); };
const isi = (n) => { const [url, body, cfg] = mockPost.mock.calls[n]; return { url, body, kunci: cfg.headers["Idempotency-Key"] }; };

test("putus, hitungan selisih baru tiba, tekan lagi: isi dan kunci sama, tidak diminta memutus selisih", async () => {
  await kirim(new Error("Network Error"));
  await act(async () => selesai(SELISIH)); await tunggu();
  expect(q("ar-receipt-variance-hint")).not.toBeNull();
  mockPost.mockResolvedValueOnce({ data: { id: "arc_1", number: "KSC/AR-1", amount: 1500000 } });
  await klik(q("ar-receipt-submit"));
  expect(q("dialog-selisih")).toBeNull();
  await klik(q("ar-receipt-confirm-confirm"));
  expect(mockPost).toHaveBeenCalledTimes(2); expect(isi(1)).toEqual(isi(0));
});

test("ditolak pasti oleh server: kiriman berikutnya tetap meminta keputusan selisih", async () => {
  await kirim(Object.assign(new Error("400"), { response: { status: 400, data: { detail: "Tanggal belum diisi." } } }));
  await act(async () => selesai(SELISIH)); await tunggu();
  await klik(q("ar-receipt-submit"));
  expect(q("dialog-selisih")).not.toBeNull(); expect(mockPost).toHaveBeenCalledTimes(1);
});
