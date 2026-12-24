// G2-D — latar pop-up tidak ikut bergeser saat dirender di dalam pembungkus ber-`space-y-*` (jarak antaranak Tailwind).
import fs from "fs";
import path from "path";

const baca = (p) => fs.readFileSync(path.join(__dirname, "../..", p), "utf8");

test("latar pop-up menolak jarak dari pembungkusnya; FormModal dan DetailModal memakai kelas itu", () => {
  const aturan = baca("styles/purchasing.css").match(/^\.modal-overlay \{[^}]*\}/m)[0];
  expect(aturan).toMatch(/margin:\s*0\s*!important/);
  for (const p of ["components/FormModal.jsx", "components/DetailModal.jsx"]) expect(baca(p)).toMatch(/className="modal-overlay kn-modal-overlay /);
});

test("layar HP lama yang tidak dipakai sudah tidak ada", () => {
  for (const p of ["features/pos/mobile/MobilePOS.jsx", "features/pos/mobile/MobileCartSheet.jsx", "components/CustomerPanel.jsx"]) {
    expect(fs.existsSync(path.join(__dirname, "../..", p))).toBe(false);
  }
});
