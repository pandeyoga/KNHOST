// KODE (22 Des) — "Data SKU & impor" (AdminView tab Produk): produk biasa lahir dari Induk Artikel (kode dibuat
// otomatis; POST /products tanpa induk ditolak 400 INDUK_WAJIB). Tombol "Buat Produk" diganti catatan + tombol yang
// membuka formulir Induk Artikel; daftar & "Ubah" tetap jalan (ubah = PATCH, tidak pernah POST).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import AdminView from "../AdminView";
import CatalogWorkspace from "../../catalog/CatalogWorkspace";

const mockGet = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: jest.fn(() => Promise.resolve({ data: {} })),
    patch: jest.fn(() => Promise.resolve({ data: {} })), delete: jest.fn(), defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../../../components/KNDatePicker", () => () => null);
jest.mock("../CategoryManager", () => () => null);
jest.mock("../IntegrationsPanel", () => () => null);
jest.mock("../GeminiIntegrationPanel", () => () => null);
jest.mock("../OpenAiIntegrationPanel", () => () => null);
jest.mock("../WhatsAppConnectionPanel", () => () => null);
jest.mock("../AdminAuditList", () => () => null);
jest.mock("../products/ProductMasterForm", () => (props) => (
  <div data-testid="pmf-stub" data-editing={props.editingProductId || ""}>
    <button type="button" data-testid="pmf-stub-save" onClick={props.onSave}>Simpan</button>
  </div>));
jest.mock("../../crm/CustomerFormModal", () => () => null);
jest.mock("../../rnd/ProductLifecycleCell", () => () => null);
jest.mock("../../sales/mobile/MobileCustomerBar", () => ({ useCreditStatus: () => null }));
jest.mock("../../../components/ProductGallery", () => ({
  __esModule: true, mediaUrl: (u) => u, ProductGallery: () => <div data-testid="stub-gallery" />,
}));
jest.mock("../../catalog/VariantMedia", () => ({ VariantMedia: () => <div /> }));
jest.mock("../../catalog/FamilyRoutesTab", () => () => <div />);
jest.mock("../../../components/AuditHistoryPanel", () => () => <div />);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
Element.prototype.scrollIntoView = Element.prototype.scrollIntoView || (() => {});
window.scrollTo = () => {};

const MD = { role: "md", permissions: { product: ["view", "create", "update", "export"] } };
const UBAH_SAJA = { role: "custom", permissions: { product: ["view", "update"] } };
const PRODUK = { id: "p1", sku: "KNWVN0012-L-NVY-A", name: "Rivera Navy", status: "active", price: 1000 };
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const tunggu = async () => { for (let i = 0; i < 6; i += 1) await act(async () => {}); };
let akar = [];

async function pasangAdmin(user, extra = {}) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  akar.push(root);
  const props = { data: { customers: [] }, auditLogs: [], auditFilters: {}, setAuditFilters: () => {},
    onAdminCreate: jest.fn(), onAdminPatch: jest.fn(async () => ({ ok: true })), onAdminDelete: () => {},
    onImportMaster: () => {}, onExportMaster: () => {}, onRefreshAudit: () => {}, onShowDetail: () => {},
    onReload: () => {}, currentUser: user, only: ["products"], ...extra };
  await act(async () => { root.render(<AdminView {...props} />); });
  await tunggu();
  return props;
}

// G5-D — tab Produk berhalaman di server (`/products/katalog`); daftar barang tidak lagi ikut dasbor
beforeEach(() => { mockGet.mockImplementation((url) => Promise.resolve({
  data: url.endsWith("/products/katalog") ? { items: [PRODUK], total: 1, page: 1, page_size: 20, has_more: false } : [] })); });
afterEach(async () => {
  for (const r of akar) await act(async () => { r.unmount(); });
  akar = [];
  document.body.innerHTML = "";
});

test("KODE tab Produk: tanpa 'Buat Produk'; catatan + tombol membuka formulir Induk Artikel", async () => {
  const onCreateFamily = jest.fn();
  await pasangAdmin(MD, { onCreateFamily });
  expect(q("toggle-admin-create-form-button")).toBeNull();
  expect(q("admin-products-create-note").textContent).toContain("Produk baru dibuat dari Induk Artikel");
  await act(async () => { q("admin-products-create-family").click(); });
  expect(onCreateFamily).toHaveBeenCalledTimes(1);
});

