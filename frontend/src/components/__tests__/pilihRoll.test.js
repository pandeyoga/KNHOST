/** PP-17 — kain yang mutunya di bawah grade kodenya: satu kalimat di semua layar, di luar "Tersedia", dan kartunya tidak menulis "Habis". */
import { gabungPilihRoll, kalimatPilihRoll } from "../PilihRoll";
import { figuresForGroup } from "../StockFigures";

const B = (qty, rolls) => ({ qty, rolls, grades: [{ grade: "B", qty, rolls }] });
const angka = (qty, lain) => ({ qty, rolls: 2, state: qty > 0 ? "rendah" : "pilih_roll", pilih_roll: lain });
const barang = (qty, lain) => ({ variants: [{ id: "a", stock_figures: { unit: "yard", low_stock_qty: 100, local: angka(qty, lain), global: angka(qty, lain) } }] });

test("kalimatnya menyebut jumlah, grade, dan caranya", () => {
  expect(kalimatPilihRoll(B(70, 2), "yard")).toBe("70 yard grade B, dipesan dengan memilih rollnya");
  expect(kalimatPilihRoll({ qty: 85, rolls: 3, grades: [...B(70, 2).grades, { grade: "BS", qty: 15, rolls: 1 }] }, "yard"))
    .toBe("70 yard grade B, dipesan dengan memilih rollnya. 15 yard BS, dijual lewat pesanan BS");
  expect(kalimatPilihRoll({ qty: 70, rolls: 2 }, "yard")).toBe("70 yard lagi, dipesan dengan memilih rollnya");   // tidak boleh melihat mutu
  expect([undefined, {}, { qty: 0 }].map((x) => kalimatPilihRoll(x, "yard"))).toEqual(["", "", ""]);
  expect(gabungPilihRoll([B(45, 1), null, B(25, 1)])).toEqual(B(70, 2));
});

test("kartu kasir: 90 tersedia dan 70 disebut terpisah; tinggal B = pilih rollnya, bukan habis", () => {
  const ab = figuresForGroup(barang(90, B(70, 2)));
  expect([ab.local.qty, ab.global.qty, ab.global.pilih_roll.qty, ab.badge.key]).toEqual([90, 90, 70, "rendah"]);
  expect(figuresForGroup(barang(0, B(70, 2))).badge).toMatchObject({ key: "pilih_roll", text: "Pilih rollnya" });
  const kota = figuresForGroup(barang(90, B(70, 2)), { siteStock: { a: { own_qty: 0, rolls: 0, pilih_roll: B(25, 1) } }, siteName: "Bandung" });
  expect([kota.local.qty, kota.local.pilih_roll.qty, kota.badge.key]).toEqual([0, 25, "pilih_roll"]);
});
