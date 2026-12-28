// VP-1 (28 Des 2026, U01) — satu artikel, pemasok berbeda = varian berbeda. Artikel berkode pendek `KF-WV26000001` dikenali sebagai
// kode baru (tidak meminta kode diketik), "Buat kombinasi" dan "SKU baru" menanyakan satu pemasok, dan form artikel tidak lagi
// meminta asal & pemasok. Selama server menjawab tanpa `pemasok_varian`, form artikel sama persis dengan sebelumnya
// (`KodeProdukFormInduk.test.jsx`).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { FamilyForm } from "../FamilyForm";
import { GenerateVariants } from "../GenerateVariants";
import { VariantEditor } from "../VariantEditor";
import { isIndukKodeBaru, kodeVarian, pemasokDiVarian, pratinjauKodeVarian, sebutanPemasok } from "../kodeProduk";
import { gradeTertulis } from "../../../utils/rollLabels";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: jest.fn(), delete: jest.fn(), defaults: { headers: { common: {} } } },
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

const KODE = "CT-WV26000004";
const GST = { identitas: "sup_gst", supplier_id: "sup_gst", nama: "Gistex", kode: "GST", asal: "lokal", nomor: 1 };
const AXES = [{ key: "color", label: "Warna", options: [{ code: "HITAM", label: "HITAM" }, { code: "MAUVE", label: "MAUVE" }] },
  { key: "grade", label: "Grade", options: [{ code: "A", label: "A" }] }];
const varian = (kode, asal, sup, warna, nomor, versi, nama) => ({ id: `p_${sup}_${warna}`, sku: `${KODE}-${asal}-${kode}-00${nomor}-A`, nomor_warna: nomor, versi_pemasok: versi,
  supplier: nama, variant_options: { color: warna, grade: "A", supplier: sup } });
const artikel = (lain = {}) => ({ id: "tpl_1", name: "CERUTY", sku_prefix: KODE, pt_pendaftar: "ent_ct", nomor_warna_terakhir: 2, axes: AXES, pemasok: [GST],
  variants: [varian("GST", "L", "sup_gst", "HITAM", 1, 1, "Gistex")], ...lain });
const MD = { role: "md", permissions: { product: ["view", "create", "update"], field_visibility: ["supplier"] } };
const SUPPLIERS = [{ id: "sup_gst", identitas: "sup_gst", name: "Gistex", kode_singkat: "GST", origin_type: "local", status: "active" },
  { id: "sup_gzf", identitas: "sup_gzf", name: "Guangzhou", kode_singkat: "GZF", origin_type: "import", status: "active" }];

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const tunggu = async () => { for (let i = 0; i < 6; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, 60)); }); };
const pilih = async (id, v) => { await act(async () => { const el = q(id); Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(el, v); el.dispatchEvent(new Event("change", { bubbles: true })); }); };
let root; let wadah;
const tampil = async (el) => { wadah = document.createElement("div"); document.body.appendChild(wadah); root = createRoot(wadah); await act(async () => { root.render(el); }); await tunggu(); };
beforeEach(() => {
  mockPost.mockReset().mockResolvedValue({ data: { id: "x", created: 1, skipped: 0 } });
  mockGet.mockReset().mockImplementation(async (url) => {
    if (url === "/api/suppliers") return { data: SUPPLIERS };
    if (url === "/api/auth/context") return { data: { active_entity_id: "ent_ct", entities: [{ id: "ent_ct", name: "Cipta Sandang", kode_produk: "CT", status: "active" }] } };
    if (url === "/api/product-categories") return { data: [{ id: "c", name: "Woven", kode2: "WV", status: "active" }] };
    if (url === "/api/product-motifs") return { data: { items: [] } };
    if (url === "/api/product-templates/kode-pratinjau") return { data: { kode: KODE, lengkap: true, kurang: [], pemasok_varian: true } };
    return { data: [] };
  });
});
afterEach(async () => { await act(async () => root?.unmount()); wadah?.remove(); document.body.innerHTML = ""; });

test("kode artikel pendek dikenali sebagai kode baru; kode varian menyebut pemasoknya", () => {
  expect(isIndukKodeBaru({ sku_prefix: KODE })).toBe(true);
  expect(isIndukKodeBaru({ sku_prefix: `${KODE}-L-GST` })).toBe(true);
  expect(isIndukKodeBaru({ sku_prefix: "KNWVN0012" })).toBe(false);
  expect(pemasokDiVarian({ sku_prefix: KODE })).toBe(true);
  expect(pemasokDiVarian({ sku_prefix: `${KODE}-L-GST` })).toBe(false);
  expect(kodeVarian(KODE, 23, "A", GST)).toBe(`${KODE}-L-GST-023-A`);
  // Nomor warna sama untuk semua pemasok; warna baru mendapat nomor sesudah nomor terakhir artikel itu.
  expect(pratinjauKodeVarian(artikel(), [{ warna: "HITAM", grade: "A" }, { warna: "NAVY", grade: "B" }], { asal: "impor", kode: "GZF" }))
    .toEqual([`${KODE}-I-GZF-001-A`, `${KODE}-I-GZF-003-B`]);
  // Tanpa `nomor_warna` di variannya, nomornya dibaca dari kodenya.
  const t = artikel(); delete t.variants[0].nomor_warna;
  expect(pratinjauKodeVarian(t, [{ warna: "HITAM", grade: "A" }], GST)).toEqual([`${KODE}-L-GST-001-A`]);
  expect(gradeTertulis({ grade: "B", sku: `${KODE}-L-GST-001-B` })).toBe("");
});

