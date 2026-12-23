// PLG-T11 — daftar pelanggan CRM: lencana status (Nonaktif / Digabung) + saringan status ke server;
// HP: baris pelanggan menampilkan `assigned_sales_name` (bukan `sales_name` yang tak pernah ada).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import CustomerList from "../CustomerList";
import MobileCustomers from "../../sales/mobile/MobileCustomers";

const mockPaged = jest.fn();
const mockGet = jest.fn();
jest.mock("../../../hooks/usePagedList", () => ({ usePagedList: (...a) => mockPaged(...a) }));
jest.mock("../../../services/apiClient", () => ({
  __esModule: true, default: { get: (...a) => mockGet(...a), defaults: { headers: { common: {} } } }, API: "/api",
}));
jest.mock("../../../components/KNSelect", () => {
  const S = (p) => (
    <select data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onValueChange?.(e.target.value)}>
      {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: S, KNSelect: S };
});
jest.mock("../CustomerFormModal", () => () => null);
jest.mock("../Customer360Panel", () => () => null);
jest.mock("../../sales/mobile/MobileSalesFlows", () => ({
  CustomerAddressSheet: () => null, CustomerContactBar: () => null, CustomerCreditCard: () => null,
  CustomerFollowupSheet: () => null, outcomeLabel: (x) => x,
}));
jest.mock("../../sales/mobile/MobileArReceipt", () => () => null);
jest.mock("../../sales/mobile/MobileCustomerForm", () => () => null);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const ADMIN = { role: "admin", permissions: { customer: ["view", "create"] } };
const baris = [
  { id: "c1", name: "Toko Aktif", code: "C1", city: "Bandung", segment: "Retail", status: "active", credit: {} },
  { id: "c2", name: "Toko Off", code: "C2", city: "Bandung", segment: "Retail", status: "inactive", credit: {} },
  { id: "c3", name: "Toko Gabung", code: "C3", city: "Bandung", segment: "Retail", status: "merged", credit: {} },
];
const pagedBasis = (items) => ({ items, loading: false, error: "", refresh: jest.fn(), page: 1, pageSize: 20, total: items.length,
  hasMore: false, prev: jest.fn(), next: jest.fn(), setPageSize: jest.fn(), fetchAll: jest.fn() });
const flush = async () => { for (let i = 0; i < 6; i += 1) await act(async () => {}); };

test("PLG11 CustomerList: lencana hanya untuk nonaktif/digabung; saringan status masuk ke params", async () => {
  mockPaged.mockReturnValue(pagedBasis(baris));
  const host = document.createElement("div");
  document.body.appendChild(host);
  await act(async () => { createRoot(host).render(<CustomerList currentUser={ADMIN} selectedEntity="all" />); });
  expect(host.querySelector('[data-testid="customer-status-c1"]')).toBeNull();
  expect(host.querySelector('[data-testid="customer-status-c2"]').textContent).toBe("Nonaktif");
  expect(host.querySelector('[data-testid="customer-status-c3"]').textContent).toBe("Digabung");
  expect(mockPaged.mock.calls.at(-1)[1].params.status).toBeUndefined();
  const pilih = host.querySelector('[data-testid="customer-filter-status"]');
  await act(async () => {
    const set = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set;
    set.call(pilih, "merged");
    pilih.dispatchEvent(new Event("change", { bubbles: true }));
  });
  expect(mockPaged.mock.calls.at(-1)[1].params.status).toBe("merged");
});

test("PLG11 MobileCustomers: menampilkan assigned_sales_name", async () => {
  mockGet.mockResolvedValue({ data: [{ id: "c1", name: "Toko Michi", city: "Bandung", phone: "0812", assigned_sales_name: "Budi" }] });
  const host = document.createElement("div");
  document.body.appendChild(host);
  await act(async () => { createRoot(host).render(<MobileCustomers selectedEntity="all" user={ADMIN} />); });
  await flush();
  expect(host.querySelector('[data-testid="m-customer-c1"]').textContent).toContain("Budi");
});
