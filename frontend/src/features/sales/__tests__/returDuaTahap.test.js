// G6-C putaran 2 — rincian retur alur dua tahap dibaca dari keadaan barangnya (bukan status uang), tombol yang pasti ditolak
// server tidak tampil, retur lewat batas disetujui satu langkah, dan sales melihat "Barang belum kembali".
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ApprovalDecisionModal from "../../approvals/ApprovalDecisionModal";
import ReturnDetail from "../ReturnDetail";
import ReturnReplacementPanel from "../ReturnReplacementPanel";
import { ReturnStatusPill } from "../ReturnShared";
import ReturnStepper, { langkahQc2 } from "../ReturnStepper";
import InfoPengajuan from "../retur/InfoPengajuan";
import { labelUangSelesai, tandaHangtag } from "../returns/qc2Labels";
import KartuReturBelumKembali from "../mobile/returns/KartuReturBelumKembali";
import { fmtWhen } from "../../sales_admin/workDeskApi";
import MobileReturnQc2Bar from "../mobile/returns/MobileReturnQc2Bar";

const mockGet = jest.fn(); const mockPost = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true, API: "/api", setAuthToken: () => {}, setActiveEntity: () => {},
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), put: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } } },
}));
jest.mock("../../../components/KNSelect", () => (p) => <select data-testid={p["data-testid"]} />);
jest.mock("../../../components/AskKnButton", () => ({ AskKnButton: () => null }));
jest.mock("../../documents/DocumentActionsBar", () => () => null);
jest.mock("../ReturnChainPanel", () => () => null);
jest.mock("../ReturnCompensationPanel", () => () => null);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = (id) => (q(id)?.textContent || "").replace(/\s+/g, " ").trim();
let roots = []; let jawab = {};
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(el); }); for (let i = 0; i < 8; i += 1) await act(async () => {});
}
const bersih = async () => { await act(async () => roots.forEach((r) => r.unmount())); roots = []; document.body.innerHTML = ""; };
const klik = async (id) => { await act(async () => { q(id).click(); }); for (let i = 0; i < 6; i += 1) await act(async () => {}); };
const tulis = async (id, v) => act(async () => {
  Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set.call(q(id), v); q(id).dispatchEvent(new Event("input", { bubbles: true }));
});
beforeEach(() => { jawab = {}; mockGet.mockReset().mockImplementation(async (u) => ({ data: jawab[u] ?? (u.endsWith("/logistics") ? { types: {}, logistics_costs: {} } : {}) })); mockPost.mockReset().mockResolvedValue({ data: {} }); });
afterEach(bersih);

const RET = {
  id: "sr1", number: "SRET-1", flow: "qc2", status: "refund_settled", outcome: "refund", return_type: "penggantian", customer_name: "Toko Ani", order_number: "SO-1",
  entity_id: "ent_ksc", created_at: "2026-12-20T03:00:00Z", goods_stage: "at_customer", goods_counts: { at_customer: 2 }, goods_open: true,
  customer_wish: "ganti_barang", customer_wish_label: "Ganti barang", return_plan: { cara: "dijemput", cara_label: "Dijemput", date: "2026-12-26", address: { address: "Jl. Braga 1" } },
  items: [{ product_id: "p1", product_name: "Kain", unit: "yard", quantity_returned: 90, roll_ids: ["r1", "r2"], roll_nos: { r1: "R-1", r2: "R-2" }, roll_qtys: { r1: 50, r2: 40 }, roll_details: {} }],
  roll_outcomes: { r1: { outcome: "refund" }, r2: { outcome: "refund" } },
};
const langkah = (ret) => Object.fromEntries(langkahQc2(ret).map((x) => [x.key, x.done ? "selesai" : x.now ? "kini" : ""]));

