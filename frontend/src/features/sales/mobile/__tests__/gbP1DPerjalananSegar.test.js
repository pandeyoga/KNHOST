// P1-D (X2-A A-2) — Perjalanan pesanan di HP ikut berubah sesudah aksi pada pesanannya, tanpa menutup lalu membuka kartunya.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import MobileOrderJourney from "../MobileOrderJourney";

const mockJourney = jest.fn(); const mockLive = jest.fn();
jest.mock("../../../sales_admin/workDeskApi", () => ({ orderJourney: (...a) => mockJourney(...a) }));
jest.mock("../../../../hooks/useLive", () => ({ useLive: (...a) => mockLive(...a) }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let root;
const jawab = (persen, teks) => ({ progress: { percent: persen }, steps: [{ key: "verifikasi", label: teks, state: persen > 20 ? "done" : "pending" }] });
const gambar = async (el) => { await act(async () => { root.render(el); }); await act(async () => {}); };
beforeEach(() => { const h = document.createElement("div"); document.body.appendChild(h); root = createRoot(h); });
afterEach(() => { act(() => root.unmount()); document.body.innerHTML = ""; mockJourney.mockReset(); mockLive.mockReset(); });

test("pesanan berubah: perjalanan dimuat ulang diam-diam; gagal memuat ulang tidak menghapus yang tampil", async () => {
  mockJourney.mockResolvedValue(jawab(11, "Diperiksa Admin Sales"));
  await gambar(<MobileOrderJourney orderId="so1" versi="a" />);
  expect(document.body.textContent).toContain("11%");
  mockJourney.mockResolvedValue(jawab(44, "Diperiksa Admin Sales"));
  await gambar(<MobileOrderJourney orderId="so1" versi="b" />);
  expect(document.body.textContent).toContain("44%");
  mockJourney.mockRejectedValue(new Error("putus"));
  await gambar(<MobileOrderJourney orderId="so1" versi="c" />);
  expect(document.body.textContent).toContain("44%");
});
test("aksi orang lain (tugas gudang, pengiriman) juga menyegarkannya", async () => {
  mockJourney.mockResolvedValue(jawab(11, "x"));
  await gambar(<MobileOrderJourney orderId="so1" />);
  const [topik, muat, opsi] = mockLive.mock.calls.at(-1);
  expect(topik).toEqual(expect.arrayContaining(["sales-orders", "wms", "deliveries"])); expect(opsi.ids).toEqual(["so1"]);
  mockJourney.mockResolvedValue(jawab(60, "x"));
  await act(async () => { await muat({ quiet: true }); });
  expect(document.body.textContent).toContain("60%");
});
