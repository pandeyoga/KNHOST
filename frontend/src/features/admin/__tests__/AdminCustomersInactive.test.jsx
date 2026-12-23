// PLG-T11 — Master Data › Pelanggan memuat daftarnya sendiri (`GET /customers`), bukan umpan dasbor yang menyaring
// nonaktif/digabung: sesudah "Nonaktifkan" pelanggan tetap tampil "Nonaktif" dengan tombol "Aktifkan".
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import AdminView from "../AdminView";

const mockGet = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: jest.fn(), patch: jest.fn(), defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../../../components/KNDatePicker", () => () => null);
jest.mock("../CategoryManager", () => () => null);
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
Element.prototype.scrollIntoView = Element.prototype.scrollIntoView || (() => {});   // jsdom tak punya; dipakai ErrorNotice

const ADMIN = { role: "admin", permissions: { customer: ["view", "create", "update"] } };
const aktif = { id: "c1", name: "Toko Michi", code: "C1", city: "Bandung", status: "active" };
const off = { ...aktif, status: "inactive" };

const pasang = (root, customers) => root.render(
  <AdminView data={{ products: [], customers }} auditLogs={[]} auditFilters={{}} setAuditFilters={() => {}}
    onAdminCreate={() => {}} onAdminPatch={() => {}} onAdminDelete={() => {}} onImportMaster={() => {}}
    onExportMaster={() => {}} onRefreshAudit={() => {}} onShowDetail={() => {}} onSeedDemo={() => {}}
    onReload={() => {}} currentUser={ADMIN} only={["customers"]} />);

test("PLG11 Master Data: pelanggan nonaktif tetap tampil dengan tombol Aktifkan walau umpan dasbor tak memuatnya", async () => {
  mockGet.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/customers") ? [off] : [] }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  // umpan dasbor: tanpa pelanggan nonaktif (tersaring) — daftar harus tetap datang dari GET /customers
  await act(async () => { pasang(root, []); });
  for (let i = 0; i < 6; i += 1) await act(async () => {});
  expect(mockGet.mock.calls.some(([u]) => u === "/api/customers")).toBe(true);
  const meta = host.querySelector('[data-testid="admin-record-meta-c1"]');
  expect(meta.textContent).toContain("Nonaktif");
  expect(host.querySelector('[data-testid="admin-update-customers-c1-button"]').textContent).toBe("Aktifkan");
  expect(host.querySelector('[data-testid="admin-delete-customers-c1-button"]')).toBeNull();
});

test("PLG11 Master Data: pelanggan aktif tampil dengan tombol Nonaktifkan", async () => {
  mockGet.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/customers") ? [aktif] : [] }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => { pasang(root, [aktif]); });
  for (let i = 0; i < 6; i += 1) await act(async () => {});
  expect(host.querySelector('[data-testid="admin-delete-customers-c1-button"]').textContent).toBe("Nonaktifkan");
});

const tunggu = async () => { for (let i = 0; i < 8; i += 1) await act(async () => {}); };
const reqCustomers = () => mockGet.mock.calls.filter(([u]) => u === "/api/customers").map(([, c]) => c.params);

test("PLG11 Master Data: daftar berhalaman di server — halaman 2 diminta dan barisnya tampil (tidak terpotong)", async () => {
  const baris = (n, mulai) => Array.from({ length: n }, (_, i) => ({ id: `c${mulai + i}`, name: `Toko ${mulai + i}`, status: "active" }));
  mockGet.mockImplementation((url, cfg) => {
    if (url !== "/api/customers") return Promise.resolve({ data: [] });
    const p = cfg.params.page;
    // 45 toko, 20 per halaman: halaman 1 = c1..c20, halaman 2 = c21..c40, halaman 3 = c41..c45
    return Promise.resolve({ data: { items: baris(p === 3 ? 5 : 20, (p - 1) * 20 + 1), total: 45, page: p, page_size: 20, has_more: p < 3 } });
  });
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => { pasang(root, []); });
  await tunggu();
  expect(reqCustomers()[0]).toMatchObject({ page: 1, page_size: 20, with_credit: false });
  expect(host.querySelector('[data-testid="admin-record-customers-c1"]')).not.toBeNull();
  expect(host.querySelector('[data-testid="admin-record-customers-c21"]')).toBeNull();
  await act(async () => { host.querySelector('[data-testid="admin-customers-pager-next"]').click(); });
  await tunggu();
  expect(reqCustomers().at(-1)).toMatchObject({ page: 2 });
  expect(host.querySelector('[data-testid="admin-record-customers-c21"]')).not.toBeNull();
  expect(host.querySelector('[data-testid="admin-record-customers-c1"]')).toBeNull();
});

test("PLG11 Master Data: gagal memuat = galat terlihat, bukan jatuh ke umpan dasbor", async () => {
  mockGet.mockImplementation((url) => (url === "/api/customers"
    ? Promise.reject({ response: { data: { detail: "Server sibuk" } } }) : Promise.resolve({ data: [] })));
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => { pasang(root, [aktif]); });   // umpan dasbor berisi `aktif` — tidak boleh dipakai
  await tunggu();
  expect(host.querySelector('[data-testid="admin-customers-error"]')).not.toBeNull();
  expect(host.querySelector('[data-testid="admin-record-customers-c1"]')).toBeNull();
});
