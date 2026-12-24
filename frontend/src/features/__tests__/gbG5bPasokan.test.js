// Gelombang besar G5-B putaran 2 — barang yang akan datang tidak dijanjikan dua kali: layar menulis pembagiannya sebelum
// simpan (dari stok, dari kedatangan, belum ada pasokan) dan yang benar-benar terikat sesudahnya; harga & PT katalog.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import CheckoutDrawer from "../pos/CheckoutDrawer";
import ProductQuickView from "../../components/ProductQuickView";
import StokSales from "../../components/StokSales";
import MobileQuickView from "../sales/mobile/MobileQuickView";
import MobileCatalog from "../sales/mobile/MobileCatalog";
import MobileCart from "../sales/mobile/MobileCart";
import { SalesPortal } from "../sales/SalesPortal";
import PasokanPesanan from "../orders/PasokanPesanan";
import { datangKartu } from "../pos/datangKartu";
import { bagiPasokan, kalimatPasokan, kalimatTerikat } from "../../utils/pasokan";

jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api",
  default: { get: jest.fn(), post: jest.fn(), put: jest.fn(() => Promise.resolve({ data: {} })) } }));
jest.mock("../../components/KNDatePicker", () => () => null);
jest.mock("../../components/ProductGallery", () => ({ __esModule: true, default: () => null, ProductGallery: () => null }));
jest.mock("../crm/picker/TokoPicker", () => () => null);
jest.mock("../pos/CreateCustomerModal", () => () => null);
jest.mock("../../components/StoreCreditBadge", () => () => null);
jest.mock("../pos/SalesTeamEditor", () => ({ SalesTeamEditor: () => null, salesTeamError: () => "", customerDefaultTeam: () => [],
  useSalesTeamRules: () => ({ can_set_team: false }) }));
jest.mock("../pos/CheckoutPaymentDestination", () => () => null);
jest.mock("../../context/EntityScopeContext", () => ({ useEntityScope: () => ({ canWrite: true, writeBlockHint: "" }) }));
jest.mock("../../components/SiteSelect", () => ({ __esModule: true, default: () => null,
  useSites: () => [{ id: "s1", name: "Rancamalang", city_key: "bandung", city_name: "Bandung" }] }));
jest.mock("../pos/PosStartGate", () => ({ __esModule: true, default: () => null, loadPosCtx: () => ({ city: "bandung" }), savePosCtx: () => {} }));
jest.mock("../sales/mobile/MobileCustomerBar", () => ({ __esModule: true, default: () => null, useCreditStatus: () => null }));
const mockTanda = (nama) => ({ entityId }) => <i data-testid={`pt-${nama}`}>{entityId}</i>;
jest.mock("../pos/PosHighlightStrips", () => ({ DeretanEtalase: (p) => mockTanda("sorotan")(p), PosRecommended: (p) => mockTanda("rekomendasi")(p) }));
jest.mock("../pos/ReorderStrip", () => ({ ReorderStrip: (p) => mockTanda("ulang")(p) }));
jest.mock("../pos/PosFBT", () => ({ PosFBT: (p) => mockTanda("bersama")(p) }));

const axios = require("../../services/apiClient").default;
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
Element.prototype.scrollIntoView = () => {};
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const wait = (ms) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const klik = (id) => act(async () => { q(id).click(); });
const ubah = (el, v) => act(async () => {
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set.call(el, v);
  el.dispatchEvent(new Event("input", { bubbles: true }));
});
let root;
const pasang = async (el) => {
  const host = document.createElement("div"); document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(el); });
  await wait(5);
};
beforeEach(() => { axios.get.mockImplementation(async () => ({ data: {} })); axios.post.mockImplementation(async () => ({ data: { lines: [] } })); });
afterEach(async () => { if (root) await act(async () => { root.unmount(); }); root = null; document.body.innerHTML = ""; });

const ANGKA = (tersedia, bebas, tambahan = {}) => ({ pt: ["KSC"], kota: "bandung", tersedia: { qty: tersedia, rolls: 0 }, dipesan: { qty: 0 },
  akan_datang: { qty: bebas, perkiraan: "2099-01-05" }, per_kota: [], kedatangan: [], pt_lain: { tersedia: 0, akan_datang: 0 },
  untuk_makloon: 0, di_gudang: tersedia, tidak_bisa_dipesan: 0, ...tambahan });
const KALIMAT = "400 yard dari kedatangan, 200 yard belum ada pasokannya (perlu dibeli)";

