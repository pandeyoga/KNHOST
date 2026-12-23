// KODE (22 Des, Task 3, R-12) — dialog "Persetujuan Saya" ACC desain: SKU mengikuti `item.kode_sku` dari antrean.
// Induk berkode baru → tanpa isian SKU (kode otomatis), Setujui langsung bisa; induk format lama → SKU wajib;
// tanpa induk → arahan memilih induk, Setujui mati.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import MyApprovalDecisionModal from "../MyApprovalDecisionModal";

const mockPost = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: jest.fn(), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } },
  API: "/api",
  setActiveEntity: () => {}, setAuthToken: () => {},
}));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const KODE = "KF-WV26000001-L-ABC";
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
let akar = [];
afterEach(async () => {
  for (const r of akar) await act(async () => { r.unmount(); });
  akar = [];
  document.body.innerHTML = "";
  mockPost.mockReset();
});
async function pasang(kodeSku) {
  mockPost.mockImplementation(() => Promise.resolve({ data: {} }));
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host);
  akar.push(root);
  const modal = { action: "approve", item: { stage: "design_acc", id: "spec1", number: "KSC/SPEC-1", title: "Kain", requester: "Pengaju",
    kode_sku: kodeSku } };
  await act(async () => { root.render(<MyApprovalDecisionModal modal={modal} onClose={() => {}} onDone={() => {}} />); });
}

test("induk berkode baru: tanpa isian SKU, Setujui bisa langsung, POST sku kosong", async () => {
  await pasang({ mode: "otomatis", induk_id: "ptpl_baru", induk_nama: "Rayon Twill", induk_kode: KODE, sku: "" });
  expect(q("my-approvals-sku")).toBeNull();
  expect(q("my-approvals-kode-sku-otomatis").textContent).toContain(`${KODE}-001-A`);   // P-14: grade A berakhiran -A
  expect(q("my-approvals-modal-submit").disabled).toBe(false);
  await act(async () => { q("my-approvals-modal-submit").click(); });
  await act(async () => {});
  expect(mockPost).toHaveBeenCalledWith("/api/rnd/specs/spec1/approve", expect.objectContaining({ sku: "", name: "Kain" }));
});

test("induk format lama: SKU wajib (min. 3 huruf) sebelum Setujui", async () => {
  await pasang({ mode: "wajib", induk_id: "ptpl_lama", induk_nama: "Induk Lama", induk_kode: "KNWVN0012", sku: "" });
  expect(q("my-approvals-kode-sku-wajib").textContent).toContain("format lama");
  expect(q("my-approvals-modal-submit").disabled).toBe(true);
});

test("tanpa induk: arahan memilih induk artikel, Setujui mati", async () => {
  await pasang({ mode: "tanpa_induk", induk_id: "", induk_nama: "", induk_kode: "", sku: "" });
  expect(q("my-approvals-sku")).toBeNull();
  expect(q("my-approvals-kode-sku-tanpa-induk")).not.toBeNull();
  expect(q("my-approvals-modal-submit").disabled).toBe(true);
});
