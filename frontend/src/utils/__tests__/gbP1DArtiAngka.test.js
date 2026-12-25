// P1-D (X2-A S-4c) — arti teks angka di layar. Tabelnya sama dengan uji server `backend/tests_mem/test_GB_P1D_arti_angka.py`.
import contoh from "./contohAngka.json";
import { parseDecimal, teksBaku, tampilAngka, toDecimalText } from "../decimalInput";
import { moneyText, parseMoney } from "../parseMoney";

const sama = (hasil, harap) => (harap === null ? expect(Number.isNaN(hasil)).toBe(true) : expect(hasil).toBe(harap));

test.each(contoh.teks)("jumlah: %p → %p", (teks, jumlah) => { sama(parseDecimal(teks), jumlah); });
test.each(contoh.teks)("uang: %p", (teks, _jumlah, uang) => { sama(parseMoney(teks), uang); });

test.each(contoh.baku)("teks baku %p = %p, dibaca kembali sama oleh semua pembaca", (angka, teks) => {
  expect(teksBaku(angka)).toBe(teks);
  expect(Number(teks)).toBe(angka);
  expect(parseDecimal(teks)).toBe(angka);
  expect(parseMoney(teks)).toBe(angka);
});
test("teks baku: kosong dan bukan angka = kosong; uang bertiga desimal tidak berubah arti", () => {
  expect([teksBaku(""), teksBaku(null), teksBaku(NaN)]).toEqual(["", "", ""]);
  expect(parseMoney(moneyText("99.125,125"))).toBe(99125.125);
  expect(parseDecimal(moneyText("0,125"))).toBe(0.125);
});
test.each([[1400.5, "1.400,5"], [1250000, "1.250.000"], [1.234, "1,234"], [0.9144, "0,9144"], [-1400.5, "-1.400,5"], [0, "0"]])(
  "tampil %p = %p, dan dibaca kembali sama", (angka, teks) => {
    expect(tampilAngka(angka)).toBe(teks);
    expect(parseDecimal(teks)).toBe(angka);
  });
test("teks isian awal dari angka server (koma, tanpa titik) dibaca kembali sama", () => {
  for (const n of [1.234, 45.125, 1400.5, 1234567.891]) expect(parseDecimal(toDecimalText(n))).toBe(n);
});