describe("pembagian jumlah yang dipesan", () => {
  test("stok dulu, lalu yang masih bebas dari kedatangan, lalu PT lain; sisanya belum ada pasokannya", () => {
    expect(bagiPasokan(ANGKA(0, 400), 600)).toEqual({ stok: 0, datang: 400, ptLain: 0, kurang: 200 });
    expect(bagiPasokan(ANGKA(100, 400), 80)).toEqual({ stok: 80, datang: 0, ptLain: 0, kurang: 0 });
    expect(bagiPasokan(ANGKA(100, 400, { pt_lain: { tersedia: 50 } }), 600)).toEqual({ stok: 100, datang: 400, ptLain: 50, kurang: 50 });
    expect(kalimatPasokan({ stok: 0, datang: 400, ptLain: 0, kurang: 200 }, "yard")).toBe(KALIMAT);
    expect(kalimatPasokan({ stok: 100, datang: 0, ptLain: 50, kurang: 0 }, "kg")).toBe("100 kg dari stok, 50 kg dari PT lain (diatur Admin Sales)");
  });

  test("sesudah disimpan: yang benar-benar terikat dari jawaban server, juga bila sudah didahului pesanan lain", () => {
    const p = { product_name: "Rayon", unit: "yard", kurang: 600, dari_kedatangan: 400, belum_ada_pasokan: 200, kedatangan: [{ number: "PO-1", eta: "2099-01-05", qty: 400 }] };
    expect(kalimatTerikat([p])).toMatch(/^Rayon: 400 yard dari kedatangan PO-1 \(.+\), 200 yard belum ada pasokannya$/);
    expect(kalimatTerikat([{ ...p, dari_kedatangan: 0, belum_ada_pasokan: 600, kedatangan: [] }])).toBe("Rayon: 600 yard belum ada pasokannya");
    expect(kalimatTerikat([{ ...p, belum_ada_pasokan: 0, kedatangan: [{ number: "PO-1", eta: "2099-01-05", qty: 400, tahap: "periksa_mutu" }] }]))
      .toBe("Rayon: 400 yard dari kedatangan PO-1 (sudah tiba, menunggu periksa mutu)");
    expect(kalimatTerikat([])).toBe("");
    expect(kalimatTerikat(undefined)).toBe("");
  });
});

const BARANG = { id: "p1", name: "Rayon", sku: "R-1", base_unit: "yard", units: ["yard"], price: 100, available_qty: 0, roll_count: 0, lifecycle_status: "active" };
const GRUP = { key: "g1", name: "Rayon", category: "Kain", variants: [BARANG], base: BARANG, isMulti: false };

describe("jendela barang", () => {
  beforeEach(() => axios.get.mockImplementation(async (url) => ({ data: url.includes("/stock/figures/") ? { unit: "yard", sales: ANGKA(0, 400) } : {} })));

  test.each([["komputer", ProductQuickView, "quickview", "quickview-add-button"], ["HP", MobileQuickView, "mobile-quickview", "mobile-quickview-add"]])(
    "%s: diketik melebihi yang bebas = pembagiannya tertulis; tombol kedatangan paling banyak sejumlah yang bebas", async (_, Jendela, awalan, tombol) => {
      const tambah = jest.fn();
      await pasang(<Jendela open group={GRUP} entityId="ent_ksc" customerId="c1" onAdd={tambah} onClose={() => {}} rndEnforcement="off" />);
      const isian = document.querySelector(`[data-testid="${awalan}-qty"], [data-testid="${awalan}-qty-input"], input[type="number"]`);
      await ubah(isian, "600");
      expect(q(`${awalan}-stok-pembagian`).textContent).toBe(`600 yard: ${KALIMAT}.`);
      await klik(`${awalan}-stok-pesan-datang`);
      expect(tambah.mock.calls[0].slice(0, 3)).toEqual([BARANG, 400, "yard"]);
      await klik(tombol);
      expect(Number(tambah.mock.calls[1][1])).toBe(600);
    });
});

test("tiga angka bisa dijumlahkan: yang ditahan untuk makloon dan yang belum bisa dipesan disebut di rinciannya", async () => {
  const sales = ANGKA(200, 0, { dipesan: { qty: 80 }, untuk_makloon: 150, tidak_bisa_dipesan: 70, di_gudang: 500, per_kota: [
    { kota: "bandung", nama: "Bandung", tersedia: 200, dipesan: 80, untuk_makloon: 150, tidak_bisa_dipesan: 70, di_gudang: 500, akan_datang: 0, perkiraan: "" }] });
  await pasang(<StokSales stok={{ sales, unit: "yard" }} testId="stok" rincian />);
  expect(q("stok-tertahan").textContent).toMatch(/Di gudang 500 yard: 200 yard tersedia, 80 yard dipesan, 150 yard ditahan untuk makloon, 70 yard belum bisa dipesan/);
  expect(q("stok-kota").textContent).toMatch(/Tertahan/);
  expect(q("stok-kota").textContent).toMatch(/220 yard.*150 yard untuk makloon/);
});

