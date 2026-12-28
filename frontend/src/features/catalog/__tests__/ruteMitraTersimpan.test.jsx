// VP-2 — mitra langkah rute yang tidak ada di daftar pilihan (tidak ditampilkan untuk akun ini, atau sudah nonaktif) tetap terlihat terisi dan tidak hilang saat disimpan.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { RouteForm } from "../FamilyRoutesTab";

jest.mock("../../../services/apiClient", () => ({ __esModule: true, default: { get: jest.fn(async () => ({ data: [] })), post: jest.fn(), patch: jest.fn() }, API: "/api" }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
let root; let wadah;
afterEach(async () => { await act(async () => root.unmount()); wadah.remove(); });

test("langkah beli yang mitranya tidak ada di pilihan tetap terpilih", async () => {
  wadah = document.createElement("div"); document.body.appendChild(wadah); root = createRoot(wadah);
  const route = { id: "r1", name: "Beli dari pemasok", steps: [{ kind: "purchase", partner_id: "p_1", partner_name: "pemasok" }] };
  await act(async () => { root.render(<RouteForm family={{ id: "t1", name: "CERUTY" }} route={route} opts={{ stages: [], suppliers: [], contracts: [], boms: [] }} onClose={() => {}} onSaved={() => {}} />); });
  const pilih = q("route-step-1-partner");
  expect(pilih.value).toBe("p_1");
  expect(pilih.selectedOptions[0].textContent).toBe("pemasok");
});
