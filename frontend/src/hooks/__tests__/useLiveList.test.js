// DS-T9 — pembantu muat ulang diam untuk layar yang memuat daftarnya sendiri (bukan `usePagedList`):
// giliran muat (`useLoadTurn`), sorot baris baru 3 dtk (`useFreshIds`), batas "Muat berikutnya" (`liveLimit`).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { freshClass, liveLimit, useFreshIds, useLoadTurn } from "../useLiveList";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let terakhir = null;
function Harness() {
  terakhir = { turn: useLoadTurn(), ...useFreshIds() };
  return null;
}
let root = null;
let host = null;
beforeEach(async () => {
  jest.useFakeTimers();
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<Harness />); });
});
afterEach(async () => {
  await act(async () => { root.unmount(); });
  host.remove();
  jest.useRealTimers();
});

test("liveLimit: daftar sepanjang halaman bawaan → tanpa limit; diperpanjang → sepanjang itu, maks. 500", () => {
  expect(liveLimit(0, 200)).toEqual({});
  expect(liveLimit(200, 200)).toEqual({});
  expect(liveLimit(230, 200)).toEqual({ limit: 230 });
  expect(liveLimit(900, 100)).toEqual({ limit: 500 });
});

test("freshClass: id (angka/teks) di set → kn-live-fresh", () => {
  const s = new Set(["7", "a"]);
  expect(freshClass(s, 7)).toBe("kn-live-fresh");
  expect(freshClass(s, "a")).toBe("kn-live-fresh");
  expect(freshClass(s, "b")).toBe("");
  expect(freshClass(null, "a")).toBe("");
});

test("useLoadTurn: giliran lama diabaikan; diam yang menyusul muat biasa yang berjalan = muat biasa", () => {
  const { turn } = terakhir;
  const a = turn();                      // muat biasa (spinner menyala di layar)
  expect(a.quiet).toBe(false);
  const b = turn({ quiet: true });       // sinyal datang saat muat biasa berjalan
  expect(b.quiet).toBe(false);
  expect(a.current()).toBe(false);
  expect(a.end()).toBe(false);           // giliran lama tidak memadamkan apa pun
  expect(b.current()).toBe(true);
  expect(b.end()).toBe(true);            // giliran terakhir memadamkan spinner

  const c = turn({ quiet: true });       // tidak ada muat biasa berjalan → benar-benar diam
  expect(c.quiet).toBe(true);
  const d = turn({ target: {} });        // penangan klik (objek peristiwa) = muat biasa
  expect(d.quiet).toBe(false);
  expect(c.current()).toBe(false);
  expect(d.end()).toBe(true);
  expect(turn({ quiet: true }).quiet).toBe(true);
});

test("useFreshIds: id baru (dibanding daftar lama) disorot 3 dtk; tanpa baris baru → set tetap", async () => {
  const awal = terakhir.freshIds;
  await act(async () => { terakhir.markFrom([{ id: "a" }], [{ id: "a" }]); });
  expect(terakhir.freshIds).toBe(awal);
  await act(async () => { terakhir.markFrom([{ id: "a" }], [{ id: "b" }, { id: 3 }, { id: "a" }]); });
  expect([...terakhir.freshIds].sort()).toEqual(["3", "b"]);
  await act(async () => { jest.advanceTimersByTime(2999); });
  expect(terakhir.freshIds.size).toBe(2);
  await act(async () => { jest.advanceTimersByTime(1); });
  expect(terakhir.freshIds.size).toBe(0);
});
