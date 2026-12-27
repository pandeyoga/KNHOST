// T-21 — nama hari dan tanggalnya satu kolom, dan warna kalender berasal dari token bersama (bukan palet lama yang hijau).
import React, { act } from "react";
import fs from "fs";
import path from "path";
import { createRoot } from "react-dom/client";
import Kalender from "../Kalender";

let root, host;
beforeEach(() => { global.IS_REACT_ACT_ENVIRONMENT = true; host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); });
afterEach(async () => { await act(async () => { root.unmount(); }); host.remove(); });

test("kepala dan angka memakai lebar kolom yang sama", async () => {
  await act(async () => { root.render(<Kalender value={new Date(2026, 11, 28)} onSelect={() => {}} />); });
  const hari = [...host.querySelectorAll("thead th")], tanggal = [...host.querySelectorAll("tbody tr:first-child td")];
  expect(hari.map((x) => x.textContent)).toEqual(["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"]);
  expect(tanggal).toHaveLength(7);
  for (const x of [...hari, ...tanggal]) expect(x.className).toMatch(/\bflex-1\b/);
  for (const x of hari) expect(x.className).toMatch(/\btext-center\b/);
});

test("warna `components/ui/` hanya merujuk token --kn-*", () => {
  const css = fs.readFileSync(path.join(__dirname, "../../index.css"), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  const nilai = [...css.matchAll(/--([\w-]+)\s*:\s*([^;]+);/g)].filter(([, n]) => n !== "radius").map(([, , v]) => v.trim());
  expect(nilai.length).toBeGreaterThan(20);
  expect(nilai.filter((v) => !/^var\(--kn-[\w-]+\)$/.test(v))).toEqual([]);
});
