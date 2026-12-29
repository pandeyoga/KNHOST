/**
 * Menu Unduh digambar di luar kartu tabelnya. Sejak kepala tabel biru tua (27 Des 2026) kartu tabel memotong apa pun yang keluar dari
 * tepinya, sehingga pilihan Excel dan CSV di kaki tabel tidak bisa ditekan. Uji ini merah bila menunya kembali ke dalam kartu.
 */
import React, { act } from "react";
import { createRoot } from "react-dom/client";

jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: jest.fn(), post: jest.fn() } }));
jest.mock("../../config/roles", () => ({ canCurrent: () => true }));
import ExportMenu from "../ExportMenu";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
let root; let kartu;
beforeEach(async () => {
  kartu = document.createElement("div"); kartu.className = "rt"; document.body.appendChild(kartu); root = createRoot(kartu);
  await act(async () => { root.render(<ExportMenu dataset="vehicle_logs" label="perjalanan" testId="uji" />); });
});
afterEach(async () => { await act(async () => root.unmount()); document.body.innerHTML = ""; });

test("menunya terbuka di luar kartu tabel, lengkap dengan pilihannya", async () => {
  expect(q("uji-menu")).toBeNull();
  await act(async () => { q("uji-button").click(); });
  expect(q("uji-menu")).not.toBeNull();
  expect(kartu.contains(q("uji-menu"))).toBe(false);
  expect(q("uji-xlsx")).not.toBeNull(); expect(q("uji-csv")).not.toBeNull();
});

test("ditekan sekali lagi menunya tertutup", async () => {
  await act(async () => { q("uji-button").click(); });
  await act(async () => { q("uji-button").click(); });
  expect(q("uji-menu")).toBeNull();
});
