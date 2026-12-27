// U-16 — "harus bisa pilih tahun biar cepat": judul kalender = tombol bulan + tombol tahun; batas tanggal isian tetap dijaga.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import Kalender, { rentangTahun } from "../Kalender";

let root, host;
const mount = async (ui) => { await act(async () => { root.render(ui); }); };
const tombol = (teks) => [...host.querySelectorAll("button")].find((b) => b.textContent === teks);
const klik = async (teks) => { await act(async () => { tombol(teks).click(); }); };
beforeEach(() => { global.IS_REACT_ACT_ENVIRONMENT = true; host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); });
afterEach(async () => { await act(async () => { root.unmount(); }); host.remove(); });

test("pindah tahun: klik tahun, pilih tahun, pilih bulan, pilih hari", async () => {
  const pilih = jest.fn();
  await mount(<Kalender value={new Date(2026, 9, 5)} onSelect={pilih} testId="k" />);
  await klik("2026"); await klik("1994"); await klik("Maret"); await klik("17");
  const d = pilih.mock.calls[0][0];
  expect([d.getFullYear(), d.getMonth(), d.getDate()]).toEqual([1994, 2, 17]);
});

test("bulan dan tahun di luar batas isian tidak bisa dipilih", async () => {
  await mount(<Kalender value={new Date(2026, 9, 5)} minD={new Date(2026, 8, 20)} maxD={new Date(2026, 10, 10)} onSelect={() => {}} />);
  await klik("Oktober");
  expect(["Agustus", "September", "Oktober", "November", "Desember"].map((b) => tombol(b).disabled)).toEqual([true, false, false, false, true]);
  await klik("2026");
  expect(host.querySelectorAll('[aria-label="Tahun"] button')).toHaveLength(1);
});

test("rentang tahun: tanpa batas mencakup tanggal lahir; nilai lama di luar batas tetap terlihat", () => {
  const r = rentangTahun(null, null, 2026);
  expect([r[0], r[r.length - 1]]).toEqual([1946, 2036]);
  expect(rentangTahun(new Date(2025, 0, 1), new Date(2027, 0, 1), 2026, 2019)[0]).toBe(2019);
});
