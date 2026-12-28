// VP-2 (28 Des 2026, U01) — pemasok baru yang perusahaannya sudah ada di buku PT lain ditawari memakai kode singkat yang sama, supaya barangnya tidak
// menjadi dua varian. Server menjawab kosong selama PT ini belum memakai artikel dengan beberapa pemasok: form tidak berubah sama sekali.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import SupplierFormModal from "../SupplierFormModal";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: jest.fn(), defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../../../components/LocationFields", () => ({ __esModule: true, default: () => null, locationIncomplete: () => "" }));
jest.mock("../../../components/ReturnPolicyEditor", () => ({ ReturnPolicyEditor: () => null }));
jest.mock("../SupplierLabelPatternEditor", () => ({ __esModule: true, default: () => null, DEFAULT_LABEL_PATTERN: {} }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const GISTEX = { id: "sup_gst", name: "Gistex", kode_singkat: "GST", pt: "Cipta Sandang" };
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const ketik = async (id, v) => { await act(async () => { const el = q(id); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, v); el.dispatchEvent(new Event("input", { bubbles: true })); }); };
const tunggu = async () => { for (let i = 0; i < 5; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, 120)); }); };
let root; let wadah; let kembar;
beforeEach(async () => {
  kembar = [GISTEX];
  mockPost.mockReset().mockResolvedValue({ data: { name: "Gistex", code: "SUP-1" } });
  mockGet.mockReset().mockImplementation(async (url) => ({ data: url === "/api/suppliers/kembar" ? { kembar } : [] }));
  wadah = document.createElement("div"); document.body.appendChild(wadah); root = createRoot(wadah);
});
afterEach(async () => { await act(async () => root.unmount()); wadah.remove(); document.body.innerHTML = ""; });
const buka = async () => { await act(async () => { root.render(<SupplierFormModal open selectedEntity="ent_kf" onClose={() => {}} onSaved={() => {}} />); }); await ketik("supplier-name-input", "PT Gistex"); await tunggu(); };

test("perusahaan yang sama: kodenya mengikuti dan dikirim sebagai sama_dengan", async () => {
  await buka();
  expect(q("supplier-kembar").textContent).toContain("Sama dengan Gistex di Cipta Sandang (GST)");
  await act(async () => q("supplier-kembar-sup_gst").click());
  expect(q("supplier-kode-singkat-input").value).toBe("GST");
  expect(q("supplier-kode-singkat-input").disabled).toBe(true);
  await act(async () => q("submit-supplier-button").click()); await tunggu();
  expect(mockPost.mock.calls[0][1]).toMatchObject({ name: "PT Gistex", sama_dengan: "sup_gst", kode_singkat: "" });
});

test("tidak ada yang sama → form dan isinya seperti biasa", async () => {
  kembar = [];
  await buka();
  expect(q("supplier-kembar")).toBeNull();
  await ketik("supplier-kode-singkat-input", "GSX");
  await act(async () => q("submit-supplier-button").click()); await tunggu();
  expect(mockPost.mock.calls[0][1]).not.toHaveProperty("sama_dengan");
  expect(mockPost.mock.calls[0][1].kode_singkat).toBe("GSX");
});
