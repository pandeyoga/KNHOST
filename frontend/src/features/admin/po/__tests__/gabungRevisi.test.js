import { gabungRevisi, isianRevisi, pakaiTerbaru } from "../gabungRevisi";

const baris = (id, x = {}) => ({ product_id: id, sku: id.toUpperCase(), product_name: id, quantity: 100, unit: "meter", price: 14000, discount_percent: 0, received_qty: 0, ...x });
const PO = { version: 1, supplier_id: "s1", supplier_name: "A", notes: "", expected_delivery_date: "2026-12-20", items: [baris("a"), baris("b")] };
const kolom = (items, k) => Object.fromEntries(items.map((it) => [it.product_id, it[k]]));

test("yang tidak diubah perevisi memakai nilai terbaru, ketikannya tetap", () => {
  const terbaru = { ...PO, version: 2, notes: "Hasil nego", items: [baris("a", { price: 12500 }), baris("b"), baris("c")] };
  const kini = isianRevisi(PO); kini.items[0].quantity = 120;
  const g = gabungRevisi(PO, terbaru, kini);
  expect([g.isian.notes, g.bentrok]).toEqual(["Hasil nego", []]);
  expect(kolom(g.isian.items, "price")).toEqual({ a: 12500, b: 14000, c: 14000 });
  expect(kolom(g.isian.items, "quantity")).toEqual({ a: 120, b: 100, c: 100 });
});

test("yang diubah dua-duanya disebut dan bisa memakai nilai terbaru tanpa menghapus ketikan lain", () => {
  const terbaru = { ...PO, version: 2, notes: "Dari A", items: [baris("a", { price: 12500 })] };
  const kini = isianRevisi(PO); kini.notes = "Dari B"; kini.items[0] = { ...kini.items[0], price: 13000, quantity: 120 }; kini.items[1].quantity = 50;
  const g = gabungRevisi(PO, terbaru, kini);
  expect(g.bentrok.map((x) => x.field)).toEqual(["notes", "price:a", "baris:b"]);
  expect([g.isian.notes, g.isian.items[0].price, g.isian.items.length]).toEqual(["Dari B", 13000, 2]);
  const p = pakaiTerbaru(terbaru, g.isian, g.bentrok);
  expect([p.notes, p.items.map((x) => [x.product_id, x.price, x.quantity])]).toEqual(["Dari A", [["a", 12500, 120]]]);
});

test("baris yang barangnya sudah datang mengikuti PO, dan yang dihapus di sini tidak kembali diam-diam", () => {
  const terbaru = { ...PO, version: 2, items: [baris("a", { received_qty: 40 }), baris("b")] };
  const kini = isianRevisi(PO); kini.items = [{ ...kini.items[0], quantity: 30 }];
  const g = gabungRevisi(PO, terbaru, kini);
  expect(g.isian.items.map((x) => [x.product_id, x.quantity, x.received_qty])).toEqual([["a", 100, 40]]);
  expect(g.bentrok.map((x) => x.field)).toEqual(["quantity:a"]);
});

test("harga yang tidak tampil tidak dianggap berubah", () => {
  const M = "••••", sembunyi = { ...PO, items: [baris("a", { price: M })] };
  const g = gabungRevisi(sembunyi, { ...sembunyi, version: 2, notes: "x" }, isianRevisi(sembunyi));
  expect([g.bentrok, g.isian.items[0].price]).toEqual([[], M]);
});
