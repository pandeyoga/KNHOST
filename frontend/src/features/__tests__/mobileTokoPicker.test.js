// PLB-T4 — pemilih toko di HP sales memakai pemilih server (bukan daftar dasbor yang disaring di klien).
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../pos/CreditOverrideRequest", () => ({ __esModule: true, default: () => null }));

/* eslint-disable import/first */
import MobileCustomerBar from "../sales/mobile/MobileCustomerBar";
/* eslint-enable import/first */

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 6) { for (let i = 0; i < n; i += 1) await act(async () => {}); }

const dasar = { entity_id: "ent_ksc", code: "", verification_status: "belum", last_order_at: "", hari_sejak_belanja: null, kunci: "" };
const ROWS = [
  { ...dasar, id: "c2", name: "Toko Sari", city: "Bandung", relasi: "milik", bisa_pilih: true, assigned_sales_name: "Anda",
    phone: "0811", addresses: [{ id: "a1", street: "Jl. Satu" }], sales_team: [], segment: "Retail", status: "active",
    shared_walk_in: false, tax_profile: {} },
  { ...dasar, id: "c1", name: "Toko Michi", city: "Bandung", relasi: "lain", bisa_pilih: false, kunci: "TOKO_SALES_LAIN", assigned_sales_name: "Rina" },
];
// 100 pelanggan di dasbor: dulu disaring klien + dipotong 80; kini daftar dasbor tidak dipakai sama sekali
const DASBOR = Array.from({ length: 100 }, (_, i) => ({ id: `d${i}`, name: `Dasbor ${i}`, city: "X" }));

let root; let host;
afterEach(async () => { await act(async () => { root.unmount(); }); host.remove(); mockGet.mockReset(); });

test("MobileCustomerBar memilih lewat pemilih server: tanpa saringan klien, terkunci tampil, pilih membawa baris lengkap", async () => {
  mockGet.mockImplementation((url) => Promise.resolve(url.includes("customer-picker")
    ? { data: { items: ROWS, total: 2, page: 1, page_size: 30, has_more: false } } : { data: null }));
  const onSelect = jest.fn();
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<MobileCustomerBar customers={DASBOR} selectedCustomer={null} entityId="ent_ksc" onSelect={onSelect} />); });
  await act(async () => { q("m-customer-pick").click(); });
  await flush();
  // dipanggil ke server dengan PT; daftar dasbor tidak dirender
  const panggilan = mockGet.mock.calls.find(([u]) => u.includes("customer-picker"));
  expect(panggilan[1].params.entity_id).toBe("ent_ksc");
  expect(q("m-customer-sheet").textContent).not.toContain("Dasbor 0");
  expect(q("m-customer-option-d0")).toBeNull();
  // baris terkunci tampil terkunci
  expect(q("m-customer-picker-row-c1").textContent).toContain("terkunci");
  expect(q("m-customer-picker-pick-c1").disabled).toBe(true);
  // pilih baris sah → onSelect menerima baris lengkap (addresses dipakai alamat kirim default)
  await act(async () => { q("m-customer-picker-pick-c2").click(); });
  expect(onSelect).toHaveBeenCalledTimes(1);
  expect(onSelect.mock.calls[0][0]).toMatchObject({ id: "c2", name: "Toko Sari", entity_id: "ent_ksc", addresses: [{ id: "a1", street: "Jl. Satu" }] });
});
