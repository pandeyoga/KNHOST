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
