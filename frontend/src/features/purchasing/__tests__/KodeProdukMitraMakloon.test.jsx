// KODE P-11 (22 Des, Task 6 — R-17 opsi B) — Master Mitra Makloon: isian "Pemasok untuk kode produk" (`supplier_id`,
// tautan ke baris pemasok; pilihan = pemasok semua PT, satu baris per identitas) + kode singkatnya; daftar menampilkan
// pemasok tertaut (`pemasok_tertaut`) atau "Belum tertaut".
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import MakloonFormModal from "../MakloonFormModal";
import MakloonsView from "../MakloonsView";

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
jest.mock("@/components/MoneyInput", () => () => null);
jest.mock("../../../hooks/useProcessTypes", () => () => ({ options: () => [], labelOf: (x) => x }));
jest.mock("../../../hooks/useUomConversions", () => () => null);
jest.mock("../../../utils/uomCatalog", () => ({ uomSelectOptions: () => [{ value: "yard", label: "yard" }] }));
jest.mock("../Makloon360Panel", () => () => null);
jest.mock("../../../components/EntityBadge", () => () => null);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const PEMASOK = [
  { id: "sup_abc", name: "ABC Textile", kode_singkat: "ABC", status: "active", identitas: "sup_abc" },
  { id: "sup_grp_ksc_kanda", name: "Kanda Fabric", kode_singkat: "KFB", status: "active", identitas: "grp:ent_kanda" },
  { id: "sup_nok", name: "Tenun Belum Berkode", kode_singkat: "", status: "active", identitas: "sup_nok" },
];
const MITRA = { id: "mak_1", code: "MAK-00001", name: "Tenun Jaya", entity_id: "ent_ksc", status: "active", process_types: [],
  supplier_id: "", pemasok_tertaut: null };

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const tunggu = async () => { for (let i = 0; i < 8; i += 1) await act(async () => {}); };
const pilih = async (id, value) => {
  const el = q(id);
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event("change", { bubbles: true }));
  });
};
// G7-L2 — daftar mitra berhalaman di server: {items, total, by_status}.
const halaman = (items) => ({ items, total: items.length, page: 1, page_size: 20, has_more: false, by_status: { active: items.length } });
let akar = [];
async function pasang(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  akar.push(root);
  await act(async () => { root.render(el); });
  await tunggu();
}
const modal = (editTarget, bolehPemasok = true) => <MakloonFormModal open editTarget={editTarget} entities={[]} terms={[]}
  selectedEntity="ent_ksc" bolehPemasok={bolehPemasok} onClose={() => {}} onSaved={() => {}} onError={() => {}} />;
const ADMIN = { role: "admin", permissions: { makloon: ["view", "create", "update"], field_visibility: ["supplier"] } };
const SALES = { role: "sales", permissions: { makloon: ["view", "update"], field_visibility: [] } };

beforeEach(() => {
  mockGet.mockImplementation((url, cfg) => Promise.resolve({ data: url === "/api/suppliers" && cfg?.params?.per_identitas ? PEMASOK
    : url === "/api/makloons" ? halaman([MITRA, { ...MITRA, id: "mak_2", name: "Celup Abadi", supplier_id: "sup_abc",
      pemasok_tertaut: { id: "sup_abc", name: "ABC Textile", kode_singkat: "ABC" } }]) : [] }));
  mockPatch.mockImplementation(() => Promise.resolve({ data: {} }));
});
afterEach(async () => {
  for (const r of akar) await act(async () => { r.unmount(); });
  akar = [];
  document.body.innerHTML = "";
  mockGet.mockReset(); mockPost.mockReset(); mockPatch.mockReset();
});

test("tautkan mitra ke pemasok: pilihan per identitas, kode singkat tampil, PATCH membawa supplier_id", async () => {
  await pasang(modal(MITRA));
  expect(mockGet.mock.calls.find(([u, c]) => u === "/api/suppliers")[1].params).toEqual({ per_identitas: true, pt: "ent_ksc" });
  expect(q("makloon-supplier-kode").textContent).toContain("Belum tertaut");
  const opsi = [...q("makloon-supplier-select").options].map((o) => o.textContent);
  expect(opsi).toEqual(["Belum tertaut ke pemasok", "ABC Textile · ABC", "Kanda Fabric · KFB", "Tenun Belum Berkode · kode singkat belum diisi"]);
  await pilih("makloon-supplier-select", "sup_grp_ksc_kanda");
  expect(q("makloon-supplier-kode").textContent).toContain("KFB");
  await pilih("makloon-supplier-select", "sup_nok");
  expect(q("makloon-supplier-kode").textContent).toContain("belum punya kode singkat");
  await pilih("makloon-supplier-select", "sup_grp_ksc_kanda");
  await act(async () => { q("makloon-form-save").click(); });
  await tunggu();
  expect(mockPatch).toHaveBeenCalledTimes(1);
  expect(mockPatch.mock.calls[0][0]).toBe("/api/makloons/mak_1");
  expect(mockPatch.mock.calls[0][1].data.supplier_id).toBe("sup_grp_ksc_kanda");
});