test("langkah dua tahap mengikuti barangnya: uang selesai tidak ikut mencentang barang dan QC", () => {
  expect(langkah({ ...RET, status: "pending_approval" })).toEqual({ draft: "selesai", approval: "kini", settlement: "", return: "", inspection: "", fate: "" });
  expect(langkah({ ...RET, status: "approved" })).toEqual({ draft: "selesai", approval: "selesai", settlement: "kini", return: "kini", inspection: "", fate: "" });
  expect(langkah(RET)).toEqual({ draft: "selesai", approval: "selesai", settlement: "selesai", return: "kini", inspection: "", fate: "" });
  expect(langkah({ ...RET, status: "approved", goods_stage: "at_qc" })).toMatchObject({ settlement: "kini", return: "selesai", inspection: "kini" });
  expect(langkah({ ...RET, goods_stage: "qc_done" })).toMatchObject({ inspection: "selesai", fate: "kini" });
  expect(langkah({ ...RET, goods_stage: "done" })).toMatchObject({ inspection: "selesai", fate: "selesai" });
  expect(langkah({ ...RET, goods_stage: "not_returning" })).toMatchObject({ return: "selesai", inspection: "selesai", fate: "selesai" });
});

test("petunjuk langkah berikutnya memakai cara kembali dari form, tidak menyuruh mencatatnya lagi", async () => {
  await mount(<ReturnStepper ret={RET} />);
  expect(teks("return-stepper-hint")).toMatch(/Barang masih di pelanggan, rencananya dijemput .*2026\. Pindai Terima saat tiba di gudang\./);
  expect(teks("return-stepper-hint")).not.toMatch(/catat|Finance/i);
  await bersih();
  await mount(<ReturnStepper ret={{ ...RET, status: "approved", goods_stage: "at_qc", goods_counts: { at_qc: 1, qc_done: 1 }, inspection_number: "INS-7" }} />);
  expect(teks("return-stepper-hint")).toMatch(/Uang pelanggan menunggu diproses Finance\. QC memeriksa tiap roll di SPK INS-7 \(1 dari 2 sudah\)\./);
  await bersih();
  await mount(<ReturnStepper ret={{ ...RET, flow: undefined, status: "approved", roll_locations: {} }} />);   // retur lama: langkah dan kalimat lamanya
  expect(q("return-step-fate")).toBeNull(); expect(q("return-step-settlement")).not.toBeNull();
});

const ADMIN = { id: "u1", name: "Admin", permissions: { "*": ["*"], sales_return: ["*"], inspection: ["*"], qc: ["*"], wms: ["*"], inventory: ["*"], order: ["*"] } };
const rincian = async (ret) => {
  jawab["/api/sales-returns/sr1"] = ret;
  jawab["/api/sales-returns/sr1/timeline"] = { rolls: [{ roll_id: "r1", roll_no: "R-1" }], summary: { per_unit: [], value_basis: "" }, lanes: {}, events: [] };
  await mount(<ReturnDetail ret={ret} token="t" currentUser={ADMIN} canApprove onApprove={() => {}} onReject={() => {}} onSubmit={() => {}} onSettle={() => {}} onReverse={() => {}} onBack={() => {}} onAttachmentUploaded={() => {}} />);
};

test("rincian dua tahap: cara kembali ditampilkan sekali, tombol jalur lama tidak ada, pindai tetap ada selama barang berjalan", async () => {
  await rincian(RET);
  expect(teks("retur-info-kembali")).toContain("Dijemput");
  expect(q("return-shipment-panel")).toBeNull();
  expect(q("return-replacement-lane")).toBeNull();
  expect(q("journey-scan-form")).not.toBeNull();
  expect(teks("return-outcome-chip")).toContain("Uang pelanggan selesai");
  expect(teks("return-status-pill-refund_settled")).toBe("Barang belum kembali");
  await bersih();
  await rincian({ ...RET, goods_stage: "done", goods_open: false });
  expect(q("journey-scan-form")).toBeNull();
  expect(teks("return-status-pill-refund_settled")).toBe("Uang pelanggan selesai");
  await bersih();
  await rincian({ ...RET, status: "rejected" });                    // ditolak: tidak ada pindai masuk
  expect(q("journey-scan-form")).toBeNull();
  await bersih();
  await rincian({ ...RET, flow: undefined, status: "approved", roll_outcomes: undefined });   // retur lama tetap punya panelnya
  expect(q("return-shipment-panel")).not.toBeNull(); expect(q("return-replacement-lane")).not.toBeNull();
});

