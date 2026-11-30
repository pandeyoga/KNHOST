// G6-B (MK-2) — layar: cocokkan faktur jasa makloon berselisih (O9-2 b), putuskan selisih di atas toleransi (izin
// `vendor_bill.approve`), dan kiriman sebagian per kiriman (O9-4) di riwayat kiriman langkah.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import MkoInvoiceMatchModal from "../MkoInvoiceMatchModal";
import MkoSelisihFakturPutus from "../MkoSelisihFakturPutus";
import MakloonPartialReceipts from "../MakloonPartialReceipts";

const mockPost = jest.fn();
const mockGet = jest.fn();
jest.mock("../../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } },
  API: "/api", setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const norm = (s) => String(s || "").replace(/\s+/g, " ").trim();
async function flush(n = 6) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
function ketik(el, nilai) {
  const set = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
  set.call(el, nilai);
  el.dispatchEvent(new Event("input", { bubbles: true }));
}
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await flush();
}
beforeEach(() => {
  mockPost.mockImplementation(() => Promise.resolve({ data: { status: "posted" } }));
  mockGet.mockImplementation(() => Promise.resolve({ data: {} }));
});
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = [];
  document.body.innerHTML = "";
  mockPost.mockReset();
});

const BILL = { id: "vb_1", bill_number: "VBM-00001", step_seq: 2, net_amount: 2000000, supplier_name: "Pencelup Jaya" };

test("faktur sama dengan nilai diterima: tanpa isian alasan; kirim memuat bill_id & kunci idempoten", async () => {
  const done = jest.fn();
  await mount(<MkoInvoiceMatchModal mkoId="mko_1" bill={BILL} onClose={() => {}} onDone={done} />);
  expect(q("mko-invoice-selisih")).toBeNull();
  await act(async () => ketik(q("mko-invoice-no"), "INV-9"));
  await act(async () => q("mko-invoice-confirm").click());
  await flush();
  expect(mockPost).toHaveBeenCalledTimes(1);
  const [url, body, cfg] = mockPost.mock.calls[0];
  expect(url).toBe("/api/makloon-orders/mko_1/steps/2/service-invoice");
  expect(body).toMatchObject({ supplier_invoice_no: "INV-9", net_amount: 2000000, bill_id: "vb_1", alasan: "" });
  expect(cfg.headers["Idempotency-Key"]).toMatch(/^faktur-makloon-/);
  expect(done).toHaveBeenCalledWith({ status: "posted" });
});

test("faktur berselisih: kotak selisih + alasan ikut terkirim; jawaban menunggu persetujuan diteruskan", async () => {
  mockPost.mockImplementation(() => Promise.resolve({ data: { status: "menunggu_persetujuan", selisih: 100000 } }));
  const done = jest.fn();
  await mount(<MkoInvoiceMatchModal mkoId="mko_1" bill={BILL} onClose={() => {}} onDone={done} />);
  await act(async () => ketik(q("mko-invoice-no"), "INV-10"));
  await act(async () => ketik(q("mko-invoice-net"), "2100000"));
  expect(norm(q("mko-invoice-selisih").textContent)).toMatch(/Selisih \+Rp\s?100\.000/);
  await act(async () => ketik(q("mko-invoice-alasan"), "obat celup naik"));
  await act(async () => q("mko-invoice-confirm").click());
  await flush();
  expect(mockPost.mock.calls[0][1]).toMatchObject({ net_amount: 2100000, alasan: "obat celup naik" });
  expect(done).toHaveBeenCalledWith({ status: "menunggu_persetujuan", selisih: 100000 });
});

const MENUNGGU = { ...BILL, status: "awaiting_invoice", invoice_variance_request: {
  id: "ivr_1", status: "menunggu", supplier_invoice_no: "INV-10", net_amount: 2100000, ppn_amount: 0, amount: 100000, pct: 5,
  tolerance_pct: 0.5, alasan: "obat celup naik", requested_by: "Rina", requested_at: "2026-11-30T03:00:00Z" } };

