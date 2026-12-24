// RQC-T12 — layar web retur qc2: putusan (tanda hangtag/label + perkiraan), tahap barang, "Uang pelanggan selesai",
// penyelesaian Finance per roll (`sales_return.post`, baris ongkir), temuan QC di kartu pelanggan. Retur lama tidak berubah.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ApprovalDecisionModal from "../approvals/ApprovalDecisionModal";
import ReturnRollSettleModal from "../sales/ReturnRollSettleModal";
import { ReturnStatusPill } from "../sales/ReturnShared";
import { Qc2GoodsStagePill } from "../sales/returns/Qc2GoodsStage";
import { goodsStageText, isQc2 } from "../sales/returns/qc2Labels";
import CustomerReturnFindings from "../crm/CustomerReturnFindings";
import ReturnDetail from "../sales/ReturnDetail";
import { rollLocationText } from "../sales/returns/qc2Labels";
import { PERLU_TINDAKAN } from "../finance/FinanceDesk";
import { rowLink } from "../sales_admin/workDeskApi";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: () => Promise.resolve({ data: {} }),
    defaults: { headers: { common: {} } } },
  API: "/api", setActiveEntity: () => {}, setAuthToken: () => {},
}));
jest.mock("../../components/KNSelect", () => (props) => (
  <select data-testid={props["data-testid"]} value={props.value} onChange={(e) => props.onValueChange(e.target.value)}>
    {(props.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>
));

// Panel detail yang tidak relevan untuk uji tombol izin dikosongkan (pola fe07ReturnErrors).
jest.mock("../sales/ReturnStepper", () => () => null);
jest.mock("../sales/ReturnSpkPanel", () => () => null);
jest.mock("../sales/ReturnQuarantinePanel", () => () => null);
jest.mock("../sales/ReturnChainPanel", () => () => null);
jest.mock("../sales/ReturnGradeLossPanel", () => () => null);
jest.mock("../sales/ReturnDispositionPanel", () => () => null);
jest.mock("../sales/ReturnJourneyPanel", () => () => null);
jest.mock("../sales/ReturnTimelinePanel", () => () => null);
jest.mock("../sales/ReturnEligibilityPanel", () => () => null);
jest.mock("../sales/ReturnExceptionsPanel", () => () => null);
jest.mock("../sales/ReturnCompensationPanel", () => () => null);
jest.mock("../sales/ReturnReplacementPanel", () => () => null);
jest.mock("../sales/ReturnLogisticsPanel", () => () => null);
jest.mock("../sales/ReturnShipmentPanel", () => () => null);
jest.mock("../sales/ReturnRollSettlementsPanel", () => () => null);
jest.mock("../sales/ReturnRollsPanel", () => () => null);
jest.mock("../../hooks/useBlobUrl", () => ({ ...jest.requireActual("../../hooks/useBlobUrl"), useBlobUrl: () => ({ src: "", status: "loading" }) }));   // tanpa XHR sungguhan
jest.mock("../../components/ReturnTimeline", () => () => null);
jest.mock("../documents/DocumentActionsBar", () => () => null);
jest.mock("../../components/AskKnButton", () => ({ AskKnButton: () => null }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = (el) => (el ? el.textContent.replace(/\s+/g, " ").trim() : "");
let roots = [];
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(el); });
  for (let i = 0; i < 4; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
  return host;
}
const isi = async (el, v) => act(async () => {
  const proto = el.tagName === "TEXTAREA" ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, "value").set.call(el, v);
  el.dispatchEvent(new Event("input", { bubbles: true }));
});
const klik = async (el) => act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = ""; mockGet.mockReset(); mockPost.mockReset();
});

const ITEM = { kind: "sales_return", id: "sr1", title: "SRET-1", subtitle: "Toko Sari" };
const MGR = { permissions: { sales_return: ["view", "approve"] } };
const QC2 = {
  id: "sr1", number: "SRET-1", flow: "qc2", status: "pending_approval", customer_name: "Toko Sari", order_number: "SO-1",
  items: [{ product_name: "Kain Uji", unit: "yard", quantity_returned: 60, roll_ids: ["R1", "R2"],
    roll_nos: { R1: "RL-1", R2: "RL-2" }, roll_qtys: { R1: 10, R2: 50 },
    roll_details: { R1: { hangtag_missing: true, label_missing: false, shipped_qty: 100 },
      R2: { cut_by_customer: true, est_length: 50, shipped_qty: 60 } } }],
};
const LAMA = { id: "sr2", number: "SRET-2", status: "pending_approval", customer_name: "Toko Sari", order_number: "SO-2",
  items: [{ product_name: "Kain Uji", unit: "yard", quantity_returned: 10, condition: "ok" }] };

