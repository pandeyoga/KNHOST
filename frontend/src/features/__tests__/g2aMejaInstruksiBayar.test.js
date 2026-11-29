// G2-A (keputusan pemilik M4) — Meja Keuangan & Admin Sales:
//  * T4: kartu mutasi berkode berkode alasan `diajukan_batal` (uang ditahan selama permintaan batal/tutup sisa menunggu)
//    tampil sebagai lencana berkata Indonesia bernada "perlu dicek", bukan kode mentah.
import { badgeClass, badgeLabel } from "../sales_admin/workDeskApi";

jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: jest.fn(), post: jest.fn() } }));

test("kartu mutasi 'diajukan_batal' berlabel dan bernada perlu dicek", () => {
  expect(badgeLabel("diajukan_batal")).toBe("Sedang diajukan batal");
  expect(badgeClass("diajukan_batal")).toBe(badgeClass("kemungkinan_ganda"));
});
