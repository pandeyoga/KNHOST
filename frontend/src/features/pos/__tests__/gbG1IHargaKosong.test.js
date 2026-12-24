// G1-I (X1-18) — barang tanpa harga jual dikatakan di keranjang (kasir komputer & HP memakai checkout yang sama).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { HargaKosongNotice, barangTanpaHarga } from "../HargaKosongNotice";
import { PosProductCard } from "../PosProductCard";
import { MobileProductCard } from "../mobile/MobileProductCard";
import { groupByTemplate } from "../../../utils/variants";

jest.mock("../../../services/apiClient", () => ({ __esModule: true, default: { get: jest.fn() }, API: "/api" }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const baris = (id, nama, extra = {}) => ({ product: { id, name: nama, price: 0 }, quantity: 10, ...extra });
async function render(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => { root.render(el); });
  return host;
}

test("hanya harga yang sudah dimuat dan nol yang dihitung; sample, harga tersamar, dan sakelar PT tidak", () => {
  const cart = [baris("a", "Kain A"), baris("b", "Kain B"), baris("c", "Kain C", { is_sample: true }), baris("d", "Kain D"), baris("e", "Kain E")];
  const harga = { a: { price: 0 }, b: { price: 15000 }, c: { price: 0 }, d: { price: "••••" } };   // e belum dimuat
  expect(barangTanpaHarga(cart, harga, {}).map((x) => x.product.id)).toEqual(["a"]);
  expect(barangTanpaHarga(cart, harga, { sales: { boleh_harga_nol: true } })).toEqual([]);
  expect(barangTanpaHarga(cart, harga, { sales: { boleh_harga_nol: false } })).toHaveLength(1);
});

test("pemberitahuan menyebut nama barang dan jalan keluarnya", async () => {
  const host = await render(<HargaKosongNotice items={[baris("a", "Kain A"), baris("b", "Kain B")]} />);
  const el = host.querySelector('[data-testid="checkout-harga-kosong"]');
  expect(el.textContent).toContain("Harga Kain A, Kain B belum ditetapkan. Minta MD mengisi harganya dulu");
  expect((await render(<HargaKosongNotice items={[]} />)).innerHTML).toBe("");
});

test("kartu produk komputer dan HP menulis 'Harga belum ditetapkan', bukan Rp0", async () => {
  const [tanpa] = groupByTemplate([{ id: "p1", name: "Kain Baru", price: 0, available_qty: 10, base_unit: "yard" }]);
  const [ada] = groupByTemplate([{ id: "p2", name: "Kain Lama", price: 20000, available_qty: 10, base_unit: "yard" }]);
  for (const [Kartu, id] of [[PosProductCard, "product-price-"], [MobileProductCard, "mobile-product-price-"]]) {
    const a = (await render(<Kartu group={tanpa} onOpen={() => {}} />)).querySelector(`[data-testid="${id}p1"]`);
    expect(a.textContent).toBe("Harga belum ditetapkan");
    const b = (await render(<Kartu group={ada} onOpen={() => {}} />)).querySelector(`[data-testid="${id}p2"]`);
    expect(b.textContent).toContain("20.000");
  }
});

test("harga umum nol tetapi harga PT ada: kartu tidak menulis 'belum ditetapkan'", async () => {
  const kain = (id, warna, extra = {}) => ({ id, template_id: "t1", name: `Kain ${warna}`, color: warna, grade: "A", price: 0,
    available_qty: 10, base_unit: "yard", ...extra });
  const [grup] = groupByTemplate([kain("p1", "Hitam", { harga_pt_ada: true }), kain("p2", "Putih")]);
  for (const [Kartu, id] of [[PosProductCard, "product-price-"], [MobileProductCard, "mobile-product-price-"]]) {
    const baca = async (specialMap) => (await render(<Kartu group={grup} onOpen={() => {}} specialMap={specialMap} />))
      .querySelector(`[data-testid^="${id}"]`).textContent;
    expect(await baca({})).toBe("Harga mengikuti pelanggan");
    // Pelanggan dipilih: harga yang diketahui tampil walau satu varian lain belum berharga.
    const isi = await baca({ p1: { price: 30000 }, p2: { price: 0 } });
    expect(isi).toContain("30.000");
    expect(isi).not.toMatch(/Rp\s?0/);
  }
});