const PELANGGAN = { id: "c1", name: "Toko Uji", entity_id: "ent_kanda", addresses: [{ id: "a1", label: "Toko", address: "Jl. Braga 1", city: "Bandung", recipient_name: "Bu Rina", phone: "08123456789" }] };

test("checkout: sisa yang belum ada pasokannya tertulis di langkah 2 dan di ringkasan, dan pesanan tetap bisa disimpan", async () => {
  axios.post.mockImplementation(async (url) => ({ data: url.endsWith("/preview-allocation") ? { entity_id: "ent_kanda", entity_name: "Kanda", lines: [
    { product_id: "p1", unit: "yard", requested_qty: 600, own_available: 0, own_incoming: 400, own_atp: 400, primary_mode: "from_incoming",
      breakdown: { from_stock: 0, from_incoming: 400, inter_company: 0, backorder: 200 } }] } : { lines: [] } }));
  axios.get.mockImplementation(async (url) => ({ data: url.endsWith("/customer-prices/quote") ? { prices: { p1: { price: 100, source: "entity" } } } : {} }));
  const kirim = jest.fn();
  await pasang(<CheckoutDrawer open onClose={() => {}} cart={[{ product: BARANG, quantity: 600, unit: "yard" }]} setCart={() => {}} selectedCustomer={PELANGGAN}
    setSelectedCustomer={() => {}} selectedAddress="a1" setSelectedAddress={() => {}} onSubmitOrder={kirim} city="bandung" />);
  await wait(500);
  await klik("checkout-next");
  expect(q("backorder-option-card").textContent).toContain("600 yard belum ada di stok Kanda");
  expect(q("backorder-line-p1").textContent).toBe(`Rayon: ${KALIMAT}`);
  await klik("checkout-next");
  expect(q("checkout-pasokan-p1").textContent).toBe(`Rayon: ${KALIMAT}`);
  await klik("checkout-submit");
  expect(kirim).toHaveBeenCalledWith(expect.objectContaining({ allow_backorder: true }));
});

test("rincian pesanan: Pending dibagi menjadi dari kedatangan yang mana dan yang belum ada pasokannya", async () => {
  const pasokan = [{ product_id: "p1", product_name: "Rayon", unit: "yard", kurang: 600, dari_kedatangan: 400, belum_ada_pasokan: 200,
    kedatangan: [{ source: "po", number: "PO-1", eta: "2099-01-05", qty: 400 }] }];
  axios.get.mockImplementation(async () => ({ data: { id: "so1", pasokan } }));
  await pasang(<PasokanPesanan order={{ id: "so1", has_backorder: true, backorders: [{ product_id: "p1", backorder_qty: 600 }] }} testId="pas" />);
  expect(axios.get).toHaveBeenCalledWith("/api/sales-orders/so1");
  expect(q("pas-p1").textContent).toMatch(/Rayon.*600 yard menunggu/);
  expect(q("pas-p1").textContent).toMatch(/400 yard dari PO-1/);
  expect(q("pas-p1").textContent).toMatch(/200 yard belum ada pasokannya/);
});

test("barang yang sedang diperiksa mutunya tetap milik pesanannya, bukan 'perlu dibeli'", async () => {
  const pasokan = [{ product_id: "p1", product_name: "Rayon", unit: "yard", kurang: 300, dari_kedatangan: 300, belum_ada_pasokan: 0,
    kedatangan: [{ source: "po", number: "PO-1", eta: "", tahap: "periksa_mutu", qty: 300 }] }];
  axios.get.mockImplementation(async () => ({ data: { id: "so1", pasokan } }));
  await pasang(<PasokanPesanan order={{ id: "so1", has_backorder: true, backorders: [{ product_id: "p1", backorder_qty: 300 }] }} testId="pas" />);
  expect(q("pas-p1").textContent).toMatch(/300 yard dari PO-1, sudah tiba, menunggu periksa mutu/);
  expect(q("pas-kosong-p1")).toBeNull();
});

