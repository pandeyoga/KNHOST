// G6-B putaran 4 — koreksi harga sesudah sebagian barangnya diretur:
//  * pengusul dan penyetuju membaca barang mana yang tidak ikut dikoreksi, di jendela permintaan (komputer dan HP) maupun kartu lama;
//  * putusan barang kurang yang terhenti di gudang: tombolnya meneruskan, dan kabarnya sesuai yang terjadi;
//  * angka yang dilihat penyetuju ikut dikirim; sudah berubah → sebabnya tampil dan angka barunya dimuat, tidak disetujui diam-diam.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: jest.fn(), delete: jest.fn(), defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../../components/KNSelect", () => ({ __esModule: true, default: () => null, KNSelect: () => null }));
jest.mock("../../components/AttachmentThumb", () => ({ __esModule: true, default: () => null }));
jest.mock("../../hooks/useCanDecide", () => ({ __esModule: true, useCanDecideMap: () => ({ amd1: { allowed: true, loading: false } }), default: () => ({ allowed: true }) }));

jest.mock("../../utils/feedback", () => ({ __esModule: true, ...jest.requireActual("../../utils/feedback"), notifySuccess: jest.fn() }));

// eslint-disable-next-line import/first
import { notifySuccess } from "../../utils/feedback";
// eslint-disable-next-line import/first
import EscalationManagement from "../manager/EscalationManagement";
// eslint-disable-next-line import/first
import DampakPerubahan from "../orders/perubahan/DampakPerubahan";
// eslint-disable-next-line import/first
import AmendmentImpactCard from "../finance/amendments/AmendmentImpactCard";
// eslint-disable-next-line import/first
import AmendmentDetailPanel from "../finance/amendments/AmendmentDetailPanel";
// eslint-disable-next-line import/first
import ApprovalDecisionModal from "../approvals/ApprovalDecisionModal";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = (id) => q(id).textContent.replace(/\u00a0/g, " ");
const flush = async (n = 6) => { for (let i = 0; i < n; i += 1) await act(async () => {}); };   // eslint-disable-line no-await-in-loop
const klik = async (id) => { await act(async () => { q(id).click(); }); await flush(); };
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await flush();
}
beforeEach(() => { mockGet.mockReset(); mockPost.mockReset(); });
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });   // eslint-disable-line no-await-in-loop
  roots = []; document.body.innerHTML = "";
});

const KALIMAT = "2 dari 4 roll sudah diretur dan tidak ikut dikoreksi.";
const AMD = (delta, catatan = []) => ({ id: "amd1", number: "AMD-1", status: "pending_approval", doc_number: "SO-1", reason_label: "Koreksi harga",
  proposed_by_id: "u9", approval_permission: "finance_amendment.approve", requires_approval: true, policy_snapshot: {}, changes: [],
  method: "credit_note", before: { grand_total: 2000000 }, after: { grand_total: 2000000 + delta }, impact: { delta, delta_pct: 50 },
  returned_notes: catatan });
const PEMUTUS = { id: "u1", role: "manager", permissions: { finance_amendment: ["view", "approve"] } };
const BERUBAH = { response: { status: 409, data: { detail: { code: "angka_berubah",
  message: `Angka permintaan AMD-1 sudah berubah sejak Anda lihat. ${KALIMAT}` } } } };

test("barang yang tidak ikut dikoreksi disebut di jendela permintaan dan di kartu dampak", async () => {
  await mount(<DampakPerubahan data={{ ...AMD(-500000, [KALIMAT]), lines: [] }} />);
  expect(teks("dampak-retur")).toContain(KALIMAT);
  await mount(<AmendmentImpactCard data={AMD(-500000, [KALIMAT])} testId="kartu" />);
  expect(teks("kartu-retur")).toContain(KALIMAT);
});

test("tanpa retur tidak ada baris tambahan", async () => {
  await mount(<DampakPerubahan data={{ ...AMD(-500000), lines: [] }} />);
  await mount(<AmendmentImpactCard data={AMD(-500000)} testId="kartu" />);
  expect(q("dampak-retur")).toBeNull();
  expect(q("kartu-retur")).toBeNull();
});

