// G3-A T6 — rincian pengiriman sopir: bar dokumen manifest memuat `GET /pdf/doc-types` (`document.view`). Sopir bawaan
// (izin logistik saja) dulu mendapat 403 di rincian pengiriman di tempat (Meja Saya › Kiriman) dan layar Logistik.
// Kini bar tidak digambar tanpa `document.view` (tanpa izin itu tidak satu tombol dokumen pun bisa muncul).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ManifestPanel from "../logistics/ManifestPanel";
import { resetDocTypesCache } from "../documents/docTypesAccess";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } } },
  API: "/api",
}));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let roots = [];
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(el); });
  for (let i = 0; i < 3; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
  return host;
}
beforeEach(() => {
  mockGet.mockImplementation((u) => Promise.resolve({
    data: String(u).includes("/pdf/doc-types") ? [{ doc_type: "delivery_manifest", label: "Manifest", module: "logistics" }] : {} }));
  resetDocTypesCache();
});
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = "";
});

const docTypesDipanggil = () => mockGet.mock.calls.some(([u]) => String(u).includes("/pdf/doc-types"));

test("sopir tanpa document.view: bar dokumen tidak digambar, doc-types tidak dipanggil", async () => {
  const host = await mount(<ManifestPanel deliveryId="lg1" currentUser={{ id: "u1", role: "driver",
    permissions: { logistics: ["view", "update"] } }} />);
  expect(host.querySelector('[data-testid="logistics-manifest-toggle"]')).not.toBeNull();
  expect(docTypesDipanggil()).toBe(false);
});

test("pemegang document.view: bar dokumen tetap dimuat", async () => {
  await mount(<ManifestPanel deliveryId="lg1" currentUser={{ id: "u2", role: "warehouse_admin",
    permissions: { logistics: ["view"], document: ["view", "print"] } }} />);
  expect(docTypesDipanggil()).toBe(true);
});
