// KODE (22 Des, Task 2) — ACC spesifikasi R&D tanpa induk artikel dijawab 400 `detail` OBJEK
// `{code: "INDUK_WAJIB", message}`. `apiErr` dulu meneruskan objek itu ke `setError` lalu dirender di dialog Persetujuan
// Saya → React melempar "Objects are not valid as a React child". Pesan galat harus selalu kalimat.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import MyApprovalDecisionModal from "../MyApprovalDecisionModal";
import { apiErr } from "../approvalsMatrixApi";

const mockPost = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: jest.fn(), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } },
  API: "/api",
  setActiveEntity: () => {}, setAuthToken: () => {},
}));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const PESAN = "Pilih atau buat induk artikel dulu (PT, kategori, asal, pemasok) untuk spesifikasi ini — kode produk "
  + "dibuat otomatis dari induk artikel.";
const galatInduk = { response: { status: 400, data: { detail: { code: "INDUK_WAJIB", message: PESAN } } } };
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);

afterEach(() => { document.body.innerHTML = ""; mockPost.mockReset(); });

test("apiErr: detail objek → kalimat `message`; detail teks tetap; kosong → cadangan", () => {
  expect(apiErr(galatInduk, "cadangan")).toBe(PESAN);
  expect(apiErr({ response: { status: 400, data: { detail: "SKU 'X' sudah dipakai produk lain." } } }, "cadangan"))
    .toBe("SKU 'X' sudah dipakai produk lain.");
  expect(apiErr(undefined, "cadangan")).toBe("cadangan");
  expect(typeof apiErr({ response: { status: 409, data: { detail: { code: "LAIN" } } } }, "cadangan")).toBe("string");
});

test("dialog ACC desain: galat INDUK_WAJIB tampil sebagai kalimat, dialog tidak runtuh", async () => {
  mockPost.mockRejectedValue(galatInduk);
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host);
  const modal = { action: "approve", item: { stage: "design_acc", id: "spec1", number: "KSC/SPEC-1", title: "Kain",
    requester: "Pengaju" } };
  await act(async () => { root.render(<MyApprovalDecisionModal modal={modal} onClose={() => {}} onDone={() => {}} />); });
  const sku = q("my-approvals-sku");
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(sku, "KETIK-SKU");
    sku.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await act(async () => { q("my-approvals-modal-submit").click(); });
  await act(async () => {});
  expect(mockPost).toHaveBeenCalledWith("/api/rnd/specs/spec1/approve", expect.objectContaining({ sku: "KETIK-SKU" }));
  expect(q("my-approvals-modal")).not.toBeNull();
  expect(q("my-approvals-modal").textContent).toContain("Pilih atau buat induk artikel dulu");
  await act(async () => { root.unmount(); });
});
