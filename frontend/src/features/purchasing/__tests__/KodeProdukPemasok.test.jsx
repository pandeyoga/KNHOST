// KODE (22 Des, Task 3) — Master Pemasok: isian Kode singkat (3 huruf/angka, mis. ABC) = segmen pemasok di kode produk;
// usulan dari nama; terkunci sesudah dipakai satu kode artikel (non-aktif + alasan dari `kode_singkat_kunci`).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import SuppliersView from "../SuppliersView";

const mockGet = jest.fn();
const mockPost = jest.fn();
const mockPatch = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: (...a) => mockPatch(...a), delete: jest.fn(),
    defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../../../components/KNSelect", () => (p) => (
  <select data-testid={p["data-testid"]} value={p.value ?? ""} onChange={(e) => p.onValueChange?.(e.target.value)}>
    {(p.options || []).map((o) => <option key={String(o.value)} value={o.value}>{o.label}</option>)}
  </select>
));
jest.mock("../../../components/LocationFields", () => ({ __esModule: true, default: () => null, locationIncomplete: () => "" }));
jest.mock("../../../components/ReturnPolicyEditor", () => ({ ReturnPolicyEditor: () => null }));
jest.mock("../SupplierBankFields", () => ({ SupplierBankFields: () => null, bankSummary: () => "" }));
jest.mock("../SupplierLabelPatternEditor", () => ({ __esModule: true, default: () => null, DEFAULT_LABEL_PATTERN: {} }));
jest.mock("../Supplier360Panel", () => () => null);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const ALASAN = "Kode singkat pemasok “ABC” sudah dipakai kode artikel KF-WV26000001-L-ABC, jadi tidak bisa diubah lagi. "
  + "Kode produk tidak berubah sesudah dibuat.";
const PEMASOK = [
  { id: "sup_abc", code: "SUP-00001", name: "ABC Textile", kode_singkat: "ABC", status: "active", entity_id: "ent_ksc",
    kode_singkat_kunci: { terkunci: true, contoh: "KF-WV26000001-L-ABC", alasan: ALASAN } },
  { id: "sup_sja", code: "SUP-00002", name: "Sinar Jaya Abadi", kode_singkat: "", status: "active", entity_id: "ent_ksc",
    kode_singkat_kunci: { terkunci: false, contoh: "", alasan: "" } },
];
const ADMIN = { role: "admin", permissions: { supplier: ["view", "create", "update", "delete"] } };

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const tunggu = async () => { for (let i = 0; i < 8; i += 1) await act(async () => {}); };
const ketik = async (id, value) => {
  const el = q(id);
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
};
let akar = [];
async function pasang() {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  akar.push(root);
  await act(async () => { root.render(<SuppliersView currentUser={ADMIN} selectedEntity="ent_ksc" />); });
  await tunggu();
}

beforeEach(() => {
  mockGet.mockImplementation((url) => Promise.resolve({ data: url === "/api/suppliers"
    ? { items: PEMASOK, total: PEMASOK.length, page: 1, page_size: 20, has_more: false } : [] }));
  mockPost.mockImplementation(() => Promise.resolve({ data: { code: "SUP-00003", name: "Baru" } }));
  mockPatch.mockImplementation(() => Promise.resolve({ data: {} }));
});
afterEach(async () => {
  for (const r of akar) await act(async () => { r.unmount(); });
  akar = [];
  document.body.innerHTML = "";
  mockGet.mockReset(); mockPost.mockReset(); mockPatch.mockReset();
});

test("kode singkat terkunci: tampil di daftar, isian non-aktif + alasan, simpan tidak mengirim kode_singkat", async () => {
  await pasang();
  expect(q("supplier-kode-singkat-sup_abc").textContent).toContain("ABC");
  await act(async () => { q("edit-supplier-sup_abc").click(); });
  const isian = q("supplier-kode-singkat-input");
  expect(isian.disabled).toBe(true);
  expect(isian.value).toBe("ABC");
  expect(q("supplier-kode-singkat-locked").textContent).toBe(ALASAN);
  await act(async () => { q("submit-supplier-button").click(); });
  await tunggu();
  expect(mockPatch).not.toHaveBeenCalled();   // P1-C — tidak ada yang berubah, tidak ada yang dikirim
  await ketik("supplier-pic-input", "Rina");
  await act(async () => { q("submit-supplier-button").click(); });
  await tunggu();
  expect(mockPatch).toHaveBeenCalledTimes(1);
  expect(mockPatch.mock.calls[0][1]).toEqual({ data: { pic_name: "Rina" }, dilihat: { pic_name: null } });
});

test("kode singkat belum diisi: usulan dari nama, 2 karakter ditolak, 3 karakter dikirim", async () => {
  await pasang();
  await act(async () => { q("edit-supplier-sup_sja").click(); });
  expect(q("supplier-kode-singkat-input").disabled).toBe(false);
  expect(q("supplier-kode-singkat-locked")).toBeNull();
  await ketik("supplier-kode-singkat-input", "SJ");
  await act(async () => { q("submit-supplier-button").click(); });
  await tunggu();
  expect(mockPatch).not.toHaveBeenCalled();
  expect(q("supplier-form").textContent).toContain("tepat 3 huruf/angka");
  await ketik("supplier-kode-singkat-input", "");
  await act(async () => { q("supplier-kode-singkat-usul").click(); });
  expect(q("supplier-kode-singkat-input").value).toBe("SJA");
  await act(async () => { q("submit-supplier-button").click(); });
  await tunggu();
  expect(mockPatch.mock.calls[0][1].data.kode_singkat).toBe("SJA");
});
