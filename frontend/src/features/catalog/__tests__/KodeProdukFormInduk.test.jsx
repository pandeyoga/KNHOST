// KODE (22 Des, Task 3) — formulir induk & generator varian berkode baru (spec kode produk baru §5.2–§5.5, R-11/R-14).
// Induk BARU: PT pendaftar, kategori, asal L/I, pemasok (hanya pemegang "Lihat pemasok barang") + pratinjau kode dari
// server (`kode-pratinjau`) atau daftar isian yang kurang; kode tidak bisa diketik. Induk berkode baru yang ada: kode &
// identitas tampil terkunci beserta alasan. Generator varian & SKU baru: kode otomatis …-001-A/-002-B, tanpa ketik SKU.
// P-14 (pemilik 24 Des 2026) — kode varian BARU selalu berakhiran grade, termasuk A; varian lama `…-001` (tanpa akhiran,
// dibuat sebelum 24 Des) tetap tampil dengan kodenya sendiri dan nomor warnanya tetap dipakai.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { FamilyForm } from "../FamilyForm";
import { GenerateVariants } from "../GenerateVariants";
import { VariantEditor } from "../VariantEditor";
import { kodeVarian, pratinjauKodeVarian } from "../kodeProduk";

const mockGet = jest.fn();
const mockPost = jest.fn();
const mockPatch = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: (...a) => mockPatch(...a),
    delete: jest.fn(), defaults: { headers: { common: {} } } },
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

const KODE = "KF-WV26000001-L-ABC";
const MD = { role: "md", permissions: { product: ["view", "create", "update"], field_visibility: ["grade", "lot", "origin", "supplier"] } };
const SALES = { role: "sales", permissions: { product: ["view", "create"], field_visibility: [] } };
const SUPPLIERS = [{ id: "sup_abc", name: "ABC Textile", kode_singkat: "ABC", status: "active" },
  { id: "sup_baru", name: "Pemasok Baru", kode_singkat: "", status: "active" }];
const KURANG = { pt: "PT pendaftar artikel belum dipilih.", kategori: "Kategori produk belum dipilih.",
  asal: "Asal wajib Lokal atau Impor.", pemasok: "Pemasok artikel belum dipilih." };