test("KODE tab Produk: tanpa izin buat produk (atau tanpa formulir induk) → catatan saja, tanpa tombol", async () => {
  await pasangAdmin(UBAH_SAJA, { onCreateFamily: jest.fn() });
  expect(q("admin-products-create-note")).not.toBeNull();
  expect(q("admin-products-create-family")).toBeNull();
  document.body.innerHTML = "";
  await pasangAdmin(MD);
  expect(q("admin-products-create-note")).not.toBeNull();
  expect(q("admin-products-create-family")).toBeNull();
});

test("KODE tab Produk: daftar & 'Ubah' tetap jalan — simpan = PATCH, tidak pernah POST /products", async () => {
  const props = await pasangAdmin(MD, { onCreateFamily: jest.fn() });
  expect(q("admin-record-products-p1")).not.toBeNull();
  await act(async () => { q("admin-edit-products-p1-button").click(); });
  await tunggu();
  expect(q("pmf-stub").getAttribute("data-editing")).toBe("p1");
  await act(async () => { q("pmf-stub-save").click(); });
  await tunggu();
  expect(props.onAdminPatch).toHaveBeenCalledWith("products", "p1", expect.objectContaining({ sku: PRODUK.sku }));
  expect(props.onAdminCreate).not.toHaveBeenCalled();
});

test("KODE Katalog › Data SKU & impor: tombol induk menutup alat dan membuka formulir Induk Artikel", async () => {
  jest.useFakeTimers();   // menu & muat katalog memakai pengatur waktu (pola `polaUiProduk.test.js`)
  const tenang = async () => { for (let i = 0; i < 4; i += 1) await act(async () => { jest.advanceTimersByTime(300); }); };
  mockGet.mockImplementation((url) => Promise.resolve({ data:
    url === "/api/product-catalog/meta" ? { permissions: { create: true, update: true }, variant_axes: [] }
      : url === "/api/product-templates" ? { items: [], total: 0 } : [] }));
  function StubLegacy({ onCreateFamily }) {
    return <button type="button" data-testid="stub-legacy-create" onClick={onCreateFamily}>Buat induk artikel</button>;
  }
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  akar.push(root);
  try {
    await act(async () => { root.render(<CatalogWorkspace currentUser={MD} selectedEntity="ent_ksc" focus={null}
      legacyView={<StubLegacy />} />); });
    await tenang();
    await act(async () => { q("catalog-tools-button").click(); });
    await tenang();
    await act(async () => { q("catalog-legacy").click(); });
    await tenang();
    expect(q("catalog-legacy-view")).not.toBeNull();
    await act(async () => { q("stub-legacy-create").click(); });
    await tenang();
    expect(q("catalog-tools-view")).toBeNull();
    expect(q("family-form-dialog")).not.toBeNull();
  } finally {
    jest.useRealTimers();
  }
});

test("impor: hasilnya tetap terbaca di panel sesudah disimpan, dan pratinjau hilang bila berkasnya diganti", async () => {
  mockGet.mockResolvedValue({ data: { items: [PRODUK], total: 1 } });
  const onImportMaster = jest.fn(async (_r, _f, coba) => ({ total: 2, created: 0, updated: 1, berubah: 1, errors: ["Baris 3: SKU tidak ditemukan."], dry_run: coba, perubahan: [], diabaikan: [] }));
  await pasangAdmin({ role: "admin", permissions: { product: ["view", "update", "import", "export"] } }, { onImportMaster });
  const klik = async (id) => { await act(async () => { q(id).click(); }); await tunggu(); };
  const pilih = async (nama) => {
    const kotak = q("admin-import-file-input");
    Object.defineProperty(kotak, "files", { value: [new File(["sku\n"], nama)], configurable: true });
    await act(async () => { kotak.dispatchEvent(new Event("change", { bubbles: true })); });
  };
  await klik("admin-toggle-import-export");
  await pilih("a.csv");
  await klik("admin-dry-run-button");
  expect(q("import-preview-result").textContent).toMatch(/^Pratinjau 2 baris/);
  await pilih("b.csv");
  expect(q("import-preview-result")).toBeNull();
  await klik("admin-dry-run-button");
  await klik("confirm-import-button");
  expect(onImportMaster.mock.calls.map((c) => [c[1].name, c[2]])).toEqual([["a.csv", true], ["b.csv", true], ["b.csv", false]]);
  expect(q("import-preview-result").textContent).toMatch(/^Hasil impor 2 baris/);
  expect(q("import-preview-result").textContent).toContain("Baris 3: SKU tidak ditemukan.");
  expect(q("confirm-import-button")).toBeNull();
});