test("putusan qc2 bertanda: Setujui mati sampai centang + catatan >= 5 huruf; payload memuat ack & perkiraan; lebih dari SJ -> pesan batas", async () => {
  mockGet.mockResolvedValue({ data: QC2 });
  mockPost.mockResolvedValue({ data: {} });
  const onDecided = jest.fn();
  await mount(<ApprovalDecisionModal item={ITEM} currentUser={MGR} onClose={() => {}} onDecided={onDecided} />);
  expect(q("qc2-approval-fields")).not.toBeNull();
  expect(teks(q("qc2-flag-RL-1"))).toContain("Hangtag hilang");
  expect(q("decision-modal-approve").disabled).toBe(true);
  await klik(q("qc2-ack-flags"));
  expect(q("decision-modal-approve").disabled).toBe(true);             // catatan belum cukup
  await isi(q("qc2-ack-note"), " abc ");                               // 3 huruf sesudah dipangkas
  expect(q("decision-modal-approve").disabled).toBe(true);
  await isi(q("qc2-ack-note"), "Hangtag lepas, kain benar");
  expect(q("decision-modal-approve").disabled).toBe(false);
  // perkiraan melebihi panjang Surat Jalan (60) -> pesan batas + tombol mati
  await isi(q("qc2-est-R2"), "75");
  expect(teks(q("qc2-est-error-R2"))).toBe("Perkiraan panjang RL-2 harus lebih dari 0 dan tidak lebih dari 60 yard (panjang di Surat Jalan).");
  expect(q("decision-modal-approve").disabled).toBe(true);
  await isi(q("qc2-est-R2"), "45");
  expect(q("qc2-est-error-R2")).toBeNull();
  expect(q("decision-modal-approve").disabled).toBe(false);
  await klik(q("decision-modal-approve"));
  expect(mockPost).toHaveBeenCalledWith("/api/sales-returns/sr1/approve", {
    notes: "", ack_flags: true, ack_note: "Hangtag lepas, kain benar", roll_qty_overrides: { R2: 45 } });
  expect(onDecided).toHaveBeenCalled();
});

test("retur lama di dialog yang sama: tanpa isian qc2 dan payload lama", async () => {
  mockGet.mockResolvedValue({ data: LAMA });
  mockPost.mockResolvedValue({ data: {} });
  await mount(<ApprovalDecisionModal item={{ ...ITEM, id: "sr2" }} currentUser={MGR} onClose={() => {}} onDecided={() => {}} />);
  expect(q("qc2-approval-fields")).toBeNull();
  expect(q("decision-modal-approve").disabled).toBe(false);
  await klik(q("decision-modal-approve"));
  expect(mockPost).toHaveBeenCalledWith("/api/sales-returns/sr2/approve", { notes: "" });
});

test("tahap barang & label status qc2", async () => {
  const ret = { flow: "qc2", goods_stage: "with_holder", status: "approved",
    roll_locations: { R1: { stage: "with_holder", holder: { type: "sales", name: "Rina" } } } };
  expect(goodsStageText(ret)).toBe("Dibawa Rina");
  expect(goodsStageText({ flow: "qc2", goods_stage: "at_warehouse", roll_locations: { R1: { stage: "received", warehouse_id: "w1", warehouse_name: "Gudang Jakarta" } } }))
    .toBe("Di gudang Gudang Jakarta");
  expect(goodsStageText({ flow: "qc2", goods_stage: "at_qc" })).toBe("Tiba di Rancamalang — menunggu QC");
  expect(goodsStageText({ flow: "qc2", goods_stage: "qc_done" })).toBe("Sudah QC — menunggu nasib barang");
  expect(goodsStageText({ flow: "qc2", goods_stage: "not_returning" })).toBe("Barang tidak kembali (diskon)");
  expect(goodsStageText({ goods_stage: "at_qc" })).toBe("");           // retur lama: tidak ada tahap barang
  expect(isQc2({ flow: "qc2" })).toBe(true);
  expect(isQc2({})).toBe(false);
  await mount(<><Qc2GoodsStagePill ret={ret} /><ReturnStatusPill status="credit_settled" flow="qc2" /></>);
  expect(teks(q("return-goods-stage-pill"))).toBe("Dibawa Rina");
  expect(teks(q("return-status-pill-credit_settled"))).toBe("Uang pelanggan selesai");
  expect(q("return-settle-kind-credit_settled")).toBeNull();
  await mount(<ReturnStatusPill status="refund_settled" />);           // retur lama tetap "Selesai"
  expect(teks(q("return-status-pill-refund_settled"))).toBe("Selesai");
});