test("pesanan pengganti ditawarkan menurut putusan per roll, bukan permintaan toko", async () => {
  jawab["/api/sales-returns/sr1/replacement"] = { obligation: [], summary: {} };
  await mount(<ReturnReplacementPanel ret={RET} />);
  expect(q("return-replacement-panel")).toBeNull();
  await mount(<ReturnReplacementPanel ret={{ ...RET, return_type: "retur", exchange_pending: true }} />);
  expect(q("return-replacement-panel")).not.toBeNull();
  await bersih();
  await mount(<ReturnReplacementPanel ret={{ ...RET, flow: undefined, roll_outcomes: undefined, status: "credit_settled" }} />);
  expect(q("return-replacement-panel")).not.toBeNull();             // alur lama: jenis dokumennya yang menentukan
});

test("lencana status: uang selesai tetapi barang belum tiba", async () => {
  for (const [tahap, hasil] of [["at_customer", "Barang belum kembali"], ["with_holder", "Barang belum kembali"], ["at_warehouse", "Uang pelanggan selesai"]]) {
    await mount(<ReturnStatusPill status="credit_settled" flow="qc2" goodsStage={tahap} />);
    expect(teks("return-status-pill-credit_settled")).toBe(hasil); await bersih();
  }
  await mount(<ReturnStatusPill status="approved" flow="qc2" goodsStage="at_customer" />);
  expect(teks("return-status-pill-approved")).toBe("Disetujui");
});

test("HP: Ambil barang tidak ditawarkan untuk retur yang ditolak", async () => {
  await mount(<MobileReturnQc2Bar ret={RET} />); expect(q("m-rqc-pickup")).not.toBeNull(); await bersih();
  await mount(<MobileReturnQc2Bar ret={{ ...RET, status: "rejected" }} />); expect(q("m-rqc-pickup")).toBeNull();
});

test("beranda HP: barang retur belum kembali membuka returnya; kosong = tidak tampil", async () => {
  const buka = jest.fn();
  jawab["/api/penjualan-saya/retur-belum-kembali"] = { items: [{ ref_id: "sr1", title: "Toko Ani", subtitle: "2 roll · Dijemput", badge: "terlambat", age_days: 3 }] };
  await mount(<KartuReturBelumKembali onBuka={buka} />);
  expect(teks("m-home-retur-belum-kembali")).toMatch(/Barang retur belum kembali \(1\).*Toko Ani.*Terlambat 3 hari/);
  await klik("m-home-retur-sr1"); expect(buka).toHaveBeenCalledWith({ id: "sr1" });
  await bersih(); jawab = {};
  await mount(<KartuReturBelumKembali onBuka={buka} />); expect(q("m-home-retur-belum-kembali")).toBeNull();
});

const ITEM = { kind: "sales_return", id: "sr1", title: "SRET-1", subtitle: "Toko Ani" };
const MGR = { permissions: { sales_return: ["view", "approve"] } };
const dialog = async (tambahan) => {
  jawab["/api/sales-returns/sr1"] = { ...RET, status: "pending_approval", roll_outcomes: undefined, ...tambahan };
  await mount(<ApprovalDecisionModal item={ITEM} currentUser={MGR} onClose={() => {}} onDecided={() => {}} />);
};
const BATAS = { needed: true, allowed: true, who: "", deadline: "2026-12-10", request_reason: "", has_photo: true };

test("lewat batas: alasan diminta di dialog yang sama dan ikut terkirim, untuk kedua alur", async () => {
  await dialog({ window_exception: BATAS });
  expect(q("decision-modal-approve").disabled).toBe(true); expect(teks("qc2-tahan")).toMatch(/^Tulis alasan menerima retur/);
  await tulis("return-window-note", "pendek"); expect(q("decision-modal-approve").disabled).toBe(true);
  await tulis("return-window-note", " Toko langganan, cacat dari pabrik "); expect(q("decision-modal-approve").disabled).toBe(false); expect(q("qc2-tahan")).toBeNull();
  await klik("decision-modal-approve");
  expect(mockPost.mock.calls[0][1]).toEqual({ notes: "", ack_flags: false, ack_note: "", roll_qty_overrides: {}, window_reason: "Toko langganan, cacat dari pabrik" });
  await bersih(); mockPost.mockClear();
  await dialog({ window_exception: BATAS, flow: undefined });
  await tulis("return-window-note", "Toko langganan lama"); await klik("decision-modal-approve");
  expect(mockPost.mock.calls[0][1]).toEqual({ notes: "", window_reason: "Toko langganan lama" });
});

