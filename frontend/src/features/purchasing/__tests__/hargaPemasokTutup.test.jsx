// Menutup jendela harga beli tanpa menyimpan tidak boleh merusak layar, dan "Tambah harga" sesudahnya mulai dari kosong.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import SupplierPriceList from "../SupplierPriceList";

const mockHarga = [{ id: "h1", product_id: "p1", sku: "KN-1", product_name: "Katun", price: 25000, unit: "meter", status: "active", min_qty: 0, lead_time_days: 0 }];
jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: async () => ({ data: mockHarga }) } }));
jest.mock("../../../services/confirmService", () => ({ askConfirm: async () => true, askReason: async () => "" }));
jest.mock("../../../components/ProductSelect", () => ({ __esModule: true, default: () => null, ProductSelect: () => null }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const klik = (el) => act(async () => { el.click(); });

test("Ubah lalu Batal, lalu Tambah harga", async () => {
  const root = createRoot(document.body.appendChild(document.createElement("div")));
  await act(async () => { root.render(<SupplierPriceList supplierId="s1" canManage />); });
  await klik(q("edit-price-h1"));
  expect(q("price-entry-form").textContent).toContain("Ubah harga beli");
  await klik(q("cancel-price-entry-button"));
  expect(q("price-entry-form")).toBeNull();
  await klik(q("add-price-entry-button"));
  expect(q("price-entry-form").textContent).toContain("Tambah harga beli");
  await act(async () => { root.unmount(); });
});
