// KODE P-10 (22 Des, Task 6) — Master Pemasok: baris pemasok GRUP (cermin badan usaha grup, satu salinan per PT tuan
// rumah) hanya bisa diubah KODE SINGKAT-nya — satu kode bersama untuk semua salinan PT mitra itu (server mengisi semua
// salinan). Identitas lain (nama, NPWP, alamat, status) tetap dari Profil PT; kunci & alasan seperti pemasok biasa.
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

const ALASAN = "Kode singkat pemasok “CSY” sudah dipakai kode artikel KF-WV26000001-L-CSY, jadi tidak bisa diubah lagi. "
  + "Kode produk tidak berubah sesudah dibuat.";
const BEBAS = { terkunci: false, contoh: "", alasan: "" };
const PEMASOK = [
  { id: "sup_grp_ksc_kanda", code: "SUP-00010", name: "Kanda Fabric", kode_singkat: "", status: "active", entity_id: "ent_ksc",
    partner_kind: "entity", group_entity_id: "ent_kanda", group_entity_short_name: "Kanda Fabric", kode_singkat_kunci: BEBAS },
  { id: "sup_grp_ksc_cs", code: "SUP-00011", name: "CV Cipta Sandang Textile", kode_singkat: "CSY", status: "active",
    entity_id: "ent_ksc", partner_kind: "entity", group_entity_id: "ent_cs", group_entity_short_name: "Cipta Sandang",
    kode_singkat_kunci: { terkunci: true, contoh: "KF-WV26000001-L-CSY", alasan: ALASAN } },
  { id: "sup_abc", code: "SUP-00001", name: "ABC Textile", kode_singkat: "ABC", status: "active", entity_id: "ent_ksc",
    kode_singkat_kunci: BEBAS },
];
const ADMIN = { role: "admin", permissions: { supplier: ["view", "create", "update", "delete"] } };
const PEMBACA = { role: "kustom", permissions: { supplier: ["view"] } };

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
async function pasang(user = ADMIN) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  akar.push(root);
  await act(async () => { root.render(<SuppliersView currentUser={user} selectedEntity="ent_ksc" />); });
  await tunggu();
}

beforeEach(() => {
  mockGet.mockImplementation((url) => Promise.resolve({ data: url === "/api/suppliers"
    ? { items: PEMASOK, total: PEMASOK.length, page: 1, page_size: 20, has_more: false } : [] }));
  mockPatch.mockImplementation(() => Promise.resolve({ data: {} }));
});
afterEach(async () => {
  for (const r of akar) await act(async () => { r.unmount(); });
  akar = [];
  document.body.innerHTML = "";
  mockGet.mockReset(); mockPost.mockReset(); mockPatch.mockReset();
});

test("baris grup: hanya kode singkat yang bisa diubah, keterangan semua salinan, PATCH hanya kode_singkat", async () => {
  await pasang();
  expect(q("group-entity-locked-sup_grp_ksc_kanda")).not.toBeNull();
  expect(q("deactivate-supplier-sup_grp_ksc_kanda")).toBeNull();
  await act(async () => { q("edit-supplier-sup_grp_ksc_kanda").click(); });
  expect(q("supplier-grup-form")).not.toBeNull();
  expect(q("supplier-name-input")).toBeNull();
  expect(q("supplier-npwp-input")).toBeNull();
  expect(q("supplier-notes-input")).toBeNull();
  expect(q("supplier-kode-singkat-salinan").textContent).toContain("Berlaku untuk semua salinan Kanda Fabric");
  expect(q("supplier-kode-singkat-input").disabled).toBe(false);
  await ketik("supplier-kode-singkat-input", "KF");
  await act(async () => { q("submit-supplier-button").click(); });
  await tunggu();
  expect(mockPatch).not.toHaveBeenCalled();
  expect(q("supplier-form").textContent).toContain("tepat 3 huruf/angka");
  await ketik("supplier-kode-singkat-input", "kfb");
  expect(q("supplier-kode-singkat-input").value).toBe("KFB");
  await act(async () => { q("submit-supplier-button").click(); });
  await tunggu();
  expect(mockPatch).toHaveBeenCalledTimes(1);
  expect(mockPatch.mock.calls[0][0]).toBe("/api/suppliers/sup_grp_ksc_kanda");
  expect(mockPatch.mock.calls[0][1]).toEqual({ data: { kode_singkat: "KFB" }, dilihat: { kode_singkat: "" } });
  expect(q("supplier-notice").textContent).toContain("berlaku untuk semua salinannya");
});

test("baris grup terkunci: isian non-aktif + alasan, Simpan non-aktif, tidak ada PATCH", async () => {
  await pasang();
  await act(async () => { q("edit-supplier-sup_grp_ksc_cs").click(); });
  expect(q("supplier-grup-form")).not.toBeNull();
  expect(q("supplier-kode-singkat-input").disabled).toBe(true);
  expect(q("supplier-kode-singkat-input").value).toBe("CSY");
  expect(q("supplier-kode-singkat-locked").textContent).toBe(ALASAN);
  expect(q("supplier-kode-singkat-salinan").textContent).toContain("CV Cipta Sandang Textile");
  expect(q("submit-supplier-button").disabled).toBe(true);
  await act(async () => { q("submit-supplier-button").click(); });
  await tunggu();
  expect(mockPatch).not.toHaveBeenCalled();
});

test("pemasok biasa tetap formulir lengkap; tanpa izin ubah tidak ada tombol ubah di baris grup", async () => {
  await pasang();
  await act(async () => { q("edit-supplier-sup_abc").click(); });
  expect(q("supplier-grup-form")).toBeNull();
  expect(q("supplier-name-input")).not.toBeNull();
  for (const r of akar) await act(async () => { r.unmount(); });
  akar = [];
  document.body.innerHTML = "";
  await pasang(PEMBACA);
  expect(q("edit-supplier-sup_grp_ksc_kanda")).toBeNull();
});