test("putus selisih: tanpa izin hanya ringkasan; dengan izin setujui minta konfirmasi bernominal", async () => {
  await mount(<MkoSelisihFakturPutus mkoId="mko_1" bill={MENUNGGU} entityId="ent_ksc" canDecide={false} />);
  expect(norm(q("mko-selisih-vb_1").textContent)).toMatch(/Menunggu persetujuan selisih faktur.*\+Rp\s?100\.000/);
  expect(q("mko-selisih-setujui-vb_1")).toBeNull();
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = "";
  const done = jest.fn();
  await mount(<MkoSelisihFakturPutus mkoId="mko_1" bill={MENUNGGU} entityId="ent_ksc" canDecide onDone={done} />);
  await act(async () => q("mko-selisih-setujui-vb_1").click());
  expect(norm(q("mko-selisih-konfirmasi-vb_1").textContent)).toMatch(/Setujui selisih \+Rp\s?100\.000 untuk tagihan VBM-00001/);
  expect(mockPost).not.toHaveBeenCalled();
  await act(async () => q("mko-selisih-ya-vb_1").click());
  await flush();
  expect(mockPost.mock.calls[0][0]).toBe("/api/makloon-orders/mko_1/steps/2/service-invoice/approve");
  expect(mockPost.mock.calls[0][1]).toMatchObject({ bill_id: "vb_1", request_id: "ivr_1", nominal: 100000 });
  expect(done).toHaveBeenCalled();
});

test("tolak selisih: tombol mati sampai alasan ≥ 5 huruf", async () => {
  await mount(<MkoSelisihFakturPutus mkoId="mko_1" bill={MENUNGGU} entityId="ent_ksc" canDecide />);
  await act(async () => q("mko-selisih-tolak-vb_1").click());
  expect(q("mko-selisih-kirim-tolak-vb_1").disabled).toBe(true);
  await act(async () => ketik(q("mko-selisih-alasan-tolak-vb_1"), "tarif tidak disepakati"));
  expect(q("mko-selisih-kirim-tolak-vb_1").disabled).toBe(false);
  await act(async () => q("mko-selisih-kirim-tolak-vb_1").click());
  await flush();
  expect(mockPost.mock.calls[0][0]).toBe("/api/makloon-orders/mko_1/steps/2/service-invoice/reject");
  expect(mockPost.mock.calls[0][1]).toMatchObject({ catatan: "tarif tidak disepakati" });
});

test("kiriman per kiriman tampil sudah jadi stok tanpa tombol batal; kiriman ditahan tetap bisa dibatalkan", async () => {
  const step = { seq: 1, status: "issued", output_unit: "yard", partial_receipts: [
    { grn_id: "g1", grn_number: "GRN-1", out_qty: 2000, rolls: [{}], mode: "per_kiriman", posted: true, n: 1,
      value: 18000000, service_value: 2000000, by: "Budi", at: "2026-11-30T03:00:00Z" },
    { grn_id: "g2", grn_number: "GRN-2", out_qty: 500, rolls: [{}], posted: false, by: "Budi", at: "2026-11-30T04:00:00Z" }] };
  await mount(<MakloonPartialReceipts step={step} mkoId="mko_1" />);
  expect(norm(q("mko-step-partial-stok-1-k1").textContent)).toMatch(/Sudah jadi stok · kiriman ke-1 · nilai Rp\s?18\.000\.000/);
  expect(norm(q("mko-step-partials-stok-1").textContent)).toMatch(/1 sudah jadi stok · 2\.000 yard/);
  expect(q("mko-partial-cancel-btn-1-GRN-1")).toBeNull();
  expect(q("mko-partial-cancel-btn-1-GRN-2")).not.toBeNull();
});


test("tutup langkah: tombol hanya bila semua kiriman per kiriman & boleh menerima; kirim qty 0 tanpa roll", async () => {
  const done = jest.fn();
  const step = { seq: 1, status: "issued", output_unit: "yard", partial_receipts: [
    { grn_id: "g1", grn_number: "GRN-1", out_qty: 5000, rolls: [{}], mode: "per_kiriman", posted: true, n: 1, value: 1 }] };
  await mount(<MakloonPartialReceipts step={step} mkoId="mko_1" />);
  expect(q("mko-step-tutup-btn-1")).toBeNull();
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = "";
  await mount(<MakloonPartialReceipts step={step} mkoId="mko_1" canClose onChanged={done} />);
  await act(async () => q("mko-step-tutup-btn-1").click());
  expect(mockPost).not.toHaveBeenCalled();
  await act(async () => q("mko-step-tutup-ya-1").click());
  await flush();
  expect(mockPost.mock.calls[0][0]).toBe("/api/makloon-orders/mko_1/steps/1/tutup-kiriman");
  expect(mockPost.mock.calls[0][1]).toEqual({});
  expect(done).toHaveBeenCalled();
});