test("lewat batas tanpa izin: disebut siapa yang bisa, tombol Setujui mati, Tolak tetap bisa", async () => {
  await dialog({ window_exception: { ...BATAS, allowed: false, who: "Retur lewat batas disetujui oleh Manajer." } });
  expect(teks("return-window-who")).toBe("Retur lewat batas disetujui oleh Manajer.");
  expect(q("return-window-note")).toBeNull(); expect(q("decision-modal-approve").disabled).toBe(true);
  await tulis("decision-modal-notes", "Sudah lewat"); expect(q("decision-modal-reject").disabled).toBe(false);
  await bersih();
  await dialog({ window_exception: { ...BATAS, has_photo: false } });
  expect(teks("return-window-photo")).toMatch(/Belum ada foto/); expect(q("decision-modal-approve").disabled).toBe(true);
});

test("tanda hangtag/label terlihat per roll di dialog persetujuan, juga untuk alur lama dan barang tanpa nomor roll", async () => {
  const items = [{ ...RET.items[0], roll_details: { r2: { hangtag_missing: true, label_missing: true } } }];
  await dialog({ items });
  expect(teks("qc2-flag-R-2")).toBe("R-2Hangtag atau label hilang/rusak"); expect(q("qc2-flag-R-1")).toBeNull();
  expect(q("qc2-ack-flags")).not.toBeNull(); expect(q("decision-modal-approve").disabled).toBe(true);
  await bersih();
  await dialog({ items, flow: undefined });
  expect(teks("qc2-flag-R-2")).toContain("Hangtag atau label"); expect(q("decision-modal-approve").disabled).toBe(false);
  await bersih();
  await dialog({ flow: undefined, items: [{ product_id: "p1", product_name: "Kain", unit: "yard", quantity_returned: 5 }], condition_flags: { hangtag_missing: true } });
  expect(teks("qc2-flag-dokumen")).toContain("Hangtag atau label hilang/rusak");
});

test("alasan yang berbeda per roll disebut semua; tanda hangtag di tabel roll sama dengan di dialog", async () => {
  const items = [{ ...RET.items[0], reason: "Warna tidak sesuai", roll_details: { r1: { reason: "Warna tidak sesuai" }, r2: { reason: "Salah pesan", hangtag_missing: true, label_missing: true } } }];
  await mount(<InfoPengajuan ret={{ ...RET, items, complaint_label: "Salah pesan" }} />); expect(teks("retur-info-alasan")).toBe("AlasanWarna tidak sesuai, Salah pesan");
  await bersih(); await mount(<InfoPengajuan ret={{ ...RET, complaint_label: "Salah pesan" }} />); expect(teks("retur-info-alasan")).toBe("AlasanSalah pesan");
  expect([{}, { hangtag_missing: true }, { label_missing: true }, items[0].roll_details.r2].map(tandaHangtag)).toEqual(["", "Hangtag hilang", "Label hilang/rusak", "Hangtag atau label hilang/rusak"]);
});

test("label status uang: barang belum tiba tidak pernah disebut selesai; retur lama memakai label biasa", () => {
  const label = (x) => labelUangSelesai({ flow: "qc2", status: "credit_settled", goods_stage: "at_customer", ...x });
  expect([label(), label({ goods_stage: "with_holder" }), label({ goods_stage: "at_qc" }), label({ status: "approved" }), label({ flow: undefined })])
    .toEqual(["Barang belum kembali", "Barang belum kembali", "Uang pelanggan selesai", "", ""]);
  expect(fmtWhen("2026-12-19")).toBe("19 Des 2026"); expect(fmtWhen("2026-12-19T00:00:00Z")).toMatch(/07[.:]00/);
});
