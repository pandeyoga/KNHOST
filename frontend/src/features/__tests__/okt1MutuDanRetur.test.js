/** LN-012 dan C43 — kalimat layar: kain yang mutunya di bawah batas toko, dan batas retur per kiriman. */
import { kalimatBatasMutu } from "../../utils/batasMutu";
import { kalimatKekurangan } from "../orders/soStatusView";
import { fotoMinimal, kalimatDasar, kalimatLewat } from "../sales/retur/batasRetur";

test("kekurangan karena mutu ditulis jumlahnya, tanpa menyebut mutunya", () => {
  const so = { items: [{ product_id: "p1", base_unit: "yard" }], backorders: [{ product_id: "p1", product_name: "Katun Navy", backorder_qty: 50, mutu_tahan: { qty: 50 } }] };
  expect(kalimatKekurangan(so)).toBe("Katun Navy: 50 yard ada di gudang, tetapi mutunya di bawah batas toko ini. Sisanya menunggu barang yang memenuhi.");
  expect(kalimatKekurangan({ ...so, backorders: [{ ...so.backorders[0], mutu_tahan: undefined }] })).toMatch(/menunggu barang masuk/);
  expect(kalimatBatasMutu(0, "yard")).toBe("");
  expect(kalimatKekurangan({ ...so, backorders: [{ ...so.backorders[0], mutu_tahan: { qty: 0, belum_diisi: 50 } }] }))
    .toBe("Katun Navy: 50 yard ada di gudang, tetapi grade-nya belum diisi. Minta gudang atau QC mengisinya. Sisanya menunggu barang yang memenuhi.");
});

const FORM = {
  photo_min: 0, window: { within: true, blocked: false, deadline: "2026-12-31T16:59:59+00:00" },
  rolls: [{ roll_id: "r1", batas_retur: "2026-12-10T16:59:59+00:00", lewat_batas: true }, { roll_id: "r2", batas_retur: "2026-12-31T16:59:59+00:00", lewat_batas: false }],
};

test("diterima bertahap: yang ditegur roll yang sudah lewat, dan fotonya jadi wajib", () => {
  expect(kalimatLewat(FORM, {})).toBe("");
  expect(kalimatLewat(FORM, { r2: {} })).toBe("");
  expect(kalimatLewat(FORM, { r1: {}, r2: {} })).toMatch(/^1 roll yang dipilih sudah lewat batas retur \(10 Des 2026\)\. Tetap bisa diajukan/);
  expect([fotoMinimal(FORM, { r2: {} }), fotoMinimal(FORM, { r1: {} })]).toEqual([0, 1]);
  expect(kalimatLewat({ ...FORM, window: { within: false, deadline: "2026-12-10T16:59:59+00:00" }, rolls: [] }, {})).toMatch(/^Batas retur pesanan ini sudah lewat/);
});

test("dasar tanggalnya disebut", () => {
  const x = { type: "shipment", number: "SJ-1", date: "2026-12-05T03:00:00+00:00" };
  expect(kalimatDasar({ ...x, basis: "diterima" })).toBe("diterima toko 05 Des 2026 (SJ-1)");
  expect(kalimatDasar({ ...x, basis: "berangkat" })).toBe("berangkat 05 Des 2026 (SJ-1), belum ditandai diterima");
  expect(kalimatDasar({ type: "order_field", number: "SO-1", date: x.date })).toBe("tanggal pesanan 05 Des 2026");
});
