// GQ-1 — SPK QC pesanan yang sudah selesai harus tetap bisa dibuka di komputer, dan "Periksa ulang" hanya untuk yang boleh membuat SPK.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import InspectionDetailPanel from "../InspectionDetailPanel";

const mockPost = jest.fn();
jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: async () => ({ data: [] }), post: (...a) => mockPost(...a) } }));
jest.mock("../../../services/confirmService", () => ({ askConfirm: async () => true, askReason: async () => "" }));
jest.mock("../../documents/DocumentActionsBar", () => ({ __esModule: true, default: () => null }));
jest.mock("../../../components/AttachmentThumb", () => ({ AttachmentThumb: () => null }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const doc = (lebih = {}) => ({ id: "s1", number: "KSC/INS-00083", kind: "sales_order", ref_doc_id: "so1", ref_doc_number: "KSC/SO-1", status: "done", decision: "terima", history: [],
  lines: [{ id: "l1", roll_id: "r1", roll_no: "RL-1", quantity: 50, unit: "yard", qc_at: "2026-12-27T01:00:00Z", decision: "terima", defects: [] }], ...lebih });
const orang = (inspection) => ({ id: "u1", name: "Uji", permissions: { inspection, qc: ["view", "inspect"] } });
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
let root;
const pasang = async (el) => { const host = document.body.appendChild(document.createElement("div")); root = createRoot(host); await act(async () => { root.render(el); }); };
beforeEach(() => { mockPost.mockReset(); });
afterEach(async () => { await act(async () => { root?.unmount(); }); root = null; document.body.innerHTML = ""; });

test("SPK pesanan yang selesai terbuka, dengan Periksa ulang bagi yang boleh membuat SPK", async () => {
  await pasang(<InspectionDetailPanel doc={doc()} meta={{ policy: {} }} currentUser={orang(["view", "create"])} onChanged={() => {}} />);
  expect(q("ins-detail-number").textContent).toBe("KSC/INS-00083");
  expect(q("ins-ulang-button")).not.toBeNull();
});

test("petugas yang tidak boleh membuat SPK melihat hasilnya tanpa tombol itu", async () => {
  await pasang(<InspectionDetailPanel doc={doc()} meta={{ policy: {} }} currentUser={orang(["view"])} onChanged={() => {}} />);
  expect(q("ins-detail-panel")).not.toBeNull(); expect(q("ins-ulang-button")).toBeNull();
});

test("hasil dikirim dari jendela yang sama (SPK Inspeksi atau Meja Gudang): isinya berganti ke hasil, bukan rusak", async () => {
  const berjalan = doc({ status: "in_progress", decision: "", assigned_to: "u1" });
  await pasang(<InspectionDetailPanel doc={berjalan} meta={{ policy: {} }} currentUser={orang(["view", "create", "close"])} onChanged={() => {}} />);
  expect(q("ins-ulang-button")).toBeNull();
  await act(async () => { root.render(<InspectionDetailPanel doc={doc()} meta={{ policy: {} }} currentUser={orang(["view", "create", "close"])} onChanged={() => {}} />); });
  expect(q("ins-detail-number").textContent).toBe("KSC/INS-00083"); expect(q("ins-ulang-button")).not.toBeNull();
});
