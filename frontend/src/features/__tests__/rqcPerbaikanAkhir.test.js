// RQC-FIX — layar untuk perbaikan review akhir retur QC dua tahap: I1 Tolak terkunci sesudah uang diproses (jalan keluar
// Batal / Pembalikan juga untuk penyelesaian sebagian), I2 tanpa "Buat SJ kirim balik" untuk retur qc2, T4 penerimaan stok
// gagal tampil di panel Nasib barang dan di layar pindai. (Galat berkode di form retur: `sales/__tests__/ajukanRetur.test.js`.)
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ReturnDetail from "../sales/ReturnDetail";
import ReturnRollSettlementsPanel from "../sales/ReturnRollSettlementsPanel";
import ReturnSettlementResume from "../sales/ReturnSettlementResume";
import Qc2FatePanel from "../sales/returns/Qc2FatePanel";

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
// Panel detail yang tidak relevan untuk uji tombol dikosongkan (pola rqcWebPutusan).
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
jest.mock("../sales/ReturnRollsPanel", () => () => null);
jest.mock("../../hooks/useBlobUrl", () => ({ ...jest.requireActual("../../hooks/useBlobUrl"), useBlobUrl: () => ({ src: "", status: "loading" }) }));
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
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = ""; mockGet.mockReset(); mockPost.mockReset();
});

const DET = (o) => ({ id: "sr1", number: "SRET-1", return_type: "retur", order_number: "SO-1", customer_name: "Toko Sari",
  created_at: "2026-12-10T03:00:00+00:00",
  items: [{ product_name: "Kain", unit: "yard", quantity_returned: 20, roll_ids: ["R1", "R2"], roll_nos: { R1: "RL-1", R2: "RL-2" } }], ...o });
const DONE = { settlements: [{ id: "rst1", seq: 1, status: "done", plan: { rolls: [] } }],
  roll_outcomes: { R1: { outcome: "store_credit", seq: 1 } } };
async function detail(ret, perms) {
  mockGet.mockImplementation((u) => Promise.resolve({ data: u.endsWith("/sales-returns/sr1") ? ret : [] }));
  const user = { id: "u1", permissions: { sales_return: perms } };
  await mount(<ReturnDetail ret={ret} token="t" currentUser={user} canApprove={perms.includes("approve")}
    onApprove={() => {}} onReject={() => {}} onSubmit={() => {}} onSettle={() => {}} onReverse={() => {}} onBack={() => {}}
    onAttachmentUploaded={() => {}} />);
}
const bersih = async () => act(async () => { document.body.innerHTML = ""; });

test("I1 — qc2 disetujui: Tolak tampil sebelum uang diproses, hilang sesudah satu roll diproses; Pembalikan untuk sebagian", async () => {
  await detail(DET({ flow: "qc2", status: "approved" }), ["view", "reject", "post"]);
  expect(q("reject-return-btn")).not.toBeNull();
  expect(q("reverse-return-btn")).toBeNull();
  await bersih();
  await detail(DET({ flow: "qc2", status: "approved", ...DONE }), ["view", "reject", "post"]);
  expect(q("reject-return-btn")).toBeNull();
  expect(q("reverse-return-btn")).not.toBeNull();                       // jalan keluar yang ditunjuk pesan 409
  await bersih();
  await detail(DET({ flow: "qc2", status: "approved", settlements: [{ id: "rst1", seq: 1, status: "posting" }] }),
    ["view", "reject", "post"]);
  expect(q("reject-return-btn")).toBeNull();                            // terhenti di tengah juga mengunci Tolak
  expect(q("reverse-return-btn")).toBeNull();                           // belum ada yang selesai untuk dibalik
});

test("I1 — retur lama inspected sebagian: Tolak hilang, Pembalikan dengan izin approve", async () => {
  await detail(DET({ status: "inspected", ...DONE }), ["view", "reject", "approve"]);
  expect(q("reject-return-btn")).toBeNull();
  expect(q("reverse-return-btn")).not.toBeNull();
  await bersih();
  await detail(DET({ status: "inspected" }), ["view", "reject", "approve"]);
  expect(q("reject-return-btn")).not.toBeNull();
});

test("I2 — panel penyelesaian per roll: retur qc2 tanpa Buat SJ kirim balik; retur lama tetap", async () => {
  const ev = [{ id: "rst1", seq: 1, status: "done", credit_note_number: "NK-1", at: "2026-12-10T03:00:00+00:00", by: "Fin",
    plan: { rolls: [{ roll_id: "R1", roll_no: "RL-1", outcome_label: "Diskon", qty_back: 10, unit: "yard", credit_amount: 100000 }] } }];
  const oc = { R1: { outcome: "discount", qty_back: 10, back_pending: true } };
  await mount(<ReturnRollSettlementsPanel ret={{ id: "sr1", flow: "qc2", settlements: ev, roll_outcomes: oc }} canShip />);
  expect(q("return-roll-settlements")).not.toBeNull();
  expect(q("roll-settlement-back")).toBeNull();
  expect(q("roll-settlement-back-btn")).toBeNull();
  await bersih();
  await mount(<ReturnRollSettlementsPanel ret={{ id: "sr2", settlements: ev, roll_outcomes: oc }} canShip />);
  expect(q("roll-settlement-back-btn")).not.toBeNull();
});