function jawabGet(url, cfg = {}) {
  if (url === "/api/auth/context") {
    return { data: { active_entity_id: "ent_kanda", entities: [
      { id: "ent_kanda", name: "PT Kanda Fabric", short_name: "Kanda Fabric", kode_produk: "KF", status: "active" },
      { id: "ent_ksc", name: "PT Sukacita", short_name: "Sukacita", kode_produk: "ST", status: "active" }] } };
  }
  if (url === "/api/product-categories") return { data: [{ id: "cat_wv", name: "Woven", kode2: "WV", status: "active" }] };
  if (url === "/api/product-motifs") return { data: { items: [] } };
  if (url === "/api/suppliers") return { data: SUPPLIERS };
  if (url === "/api/product-templates/kode-pratinjau") {
    const p = cfg.params || {};
    const kurang = [["pt", p.pt], ["kategori", p.kategori], ["asal", p.asal], ["pemasok", p.supplier_id]]
      .filter(([, v]) => !v).map(([bagian]) => ({ bagian, pesan: KURANG[bagian] }));
    return { data: kurang.length ? { kode: "", lengkap: false, kurang } : { kode: KODE, lengkap: true, kurang: [] } };
  }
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
const ketik = async (id, value) => {
  const el = q(id);
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
};
let akar = [];
async function pasang(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  akar.push(root);
  await act(async () => { root.render(el); });
  await tunggu(60);
}
const panggilanPratinjau = () => mockGet.mock.calls.filter(([u]) => u === "/api/product-templates/kode-pratinjau");

beforeEach(() => {
  mockGet.mockImplementation((url, cfg) => Promise.resolve(jawabGet(url, cfg)));
  mockPost.mockImplementation(() => Promise.resolve({ data: { id: "ptpl_baru", created: 3, skipped: 1 } }));
  mockPatch.mockImplementation(() => Promise.resolve({ data: { id: "ptpl_ada" } }));
});
afterEach(async () => {
  for (const r of akar) await act(async () => { r.unmount(); });
  akar = [];
  document.body.innerHTML = "";
  mockGet.mockReset(); mockPost.mockReset(); mockPatch.mockReset();
});

test("induk baru: isian kurang tampil sebagai daftar, lengkap → pratinjau KF-WV26000001-L-ABC; kode tidak bisa diketik", async () => {
  await pasang(<FamilyForm template={null} currentUser={MD} onClose={() => {}} onSaved={() => {}} />);
  expect(q("family-sku_prefix")).toBeNull();                 // kode artikel tidak diketik
  expect(q("family-pt").value).toBe("ent_kanda");             // bawaan = PT aktif
  const kurang = q("family-kode-kurang");
  expect(kurang).not.toBeNull();
  expect(q("family-kode-kurang-kategori").textContent).toBe(KURANG.kategori);
  expect(q("family-kode-kurang-asal").textContent).toBe(KURANG.asal);
  expect(q("family-kode-kurang-pemasok").textContent).toBe(KURANG.pemasok);
  expect(q("family-kode-kurang-pt")).toBeNull();
  expect(q("family-kode-value")).toBeNull();

  await pilih("family-category", "Woven");
  await pilih("family-asal", "lokal");
  await pilih("family-supplier", "sup_abc");
  await tunggu(120);
  expect(q("family-kode-value").textContent).toBe(KODE);
  expect(q("family-kode-kurang")).toBeNull();
  expect(panggilanPratinjau().at(-1)[1].params).toEqual({ pt: "ent_kanda", kategori: "Woven", asal: "lokal", supplier_id: "sup_abc" });
  // R-14 — sumbu induk berkode baru hanya Warna & Grade; tanpa atribut ketikan sendiri.
  expect(q("axis-add-origin")).toBeNull();
  expect(q("axis-add-customer")).toBeNull();
  expect(q("axis-add-lot")).toBeNull();
  expect(q("axis-custom-label")).toBeNull();
  expect(q("axis-kode-baru-hint")).not.toBeNull();

  await ketik("family-name", "Rayon Twill");
  await act(async () => { q("family-save").click(); });   // atribut Warna bawaan belum berpilihan → ditahan
  expect(q("family-form-dialog").textContent).toContain("Atribut Warna memerlukan minimal satu pilihan");
  expect(mockPost).not.toHaveBeenCalled();
  await act(async () => { q("axis-remove-color").click(); });
  await act(async () => { q("family-save").click(); });
  await tunggu();
  const tulis = mockPost.mock.calls.find(([u]) => u === "/api/product-templates");
  expect(tulis).toBeTruthy();
  const body = tulis[1];
  expect(body).toMatchObject({ name: "Rayon Twill", category: "Woven", pt_pendaftar: "ent_kanda", asal: "lokal", supplier_id: "sup_abc" });
  expect(body).not.toHaveProperty("sku_prefix");
  expect(body.axes.map((a) => a.key).every((k) => ["color", "grade"].includes(k))).toBe(true);
});

test("sales (tanpa hak lihat pemasok): tidak ada pilihan pemasok & nama pemasok tidak tampil", async () => {
  await pasang(<FamilyForm template={null} currentUser={SALES} onClose={() => {}} onSaved={() => {}} />);
  expect(q("family-supplier")).toBeNull();
  expect(q("family-supplier-hidden")).not.toBeNull();
  expect(document.body.textContent).not.toContain("ABC Textile");
  expect(document.body.textContent).not.toContain("Pemasok Baru");
  expect(panggilanPratinjau().every(([, cfg]) => !cfg.params.supplier_id)).toBe(true);
  await ketik("family-name", "Kain Sales");
  await pilih("family-category", "Woven");
  await pilih("family-asal", "impor");
  await act(async () => { q("axis-remove-color").click(); });
  await act(async () => { q("family-save").click(); });
  await tunggu();
  expect(mockPost).not.toHaveBeenCalled();
  expect(q("family-form-dialog-error").textContent).toContain("Lihat pemasok barang");
  // KODE perbaikan (teks T3) — arahan menyebut izin, bukan nama peran (02_STANDAR §2)
  expect(q("family-form-dialog-error").textContent).toContain("pengguna yang berizin");
  expect(q("family-form-dialog-error").textContent).not.toMatch(/Admin|MD\b/);
});

test("ubah induk berkode baru: kode & identitas terkunci dengan alasan, PATCH tanpa isian identitas", async () => {
  const tpl = { id: "ptpl_ada", name: "Rayon Twill", sku_prefix: KODE, pt_pendaftar: "ent_kanda", category: "Woven", origin: "lokal",
    supplier: "ABC Textile", supplier_id: "sup_abc", fabric_type: "woven", stage: "finished", base_unit: "meter", motif: "Polos",
    axes: [{ key: "color", label: "Warna", options: [{ code: "MRH", label: "Merah", value: "" }] }], variant_count: 1 };
  await pasang(<FamilyForm template={tpl} currentUser={MD} onClose={() => {}} onSaved={() => {}} />);
  expect(q("family-kode-terkunci")).not.toBeNull();
  expect(q("family-kode-value").textContent).toBe(KODE);
  expect(q("family-kode-terkunci").textContent).toContain("Kanda Fabric (KF)");
  expect(q("family-kode-terkunci").textContent).toContain("ABC Textile");
  expect(q("family-kode-terkunci-alasan").textContent).toContain("tidak bisa diubah");
  expect(q("family-category").disabled).toBe(true);
  expect(q("family-sku_prefix")).toBeNull();
  expect(q("family-pt")).toBeNull();
  expect(panggilanPratinjau()).toHaveLength(0);
  await ketik("family-name", "Rayon Twill Halus");   // P1-C — hanya isian yang diubah yang dikirim
  await act(async () => { q("family-save").click(); });
  await tunggu();
  expect(mockPatch).toHaveBeenCalledTimes(1);
  const body = mockPatch.mock.calls[0][1];
  for (const k of ["sku_prefix", "category", "pt_pendaftar", "asal", "supplier_id", "supplier"]) expect(body).not.toHaveProperty(k);
  expect(body).toEqual({ name: "Rayon Twill Halus", dilihat: { name: "Rayon Twill" } });
});

test("ubah induk format lama: isian prefix SKU tetap seperti dulu", async () => {
  const tpl = { id: "ptpl_lama", name: "Lama", sku_prefix: "KNWVN0012", category: "Woven", fabric_type: "woven", stage: "finished",
    base_unit: "meter", axes: [], variant_count: 0 };
  await pasang(<FamilyForm template={tpl} currentUser={MD} onClose={() => {}} onSaved={() => {}} />);
  expect(q("family-sku_prefix").value).toBe("KNWVN0012");
  expect(q("family-kode-lama")).not.toBeNull();
  expect(q("family-kode-terkunci")).toBeNull();
});

const WARNA = { key: "color", label: "Warna", options: [{ code: "MRH", label: "Merah", value: "M1" }, { code: "BRU", label: "Biru", value: "B1" }] };
const GRADE = { key: "grade", label: "Grade", options: [{ code: "XA", label: "A", value: "A" }, { code: "XB", label: "B", value: "B" }] };
const INDUK_BARU = { id: "ptpl_ada", name: "Rayon Twill", sku_prefix: KODE, nomor_warna_terakhir: 1, base_price: 1000,
  axes: [WARNA, GRADE],
  variants: [{ id: "p1", sku: `${KODE}-001`, nomor_warna: 1, variant_options: { color: "MRH", grade: "XA" } }] };

test("kodeVarian (P-14): grade A / kosong → akhiran -A, grade lain → labelnya", () => {
  expect(kodeVarian(KODE, 2)).toBe(`${KODE}-002-A`);
  expect(kodeVarian(KODE, 2, "")).toBe(`${KODE}-002-A`);
  expect(kodeVarian(KODE, 2, "a")).toBe(`${KODE}-002-A`);
  expect(kodeVarian(KODE, 2, "b")).toBe(`${KODE}-002-B`);
  expect(kodeVarian(KODE, 12, "BS")).toBe(`${KODE}-012-BS`);
  // nomor warna varian yang ada dibaca dari kode lama tanpa akhiran maupun kode berakhiran -A
  const induk = { sku_prefix: KODE, variants: [{ sku: `${KODE}-001`, variant_options: { color: "MRH" } },
    { sku: `${KODE}-003-A`, variant_options: { color: "BRU" } }] };
  expect(pratinjauKodeVarian(induk, [{ warna: "MRH", grade: "B" }, { warna: "BRU", grade: "A" }, { warna: "HTM" }]))
    .toEqual([`${KODE}-001-B`, `${KODE}-003-A`, `${KODE}-004-A`]);
});

test("generator varian induk berkode baru: pratinjau …-001-B / -002-A / -002-B, kombinasi lama dikenali dari pilihannya", async () => {
  await pasang(<GenerateVariants template={INDUK_BARU} onClose={() => {}} onDone={() => {}} />);
  const kode = [0, 1, 2, 3].map((i) => q(`generate-preview-sku-${i}`).textContent);
  // baris 0 = varian lama (kode tanpa akhiran, sebelum P-14) — tampil apa adanya; varian baru selalu berakhiran grade
  expect(kode).toEqual([`${KODE}-001`, `${KODE}-001-B`, `${KODE}-002-A`, `${KODE}-002-B`]);
  expect(q("generate-preview-0").getAttribute("data-existing")).toBe("1");
  expect(q("generate-count").textContent).toContain("3 kombinasi baru");
  expect(q("generate-kode-note")).not.toBeNull();
  expect(document.body.textContent).not.toContain(`${KODE}-MRH`);   // bukan prefix + kode pilihan
  await act(async () => { q("generate-submit").click(); });
  await tunggu();
  const [url, body] = mockPost.mock.calls[0];
  expect(url).toBe("/api/product-templates/ptpl_ada/generate-variants");
  expect(body).not.toHaveProperty("sku_prefix");
});

test("SKU baru di induk berkode baru: tanpa isian SKU, pratinjau kode otomatis, POST tanpa sku", async () => {
  await pasang(<VariantEditor template={INDUK_BARU} product={null} onClose={() => {}} onSaved={() => {}} />);
  expect(q("variant-sku")).toBeNull();
  expect(q("variant-kode-pratinjau").textContent).toBe("pilih warna dulu");
  await pilih("variant-option-color", "BRU");
  await pilih("variant-option-grade", "XB");
  expect(q("variant-kode-pratinjau").textContent).toBe(`${KODE}-002-B`);
  await pilih("variant-option-color", "MRH");
  expect(q("variant-kode-pratinjau").textContent).toBe(`${KODE}-001-B`);   // warna lama = nomor lama
  await pilih("variant-option-grade", "XA");
  expect(q("variant-kode-pratinjau").textContent).toBe(`kombinasi ini sudah ada: ${KODE}-001`);
  await pilih("variant-option-grade", "XB");
  await act(async () => { q("variant-save").click(); });
  await tunggu();
  const [url, body] = mockPost.mock.calls.find(([u]) => u === "/api/products");
  expect(url).toBe("/api/products");
  expect(body).not.toHaveProperty("sku");
  expect(body).toMatchObject({ template_id: "ptpl_ada", variant_options: { color: "MRH", grade: "XB" } });
});

test("SKU baru di induk format lama: isian Kode SKU tetap wajib", async () => {
  await pasang(<VariantEditor template={{ id: "ptpl_lama", name: "Lama", sku_prefix: "KNWVN0012", axes: [] }} product={null}
    onClose={() => {}} onSaved={() => {}} />);
  expect(q("variant-sku")).not.toBeNull();
  expect(q("variant-sku").required).toBe(true);
  expect(q("variant-kode-otomatis")).toBeNull();
});
