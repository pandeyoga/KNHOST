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
