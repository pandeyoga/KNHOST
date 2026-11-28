/**
 * Meja gelombang 3 · perbaikan akhir (I4, bagian Agen A) — huruf & warna token di `ApprovalDecisionModal`, dialog Pusat
 * Persetujuan yang kini juga dibuka dari Meja Saya & Meja Gudang (spek §5.5; pola Meja gelombang 2 Tugas 9).
 * Skala huruf baku `text-fs-*` (minimal 12 px), warna `kn-*`, tanpa `uppercase` pada label/kicker.
 */
const fs = require("fs");
const path = require("path");

const ROOT = path.resolve(__dirname, "..");
// Angka awal di basis cf18e43 (diukur 28 Nov 2026, regex sama dengan uji di bawah): 44 hex, 25 `text-[Npx]`
// (12 di antaranya < 12 px menurut `verify_ui_standard.py`), 3 `uppercase`.
const BERKAS = {
  "approvals/ApprovalDecisionModal.jsx": 44,
};
const baca = (rel) => fs.readFileSync(path.join(ROOT, rel), "utf8");

describe.each(Object.entries(BERKAS))("%s", (rel, hexAwal) => {
  const src = baca(rel);

  test("tanpa ukuran huruf mentah text-[Npx]", () => {
    expect(src.match(/text-\[\d/g) || []).toEqual([]);
  });

  test("tanpa fontSize sebaris di bawah 12", () => {
    const kecil = [...src.matchAll(/fontSize\s*:\s*["'`]?(\d+(?:\.\d+)?)/g)].filter((m) => Number(m[1]) < 12);
    expect(kecil).toEqual([]);
  });

  test("jumlah hex turun dari angka awal", () => {
    const hex = (src.match(/#[0-9a-fA-F]{3,8}\b/g) || []).length;
    expect(hex).toBeLessThan(hexAwal);
  });

  test("tanpa uppercase pada label (label kolom 12/600 tanpa huruf besar)", () => {
    expect(src).not.toMatch(/\buppercase\b/);
  });
});
