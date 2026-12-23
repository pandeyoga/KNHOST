// KODE P-10 (22 Des, Task 6) — pemilih pemasok induk baru: pemasok SEMUA PT yang boleh dibaca, SATU baris per identitas
// (`GET /api/suppliers?per_identitas=true&pt=<PT pendaftar>`; salinan pemasok grup → wakil di buku PT pendaftar). Barang
// buatan sendiri KF bisa memilih "Kanda Fabric" dari sesi KF; ganti PT pendaftar → pilihan tetap identitas yang sama.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { FamilyForm } from "../FamilyForm";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: jest.fn(), delete: jest.fn(),
    defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../../../components/KNSelect", () => (p) => (
  <select data-testid={p["data-testid"]} value={p.value} disabled={p.disabled} onChange={(e) => p.onValueChange(e.target.value)}>
    <option value="">{p.placeholder || "—"}</option>
    {(p.options || []).filter((o) => o.value !== "").map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>
));
jest.mock("../../../components/BaseFabricPicker", () => () => null);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
Element.prototype.scrollIntoView = Element.prototype.scrollIntoView || (() => {});

const MD = { role: "md", permissions: { product: ["view", "create", "update"], field_visibility: ["grade", "lot", "origin", "supplier"] } };
const SALES = { role: "sales", permissions: { product: ["view", "create"], field_visibility: [] } };
const ABC = { id: "sup_abc", name: "ABC Textile", kode_singkat: "ABC", status: "active", identitas: "sup_abc" };
// Kanda Fabric tidak punya baris pemasok di buku KF; salinannya di buku CS (id terkecil) dan ST.
const PER_PT = {
  ent_kanda: [ABC, { id: "sup_grp_cs_kanda", name: "Kanda Fabric", kode_singkat: "KFB", status: "active", identitas: "grp:ent_kanda" }],
  ent_ksc: [ABC, { id: "sup_grp_ksc_kanda", name: "Kanda Fabric", kode_singkat: "KFB", status: "active", identitas: "grp:ent_kanda" }],
};

function jawabGet(url, cfg = {}) {
  if (url === "/api/auth/context") {
    return { data: { active_entity_id: "ent_kanda", entities: [
      { id: "ent_kanda", name: "PT Kanda Fabric", short_name: "Kanda Fabric", kode_produk: "KF", status: "active" },
      { id: "ent_ksc", name: "PT Sukacita", short_name: "Sukacita", kode_produk: "ST", status: "active" }] } };
  }
  if (url === "/api/product-categories") return { data: [{ id: "cat_wv", name: "Woven", kode2: "WV", status: "active" }] };
  if (url === "/api/product-motifs") return { data: { items: [] } };
  if (url === "/api/suppliers") {
    const p = cfg.params || {};
    return { data: p.per_identitas ? (PER_PT[p.pt] || []) : [ABC] };   // daftar biasa = PT sesi saja
  }
  if (url === "/api/product-templates/kode-pratinjau") return { data: { kode: "KF-WV26000001-L-KFB", lengkap: true, kurang: [] } };
  return { data: [] };
}

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const tunggu = async (ms = 0) => { for (let i = 0; i < 6; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, ms)); }); };
const pilih = async (id, value) => {
  const el = q(id);
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event("change", { bubbles: true }));
  });
};
const panggilanPemasok = () => mockGet.mock.calls.filter(([u, c]) => u === "/api/suppliers" && c?.params?.per_identitas);
let akar = [];
async function pasang(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  akar.push(root);
  await act(async () => { root.render(el); });
  await tunggu(60);
}

beforeEach(() => {
  mockGet.mockImplementation((url, cfg) => Promise.resolve(jawabGet(url, cfg)));
  mockPost.mockImplementation(() => Promise.resolve({ data: { id: "ptpl_baru" } }));
});
afterEach(async () => {
  for (const r of akar) await act(async () => { r.unmount(); });
  akar = [];
  document.body.innerHTML = "";
  mockGet.mockReset(); mockPost.mockReset();
});

test("pemasok per identitas dari semua PT: Kanda Fabric bisa dipilih di sesi KF; ganti PT → wakil salinan ikut berganti", async () => {
  await pasang(<FamilyForm template={null} currentUser={MD} onClose={() => {}} onSaved={() => {}} />);
  expect(panggilanPemasok().at(-1)[1].params).toEqual({ per_identitas: true, pt: "ent_kanda" });
  const opsi = [...q("family-supplier").options].map((o) => [o.value, o.textContent]);
  expect(opsi).toContainEqual(["sup_grp_cs_kanda", "Kanda Fabric · KFB"]);
  expect(opsi).toContainEqual(["sup_abc", "ABC Textile · ABC"]);
  expect(q("family-supplier-hint").textContent).toContain("makloon");
  await pilih("family-supplier", "sup_grp_cs_kanda");
  await pilih("family-pt", "ent_ksc");
  await tunggu(60);
  expect(panggilanPemasok().at(-1)[1].params).toEqual({ per_identitas: true, pt: "ent_ksc" });
  expect(q("family-supplier").value).toBe("sup_grp_ksc_kanda");   // identitas sama, salinan buku ST

  await act(async () => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(q("family-name"), "Kain Sendiri");
    q("family-name").dispatchEvent(new Event("input", { bubbles: true })); });
  await pilih("family-category", "Woven");
  await pilih("family-asal", "lokal");
  await act(async () => { q("axis-remove-color").click(); });
  await act(async () => { q("family-save").click(); });
  await tunggu();
  const tulis = mockPost.mock.calls.find(([u]) => u === "/api/product-templates");
  expect(tulis[1]).toMatchObject({ pt_pendaftar: "ent_ksc", supplier_id: "sup_grp_ksc_kanda", asal: "lokal" });
});

test("tanpa hak lihat pemasok: daftar pemasok per identitas tidak dimuat", async () => {
  await pasang(<FamilyForm template={null} currentUser={SALES} onClose={() => {}} onSaved={() => {}} />);
  expect(panggilanPemasok()).toHaveLength(0);
  expect(q("family-supplier")).toBeNull();
  expect(document.body.textContent).not.toContain("Kanda Fabric · KFB");
});