test("T4 — panel Nasib barang: penerimaan stok gagal menunjuk pindai terima ulang, tanpa tombol nasib/hilang", async () => {
  mockGet.mockResolvedValue({ data: { items: [{ roll_id: "R1", roll_no: "RL-1", blocked: "PENERIMAAN_STOK_GAGAL", fate_status: "",
    location: { stage: "received", warehouse_id: "w1", warehouse_name: "Gudang Jakarta" } }] } });
  await mount(<Qc2FatePanel ret={{ id: "sr1", flow: "qc2", status: "credit_settled" }}
    currentUser={{ permissions: { sales_return: ["view", "treat_cutloss", "post"] } }} />);
  expect(teks(q("qc2-fate-status-RL-1"))).toContain("pindai terima ulang roll ini di gudang yang sama");
  expect(q("qc2-fate-apply-RL-1")).toBeNull();
  expect(q("qc2-fate-lost-RL-1")).toBeNull();
});

test("G6-C — penyelesaian terhenti: Selesaikan & Pembalikan tidak ditawarkan, Lengkapi ada di layar utama (bukan di tab lain)", async () => {
  const ret = DET({ flow: "qc2", status: "approved", settlements: [...DONE.settlements,
    { id: "rst2", seq: 2, status: "posting", plan: { gross_amount: 555000, rolls: [{ roll_id: "R2", roll_no: "RL-2", outcome_label: "Saldo pelanggan" }], split: [] } }],
    roll_outcomes: DONE.roll_outcomes });
  await detail(ret, ["view", "post"]);
  expect(q("open-settle-btn")).toBeNull();                               // dulu tetap ditawarkan, lalu ditolak server
  expect(q("reverse-return-btn")).toBeNull();
  const lengkapi = q("roll-settlement-complete-2");
  expect(lengkapi).not.toBeNull();
  expect(lengkapi.closest("[hidden]")).toBeNull();                       // dulu di tab Kebijakan & keputusan yang tersembunyi
  expect(document.body.querySelectorAll('[data-testid^="roll-settlement-complete-"]')).toHaveLength(1);
  expect(teks(q("return-settlement-resume"))).toContain("RL-2 (Saldo pelanggan)");
  await bersih();
  await detail(ret, ["view"]);                                           // tanpa izin uang: tahu keadaannya, tanpa tombol
  expect(teks(q("return-settlement-resume"))).toContain("Minta Finance melengkapinya");
  expect(q("roll-settlement-complete-2")).toBeNull();
  await bersih();
  await detail(DET({ flow: "qc2", status: "approved", ...DONE }), ["view", "post"]);
  expect(q("return-settlement-resume")).toBeNull();
  expect(q("open-settle-btn")).not.toBeNull();
});

test("G6-C — Lengkapi: uang yang tidak lagi muat di tagihan → pilih rekening dulu, lalu dikirim lagi", async () => {
  mockGet.mockResolvedValue({ data: [
    { id: "rk1", name: "BCA Utama", entity_id: "ent_ksc", cash_type: "kas_besar", is_active: true },
    { id: "rk2", name: "Mandiri", entity_id: "ent_ksc", cash_type: "kas_besar", is_active: true }] });
  const pesan = "Sisa tagihan SO/1 sudah berubah, jadi Rp 1.776.000 dari retur ini dikembalikan tunai. Pilih rekening kas/bank.";
  mockPost.mockRejectedValueOnce({ response: { status: 409, data: { detail: {
    code: "PILIH_REKENING_REFUND", amount: 1776000, cash_type: "kas_besar", message: pesan } } } });
  mockPost.mockResolvedValueOnce({ data: {} });
  const selesai = jest.fn();
  const ev = [{ id: "st9", seq: 2, status: "posting", at: "2026-12-24T03:00:00+00:00", by: "Finance", plan: { rolls: [], split: [] } }];
  await mount(<ReturnSettlementResume ret={{ id: "sr9", entity_id: "ent_ksc", flow: "qc2", settlements: ev }} canComplete onChanged={selesai} />);
  expect(q("roll-settlement-refund-bank-account")).toBeNull();
  await act(async () => { q("roll-settlement-complete-2").click(); });
  await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
  expect(teks(q("roll-settlement-error"))).toContain("dikembalikan tunai");
  expect(q("roll-settlement-complete-2").disabled).toBe(true);                    // menunggu rekening dipilih
  expect(teks(q("roll-settlement-refund-bank-account"))).toContain("Rekening pengembalian dana");
  expect(selesai).not.toHaveBeenCalled();
  const pilih = q("roll-settlement-refund-bank-account-select");
  await act(async () => { pilih.value = "rk2"; pilih.dispatchEvent(new Event("change", { bubbles: true })); });
  await act(async () => { q("roll-settlement-complete-2").click(); });
  expect(mockPost).toHaveBeenLastCalledWith("/api/sales-returns/sr9/roll-settlement/st9/complete", { refund_account_id: "rk2" });
  expect(selesai).toHaveBeenCalled();
  expect(q("roll-settlement-refund-bank-account")).toBeNull();
  expect(q("roll-settlement-error")).toBeNull();
});
