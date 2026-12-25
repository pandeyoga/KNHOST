// G6-A — tab "Warna Supplier": pemasok yang namanya disamarkan server tampil bernomor per warna, tanpa saringan dan hitungan pemasok.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import SupplierColorsTab from "../SupplierColorsTab";

const mockGet = jest.fn();
jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: (...a) => mockGet(...a) } }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const baris = (warna, id, nama, versi) => ({ color_id: warna, color_code: warna, color_name: "Biru", hex: "#1F4E99", supplier_id: id, supplier_name: nama,
  supplier_color_name: versi, supplier_color_code: "B1", sample_id: "s1", sample_number: "KSC/SMP-1", products: [], at: "2027-01-05T03:00:00+00:00" });
const cari = (id) => document.body.querySelector(`[data-testid="${id}"]`);
let root;
async function pasang(rows) {
  mockGet.mockResolvedValue({ data: rows });
  root = createRoot(document.body.appendChild(document.createElement("div")));
  await act(async () => { root.render(<SupplierColorsTab onOpenLinks={() => {}} />); });
}
afterEach(() => { act(() => root.unmount()); document.body.innerHTML = ""; });

test("nama disamarkan: tiap versi satu baris, tanpa saringan pemasok", async () => {
  await pasang([baris("c1", "mitra-1", "Pemasok 1", "Blue 77"), baris("c1", "mitra-2", "Pemasok 2", "Navy 9"), baris("c2", "mitra-1", "Pemasok 1", "Sky")]);
  expect(cari("supplier-color-row-c1-mitra-2").textContent).toContain("Pemasok 2");
  expect(cari("supplier-color-supplier-filter")).toBeNull();
  expect(cari("supplier-color-count").textContent).toContain("3 versi warna supplier. Setiap");
});

test("nama terbaca: saringan dan hitungan pemasok tetap ada", async () => {
  await pasang([baris("c1", "sup-1", "Tenunan Jaya", "Blue 77"), baris("c2", "sup-1", "Tenunan Jaya", "Sky")]);
  expect(cari("supplier-color-supplier-filter")).not.toBeNull();
  expect(cari("supplier-color-count").textContent).toContain("2 versi warna supplier dari 1 supplier. Setiap");
});