test("tautan yang ada tampil (juga bila pemasoknya tidak ada di daftar); lepas tautan → supplier_id kosong", async () => {
  await pasang(modal({ ...MITRA, supplier_id: "sup_lama", pemasok_tertaut: { id: "sup_lama", name: "Pemasok Lama", kode_singkat: "LMA" } }));
  expect(q("makloon-supplier-select").value).toBe("sup_lama");
  expect(q("makloon-supplier-kode").textContent).toContain("LMA");
  await pilih("makloon-supplier-select", "");
  await act(async () => { q("makloon-form-save").click(); });
  await tunggu();
  expect(mockPatch.mock.calls[0][1].data.supplier_id).toBe("");
});

const ketikNama = (nilai) => act(async () => {
  Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set.call(q("makloon-name-input"), nilai);
  q("makloon-name-input").dispatchEvent(new Event("input", { bubbles: true }));
});

test("daftar pemasok gagal dimuat (mis. tanpa izin lihat pemasok) → pesan, isian lain tetap bisa disimpan", async () => {
  mockGet.mockImplementation(() => Promise.reject({ response: { status: 403, data: { detail: "Anda belum punya akses melihat pemasok." } } }));
  await pasang(modal(MITRA));
  expect(q("makloon-supplier-galat").textContent).toContain("akses");
  await ketikNama("Mitra Baru");   // P1-C — hanya isian yang diubah yang dikirim
  await act(async () => { q("makloon-form-save").click(); });
  await tunggu();
  expect(mockPatch).toHaveBeenCalledTimes(1);
});

test("daftar mitra makloon menampilkan pemasok tertaut & kode singkatnya", async () => {
  await pasang(<MakloonsView currentUser={ADMIN} selectedEntity="ent_ksc" />);
  expect(q("makloon-pemasok-mak_1").textContent).toBe("Belum tertaut");
  expect(q("makloon-pemasok-mak_2").textContent).toBe("ABC Textile, ABC");
  await act(async () => { q("edit-makloon-mak_2").click(); });
  await tunggu();
  expect(q("makloon-supplier-select")).not.toBeNull();
});

test("tanpa hak lihat pemasok (sales): baris pemasok tidak tampil, isian tautan tidak ada & tidak dikirim", async () => {
  // server tidak mengirim `pemasok_tertaut`/`supplier_id` kepada peran tanpa visibilitas pemasok
  mockGet.mockImplementation((url) => Promise.resolve({ data: url === "/api/makloons"
    ? halaman([{ id: "mak_3", code: "MAK-00003", name: "Rajut Sentosa", entity_id: "ent_ksc", status: "active", process_types: [], tertaut: true }])
    : [] }));
  await pasang(<MakloonsView currentUser={SALES} selectedEntity="ent_ksc" />);
  expect(q("makloon-row-mak_3")).not.toBeNull();
  expect(q("makloon-pemasok-mak_3")).toBeNull();
  expect(document.body.textContent).not.toContain("Pemasok tertaut");
  for (const r of akar) await act(async () => { r.unmount(); });
  akar = [];
  document.body.innerHTML = "";
  await pasang(modal({ ...MITRA, supplier_id: undefined, pemasok_tertaut: undefined, tertaut: true }, false));
  expect(q("makloon-supplier-select")).toBeNull();
  expect(mockGet.mock.calls.some(([u, c]) => u === "/api/suppliers" && c?.params?.per_identitas)).toBe(false);
  await ketikNama("Mitra Baru");
  await act(async () => { q("makloon-form-save").click(); });
  await tunggu();
  expect(mockPatch).toHaveBeenCalledTimes(1);
  expect(mockPatch.mock.calls[0][1]).toEqual({ data: { name: "Mitra Baru" }, dilihat: { name: MITRA.name } });
});