test("tutup langkah ditolak saga: pesan dari detail objek {code, message} tampil, bukan teks cadangan", async () => {
  mockPost.mockImplementation(() => Promise.reject({ response: { status: 409, data: { detail: {
    code: "SAGA_IN_PROGRESS", message: "Langkah 1 sedang diproses pengguna lain — muat ulang lalu coba lagi." } } } }));
  const step = { seq: 1, status: "issued", output_unit: "yard", partial_receipts: [
    { grn_id: "g1", grn_number: "GRN-1", out_qty: 5000, rolls: [{}], mode: "per_kiriman", posted: true, n: 1, value: 1 }] };
  await mount(<MakloonPartialReceipts step={step} mkoId="mko_1" canClose />);
  await act(async () => q("mko-step-tutup-btn-1").click());
  await act(async () => q("mko-step-tutup-ya-1").click());
  await flush();
  expect(norm(q("mko-step-tutup-error-1").textContent)).toBe(
    "Langkah 1 sedang diproses pengguna lain — muat ulang lalu coba lagi.");
});

test("papan tagihan supplier: baris selisih faktur makloon membuka Order Makloon (row.link); baris lain layar papan", async () => {
  const { boardRowLink } = require("../../../../config/waitingBoards");
  const WaitingQueueBoard = require("../../../../components/WaitingQueueBoard").default;
  const link = { view: "makloon-orders", nav_id: "purchase-orders", focus_type: "makloon_order", focus_id: "mko_1",
    number: "KSC/MKO-00001" };
  const board = { key: "vendor_bill", view: "vendor-bills", count: 2, shown: 2, hidden: 0, truncated: false, rows: [
    { id: "vb_1", number: "VBM-00001", title: "Pencelup Jaya", amount: 100000, days_waiting: 1, action: null, link },
    { id: "vb_2", number: "VB-00002", title: "Pemasok B", amount: 5000, days_waiting: 0, action: null }] };
  expect(boardRowLink(board, board.rows[0])).toEqual(link);
  expect(boardRowLink(board, board.rows[1])).toEqual({ view: "vendor-bills" });
  const opened = []; const navs = [];
  await mount(<WaitingQueueBoard board={board} testIdBase="vb" rowTestIdBase="vb-row" onNavigate={(v) => navs.push(v)}
    onOpenRow={(r) => opened.push(boardRowLink(board, r))} />);
  await act(async () => q("vb-row-vb_1").click());
  expect(opened).toEqual([link]);
  expect(navs).toEqual([]);
  await act(async () => q("vb-row-vb_2").click());
  expect(navs).toEqual(["vendor-bills"]);
  expect(opened).toHaveLength(1);
});

// ── G6-B R3 (b) — tautan baris selisih faktur ke Order Makloon di semua pintu yang menampilkan barisnya ──
jest.mock("../../../approvals/MyApprovalsPanel", () => () => null);
const LINK_R3 = { view: "makloon-orders", nav_id: "purchase-orders", focus_type: "makloon_order", focus_id: "mko_1",
  number: "KSC/MKO-00001" };
const PAPAN_VB = { key: "vendor_bill", view: "vendor-bills", count: 2, shown: 2, hidden: 0, truncated: false, rows: [
  { id: "vb_1", number: "VBM-00001", title: "Pencelup Jaya", amount: 100000, days_waiting: 1, action: null, link: LINK_R3 },
  { id: "vb_2", number: "VB-00002", title: "Pemasok B", amount: 5000, days_waiting: 0, action: null }] };