const STATE = { mode: true, status: "approved", settlements: [], rows: [
  { roll_id: "R1", roll_no: "RL-1", product_name: "Kain Uji", unit: "yard", actual_qty: 100, settled: {},
    options: [{ value: "refund", label: "Pengembalian Dana", ok: true, why: "" }] }] };
const PREVIEW = { rolls: [{ roll_id: "R1", qty_stock: 100, qty_cut: 0, qty_back: 0, credit_amount: 5000000 }], lines: [],
  net_amount: 5000000, ppn_amount: 550000, gross_amount: 5550000, post_stock: true, blocked: "", journal: [],
  split: [{ kind: "ongkir", label: "Dipotong ongkir retur (ditanggung pelanggan)", amount: 200000 },
    { kind: "refund", label: "Dikembalikan tunai", amount: 5350000 }],
  basis: "Harga transaksi neto efektif SO asal × panjang Surat Jalan / perkiraan disetujui (pemeriksaan dua tahap)",
  source_bill_checked: true, order_number: "SO-1" };
function rutePenyelesaian() {
  mockGet.mockImplementation((u) => Promise.resolve({ data: u.endsWith("/roll-settlement") ? STATE : [] }));
  mockPost.mockImplementation((u) => Promise.resolve({ data: u.endsWith("/preview") ? PREVIEW : {} }));
}

test("penyelesaian per roll qc2: tanpa sales_return.post tombol simpan tersembunyi; dengan izin tampil + baris ongkir", async () => {
  rutePenyelesaian();
  const ret = { id: "sr1", number: "SRET-1", flow: "qc2", status: "approved" };
  await mount(<ReturnRollSettleModal ret={ret} currentUser={{ permissions: { sales_return: ["view", "approve"] } }} open onClose={() => {}} />);
  expect(q("roll-settle-table")).not.toBeNull();
  expect(q("roll-settle-confirm")).toBeNull();
  expect(q("roll-settle-readonly")).not.toBeNull();
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = "";

  rutePenyelesaian();
  await mount(<ReturnRollSettleModal ret={ret} currentUser={{ permissions: { sales_return: ["view", "post"] } }} open onClose={() => {}} />);
  expect(q("roll-settle-confirm")).not.toBeNull();
  const sel = q("roll-settle-outcome-RL-1");
  await act(async () => { sel.value = "refund"; sel.dispatchEvent(new Event("change", { bubbles: true })); });
  await act(async () => { await new Promise((r) => setTimeout(r, 400)); });
  expect(teks(q("settle-preview-split"))).toContain("Dipotong ongkir retur (ditanggung pelanggan)");
  expect(teks(q("settle-preview-split"))).toMatch(/Rp\s?200\.000/);
  expect(teks(q("settle-preview"))).toContain("panjang Surat Jalan / perkiraan disetujui");
});

test("penyelesaian retur lama tetap tanpa pemeriksaan izin post", async () => {
  rutePenyelesaian();
  await mount(<ReturnRollSettleModal ret={{ id: "sr9", number: "SRET-9" }} currentUser={{ permissions: {} }} open onClose={() => {}} />);
  expect(q("roll-settle-confirm")).not.toBeNull();
  expect(q("roll-settle-readonly")).toBeNull();
});

