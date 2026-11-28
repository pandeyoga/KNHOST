/**
 * Meja gelombang 3 (perbaikan akhir I4): huruf & warna tiga dialog yang dipakai ulang di meja
 * (DeliveryDetailModal juga dipakai aplikasi HP pengemudi). Skala huruf baku (text-fs-*), token kn-*.
 */
const fs = require("fs");
const path = require("path");

const ROOT = path.resolve(__dirname, "..");
// baseline hex per berkas sebelum konversi (diukur 28 Nov 2026 di cf18e43)
const BERKAS = {
  "logistics/DeliveryDetailModal.jsx": 44,
  "logistics/DeliveryCreateModal.jsx": 23,
  "approvals/MyApprovalDecisionModal.jsx": 5,
};
const baca = (rel) => fs.readFileSync(path.join(ROOT, rel), "utf8");

describe.each(Object.entries(BERKAS))("%s", (rel, hexAwal) => {
  const src = baca(rel);

  test("tanpa ukuran huruf mentah text-[Npx]", () => {
    expect(src.match(/text-\[\d/g) || []).toEqual([]);
  });

  test("tanpa fontSize sebaris < 12", () => {
    const kecil = [...src.matchAll(/fontSize\s*:\s*["'`]?(\d+(?:\.\d+)?)/g)].filter((m) => Number(m[1]) < 12);
    expect(kecil).toEqual([]);
  });

  test("jumlah hex turun dari baseline", () => {
    const hex = (src.match(/#[0-9a-fA-F]{3,8}\b/g) || []).length;
    expect(hex).toBeLessThan(hexAwal);
  });

  test("tanpa uppercase pada label", () => {
    expect(src).not.toMatch(/\buppercase\b/);
  });
});