test("rincian permintaan: angka yang dilihat ikut dikirim; berubah → angka baru dimuat, setujui lagi mengirim yang baru", async () => {
  mockGet.mockResolvedValueOnce({ data: AMD(-1000000) }).mockResolvedValue({ data: AMD(-500000, [KALIMAT]) });
  mockPost.mockRejectedValueOnce(BERUBAH).mockResolvedValue({ data: { ...AMD(-500000, [KALIMAT]), status: "applied" } });
  const selesai = jest.fn();
  await mount(<AmendmentDetailPanel amdId="amd1" currentUser={PEMUTUS} onDecided={selesai} onClose={() => {}} />);
  expect(teks("amd-detail-impact-delta")).toContain("1.000.000");
  await klik("amd-approve-btn");
  expect(mockPost.mock.calls[0]).toEqual(["/api/amendments/amd1/decision", { action: "approve", note: "", seen_delta: -1000000 }]);
  expect(selesai).not.toHaveBeenCalled();
  expect(teks("amd-detail-err")).toContain("sudah berubah sejak Anda lihat");
  expect(teks("amd-detail-impact-delta")).toContain("500.000");
  expect(teks("amd-detail-impact-retur")).toContain(KALIMAT);
  await klik("amd-approve-btn");
  expect(mockPost.mock.calls[1][1].seen_delta).toBe(-500000);
  expect(selesai).toHaveBeenCalledTimes(1);
});

test("jendela keputusan: angka baru dimuat dan catatan returnya tampil", async () => {
  mockGet.mockResolvedValueOnce({ data: AMD(-1000000) }).mockResolvedValue({ data: AMD(-500000, [KALIMAT]) });
  mockPost.mockRejectedValueOnce(BERUBAH).mockResolvedValue({ data: {} });
  const selesai = jest.fn();
  await mount(<ApprovalDecisionModal item={{ kind: "amendment", id: "amd1", title: "AMD-1", subtitle: "" }} currentUser={PEMUTUS} onClose={() => {}} onDecided={selesai} />);
  await klik("decision-modal-approve");
  expect(mockPost.mock.calls[0][1].seen_delta).toBe(-1000000);
  expect(selesai).not.toHaveBeenCalled();
  expect(document.body.textContent).toContain("sudah berubah sejak Anda lihat");
  expect(teks("decision-retur")).toContain(KALIMAT);
  await klik("decision-modal-approve");
  expect(mockPost.mock.calls[1][1].seen_delta).toBe(-500000);
  expect(selesai).toHaveBeenCalledTimes(1);
});

test("nilai yang disamarkan tidak dikirim sebagai angka", async () => {
  mockGet.mockResolvedValue({ data: { ...AMD(0), impact: { delta: "••••" } } });
  mockPost.mockResolvedValue({ data: { ...AMD(0), status: "applied" } });
  await mount(<AmendmentDetailPanel amdId="amd1" currentUser={PEMUTUS} onDecided={() => {}} onClose={() => {}} />);
  await klik("amd-approve-btn");
  expect(mockPost.mock.calls[0][1].seen_delta).toBeUndefined();
});

test.each([["resolved", "Putusan dituntaskan"], ["pending_review", "Bisa diputus lagi"]])("putusan gudang yang terhenti: %s", async (status, judul) => {
  mockGet.mockImplementation((url) => Promise.resolve({ data: url.includes("inbound") ? [] : [{ id: "t1", product_name: "Katun", quantity: 200, unit: "meter",
    escalation: { status: "resolving", reason: "kurang", escalated_at: "2026-12-25T00:00:00Z", resolving_at: "2026-12-25T01:00:00Z" } }] }));
  mockPost.mockResolvedValue({ data: { id: "t1", escalation: { status } } });
  await mount(<EscalationManagement user={{}} />);
  await klik("escalated-task-t1");   // G7-L3 — rincian kendala ada di jendela baris
  expect(teks("escalation-hanging-t1")).toContain("diteruskan sendiri dalam 10 menit");
  await klik("reopen-task-t1");
  expect(notifySuccess).toHaveBeenLastCalledWith(judul, expect.any(String));
});
