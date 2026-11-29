// G1-C T7 (12-IZ-03) — aksi di tempat Meja Admin Sales menurut izin: server mengirim `verify` / `fulfill` / `release` / `print`;
// layar menukarnya menjadi navigasi ("Buka", `open`) bila izin yang dibutuhkan endpoint-nya tidak dipegang — bukan dialog
// yang berujung 403. Izin = pemeriksaan server:
//   verify  → pratinjau `order.view` + `review-release` `order.confirm` + (aksi periksa) `order.verify`
//   fulfill → `fulfillment-plan` `order.confirm` + pemilihan sumber `internal_request.convert`
//   release → `order.confirm`
//   print   → `document.print` + izin lihat modul dokumen yang dicetak (`order.view`, `wms.view`)
import { adminSalesQueues, inPlaceAdminSales } from "../sales_admin/deskRowActions";

const baris = (kind, extra = {}) => ({ ref_type: "sales_order", ref_id: "so1", number: "SO-1", title: "Toko", value: 1,
  action: "Periksa & lepas", action_kind: kind, ...extra });
const antrean = (id, kind) => [{ id, rows: [baris(kind)] }];
const aksi = (id, kind, perms) => adminSalesQueues(antrean(id, kind), perms)[0].rows[0];

const SEMUA = { order: ["view", "confirm", "verify"], internal_request: ["convert"], document: ["view", "print"], wms: ["view"] };

test("dengan semua izin aksi di tempat tidak diubah", () => {
  expect(aksi("perlu_verifikasi", "verify", SEMUA).action_kind).toBe("verify");
  expect(aksi("perlu_dipenuhi", "fulfill", SEMUA).action_kind).toBe("fulfill");
  expect(aksi("siap_dikonfirmasi", "release", SEMUA).action_kind).toBe("release");
  expect(aksi("siap_cetak_dokumen", "print", SEMUA).action_kind).toBe("print");
});

test("verify: tanpa order.verify, order.confirm, atau order.view → navigasi lama (open) berlabel Buka", () => {
  for (const hilang of ["verify", "confirm", "view"]) {
    const perms = { ...SEMUA, order: SEMUA.order.filter((a) => a !== hilang) };
    const r = aksi("perlu_verifikasi", "verify", perms);
    expect(r.action_kind).toBe("open");
    expect(r.action).toBe("Buka");
    expect(inPlaceAdminSales(r)).toBe(false);
  }
});

test("fulfill: tanpa internal_request.convert atau order.confirm → open", () => {
  expect(aksi("perlu_dipenuhi", "fulfill", { ...SEMUA, internal_request: [] }).action_kind).toBe("open");
  expect(aksi("perlu_dipenuhi", "fulfill", { ...SEMUA, order: ["view"] }).action_kind).toBe("open");
});

test("release: tanpa order.confirm → open; print: tanpa document.print atau order.view → open", () => {
  expect(aksi("siap_dikonfirmasi", "release", { order: ["view"] }).action_kind).toBe("open");
  expect(aksi("siap_cetak_dokumen", "print", { ...SEMUA, document: ["view"] }).action_kind).toBe("open");
  expect(aksi("siap_cetak_dokumen", "print", { ...SEMUA, order: ["confirm"] }).action_kind).toBe("open");
  // G1-fix (Z-M) — tanpa `wms.view` pop-up cetak tetap terbuka: Faktur Komersial & Rekap Pengiriman = modul pesanan;
  // Surat Pengambilan (modul wms) disaring per baris di pop-up (`RelatedDocsPanel`). Dulu → "open".
  expect(aksi("siap_cetak_dokumen", "print", { ...SEMUA, wms: [] }).action_kind).toBe("print");
});

test("tanda bintang (admin) memenuhi semua izin; aksi lain Meja gelombang 2 tidak terganggu", () => {
  const admin = { order: ["*"], internal_request: ["*"], document: ["*"], sales_force: ["*"] };
  expect(aksi("perlu_verifikasi", "verify", admin).action_kind).toBe("verify");
  expect(adminSalesQueues(antrean("pelanggan_tanpa_sales", "open"), { sales_force: ["assign"] })[0].rows[0].action_kind).toBe("assign_sales");
  const lain = adminSalesQueues([{ id: "menunggu_manajer", rows: [baris("open")] }], {})[0].rows[0];
  expect(lain.action_kind).toBe("view");
});

test("masukan bukan larik / tanpa izin sama sekali tidak melempar galat", () => {
  expect(adminSalesQueues(undefined, {})).toEqual([]);
  expect(aksi("perlu_verifikasi", "verify", undefined).action_kind).toBe("open");
});