test("CustomerReturnFindings menampilkan temuan; kosong -> tidak tampil", async () => {
  mockGet.mockResolvedValue({ data: { items: [{ id: "f1", return_number: "SRET-7", roll_no: "RL-9", note: "Kain dipotong sendiri",
    at: "2026-12-10T03:00:00+00:00", customer_id: "c1" }] } });
  await mount(<CustomerReturnFindings customerId="c1" />);
  expect(mockGet).toHaveBeenCalledWith("/api/sales-returns-findings", { params: { customer_id: "c1" } });
  const baris = q("customer-return-finding-f1");
  expect(teks(baris)).toContain("SRET-7");
  expect(teks(baris)).toContain("RL-9");
  expect(teks(baris)).toContain("Kain dipotong sendiri");
  expect(teks(baris)).toContain("10 Des 2026");
  document.body.innerHTML = "";
  mockGet.mockResolvedValue({ data: { items: [] } });
  await mount(<CustomerReturnFindings customerId="c2" />);
  expect(q("customer-return-findings")).toBeNull();
});

test("dialog persetujuan menampilkan foto per roll (yang belum dihapus) di samping tanda", async () => {
  mockGet.mockResolvedValue({ data: { ...QC2, attachments: [
    { id: "a1", roll_id: "R1", filename: "hangtag.jpg", content_type: "image/jpeg" },
    { id: "a2", roll_id: "R1", filename: "dihapus.jpg", content_type: "image/jpeg", is_deleted: true },
    { id: "a3", roll_id: "R2", filename: "potong.jpg", content_type: "image/jpeg" }] } });
  await mount(<ApprovalDecisionModal item={ITEM} currentUser={MGR} onClose={() => {}} onDecided={() => {}} />);
  expect(q("qc2-photos-RL-1").contains(q("qc2-photo-a1"))).toBe(true);
  expect(q("qc2-photo-a1").getAttribute("data-url")).toBe("/api/sales-returns/sr1/attachments/a1/download");
  expect(q("qc2-photo-a2")).toBeNull();
  expect(q("qc2-photos-RL-2").contains(q("qc2-photo-a3"))).toBe(true);
});

test("G6-C: foto untuk seluruh retur, permintaan toko, dan cara barang kembali terlihat di dialog persetujuan", async () => {
  mockGet.mockResolvedValue({ data: { ...QC2, complaint_label: "Warna beda", customer_wish: "ganti_barang", customer_wish_label: "Ganti barang",
    return_plan: { cara: "dijemput", cara_label: "Dijemput", date: "2026-12-25", address: { label: "Toko", address: "Jl. Braga 1", city: "Bandung" } },
    attachments: [{ id: "a9", roll_id: "", filename: "semua.jpg", content_type: "image/jpeg" }] } });
  await mount(<ApprovalDecisionModal item={ITEM} currentUser={MGR} onClose={() => {}} onDecided={() => {}} />);
  expect(q("qc2-photos-umum").contains(q("qc2-photo-a9"))).toBe(true);
  expect(teks(q("retur-info-alasan"))).toContain("Warna beda");
  expect(teks(q("retur-info-minta"))).toContain("Ganti barang");
  expect(teks(q("retur-info-kembali"))).toContain("Dijemput, 25 Des 2026");
  expect(teks(q("retur-info-kembali"))).toContain("Jl. Braga 1");
});

test("teks lokasi per roll mengikuti makna server; 'Di gudang' tidak memuat gudang QC", () => {
  const ret = { flow: "qc2", roll_outcomes: { R9: { outcome: "discount" } } };
  expect(rollLocationText(undefined, [], ret, "R9")).toBe("Barang tidak kembali (diskon)");
  expect(rollLocationText(undefined, [], ret, "R1")).toBe("Masih di pelanggan");
  expect(rollLocationText({ stage: "lost" })).toBe("Hilang di perjalanan");
  expect(rollLocationText({ stage: "returned_to_customer" })).toBe("Dikembalikan ke pelanggan");
  expect(rollLocationText({ stage: "received", is_qc_area: true, warehouse_name: "Rancamalang" })).toBe("Di Rancamalang");
  expect(rollLocationText({ stage: "received", warehouse_name: "Gudang Jakarta" })).toBe("Di gudang Gudang Jakarta");
  expect(goodsStageText({ flow: "qc2", goods_stage: "at_warehouse", roll_locations: {
    R1: { stage: "received", is_qc_area: true, warehouse_name: "Rancamalang" },
    R2: { stage: "arrived", warehouse_name: "Gudang Jakarta" } } })).toBe("Di gudang Gudang Jakarta");
});

