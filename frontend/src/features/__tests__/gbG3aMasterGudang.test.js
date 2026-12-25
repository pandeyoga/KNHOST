// G3-A putaran 5 — Data Gudang bagi akun yang dibatasi lokasinya: isi gudang di luar lokasinya tidak diminta ke server (pasti ditolak),
// dan tidak ditulis "kosong" karena memang tidak diketahui.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

import WarehouseMasterView from "../wms/warehouses/WarehouseMasterView";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true, API: "/api",
  default: { get: (...a) => mockGet(...a), post: jest.fn(), patch: jest.fn(), delete: jest.fn(), defaults: { headers: { common: {} } } },
}));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const W = (id, x) => ({ id, code: id.toUpperCase(), name: `Gudang ${id}`, sharing_mode: "shared", active: true, zones: [], ...x });
let host; let root;
const tunggu = async () => { for (let i = 0; i < 8; i += 1) await act(async () => { await Promise.resolve(); }); };
const pasang = async (lokasi) => {
  mockGet.mockImplementation((url) => {
    if (url === "/api/location-scope") return lokasi ? Promise.resolve({ data: lokasi }) : Promise.reject(new Error("putus"));
    if (url.endsWith("/occupancy")) return Promise.resolve({ data: { owners: [{ entity_id: "ent_ksc", entity_name: "KSC", rolls: 3 }] } });
    return Promise.resolve({ data: url === "/api/warehouses" ? [W("w1"), W("w2")] : url === "/api/warehouse-sites" ? { sites: [] } : [], headers: {} });
  });
  await act(async () => { root.render(<WarehouseMasterView entities={[]} selectedEntity="ent_ksc" currentUser={{ role: "warehouse", permissions: { warehouse: ["view"] } }} />); });
  await tunggu();
};
const diminta = () => mockGet.mock.calls.map(([u]) => u).filter((u) => u.endsWith("/occupancy")).sort();
beforeEach(() => { mockGet.mockReset(); window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); });
afterEach(async () => { await act(async () => root.unmount()); document.body.innerHTML = ""; });

test("dibatasi lokasi: hanya isi gudang lokasinya yang diminta", async () => {
  await pasang({ warehouse_ids: ["w1"], restricted: true });
  expect(diminta()).toEqual(["/api/warehouses/w1/occupancy"]);
  const teks = document.body.textContent;
  expect(document.querySelector('[data-testid="wh-owners-w1"]').textContent).toContain("KSC");
  expect(teks).toContain("Di luar lokasi kerja Anda"); expect(teks).not.toContain("kosong");
});

test.each([["tidak dibatasi", { warehouse_ids: null, restricted: false }], ["lokasinya gagal dibaca", null]])("%s: isi semua gudang diminta", async (_, lokasi) => {
  await pasang(lokasi);
  expect(diminta()).toEqual(["/api/warehouses/w1/occupancy", "/api/warehouses/w2/occupancy"]);
});
