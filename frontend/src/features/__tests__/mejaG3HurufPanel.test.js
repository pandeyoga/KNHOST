/**
 * Meja gelombang 3 (I4): huruf & warna tiga panel yang dipakai ulang di meja.
 * Memakai skala huruf baku (text-fs-*) dan token warna kn-*.
 */
const fs = require("fs");
const path = require("path");

const ROOT = path.resolve(__dirname, "..");
// baseline hex per berkas sebelum konversi (diukur 28 Nov 2026, basis cf18e43)
const BERKAS = {
  "design/DesignRequestDetailPanel.jsx": 38,
  "rnd/SampleDetailPanel.jsx": 50,
  "inspections/InspectionDetailPanel.jsx": 30,
};
const baca = (rel) => fs.readFileSync(path.join(ROOT, rel), "utf8");

describe.each(Object.entries(BERKAS))("%s", (rel, hexAwal) => {
  const src = baca(rel);

  test("tanpa ukuran huruf mentah text-[Npx]", () => {
    expect(src.match(/text-\[\d/g) || []).toEqual([]);
  });

  test("jumlah hex turun dari baseline", () => {
    const hex = (src.match(/#[0-9a-fA-F]{3,8}\b/g) || []).length;
    expect(hex).toBeLessThan(hexAwal);
  });

  test("tanpa uppercase pada label", () => {
    expect(src).not.toMatch(/\buppercase\b/);
  });
});
