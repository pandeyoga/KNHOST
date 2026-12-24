// G1-I (X1-20) — pemilih roll retur beli memisahkan roll varian lain menjadi baris sendiri.
import { pakaiRoll } from "../purchasing/returPerProduk";

jest.mock("../../services/apiClient", () => ({
  __esModule: true, default: { defaults: { headers: { common: {} } } }, API: "/api",
}));

const baris = (product_id, lain = {}) => ({ product_id, quantity: "", price: "", reason: "cacat", condition: "damaged",
  roll_ids: [], rolls: [], claims: {}, ...lain });
const roll = (id, product_id, qty, cost) => ({ roll_id: id, roll_no: id, lot: "L", product_id, qty_remaining: qty, unit_cost: cost });

test("roll varian lain menjadi baris sendiri, qty dan harga tidak tercampur", () => {
  const out = pakaiRoll([baris("A"), baris("Z", { quantity: "5" })], 0, [roll("r1", "A", 50, 20000), roll("r2", "B", 40, 12000)]);
  expect(out.map((x) => [x.product_id, x.quantity, x.price, x.roll_ids])).toEqual([
    ["A", "50", "20000", ["r1"]], ["B", "40", "12000", ["r2"]], ["Z", "5", "", []]]);
  expect(out[1].reason).toBe("cacat");
  expect(Object.keys(out[1].claims)).toEqual(["r2"]);
  expect(out[1].claims.r2.condition).toBe("damaged");
});

test("baris varian yang sudah ada ditambah tanpa roll ganda", () => {
  const awal = pakaiRoll([baris("A")], 0, [roll("r1", "A", 50, 20000), roll("r2", "B", 40, 12000)]);
  const out = pakaiRoll(awal, 0, [roll("r1", "A", 50, 20000), roll("r2", "B", 40, 12000), roll("r3", "B", 10, 12000)]);
  expect(out.map((x) => [x.product_id, x.quantity, x.roll_ids])).toEqual([["A", "50", ["r1"]], ["B", "50", ["r2", "r3"]]]);
});

test("hanya roll varian lain yang dipilih: barisnya pindah ke varian itu", () => {
  const out = pakaiRoll([baris("A", { quantity: "3" })], 0, [roll("r2", "B", 40, 12000)]);
  expect(out.map((x) => [x.product_id, x.quantity])).toEqual([["B", "40"]]);
});

test("satu produk dan pilihan dikosongkan tetap seperti semula", () => {
  const satu = pakaiRoll([baris("A")], 0, [roll("r1", "A", 50, 20000), roll("r4", "A", 10, 30000)]);
  expect(satu).toHaveLength(1);
  expect([satu[0].quantity, satu[0].price]).toEqual(["60", "25000"]);
  const kosong = pakaiRoll(satu, 0, []);
  expect([kosong[0].roll_ids, kosong[0].quantity]).toEqual([[], "60"]);
});
