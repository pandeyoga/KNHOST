// G1-I (X1-18) — kasir komputer meminta harga pelanggan untuk barang yang sedang tampil, bukan hanya 60 pertama.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import axios from "../../../services/apiClient";
import { SalesPortal } from "../SalesPortal";
import { idHargaKatalog } from "../../pos/hargaKartu";

jest.mock("../../../services/apiClient", () => ({ __esModule: true, default: { get: jest.fn() }, API: "/api" }));
jest.mock("../../../components/SiteSelect", () => ({ __esModule: true, default: () => null,
  useSites: () => [{ id: "s1", name: "Rancamalang", city_key: "bandung", city_name: "Bandung" }] }));
jest.mock("../../pos/PosStartGate", () => ({ __esModule: true, default: () => null,
  loadPosCtx: () => ({ site_id: "s1" }), savePosCtx: () => {} }));
jest.mock("../../pos/CheckoutDrawer", () => ({ __esModule: true, default: () => null }));
jest.mock("../../pos/PosHighlightStrips", () => ({ DeretanEtalase: () => null, PosRecommended: () => null }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const barang = Array.from({ length: 70 }, (_, i) => ({ id: `p${i + 1}`, name: `Kain nomor ${i + 1}.`, sku: `S${i + 1}`,
  category: "Batik", color: "Hitam", grade: "A", price: i === 69 ? 0 : 1000, base_unit: "yard", available_qty: 5,
  ...(i === 69 ? { harga_pt_ada: true } : {}) }));

test("barang di luar 60 pertama yang dicari ikut diminta harganya dan harganya tampil di kartu", async () => {
  jest.useFakeTimers();
  axios.get.mockImplementation(async (url, { params } = {}) => {
    if (url.endsWith("/products/katalog")) {   // G5-D — katalog dicari di server
      const items = barang.filter((p) => p.name.includes(params.q || ""));
      return { data: { items, total: items.length, total_varian: items.length, has_more: false } };
    }
    if (!url.endsWith("/customer-prices/quote")) return { data: {} };
    const ids = params.product_ids.split(",");
    const harga = (id) => [id, { price: id === "p70" ? 30000 : 1000, source: "entity" }];
    return { data: { prices: Object.fromEntries(ids.map(harga)) } };
  });
  const pelanggan = { id: "c1", name: "Toko Uji", entity_id: "ent_kanda", addresses: [] };
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host);
  const kosong = () => {};
  await act(async () => { root.render(<SalesPortal data={{ customers: [pelanggan], orders: [] }}
    cart={[]} setCart={kosong} onAdd={kosong} selectedCustomer={pelanggan} setSelectedCustomer={kosong} selectedAddress=""
    setSelectedAddress={kosong} search="nomor 70." setSearch={kosong} selectedEntity="ent_kanda" />); });
  await act(async () => {});
  const kartu = () => host.querySelector('[data-testid^="product-price-"]').textContent;
  expect(kartu()).toBe("Harga mengikuti pelanggan");
  await act(async () => { jest.advanceTimersByTime(500); });
  await act(async () => {});
  expect(kartu()).toContain("30.000");
  jest.useRealTimers();
});

test("kartu yang tampil didahulukan, tanpa kembar, dan jumlahnya dibatasi", () => {
  const grup = Array.from({ length: 400 }, (_, i) => ({ variants: [{ id: `g${i}` }] }));
  expect(idHargaKatalog(grup, 2, ["k1", "g0", undefined])).toEqual(["g0", "g1", "k1"]);
  expect(idHargaKatalog(grup, 400, ["k1"])).toHaveLength(300);
});
