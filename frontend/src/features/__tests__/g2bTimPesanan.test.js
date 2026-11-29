/**
 * G2-B T5 (11-D-01, keputusan pemilik M31) — editor tim sales checkout:
 *  - tanpa izin "Atur tim sales pesanan" → tim pelanggan hanya-baca (tanpa sakelar, tanpa tombol tambah);
 *  - dengan izin → editor; batas anggota dari server (`GET /api/sales-team/rules`), bukan konstanta 2;
 *  - `salesTeamError` memakai batas yang diberikan.
 */
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { SalesTeamEditor, salesTeamError, TEKS_TANPA_IZIN_TIM } from "../pos/SalesTeamEditor";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), defaults: { headers: { common: {} } } },
  API: "/api",
}));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const TIM = [{ sales_id: "s1", name: "Ani", role: "pic", split_pct: 50 }, { sales_id: "s2", name: "Budi", role: "co", split_pct: 50 }];
let host;
let root;

beforeEach(() => {
  mockGet.mockImplementation((url) => {
    if (url === "/api/sales-users") return Promise.resolve({ data: [] });
    return Promise.resolve({ data: {} });
  });
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
});

async function pasang(el) {
  await act(async () => { root.render(el); });
  await act(async () => { await Promise.resolve(); await Promise.resolve(); });
}

const cari = (id) => host.querySelector(`[data-testid="${id}"]`);

test("tanpa izin atur tim: tim pelanggan hanya-baca", async () => {
  await pasang(<SalesTeamEditor value={TIM} onChange={() => {}} rules={{ max_members: 2, can_set_team: false }} />);
  expect(cari("sales-team-locked")).toBeTruthy();
  expect(host.textContent).toContain(TEKS_TANPA_IZIN_TIM);
  expect(cari("sales-team-toggle")).toBeNull();
  expect(cari("sales-team-locked-0").textContent).toContain("Ani (PIC)");
  expect(mockGet).not.toHaveBeenCalledWith("/api/sales-team/rules");
});

test("dengan izin: batas anggota dari server (3) — tombol tambah tetap ada untuk 2 anggota", async () => {
  mockGet.mockImplementation((url) => {
    if (url === "/api/sales-team/rules") return Promise.resolve({ data: { max_members: 3, can_set_team: true } });
    return Promise.resolve({ data: [] });
  });
  await pasang(<SalesTeamEditor value={TIM} onChange={() => {}} />);
  expect(mockGet).toHaveBeenCalledWith("/api/sales-team/rules");
  expect(cari("sales-team-add")).toBeTruthy();
  expect(cari("sales-team-max-note")).toBeNull();
});

test("salesTeamError memakai batas pengaturan", () => {
  const tiga = [...TIM, { sales_id: "s3", name: "Cici", role: "co", split_pct: 0 }]
    .map((m) => ({ ...m, split_pct: m.role === "pic" ? 34 : 33 }));
  expect(salesTeamError(tiga)).toContain("maksimal 2");
  expect(salesTeamError(tiga, 3)).toBe("");
});
