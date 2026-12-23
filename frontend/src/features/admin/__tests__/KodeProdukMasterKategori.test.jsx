// KODE (22 Des, Task 3) — master Kategori Produk: isian Kode produk (`kode2`, 2 huruf A–Z) wajib untuk kategori baru;
// kode yang sudah dipakai kode artikel tampil non-aktif beserta alasan (server `kode2_kunci`). Layar impor produk
// menjelaskan kolom baru `pt`, `asal`, `pemasok`, `induk` dan bahwa baris baru mengosongkan `sku`.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import CategoryManager from "../CategoryManager";
import AdminView from "../AdminView";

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
  <select data-testid={p["data-testid"]} value={p.value} onChange={(e) => p.onValueChange(e.target.value)}>
    {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>
));
jest.mock("../../../components/KNDatePicker", () => () => null);
jest.mock("../IntegrationsPanel", () => () => null);
jest.mock("../GeminiIntegrationPanel", () => () => null);
jest.mock("../OpenAiIntegrationPanel", () => () => null);
jest.mock("../WhatsAppConnectionPanel", () => () => null);
jest.mock("../AdminAuditList", () => () => null);
jest.mock("../products/ProductMasterForm", () => () => null);
jest.mock("../../crm/CustomerFormModal", () => () => null);
jest.mock("../../rnd/ProductLifecycleCell", () => () => null);
jest.mock("../../sales/mobile/MobileCustomerBar", () => ({ useCreditStatus: () => null }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
Element.prototype.scrollIntoView = Element.prototype.scrollIntoView || (() => {});
window.scrollTo = () => {};

const ALASAN = "Kode kategori “WV” sudah dipakai kode artikel KF-WV26000001-L-ABC, jadi tidak bisa diubah lagi. "
  + "Kode produk tidak berubah sesudah dibuat.";
const KATEGORI = [
  { id: "cat_wv", code: "WOVEN", kode2: "WV", name: "Woven", base_unit: "meter", status: "active", product_count: 4,
    kode2_kunci: { terkunci: true, contoh: "KF-WV26000001-L-ABC", alasan: ALASAN } },
  { id: "cat_kn", code: "KNITTING", kode2: "KN", name: "Knitting", base_unit: "meter", status: "active", product_count: 0,
    kode2_kunci: { terkunci: false, contoh: "", alasan: "" } },
  { id: "cat_lama", code: "BATIK", kode2: "", name: "Batik", base_unit: "meter", status: "active", product_count: 0,
    kode2_kunci: { terkunci: false, contoh: "", alasan: "" } },
];

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const tunggu = async () => { for (let i = 0; i < 6; i += 1) await act(async () => {}); };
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
  await tunggu();
}

beforeEach(() => {
  mockGet.mockImplementation((url) => Promise.resolve({ data: url === "/api/product-categories" ? KATEGORI : [] }));
  mockPost.mockImplementation(() => Promise.resolve({ data: {} }));
  mockPatch.mockImplementation(() => Promise.resolve({ data: {} }));
});
afterEach(async () => {
  for (const r of akar) await act(async () => { r.unmount(); });
  akar = [];
  document.body.innerHTML = "";
  mockGet.mockReset(); mockPost.mockReset(); mockPatch.mockReset();
});

test("kategori baru: kode produk 3 huruf ditolak di layar (tidak dikirim); 2 huruf → POST membawa kode2", async () => {
  await pasang(<CategoryManager />);
  await act(async () => { q("category-create-button").click(); });
  await ketik("category-name-input", "Printing");
  await ketik("category-kode2-input", "PRX");
  await act(async () => { q("category-save-button").click(); });
  await tunggu();
  expect(mockPost).not.toHaveBeenCalled();
  expect(q("category-form").textContent).toContain("harus tepat 2 huruf A–Z");

  await ketik("category-kode2-input", "");
  await act(async () => { q("category-save-button").click(); });
  await tunggu();
  expect(mockPost).not.toHaveBeenCalled();   // kategori baru wajib kode produk

  await ketik("category-kode2-input", "pr");
  await act(async () => { q("category-save-button").click(); });
  await tunggu();
  expect(mockPost).toHaveBeenCalledWith("/api/product-categories", expect.objectContaining({ name: "Printing", kode2: "PR" }));
});

test("kode kategori yang sudah dipakai: isian non-aktif + alasan; simpan tidak mengirim kode2", async () => {
  await pasang(<CategoryManager />);
  expect(q("category-kode2-cat_wv").textContent).toBe("WV");
  expect(q("category-kode2-cat_lama").textContent).toBe("belum diisi");
  await act(async () => { q("category-edit-cat_wv").click(); });
  const isian = q("category-kode2-input");
  expect(isian.disabled).toBe(true);
  expect(isian.value).toBe("WV");
  expect(q("category-kode2-locked").textContent).toBe(ALASAN);
  await ketik("category-description-input", "Tenun");
  await act(async () => { q("category-save-button").click(); });
  await tunggu();
  expect(mockPatch).toHaveBeenCalledTimes(1);
  const { data } = mockPatch.mock.calls[0][1];
  expect(data).not.toHaveProperty("kode2");
  expect(data.description).toBe("Tenun");
});

test("kode kategori belum dipakai: bisa diubah; kategori lama tanpa kode boleh diisi", async () => {
  await pasang(<CategoryManager />);
  await act(async () => { q("category-edit-cat_kn").click(); });
  expect(q("category-kode2-input").disabled).toBe(false);
  expect(q("category-kode2-locked")).toBeNull();
  await ketik("category-kode2-input", "KT");
  await act(async () => { q("category-save-button").click(); });
  await tunggu();
  expect(mockPatch.mock.calls[0][1].data.kode2).toBe("KT");
});

test("409 KODE_SUDAH_DIPAKAI (detail objek) tampil sebagai kalimat, pop-up tidak runtuh", async () => {
  mockPatch.mockImplementation(() => Promise.reject({ response: { status: 409, data: { detail: { code: "KODE_SUDAH_DIPAKAI", message: ALASAN } } } }));
  await pasang(<CategoryManager />);
  await act(async () => { q("category-edit-cat_kn").click(); });
  await ketik("category-kode2-input", "KT");
  await act(async () => { q("category-save-button").click(); });
  await tunggu();
  expect(q("category-form").textContent).toContain(ALASAN);
});

test("impor produk: kolom pt, asal, pemasok, induk dijelaskan; baris baru mengosongkan sku", async () => {
  const props = { data: { products: [], customers: [] }, auditLogs: [], auditFilters: {}, setAuditFilters: () => {},
    onAdminCreate: jest.fn(), onAdminPatch: jest.fn(), onAdminDelete: () => {}, onImportMaster: () => {}, onExportMaster: () => {},
    onRefreshAudit: () => {}, onShowDetail: () => {}, onReload: () => {},
    currentUser: { role: "md", permissions: { product: ["view", "create", "update", "import", "export"] } }, only: ["products"] };
  await pasang(<AdminView {...props} />);
  await act(async () => { q("admin-toggle-import-export").click(); });
  const teks = q("admin-import-product-columns").textContent;
  for (const kolom of ["pt", "category", "asal", "pemasok", "induk", "sku"]) expect(teks).toContain(kolom);
  expect(teks).toContain("biarkan kolom sku kosong");
  expect(teks).toContain("KF-WV26000001-L-ABC");
});
