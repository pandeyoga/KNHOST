// G5-D — daftar yang barisnya dihitung server (papan stok, margin, daftar harga) tidak punya dataset Pusat Export, tetapi tombol
// Unduh-nya tetap menawarkan Excel dan CSV; Excel memuat semua halaman dan kolom angkanya tetap angka.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({ __esModule: true, default: { post: (...a) => mockPost(...a), get: () => Promise.resolve({ data: {} }) }, API: "/api" }));
let mockBoleh = true;
jest.mock("../../config/roles", () => ({ __esModule: true, ...jest.requireActual("../../config/roles"), canCurrent: () => mockBoleh }));
jest.mock("../../services/confirmService", () => ({ __esModule: true, ...jest.requireActual("../../services/confirmService"), askChoice: () => Promise.resolve("all") }));

import PaginationBar from "../../components/PaginationBar";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
const KOLOM = [{ key: "nama", header: "Produk" }, { header: "Tersedia", type: "num", get: (r) => r.stok }];
const SEMUA = [{ nama: "Kain A", stok: "12.5" }, { nama: "Kain B", stok: null }, { nama: "Kain C", stok: 7 }];
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
let root;
async function pasang() {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<PaginationBar testId="p" label="produk" page={1} pageSize={1} total={3} hasMore
    exportSpec={{ tabel: true }} exportConfig={{ columns: KOLOM, rows: SEMUA.slice(0, 1), fetchAll: async () => SEMUA, filename: "papan-stok" }} />); });
}
const klik = async (id) => { await act(async () => { q(id).click(); }); for (let i = 0; i < 6; i += 1) await act(async () => {}); };
beforeEach(() => { mockBoleh = true; URL.createObjectURL = () => "blob:x"; URL.revokeObjectURL = () => {}; });
afterEach(async () => { await act(async () => { root.unmount(); }); document.body.innerHTML = ""; mockPost.mockReset(); });

test("Excel berisi semua halaman, angka tetap angka", async () => {
  mockPost.mockResolvedValue({ data: new Blob(["x"]), headers: {} });
  await pasang();
  await klik("p-export-button");
  expect(q("p-export-csv")).not.toBeNull();
  await klik("p-export-xlsx");
  expect(mockPost).toHaveBeenCalledWith("/api/export-center/tabel",
    { label: "papan-stok", columns: ["Produk", "Tersedia"], rows: [["Kain A", 12.5], ["Kain B", null], ["Kain C", 7]] }, { responseType: "blob" });
  expect(q("p-export-error")).toBeNull();
});

test("server menolak: alasannya tampil di layar", async () => {
  mockPost.mockRejectedValue({ response: { status: 403, data: new Blob([JSON.stringify({ detail: "Belum punya izin mengunduh." })]) } });
  await pasang();
  await klik("p-export-button"); await klik("p-export-xlsx");
  await act(async () => { await new Promise((r) => setTimeout(r, 30)); });
  expect(document.body.textContent).toContain("Belum punya izin mengunduh.");
  await klik("p-export-error-retry");
  expect(mockPost).toHaveBeenCalledTimes(2);   // yang diulang tetap Excel
});

test("tanpa izin unduh data hanya CSV yang ditawarkan, seperti sebelumnya", async () => {
  mockBoleh = false;
  await pasang();
  expect(q("p-export-button").textContent).toContain("Unduh CSV");
});
