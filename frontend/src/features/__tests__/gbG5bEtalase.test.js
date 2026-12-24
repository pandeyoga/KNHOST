// Gelombang besar G5-B — etalase sales: titik warna (S16), tiga angka stok (S11), deretan sorotan dengan harga berlaku (S5),
// layar pengelola sorotan, dan Cocokkan Warna.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import TitikWarna, { DeretWarna, hexBarang } from "../../components/TitikWarna";
import StokSales, { bisaPesanDatang, teksPerkiraan } from "../../components/StokSales";
import { DeretanEtalase, hargaKartu } from "../pos/PosHighlightStrips";
import EtalaseView, { masaTayang } from "../catalog/etalase/EtalaseView";
import { geser } from "../catalog/etalase/etalaseApi";
import CocokkanWarnaTab from "../sales/CocokkanWarnaTab";

jest.mock("../../services/apiClient", () => ({
  __esModule: true, API: "/api",
  default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), delete: jest.fn() },
}));
jest.mock("@/services/confirmService", () => ({ askConfirm: () => Promise.resolve(true) }));
jest.mock("../../services/confirmService", () => ({ askConfirm: () => Promise.resolve(true) }));
jest.mock("../../components/EntityScopeBanner", () => ({ __esModule: true, default: () => null }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
Element.prototype.scrollIntoView = () => {};

const api = require("../../services/apiClient").default;
let host; let root;
async function pasang(el) {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(el); });
  await act(async () => { await Promise.resolve(); });
}
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const klik = async (id) => { await act(async () => { q(id).click(); }); await act(async () => { await Promise.resolve(); }); };
beforeEach(() => { ["get", "post", "put", "delete"].forEach((m) => api[m].mockImplementation(() => Promise.resolve({ data: {} }))); });
afterEach(async () => { if (root) await act(async () => { root.unmount(); }); host?.remove(); root = null; });

describe("titik warna", () => {
  test("warna barang sendiri dulu, lalu dari Pustaka Warna; isian tidak sah diabaikan", () => {
    expect(hexBarang({ color_hex: "112233", warna_hex: "#445566" })).toBe("#112233");
    expect(hexBarang({ color_hex: "", warna_hex: "#445566" })).toBe("#445566");
    expect(hexBarang({ color_hex: "merah" })).toBe("");
  });

  test("warna tanpa padanan = titik bergaris putus dengan namanya, bukan warna karangan", async () => {
    await pasang(<><TitikWarna barang={{ color: "Navy", warna_hex: "#1A2B4C" }} testId="ada" /><TitikWarna barang={{ color: "TERRA 12" }} testId="belum" /><TitikWarna barang={{}} testId="kosong" /></>);
    expect(q("ada").style.backgroundColor).toBe("rgb(26, 43, 76)");
    expect(q("belum").className).toMatch(/border-dashed/);
    expect(q("belum").getAttribute("aria-label")).toMatch(/TERRA 12/);
    expect(q("belum").style.backgroundColor).toBe("");
    expect(q("kosong")).toBeNull();
  });

  test("deret kartu: warna kembar sekali, yang sudah diketahui di depan, sisanya jadi +N", async () => {
    const v = [{ id: "1", color: "Terra" }, { id: "2", color: "Navy", warna_hex: "#1A2B4C" }, { id: "3", color: "NAVY", warna_hex: "#1A2B4C" }, { id: "4", color: "Mint" }];
    await pasang(<DeretWarna barang={v} maks={2} testId="deret" />);
    const titik = [...q("deret").querySelectorAll("[role=img]")];
    expect(titik.length).toBe(2);
    expect(titik[0].getAttribute("title")).toMatch(/navy/i);
    expect(q("deret").textContent).toBe("+1");
  });
});

const SALES = {
  pt: ["Kanda"], kota: "bandung", tersedia: { qty: 0, rolls: 0 }, dipesan: { qty: 90 }, akan_datang: { qty: 850, perkiraan: "2027-01-05" },
  per_kota: [{ kota: "bandung", nama: "Bandung", dipilih: true, tersedia: 0, roll: 0, dipesan: 90, akan_datang: 550, perkiraan: "2027-01-10" }],
  kedatangan: [{ sumber: "po", nomor: "PO-2", nama_kota: "Jakarta", perkiraan: "2027-01-05", perkiraan_kasar: false, qty: 400, qty_bebas: 300, qty_terikat: 100 }],
  pt_lain: { tersedia: 1000, akan_datang: 0 }, tidak_bisa_dipesan: 60,
};

