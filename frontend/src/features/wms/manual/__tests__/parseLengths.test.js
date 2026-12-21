// ADAPTASI P1c — isian "panjang per roll" Barang Masuk Manual (spec §6.2: daftar panjang per roll + input cepat
// "N roll × L yd"; koma desimal Indonesia).
import { MAKS_ROLL, parseLengths } from "../parseLengths";

test("koma desimal, koma+spasi & baris baru memisah roll", () => {
  expect(parseLengths("55, 52,5\n48")).toEqual({ lengths: [55, 52.5, 48], error: null });
  expect(parseLengths("52.5; 48")).toEqual({ lengths: [52.5, 48], error: null });
  expect(parseLengths("55 48  50")).toEqual({ lengths: [55, 48, 50], error: null });
});

test("input cepat N × L", () => {
  expect(parseLengths("3 x 55")).toEqual({ lengths: [55, 55, 55], error: null });
  expect(parseLengths("3×55")).toEqual({ lengths: [55, 55, 55], error: null });
  expect(parseLengths("2 X 52,5, 48")).toEqual({ lengths: [52.5, 52.5, 48], error: null });
});

test("input cepat bertulisan roll & satuan (tinjauan P1c 9)", () => {
  expect(parseLengths("3 roll x 55")).toEqual({ lengths: [55, 55, 55], error: null });
  expect(parseLengths("3 x 55 yd")).toEqual({ lengths: [55, 55, 55], error: null });
  expect(parseLengths("2 rolls × 52,5 yard, 48yd")).toEqual({ lengths: [52.5, 52.5, 48], error: null });
  expect(parseLengths("3 rol x 55 yards", { unit: "yard" })).toEqual({ lengths: [55, 55, 55], error: null });
  expect(parseLengths("55 m, 40 meter", { unit: "meter" })).toEqual({ lengths: [55, 40], error: null });
  // satuan yang ditulis harus sama dengan satuan barang — tidak diam-diam dianggap satuan baris
  expect(parseLengths("3 x 55 yd", { unit: "meter" }).error).toMatch(/ditulis dalam yard, tetapi satuan barang ini meter/);
  expect(parseLengths("2 roll").error).toMatch(/"roll" bukan panjang yang sah/);
});

test("kosong = belum ada roll, bukan galat", () => {
  expect(parseLengths("")).toEqual({ lengths: [], error: null });
  expect(parseLengths("  \n ")).toEqual({ lengths: [], error: null });
  expect(parseLengths(null)).toEqual({ lengths: [], error: null });
});

test("0, negatif, dan teks lain ditolak dengan kalimat Indonesia", () => {
  const nol = parseLengths("0");
  expect(nol.lengths).toEqual([]);
  expect(nol.error).toMatch(/harus lebih dari 0/);
  expect(parseLengths("55, -5").error).toMatch(/tidak boleh negatif/);
  expect(parseLengths("55, lima").error).toMatch(/"lima" bukan panjang yang sah/);
  expect(parseLengths("3 x 0").error).toMatch(/harus lebih dari 0/);
  expect(parseLengths("0 x 55").error).toMatch(/minimal 1/);
  expect(parseLengths("x 55").error).toMatch(/bukan panjang yang sah/);
});

test("batas roll satu dokumen", () => {
  expect(parseLengths(`${MAKS_ROLL + 1} x 50`).error).toMatch(new RegExp(`paling banyak ${MAKS_ROLL} roll`));
  expect(parseLengths(`${MAKS_ROLL} x 50`).lengths).toHaveLength(MAKS_ROLL);
});
