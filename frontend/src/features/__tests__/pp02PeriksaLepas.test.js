// PP-02 — "Periksa & lepas ke gudang": tombolnya hanya untuk yang akan diterima server; yang lain melihat siapa yang berhak.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockGet = jest.fn(); const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a) } }));
/* eslint-disable import/first */
import TombolPeriksa from "../orders/TombolPeriksa";
import VerifyOrderDialog from "../sales_admin/VerifyOrderDialog";
/* eslint-enable import/first */

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
let root = null;
const pasang = async (el) => {
  const host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(el); }); await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
};
afterEach(async () => { if (root) await act(async () => { root.unmount(); }); root = null; document.body.innerHTML = ""; mockGet.mockReset(); mockPost.mockReset(); });

const tombol = (order, wewenang) => {
  if (wewenang) mockGet.mockResolvedValue({ data: { wewenang } }); else mockGet.mockRejectedValue(new Error("putus"));
  return pasang(<TombolPeriksa order={{ id: "so1" }} perms={{ order }} testId="uji"><button data-testid="lepas">Lepas</button></TombolPeriksa>);
};
const LENGKAP = ["view", "confirm", "verify"];

test("dua izin dipegang: tombol tampil, juga saat jawaban server gagal dimuat", async () => {
  await tombol(LENGKAP, null);
  expect(q("lepas")).not.toBeNull();
});

test("hanya boleh melepas: tanpa tombol, disebut siapa yang berhak", async () => {
  await tombol(["view", "confirm"], { boleh: false, pesan: "x", siapa: ["Admin", "Admin Sales", "Manajer"] });
  expect(q("lepas")).toBeNull();
  expect(q("uji-siapa").textContent).toBe("Diperiksa dan dilepas ke gudang oleh Admin, Admin Sales atau Manajer.");
});

test("izinnya ada tetapi Aturan Persetujuan menunjuk peran lain: mengikuti jawaban server", async () => {
  await tombol(LENGKAP, { boleh: false, pesan: "x", siapa: [] });
  expect(q("lepas")).toBeNull();
  expect(q("uji-siapa").textContent).toContain("Belum ada peran");
});

test("sudah diperiksa orang lain: yang boleh melepas saja tetap mendapat tombolnya", async () => {
  await tombol(["view", "confirm"], { boleh: true, pesan: "", siapa: ["Admin Sales"] });
  expect(q("lepas")).not.toBeNull();
});

test("jendela Periksa & lepas: tidak berhak = alasannya, tanpa tombol simpan", async () => {
  const isi = { checks: [], blocking_gaps: [], warnings: [], verifiable: true, ready: true, verification: null, order_preview: null };
  mockGet.mockResolvedValue({ data: { ...isi, wewenang: { boleh: false, pesan: "Diputus oleh Manajer.", siapa: ["Manajer"] } } });
  await pasang(<VerifyOrderDialog orderId="so1" orderNumber="SO-1" customerName="Toko" onClose={() => {}} />);
  expect(q("verify-wewenang").textContent).toBe("Diputus oleh Manajer. Diperiksa dan dilepas ke gudang oleh Manajer.");
  expect(q("verify-submit")).toBeNull();
  await act(async () => { root.unmount(); }); root = null; document.body.innerHTML = "";
  mockGet.mockResolvedValue({ data: { ...isi, wewenang: { boleh: true, pesan: "", siapa: ["Manajer"] } } });
  await pasang(<VerifyOrderDialog orderId="so1" orderNumber="SO-1" customerName="Toko" onClose={() => {}} />);
  expect(q("verify-wewenang")).toBeNull();
  expect(q("verify-submit").disabled).toBe(false);
});