describe("tiga angka stok", () => {
  test("Tersedia, Dipesan, Akan datang bebas; rincian per kota dan per kedatangan dibuka saat diminta", async () => {
    await pasang(<StokSales stok={{ sales: SALES, unit: "yard" }} testId="stok" />);
    expect(q("stok-tersedia").textContent).toBe("0 yard");
    expect(q("stok-dipesan").textContent).toBe("90 yard");
    expect(q("stok-datang").textContent).toBe("850 yard");
    expect(q("stok-tertahan").textContent).toMatch(/60 yard/);
    expect(q("stok-pt-lain").textContent).toMatch(/1\.000 yard/);
    expect(q("stok-kedatangan")).toBeNull();
    await klik("stok-rincian");
    expect(q("stok-kota").textContent).toMatch(/Bandung/);
    expect(q("stok-kedatangan").textContent).toMatch(/PO-2/);
    expect(q("stok-kedatangan").textContent).toMatch(/300 yard/);
  });

  test("janji yang sudah lewat disebut terlambat", () => {
    expect(teksPerkiraan("2020-01-05")).toMatch(/^terlambat dari /);
    expect(teksPerkiraan("2099-01-05")).not.toMatch(/terlambat/);
    expect(teksPerkiraan("2099-01-05", true)).toMatch(/^kira-kira /);
    expect(teksPerkiraan("")).toBe("tanggal belum ada");
  });

  test("tombol pesan dari yang akan datang hanya ada bila layar memberi jalannya", async () => {
    const pesan = jest.fn();
    await pasang(<StokSales stok={{ sales: SALES, unit: "yard" }} onPesanDatang={pesan} testId="stok" />);
    await klik("stok-pesan-datang");
    expect(pesan).toHaveBeenCalledTimes(1);
    expect(bisaPesanDatang({ sales: SALES }, 10)).toBe(true);
    expect(bisaPesanDatang({ sales: { ...SALES, tersedia: { qty: 10, rolls: 1 } } }, 10)).toBe(false);
    expect(bisaPesanDatang({ sales: { ...SALES, akan_datang: { qty: 0 } } }, 10)).toBe(false);
    expect(bisaPesanDatang({ sales: null }, 10)).toBe(false);
  });

  test("gagal dimuat = pesan dengan tombol coba lagi, bukan angka nol", async () => {
    const ulang = jest.fn();
    await pasang(<StokSales stok={{ sales: null, galat: "Info stok tidak bisa dimuat.", muatUlang: ulang }} testId="stok" />);
    expect(q("stok-tersedia")).toBeNull();
    await klik("stok-galat-retry");
    expect(ulang).toHaveBeenCalled();
  });
});

describe("deretan etalase", () => {
  const HARGA = { price: 18000, source: "customer", special_price: null, customer_price: 18000, entity_price: 20000, global_price: 21000 };
  test("harga kartu = harga yang berlaku untuk pelanggan, juga di Terlaris", async () => {
    api.get.mockImplementation(() => Promise.resolve({ data: { bagian: [
      { id: "etl_a", jenis: "bagian", nama: "Produk fokus", selesai: "2027-01-31", barang: [{ product_id: "p1", sku: "A", product_name: "Rayon", color: "Navy", warna_hex: "#1A2B4C", price: 20000, harga: HARGA, available_qty: 5, base_unit: "yard", catatan: "Promo" }] },
      { id: "etl_t", jenis: "terlaris", nama: "Produk Terlaris", window_days: 30, barang: [{ product_id: "p1", sku: "A", product_name: "Rayon", price: 20000, harga: HARGA, available_qty: 5, order_count: 4 }] },
    ] } }));
    const tambah = jest.fn();
    await pasang(<DeretanEtalase entityId="ent_ksc" customerId="c1" onAdd={tambah} />);
    expect(api.get).toHaveBeenCalledWith("/api/pos/sections", { params: { entity_id: "ent_ksc", customer_id: "c1" } });
    expect(q("etalase-etl_a").textContent).toMatch(/Produk fokus/);
    expect(q("etalase-etl_a").textContent).toMatch(/Promo/);
    expect(q("pos-best-sellers-harga-p1").textContent).toMatch(/18\.000/);
    expect(q("pos-best-sellers-p1").textContent).toMatch(/4 pesanan/);
    await klik("etalase-etl_a-add-p1");
    expect(tambah.mock.calls[0][0]).toMatchObject({ id: "p1", warna_hex: "#1A2B4C" });
    expect(hargaKartu({ product_id: "x", price: 500 })).toBe(500);
  });
});