test("antrean Finance qc2: label server tanpa istilah internal; baris klaim menyaring ke nomor retur asal", () => {
  const g = Object.fromEntries(PERLU_TINDAKAN.map((x) => [x.key, x]));
  expect(g.retur_qc2_uang.label).toBe("Retur disetujui — proses uang pelanggan");
  expect(g.retur_ongkir.label).toBe("Ongkir retur perlu ditagih");
  expect(g.retur_klaim.label).toBe("Draf klaim pemasok menunggu diperiksa");
  for (const k of ["retur_qc2_uang", "retur_ongkir", "retur_klaim"]) {
    expect(g[k].label.toLowerCase()).not.toContain("qc2");
    expect(g[k].hint.toLowerCase()).not.toContain("cutloss");
  }
  const link = rowLink({ ref_type: "return_supplier_claim", ref_id: "k1", number: "KLM-1", return_id: "sr1", return_number: "SRET-1" },
    "retur_klaim_periksa", "finance");
  expect(link).toMatchObject({ view: "returns", focus_type: "sales_return", focus_id: "sr1", number: "SRET-1" });
});

// ── tombol izin di detail retur (CARRY Task 4/5) ─────────────────────────────────────────────────────────────────
const DET = (o) => ({ id: "sr1", number: "SRET-1", return_type: "retur", order_number: "SO-1", customer_name: "Toko Sari",
  created_at: "2026-12-10T03:00:00+00:00", items: [{ product_name: "Kain", unit: "yard", quantity_returned: 10, roll_ids: ["R1"], roll_nos: { R1: "RL-1" } }], ...o });
async function detail(ret, perms) {
  mockGet.mockImplementation((u) => Promise.resolve({ data: u.endsWith("/sales-returns/sr1") ? ret : [] }));
  const user = { id: "u1", permissions: { sales_return: perms } };
  await mount(<ReturnDetail ret={ret} token="t" currentUser={user} canApprove={perms.includes("approve")}
    onApprove={() => {}} onReject={() => {}} onSubmit={() => {}} onSettle={() => {}} onReverse={() => {}} onBack={() => {}}
    onAttachmentUploaded={() => {}} />);
}
test("detail retur qc2: tombol Selesaikan (approved) & Pembalikan (settled) hanya dengan sales_return.post", async () => {
  await detail(DET({ flow: "qc2", status: "approved" }), ["view", "approve"]);
  expect(q("open-settle-btn")).toBeNull();
  await act(async () => { document.body.innerHTML = ""; });
  await detail(DET({ flow: "qc2", status: "approved" }), ["view", "post"]);
  expect(q("open-settle-btn")).not.toBeNull();
  expect(q("return-goods-stage-pill")).toBeNull();                       // belum ada goods_stage di data uji
  await act(async () => { document.body.innerHTML = ""; });
  await detail(DET({ flow: "qc2", status: "credit_settled" }), ["view", "approve"]);
  expect(q("reverse-return-btn")).toBeNull();
  expect(teks(q("return-status-pill-credit_settled"))).toBe("Uang pelanggan selesai");
  await act(async () => { document.body.innerHTML = ""; });
  await detail(DET({ flow: "qc2", status: "credit_settled" }), ["view", "post"]);
  expect(q("reverse-return-btn")).not.toBeNull();
});
test("detail retur lama: izin approve tetap (Selesaikan di inspected, Pembalikan di settled), post saja tidak cukup", async () => {
  await detail(DET({ status: "inspected" }), ["view", "approve"]);
  expect(q("open-settle-btn")).not.toBeNull();
  await act(async () => { document.body.innerHTML = ""; });
  await detail(DET({ status: "inspected" }), ["view", "post"]);
  expect(q("open-settle-btn")).toBeNull();
  await act(async () => { document.body.innerHTML = ""; });
  await detail(DET({ status: "credit_settled" }), ["view", "approve"]);
  expect(q("reverse-return-btn")).not.toBeNull();
  expect(teks(q("return-status-pill-credit_settled"))).toBe("Selesai");
});
