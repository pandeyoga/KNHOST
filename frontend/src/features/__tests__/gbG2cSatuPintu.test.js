// G2-C putaran 3 — satu permintaan satu putusan: layar mengirim keadaan yang dilihat pemakai (server menolak bila sudah berubah), memuat
// ulang sesudah kalah, dan bayar sample yang ditolak menawarkan "Ajukan Lagi", bukan "Setujui" atau "Teruskan".
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import IntercoLoansPanel from "../finance/interco/IntercoLoansPanel";
import MakloonClaimPanel from "../purchasing/makloon/MakloonClaimPanel";
import SampleOrderDetailBody from "../samples/SampleOrderDetailBody";
import CustomerPriceHistoryModal from "../sales/customerPricelist/CustomerPriceHistoryModal";
import { keadaanBayar } from "../samples/samplePayment";
import { AppNavProvider } from "../../context/AppNavContext";

const mockGet = jest.fn(), mockPost = jest.fn(), mockDelete = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true, API: "/api",
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), delete: (...a) => mockDelete(...a), defaults: { headers: { common: {} } } },
}));
jest.mock("../../components/KNSelect", () => ({ __esModule: true, default: () => null, KNSelect: () => null }));
jest.mock("../../components/KNDatePicker", () => () => null);
jest.mock("../samples/CatalogueComponents", () => () => null);
jest.mock("../../config/roles", () => ({ __esModule: true, can: () => true, canCurrent: () => true }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const tunggu = async () => { for (let i = 0; i < 8; i += 1) await act(async () => {}); };
const klik = async (el) => { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); await tunggu(); };
let akar = [];
async function pasang(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); akar.push(root);
  await act(async () => { root.render(el); }); await tunggu();
}
afterEach(() => { akar.forEach((r) => act(() => r.unmount())); akar = []; document.body.innerHTML = ""; [mockGet, mockPost, mockDelete].forEach((m) => m.mockReset()); });
const kalah = (pesan) => Promise.reject({ response: { status: 409, data: { detail: pesan } } });

test("pinjaman antar-PT: angsuran mengirim sisa yang dilihat; kalah → daftar dimuat ulang dan sebabnya tampil", async () => {
  const L = { id: "icl_1", number: "ICL-1", role: "lender", status: "disbursed", principal: 1000000, outstanding: 1000000, lender_entity_name: "PT A",
    borrower_entity_name: "PT B", purpose: "uji", kind: "pinjaman" };
  let sisa = 1000000;
  mockGet.mockImplementation(() => Promise.resolve({ data: { items: [{ ...L, outstanding: sisa }], summary: {}, status_labels: {} } }));
  mockPost.mockImplementation(() => { sisa = 400000; return kalah("Sisa pinjaman sudah berubah menjadi Rp 400.000."); });
  await pasang(<AppNavProvider value={{ navigate() {}, open() {} }}><IntercoLoansPanel canWrite /></AppNavProvider>);
  await klik(q("loan-repay-icl_1"));
  await klik(q("loan-repay-confirm"));
  const [jalur, isi] = mockPost.mock.calls[0];
  expect(jalur).toBe("/api/interco/loans/icl_1/repay");
  expect(isi.sisa_dilihat).toBe(1000000);
  expect(q("loan-repay-error").textContent).toContain("sudah berubah menjadi");
  expect(document.body.textContent).toContain("400.000");
});

test("klaim makloon: yang diputus adalah klaim yang tampil; kalah → langkahnya dimuat ulang", async () => {
  const onDone = jest.fn(), onError = jest.fn();
  mockPost.mockImplementation(() => kalah("Klaim ini sudah berubah."));
  const step = { seq: 1, claim: { status: "pending_approval", action: "potong_bon", amount: 250000 }, variance: { variance_pct: 5 } };
  await pasang(<MakloonClaimPanel mkoId="mko_1" step={step} currentUser={{ permissions: {} }} onDone={onDone} onError={onError} />);
  await klik([...document.body.querySelectorAll("button")].find((b) => /Setujui/.test(b.textContent)));
  expect(mockPost.mock.calls[0][1].dilihat).toEqual({ status: "pending_approval", action: "potong_bon", amount: 250000 });
  expect(onError).toHaveBeenCalledWith("Klaim ini sudah berubah.");
  expect(onDone).toHaveBeenCalled();
});