describe("katalog: harga dan PT", () => {
  const barang = Array.from({ length: 70 }, (_, i) => ({ id: `b${i + 1}`, name: `Kain nomor ${i + 1}.`, sku: `S${i + 1}`, category: "Batik",
    color: "Hitam", grade: "A", price: 1000, base_unit: "yard", available_qty: 5 }));
  // G5-D — kartu datang dari server per halaman (dulu dari daftar barang di dasbor), jadi tiruannya juga per halaman.
  const halaman = ({ page = 1, page_size: n = 20 }) => ({ items: barang.slice((page - 1) * n, page * n), total: barang.length, has_more: page * n < barang.length });
  const harga = () => axios.get.mockImplementation(async (url, { params } = {}) => ({ data: url.endsWith("/customer-prices/quote")
    ? { prices: Object.fromEntries(params.product_ids.split(",").map((id) => [id, { price: 30000, source: "customer" }])) }
    : url.endsWith("/products/katalog") ? halaman(params) : {} }));

  test("HP: tidak ada kartu yang tampil dengan harga umum, juga sesudah 'Muat lebih banyak'", async () => {
    harga();
    await pasang(<MobileCatalog data={{ products: barang }} onAdd={() => {}} entityId="all" cart={[]} selectedCustomer={PELANGGAN} city="bandung" />);
    const kartu = () => [...document.querySelectorAll('[data-testid^="mobile-product-price-"]')];
    await wait(520);
    const awal = kartu().length;
    expect(awal).toBeGreaterThan(0);
    expect(kartu().filter((k) => !k.textContent.includes("30.000"))).toEqual([]);
    while (q("mobile-catalog-load-more")) { await klik("mobile-catalog-load-more"); await wait(520); }
    expect(kartu().length).toBe(70);
    expect(kartu().filter((k) => !k.textContent.includes("30.000"))).toEqual([]);
    ["sorotan", "rekomendasi"].forEach((n) => expect(q(`pt-${n}`).textContent).toBe("ent_kanda"));
    axios.get.mock.calls.filter(([u]) => /site-stock|quote|products\/katalog$/.test(u)).forEach(([, o]) => expect(o.params.entity_id).toBe("ent_kanda"));
  });

  test("komputer & keranjang HP: 'Semua PT' memakai PT pelanggan di semua deretan", async () => {
    harga();
    const kosong = () => {};
    await pasang(<><SalesPortal data={{ products: barang, customers: [PELANGGAN], orders: [] }} cart={[]} setCart={kosong} onAdd={kosong} selectedCustomer={PELANGGAN}
      setSelectedCustomer={kosong} selectedAddress="" setSelectedAddress={kosong} search="" setSearch={kosong} selectedEntity="all" />
      <MobileCart cart={[{ product: BARANG, quantity: 1, unit: "yard" }]} setCart={kosong} onAdd={kosong} selectedCustomer={PELANGGAN} setSelectedCustomer={kosong}
        setSelectedAddress={kosong} customers={[PELANGGAN]} entityId="all" /></>);
    ["sorotan", "rekomendasi", "ulang", "bersama"].forEach((n) => expect([n, q(`pt-${n}`).textContent]).toEqual([n, "ent_kanda"]));
  });

  test("'Semua PT': kartu menulis yang akan datang di PT pelanggan, bukan jumlah grup", async () => {
    const kosong = () => {}, BEBAS = { ent_ksc: 400, ent_kanda: 700 };
    axios.get.mockImplementation(async (url, { params } = {}) => ({ data: url.endsWith("/products/katalog") ? { total: 1, has_more: false, items: [
      { ...BARANG, incoming_restock_qty: 1100, ...(params.entity_id ? { entity_incoming_free_qty: BEBAS[params.entity_id] } : {}) }] } : {} }));
    await pasang(<><SalesPortal data={{ products: [], customers: [PELANGGAN], orders: [] }} cart={[]} setCart={kosong} onAdd={kosong} selectedCustomer={PELANGGAN}
      setSelectedCustomer={kosong} selectedAddress="" setSelectedAddress={kosong} search="" setSearch={kosong} selectedEntity="all" />
      <MobileCatalog data={{ products: [] }} onAdd={kosong} entityId="all" cart={[]} selectedCustomer={PELANGGAN} city="bandung" /></>);
    await wait(520);
    ["product-incoming-restock-p1", "mobile-product-incoming-restock-p1"].forEach((id) => expect([id, q(id)?.textContent]).toEqual([id, "Akan datang, masih bebas: 700 yard"]));
  });

  test("varian gabungan (grade disembunyikan) menjumlah yang akan datang di semua anggotanya", () => {
    const [a, b] = [{ id: "a", entity_incoming_free_qty: 300 }, { id: "b", entity_incoming_free_qty: 120.5 }];
    expect(datangKartu({ variants: [{ ...a, merged_members: [a, b] }, { id: "c", entity_incoming_free_qty: 0, incoming_restock_qty: 900 }] })).toBe(420.5);
    expect(datangKartu({ variants: [{ id: "c", incoming_restock_qty: 1100 }] })).toBe(1100);
  });
});