const PERMS = { etalase: ["view", "update"], color: ["view", "update"] };
const BAGIAN = [
  { id: "etl_a", jenis: "bagian", nama: "Produk fokus", aktif: true, mulai: "", selesai: "2027-01-31", keadaan: "tampil", jumlah: 2,
    barang: [{ product_id: "p1", nama: "Rayon", sku: "A", color: "Navy", catatan: "", sampai: "" }, { product_id: "p2", nama: "Linen", sku: "B", catatan: "", sampai: "", tidak_tampil: "Belum atau tidak lagi dijual" }] },
  { id: "etl_t", jenis: "terlaris", nama: "Produk Terlaris", aktif: true, keadaan: "tampil", jumlah: 0, barang: [] },
];

describe("layar sorotan etalase", () => {
  beforeEach(() => { api.get.mockImplementation(() => Promise.resolve({ data: { entity_id: "ent_ksc", bagian: BAGIAN, maks_barang: 60, bagian_nyala: true } })); });

  test("masa tayang dan pindah urutan", () => {
    expect(masaTayang({ mulai: "", selesai: "" })).toBe("Selalu");
    expect(masaTayang({ mulai: "2027-01-01", selesai: "" })).toMatch(/^Mulai /);
    expect(geser(["a", "b", "c"], 0, 1)).toEqual(["b", "a", "c"]);
    expect(geser(["a", "b"], 0, -1)).toEqual(["a", "b"]);
  });

  test("naik/turun menyimpan urutan; Terlaris tidak bisa dihapus", async () => {
    await pasang(<EtalaseView currentUser={{ permissions: PERMS }} selectedEntity="ent_ksc" />);
    expect(q("etalase-view").textContent).toMatch(/Produk fokus/);
    expect(q("etalase-hapus-etl_a")).not.toBeNull();
    expect(q("etalase-hapus-etl_t")).toBeNull();
    await klik("etalase-turun-etl_a");
    expect(api.put).toHaveBeenCalledWith("/api/etalase/urutan", { ids: ["etl_t", "etl_a"], entity_id: "ent_ksc" });
  });

  test("form: isi, urutan barang, dan catatan ikut tersimpan", async () => {
    await pasang(<EtalaseView currentUser={{ permissions: PERMS }} selectedEntity="ent_ksc" />);
    await klik("etalase-row-etl_a");
    expect(q("etalase-isi-p2").textContent).toMatch(/tidak lagi dijual/);
    await klik("etalase-isi-naik-p2");
    await act(async () => { q("etalase-form").querySelector('[data-testid$="submit"], button[type=submit]').click(); });
    expect(api.put).toHaveBeenCalledWith("/api/etalase/bagian/etl_a", expect.objectContaining({
      nama: "Produk fokus", barang: [{ product_id: "p2", catatan: "", sampai: "" }, { product_id: "p1", catatan: "", sampai: "" }] }));
  });

  test("tanpa izin ubah hanya melihat; mode semua PT diminta memilih satu PT", async () => {
    await pasang(<EtalaseView currentUser={{ permissions: { etalase: ["view"] } }} selectedEntity="ent_ksc" />);
    expect(q("etalase-buat")).toBeNull();
    expect(q("etalase-turun-etl_a")).toBeNull();
    await act(async () => { root.unmount(); }); host.remove();
    api.get.mockClear();
    await pasang(<EtalaseView currentUser={{ permissions: PERMS }} selectedEntity="all" />);
    expect(api.get).not.toHaveBeenCalled();
    expect(q("etalase-view").textContent).toMatch(/Pilih satu PT/);
  });
});

test("Cocokkan Warna: saran diterima dengan satu klik; tanpa izin ubah saran hanya ditampilkan", async () => {
  const items = [{ nama: "NAVY TUA", kunci: "navy tua", jumlah_barang: 3, contoh: ["Rayon"], hex: "", sumber: "", warna: null, saran: [{ id: "col_1", kode: "N1", nama: "Navy", hex: "#1A2B4C" }] }];
  api.get.mockImplementation(() => Promise.resolve({ data: { items, ringkas: { belum: 1, cocok: 9 } } }));
  const ringkas = jest.fn();
  await pasang(<CocokkanWarnaTab bolehUbah onRingkas={ringkas} />);
  expect(ringkas).toHaveBeenCalledWith({ belum: 1, cocok: 9 });
  await klik("cocok-saran-navy tua-col_1");
  expect(api.post).toHaveBeenCalledWith("/api/color-library/pencocokan", { nama: "NAVY TUA", artikel: "", color_id: "col_1" });
  await act(async () => { root.unmount(); }); host.remove();
  await pasang(<CocokkanWarnaTab />);
  expect(q("cocok-saran-navy tua-col_1")).toBeNull();
  expect(q("cocokkan-warna").textContent).toMatch(/Navy/);
});
