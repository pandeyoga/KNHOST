// PLG-T3 — form ubah pelanggan: alamat utama berubah → PATCH /customers/{id}/addresses/{primary_id} LEBIH DULU, lalu
// PATCH /customers/{id} TANPA `addresses`. Alamat tidak berubah → tidak ada PATCH alamat.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import CustomerFormModal from "../crm/CustomerFormModal";

const mockGet = jest.fn();
const mockPost = jest.fn();
const mockPatch = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: (...a) => mockPatch(...a),
    put: jest.fn(), defaults: { headers: { common: {} } },
  },
  API: "/api",
}));
jest.mock("../../components/KNSelect", () => {
  const S = (p) => (
    <select data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onValueChange?.(e.target.value)}>
      {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: S, KNSelect: S };
});
jest.mock("../../components/LocationFields", () => ({
  __esModule: true, default: () => <div data-testid="stub-location" />, locationIncomplete: () => "",
}));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const flush = async (n = 4) => { for (let i = 0; i < n; i += 1) await act(async () => {}); };
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push({ root, host });
  await act(async () => { root.render(el); });
  await flush();
}
async function type(el, value) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await flush();
}
async function click(el) { await act(async () => { el.click(); }); await flush(); }
afterEach(async () => {
  for (const { root, host } of roots) { await act(async () => { root.unmount(); }); host.remove(); }
  roots = [];
  [mockGet, mockPost, mockPatch].forEach((m) => m.mockReset());
});

const CUS = {
  id: "cus_a", name: "Toko Alamat", segment: "Retail", pic_name: "Andi", phone: "081234567890", status: "active",
  assigned_sales_id: "u_sls", entity_id: "ent_ksc", city: "Kota Bandung", province_code: "32", city_code: "3273", postal_code: "40111",
  addresses: [
    { id: "a0", address: "Jl. Cabang 5", is_primary: false },
    { id: "a1", address: "Jl. Uji No. 1", is_primary: true, city: "Kota Bandung", province_code: "32", city_code: "3273", postal_code: "40111" },
  ],
};
const MGR = { id: "u_mgr", name: "Mira", role: "manager", permissions: { customer: ["view", "create", "update"] } };
const form = () => <CustomerFormModal open editTarget={CUS} currentUser={MGR} salesUsers={[{ id: "u_sls", name: "Ayu" }]}
  selectedEntity="ent_ksc" onClose={() => {}} onSaved={jest.fn()} />;

test("PLG-T3: alamat utama diubah → PATCH alamat utama dulu, lalu PATCH pelanggan tanpa `addresses`", async () => {
  mockPatch.mockResolvedValue({ data: CUS });
  await mount(form());
  await type(q("customer-address"), "Jl. Baru No. 99");
  await click(q("customer-form-submit"));
  expect(mockPatch).toHaveBeenCalledTimes(2);
  const [urlAlamat, bodyAlamat] = mockPatch.mock.calls[0];
  expect(urlAlamat).toBe("/api/customers/cus_a/addresses/a1");   // alamat UTAMA (a1), bukan alamat pertama (a0)
  expect(bodyAlamat.address).toBe("Jl. Baru No. 99");
  const [urlCus, bodyCus] = mockPatch.mock.calls[1];
  expect(urlCus).toBe("/api/customers/cus_a");
  expect(bodyCus.data).not.toHaveProperty("addresses");
});

test("PLG-T3: alamat tidak berubah → tidak ada PATCH alamat; PATCH pelanggan tanpa `addresses`", async () => {
  mockPatch.mockResolvedValue({ data: CUS });
  await mount(form());
  await type(q("customer-pic"), "Budi");
  await click(q("customer-form-submit"));
  expect(mockPatch).toHaveBeenCalledTimes(1);
  expect(mockPatch.mock.calls[0][0]).toBe("/api/customers/cus_a");
  expect(mockPatch.mock.calls[0][1].data).not.toHaveProperty("addresses");
});