const TUA_VB = { key: "vendor_bill", id: "vb_1", number: "VBM-00001", title: "Pencelup Jaya",
  queue_label: "Tagihan supplier menunggu ACC", view: "vendor-bills", days_waiting: 2, link: LINK_R3 };

test("R3 (b) beranda pemilik/manajer (HomeWaitingBoards): baris selisih membuka Order Makloon, baris lain layar papan", async () => {
  const HomeWaitingBoards = require("../../../home/HomeWaitingBoards").default;
  const open = jest.fn(); const navs = [];
  await mount(<HomeWaitingBoards boards={[PAPAN_VB]} onOpenDocument={open} onNavigate={(v) => navs.push(v)}
    ids={(b) => ({ testIdBase: `h-${b.key}`, rowTestIdBase: `h-${b.key}-row` })} />);
  await act(async () => q("h-vendor_bill-row-vb_1").click());
  expect(open).toHaveBeenCalledWith(LINK_R3);
  await act(async () => q("h-vendor_bill-row-vb_2").click());
  expect(navs).toEqual(["vendor-bills"]);
  expect(open).toHaveBeenCalledTimes(1);
});

test("R3 (b) beranda HP (MobileSalesHome): baris selisih membuka Order Makloon lewat onOpenDocument", async () => {
  const MobileSalesHome = require("../../../sales/mobile/MobileSalesHome").default;
  mockGet.mockImplementation((url) => Promise.resolve({ data: String(url).endsWith("/home/sales")
    ? { waiting_boards: [{ key: "special_order", view: "special-orders", count: 0, rows: [] }, PAPAN_VB] } : {} }));
  const onOpenDocument = jest.fn(); const onOpenFull = jest.fn();
  await mount(<MobileSalesHome user={{ role: "manager" }} onOpenDocument={onOpenDocument} onOpenFull={onOpenFull} />);
  await flush();
  await act(async () => q("m-home-board-vendor_bill-row-vb_1").click());
  expect(onOpenDocument).toHaveBeenCalledWith(LINK_R3);
});

test("R3 (b) Pusat Persetujuan 'paling lama menunggu': baris bertautan membuka Order Makloon", async () => {
  const ApprovalInbox = require("../../../approvals/ApprovalInbox").default;
  const { AppNavProvider } = require("../../../../context/AppNavContext");
  mockGet.mockImplementation((url) => Promise.resolve({ data: String(url).endsWith("/approvals/backlog")
    ? { total: 1, items: [], all_items: [{ key: "vendor_bill", count: 1 }], oldest: [TUA_VB] } : [] }));
  const onOpenDocument = jest.fn(); const onNavigate = jest.fn();
  await mount(<AppNavProvider role="admin" onNavigateTo={() => {}} onOpenDocument={() => {}}>
    <ApprovalInbox currentUser={{ role: "admin", permissions: { approval: ["view"], vendor_bill: ["view", "approve"] } }}
      onNavigate={onNavigate} onOpenDocument={onOpenDocument} />
  </AppNavProvider>);
  await flush();
  await act(async () => q("approval-inbox-other-open-vb_1").click());
  expect(onOpenDocument).toHaveBeenCalledWith(LINK_R3);
  expect(onNavigate).not.toHaveBeenCalled();
});

test("R3 (b) Dasbor Manajer 'paling lama menunggu keputusan Anda': baris bertautan membuka Order Makloon", async () => {
  const ManagerHome = require("../../../home/ManagerHome").default;
  const { AppNavProvider } = require("../../../../context/AppNavContext");
  mockGet.mockImplementation((url) => Promise.resolve({ data: String(url).endsWith("/home/manager")
    ? { approvals: { total: 1, items: [], oldest: [TUA_VB] }, waiting_boards: [] } : {} }));
  const open = jest.fn(); const onNavigate = jest.fn();
  await mount(<AppNavProvider role="manager" onNavigateTo={() => {}} onOpenDocument={open}>
    <ManagerHome onNavigate={onNavigate} selectedEntity="all" />
  </AppNavProvider>);
  await flush();
  await act(async () => q("manager-home-oldest-vb_1").click());
  expect(open).toHaveBeenCalledWith(LINK_R3);
  expect(onNavigate).not.toHaveBeenCalledWith("vendor-bills");
});