test("sebutan pemasok hanya muncul bila artikelnya dari beberapa pemasok; tanpa nama → Versi", () => {
  const a = artikel();
  expect(sebutanPemasok(a, a.variants[0])).toBe("");
  a.variants.push(varian("SRT", "L", "sup_srt", "HITAM", 1, 2, "Suritex"));
  expect(a.variants.map((v) => sebutanPemasok(a, v))).toEqual(["Gistex", "Suritex"]);
  expect(sebutanPemasok({ ...a }, { versi_pemasok: 2 })).toBe("Versi 2");
});

test("Buat kombinasi: satu pemasok dan pemasok lain belum dibuka → hanya disebut, varian yang ada dikenali", async () => {
  await tampil(<GenerateVariants template={artikel()} onClose={() => {}} onDone={() => {}} />);
  expect(q("generate-pemasok-satu").textContent).toBe("Pemasok: Gistex");
  expect(q("generate-pemasok")).toBeNull();
  expect(q("generate-count").textContent).toBe("1 kombinasi baru· 1 sudah ada");
  expect(q("generate-preview-sku-1").textContent).toBe(`${KODE}-L-GST-003-A`);
  await act(async () => q("generate-submit").click()); await tunggu();
  expect(mockPost.mock.calls[0][1].supplier_id).toBe("sup_gst");
});

test("Buat kombinasi untuk pemasok kedua: semua warna belum ada, nomor warnanya tetap sama", async () => {
  await tampil(<GenerateVariants template={artikel({ pemasok_lain_boleh: true })} onClose={() => {}} onDone={() => {}} />);
  await pilih("generate-pemasok", "sup_gzf");
  expect(q("generate-pemasok-asal").value).toBe("impor");
  expect(q("generate-count").textContent).toBe("2 kombinasi baru");
  expect(q("generate-preview-sku-0").textContent).toBe(`${KODE}-I-GZF-001-A`);
  await act(async () => q("generate-submit").click()); await tunggu();
  expect(mockPost.mock.calls[0][1]).toMatchObject({ supplier_id: "sup_gzf", asal: "impor" });
});

test("dua pemasok, belum dipilih: tidak menulis 'sudah ada' dari pemasok campuran, tombolnya meminta pemasok", async () => {
  const SRT = { identitas: "sup_srt", supplier_id: "sup_srt", nama: "Suritex", kode: "SRT", asal: "lokal", nomor: 2 };
  await tampil(<GenerateVariants template={artikel({ pemasok_lain_boleh: true, pemasok: [GST, SRT],
    variants: [varian("GST", "L", "sup_gst", "HITAM", 1, 1, "Gistex"), varian("SRT", "L", "sup_srt", "MAUVE", 2, 2, "Suritex")] })} onClose={() => {}} onDone={() => {}} />);
  expect(q("generate-count").textContent).toBe("Pilih pemasoknya dulu");
  expect(q("generate-preview-0")).toBeNull();
  await act(async () => q("generate-submit").click());
  expect(q("generate-error").textContent).toBe("Pilih pemasok varian ini.");
  await pilih("generate-pemasok", "sup_srt");
  expect(q("generate-count").textContent).toBe("1 kombinasi baru· 1 sudah ada");
  expect(q("generate-preview-sku-0").textContent).toBe(`${KODE}-L-SRT-001-A`);
});

test("artikel yang belum punya varian: pemasok wajib dipilih dulu", async () => {
  await tampil(<GenerateVariants template={artikel({ pemasok: [], variants: [] })} onClose={() => {}} onDone={() => {}} />);
  await act(async () => q("generate-submit").click());
  expect(q("generate-error").textContent).toBe("Pilih pemasok varian ini.");
  expect(mockPost).not.toHaveBeenCalled();
});

test("SKU baru di artikel berkode pendek: kode otomatis, tidak ada isian kode", async () => {
  await tampil(<VariantEditor template={artikel()} product={null} onClose={() => {}} onSaved={() => {}} />);
  expect(q("variant-sku")).toBeNull();
  await pilih("variant-option-color", "MAUVE"); await pilih("variant-option-grade", "A");
  expect(q("variant-kode-pratinjau").textContent).toBe(`${KODE}-L-GST-003-A`);
});

test("form artikel: server menjawab pemasok di varian → tanpa isian asal & pemasok, badannya juga tidak memuatnya", async () => {
  await tampil(<FamilyForm template={null} currentUser={MD} onClose={() => {}} onSaved={() => {}} />);
  expect(q("family-asal")).toBeNull(); expect(q("family-supplier")).toBeNull();
  expect(q("family-supplier-di-varian")).not.toBeNull();
  expect(q("family-kode-value").textContent).toBe(KODE);
});