test("harga pelanggan: menonaktifkan mengirim status yang dilihat; kalah → status terbaru dan sebabnya tampil", async () => {
  let status = "pending_approval";
  mockGet.mockImplementation(() => Promise.resolve({ data: [{ id: "cp_1", status, effective_status: status === "active" ? "current" : status, sell_price: 1000 }] }));
  mockDelete.mockImplementation(() => { status = "active"; return kalah("Harga ini baru saja disetujui dan sudah berlaku."); });
  await pasang(<CustomerPriceHistoryModal row={{ product_id: "p1", product_name: "Uji" }} customer={{ id: "c1", name: "Toko" }} entityId="ent_ksc" canManage onClose={() => {}} />);
  await klik([...document.body.querySelectorAll("button")].find((b) => b.textContent === "Nonaktifkan"));
  expect(mockDelete.mock.calls[0]).toEqual(["/api/customer-prices/cp_1", { params: { dilihat: "pending_approval" } }]);
  expect(document.body.textContent).toContain("baru saja disetujui");
  expect(document.body.textContent).toContain("Berlaku");
});

const E = (status, x = {}) => ({ id: "a", type: "pembayaran_sampel", status, ...x });
test("bayar sample: keadaannya dibaca dari permintaan terakhir", () => {
  const o = (p, x = {}) => ({ sample_billing: "paid", sample_payment_status: "awaiting_approval", pending_approvals: p, ...x });
  expect(keadaanBayar(o([E("pending")]))).toEqual({ ditolak: null, menunggu: true });
  expect(keadaanBayar(o([E("rejected")])).ditolak).toBeTruthy();
  expect(keadaanBayar(o([E("superseded"), E("pending")]))).toEqual({ ditolak: null, menunggu: true });
  expect(keadaanBayar(o([E("approved")]))).toEqual({ ditolak: null, menunggu: false });   // pesanan lama yang status bayarnya tertinggal
  expect(keadaanBayar(o([E("approved")], { sample_payment_status: "reapproval_required" })).menunggu).toBe(true);
  expect(keadaanBayar({ sample_billing: "free" })).toEqual({ ditolak: null, menunggu: false });
});

test("rincian sample: ditolak → Ajukan Lagi; disetujui di pintu lain → Teruskan", async () => {
  const dasar = { id: "so_1", number: "KSC/SOS-1", status: "waiting_approval", sample_billing: "paid", sample_payment_status: "awaiting_approval", grand_total: 1000, items: [] };
  const tombol = { onApprovePay: jest.fn(), onResubmitPay: jest.fn(), onForward: jest.fn(), onCancel: jest.fn() };
  await pasang(<SampleOrderDetailBody order={{ ...dasar, pending_approvals: [E("rejected", { decided_by: "Dewi", decision_notes: "uang belum masuk" })] }} perms={{}} {...tombol} />);
  expect(q("sample-detail-payment").textContent).toContain("ditolak oleh Dewi: uang belum masuk");
  expect(document.body.textContent).not.toMatch(/Setujui Pembayaran|Teruskan ke Gudang/);
  await klik(q("sample-detail-resubmit-payment"));
  expect(tombol.onResubmitPay).toHaveBeenCalled();
  akar.forEach((r) => act(() => r.unmount())); akar = []; document.body.innerHTML = "";
  await pasang(<SampleOrderDetailBody order={{ ...dasar, status: "approved", pending_approvals: [E("approved")] }} perms={{}} {...tombol} />);
  expect(document.body.textContent).toMatch(/Teruskan ke Gudang/);
  expect(q("sample-detail-resubmit-payment")).toBeNull();
});
