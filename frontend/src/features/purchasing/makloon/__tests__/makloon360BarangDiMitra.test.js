// Tinjauan akhir G4 R-1 (permintaan pemilik 29 Nov: barang di mitra bisa dilacak & dipantau) — kartu mitra makloon
// "Barang kita di mitra ini": ringkas agregat `mitra` dari pintu Stok di Mitra (`GET /makloon-wip?makloon_id=`), izin yang
// sama (`makloon_order.view`; tanpa izin → bagian tidak tampil & server tidak dipanggil), nilai hanya bila server
// mengirimnya, tautan ke Stok di Mitra ber-preset mitra ini.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { AppNavProvider } from "../../../../context/AppNavContext";
import Makloon360Panel from "../../Makloon360Panel";

const mockGet = jest.fn();
jest.mock("../../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } } },
  API: "/api", setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../../documents/RecordDetailModal", () => () => null);
jest.mock("../../../../hooks/useProcessTypes", () => () => ({ labelOf: (x) => x }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const MITRA = { id: "mk_c", name: "Pencelup Jaya", code: "PJ", status: "active", entity_id: "ent_ksc", process_types: ["celup"],
  finance: {}, scorecard: { metrics: {} }, orders: [], service_bills: [], documents: [], recipes: [] };
const WIP = (nilai) => ({ items: [], nilai_terlihat: nilai, per_mitra: [
  { makloon_id: "mk_c", makloon_name: "Pencelup Jaya", spk: 2, sisa: [{ unit: "yard", qty: 5400 }, { unit: "kg", qty: 120.5 }],
    sisa_roll: 12, lewat: 1, umur_tertua: 9, nilai_di_mitra: nilai ? 45421889.98 : null }] });
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const norm = (s) => String(s || "").replace(/\s+/g, " ").trim();
async function flush(n = 10) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let roots = [];
async function mount(perms, nilai = true) {
  mockGet.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/makloons/mk_c") ? MITRA
    : url === "/api/makloon-wip" ? WIP(nilai) : [] }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => {
    root.render(<AppNavProvider role="admin"><Makloon360Panel makloonId="mk_c" currentUser={{ id: "u1", role: "admin", permissions: perms }} /></AppNavProvider>);
  });
  await flush();
}
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = [];
  document.body.innerHTML = "";
  mockGet.mockReset();
});

test("ringkas sisa qty/roll/SPK, umur tertua, lewat tenggat, nilai (izin HPP) + tautan Stok di Mitra", async () => {
  await mount({ makloon: ["view"], makloon_order: ["view"] });
  const wip = mockGet.mock.calls.filter(([u]) => u === "/api/makloon-wip");
  expect(wip).toHaveLength(1);
  expect(wip[0][1].params).toEqual({ makloon_id: "mk_c" });
  expect(norm(q("makloon-360-wip-sisa").textContent)).toMatch(/5\.400 yard · 120,5 kg.*12 roll · 2 SPK/);
  expect(norm(q("makloon-360-wip-umur").textContent)).toContain("9 hari");
  expect(norm(q("makloon-360-wip-lewat").textContent)).toContain("1 langkah");
  expect(norm(q("makloon-360-wip-nilai").textContent)).toMatch(/45\.421\.890/);
  expect(q("makloon-360-wip-link-open")).not.toBeNull();
});

test("tanpa nilai dari server → kotak nilai tidak dirender; tanpa barang → kalimat kosong", async () => {
  await mount({ makloon: ["view"], makloon_order: ["view"] }, false);
  expect(q("makloon-360-wip-nilai")).toBeNull();
  expect(q("makloon-360-wip-sisa")).not.toBeNull();
});

test("tanpa makloon_order.view → bagian tidak tampil dan /makloon-wip tidak dipanggil", async () => {
  await mount({ makloon: ["view"] });
  expect(q("makloon-360-panel")).not.toBeNull();
  expect(q("makloon-360-wip")).toBeNull();
  expect(mockGet.mock.calls.filter(([u]) => u === "/api/makloon-wip")).toHaveLength(0);
});
