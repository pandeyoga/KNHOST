// G2-A (keputusan pemilik M4) — Meja Keuangan & Admin Sales:
//  * T4: kartu mutasi berkode dengan alasan `diajukan_batal` (uang ditahan selama permintaan batal/tutup sisa menunggu)
//    tampil sebagai lencana berkata Indonesia bernada "perlu dicek", bukan kode mentah.
//  * T5: "Periksa & lepas" pada pesanan yang sedang diajukan batal (`release_state.waiting = "batal"`) memberi tahu bahwa
//    lepas ditunda dan berjalan sendiri bila permintaannya ditolak/ditarik.
import { badgeClass, badgeLabel, releaseMessage } from "../sales_admin/workDeskApi";

jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: jest.fn(), post: jest.fn() } }));

test("kartu mutasi 'diajukan_batal' berlabel dan bernada perlu dicek", () => {
  expect(badgeLabel("diajukan_batal")).toBe("Sedang diajukan batal");
  expect(badgeClass("diajukan_batal")).toBe(badgeClass("kemungkinan_ganda"));
});

test("releaseMessage: lepas ditunda selama diajukan batal, dibedakan dari menunggu bayar", () => {
  const batal = { order: { number: "SO-9", status: "approved" }, released: false, release_state: { waiting: "batal" } };
  expect(releaseMessage(batal)).toBe(
    "SO-9 diperiksa — sedang diajukan batal/tutup sisa; dilepas ke gudang otomatis bila permintaannya ditolak atau ditarik.");
  expect(releaseMessage({ ...batal, release_state: { waiting: "bayar" } })).toMatch(/menunggu pembayaran dicek Finance/);
});

test("releaseMessage: 'Tahan dulu' tetap disebut ditahan walau sedang diajukan batal (tinjauan M-3)", () => {
  const res = { order: { number: "SO-9", status: "approved" }, released: false,
    release_state: { waiting: "batal", hold: true } };
  expect(releaseMessage(res)).toMatch(/DITAHAN/);
  expect(releaseMessage(res)).not.toMatch(/otomatis/);
});
