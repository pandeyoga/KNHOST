// Tinjauan akhir G6 kursi makloon M-1 (INV-HOME-01) — baris papan "Tagihan supplier menunggu ACC" membuka Tagihan
// Supplier di tab "Menunggu Persetujuan" (preset server `QUEUE_PRESETS["vendor_bill"]`), dan tagihan jasa makloon yang
// selisih fakturnya menunggu putusan (status `awaiting_invoice`) tampil berlabel Bahasa Indonesia dengan tombol ke
// Order Makloon (keputusannya di sana).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import VendorBillsView from "../purchasing/VendorBillsView";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import { ViewPresetProvider } from "../../context/ViewPresetContext";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: () => Promise.resolve({ data: {} }), patch: () => Promise.resolve({ data: {} }),
    put: () => Promise.resolve({ data: {} }), delete: () => Promise.resolve({ data: {} }),
    defaults: { headers: { common: {} } },
  },
  API: "/api",
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../components/KNSelect", () => {
  const M = (p) => (
    <select data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onValueChange?.(e.target.value)}>
      {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>);
  return { __esModule: true, default: M, KNSelect: M };
});
jest.mock("../../hooks/useCanDecide", () => ({
  __esModule: true,
  useCanDecideMap: (rows) => Object.fromEntries((rows || []).map((b) => [b.id, { allowed: true }])),
  default: () => ({ allowed: true }),
}));
jest.mock("../../components/ExportMenu", () => () => null);
jest.mock("../purchasing/VendorBillDetailPanel", () => () => <div data-testid="stub-vb-detail" />);

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 8) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
afterEach(() => { document.body.innerHTML = ""; mockGet.mockReset(); });

const MGR = { id: "u_mgr", role: "manager", permissions: { vendor_bill: ["view", "approve", "pay"] } };
const LINK = { view: "makloon-orders", tab: "", focus_type: "makloon_order", focus_id: "mko_1", number: "" };
const BILL = { id: "vb_mko", bill_number: "KSC/VBM-0001", supplier_id: "mk_1", supplier_name: "Pencelup", entity_id: "ent_ksc",
  status: "awaiting_invoice", bill_type: "makloon_service", grand_total: 2000000, items: [],
  invoice_variance_request: { status: "menunggu" }, makloon_order_id: "mko_1", makloon_order_link: LINK };

test("M-1 — preset papan membuka tab Menunggu Persetujuan; baris selisih menunggu menaut ke Order Makloon", async () => {
  mockGet.mockImplementation((url) => Promise.resolve({ data:
    url.endsWith("/vendor-bills") ? { items: [BILL], total: 1, has_more: false }
      : url.endsWith("/status-counts") ? { all: 3, pending_approval: 1, awaiting_invoice: 1 }
        : url.endsWith("/purchase-orders") ? [] : {} }));
  const buka = jest.fn();
  const host = document.createElement("div");
  document.body.appendChild(host);
  await act(async () => {
    createRoot(host).render(
      <ViewPresetProvider preset={{ view: "vendor-bills", nonce: 1, status: "pending_approval" }}>
        <EntityScopeProvider selectedEntity="ent_ksc" entities={[{ id: "ent_ksc", short_name: "Sukacita" }]}>
          <VendorBillsView currentUser={MGR} selectedEntity="ent_ksc" onOpenDocument={buka} />
        </EntityScopeProvider>
      </ViewPresetProvider>);
  });
  await flush();
  const panggil = mockGet.mock.calls.filter(([u]) => u.endsWith("/vendor-bills")).map(([, o]) => o?.params?.status);
  expect(panggil[panggil.length - 1]).toBe("pending_approval");
  const baris = q("vb-row-vb_mko");
  expect(baris.textContent).toMatch(/Menunggu faktur/);
  expect(baris.textContent).not.toMatch(/awaiting_invoice/);
  expect(q("vb-quick-approve-vb_mko")).toBeNull();
  await act(async () => { q("vb-open-mko-vb_mko").click(); });
  expect(buka).toHaveBeenCalledWith(LINK);
});
