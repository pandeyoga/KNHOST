// G1-H (tinjauan 2) — layar pesanan khusus menampilkan nilai yang berlaku (sama dengan pesanan penjualannya), laba berlabel
// jelas, tombol PR per barang, dan alasan pemasok di halaman permintaan pembelian.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import axios from "../../../services/apiClient";
import SpecialOrderFulfillmentPanel from "../SpecialOrderFulfillmentPanel";
import SpecialOrderPricingPanel from "../SpecialOrderPricingPanel";
import SpecialOrderItemsPanel from "../SpecialOrderItemsPanel";
import { SpecialOrderInfoPanels } from "../SpecialOrderInfoPanels";
import SpecialOrderPreview from "../../documents/preview/bodies/SpecialOrderPreview";
import SpecialOrders from "../SpecialOrders";
import { MobileSpecialOrderDetail } from "../mobile/MobileSalesFlows";
import { AlasanPemasok, denganPeringatan } from "../../purchasing/PemasokPesananKhusus";

jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: jest.fn(), post: jest.fn() } }));
jest.mock("../../../context/EntityScopeContext", () => ({ __esModule: true, useEntityScope: () => ({ entities: [] }) }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const barang = (n, status, isi) => ({ item_id: `i${n}`, line_no: n, description: `Kain ${n}`, unit: "yard", status, keterangan: "", ...isi });
const NILAI = { dari_so: true, subtotal: 2216000, ppn_amount: 243760, ppn_mode: "excluded", adjustment_amount: 0, grand_total: 2459760, grand_total_before: 2775000,
  keterangan: "Termasuk PPN Rp 243.760. Semula Rp 2.775.000", baris: [
    barang(1, "ditutup", { quantity: 88.64, quantity_awal: 100, line_total: 2216000, unit_price: 25000, keterangan: "Sisa ditutup, semula 100 yard" }),
    barang(2, "batal", { quantity: 0, quantity_awal: 40, line_total: 0, keterangan: "Batal, semula 40 yard" })] };
const harga = (n, isi) => ({ item_id: `i${n}`, line_no: n, description: `Kain ${n}`, quantity: 100, unit: "yard", base_unit: "yard", total: 2500000, price_per_unit: 25000,
  final_unit_price: 25000, cost_kind: "beli", cost_price: 20000, margin_actual_pct: 25, loss: false, comparator_unit_price: 26000, basis: "pic", ...isi });
const OD = { id: "o1", number: "SORD-1", status: "in_production", title: "Seragam", customer_decision: "acc", total_amount: 2500000, nilai: NILAI, chain: { pricing: { locked: true } },
  custom_item: { description: "Seragam", quantity: 100, unit: "yard" }, pricing: { locked: true },
  items: [{ id: "i1", line_no: 1, description: "Kain 1", quantity: 100, unit: "yard", status: "active" }, { id: "i2", line_no: 2, description: "Kain 2", quantity: 40, unit: "yard", status: "cancelled" }] };
const pengguna = { permissions: { od_pricing: ["view_cost"], order: ["update"] } };
let root;
async function pasang(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(el); });
  await act(async () => { await new Promise((r) => setTimeout(r, 400)); });
}
afterEach(() => { act(() => root?.unmount()); root = null; document.body.innerHTML = ""; jest.clearAllMocks(); });

test("rincian: jumlah, nilai, dan keterangan mengikuti hitungan server; barang batal tidak dijumlah", async () => {
  await pasang(<><SpecialOrderInfoPanels order={OD} /><SpecialOrderItemsPanel order={OD} /></>);
  expect(q("special-order-item-1").textContent).toContain("88,64 yard");
  expect(q("special-order-item-1").textContent).not.toContain("100 yard ·");
  expect(q("od-item-total").textContent).toContain("2.459.760");
  expect(q("od-item-total-note").textContent).toContain("Semula Rp 2.775.000");
});

test("daftar barang: nilai tiap barang, yang batal dan yang ditutup berketerangan", async () => {
  await pasang(<SpecialOrderItemsPanel order={OD} />);
  expect(q("special-order-item-1-value").textContent).toContain("2.216.000");
  expect(q("special-order-item-1-value").textContent).toContain("Sisa ditutup");
  expect(q("special-order-item-2-value").textContent).toBe("Batal, semula 40 yard");
});

test("pratinjau: barang batal bertanda, nilai baris terisi, totalnya sama dengan pesanan penjualan", async () => {
  await pasang(<SpecialOrderPreview doc={OD} currentUser={{}} />);
  const isi = q("doc-preview-special-order").textContent;
  expect(isi).toContain("Batal");
  expect(isi).toContain("2.216.000");
  expect(isi).toContain("243.760");
  expect(isi).toContain("2.459.760");
  expect(isi).not.toContain("2.500.000");
});

test("panel harga: jumlah dan total yang berlaku; laba perkiraan dan laba nyata berlabel", async () => {
  axios.get.mockResolvedValue({ data: { mode: "items", locked: true, total: 5000000, items: [harga(1, { cost_at_lock: { cost_kind: "makloon", cost_price: 17000 } })],
    actual_profit: { revenue: 2216000, cogs: 1800000, profit: 416000, pct: 23.11 } } });
  await pasang(<SpecialOrderPricingPanel order={OD} currentUser={pengguna} />);
  expect(q("od-price-item-qty-1").textContent).toContain("88,64");
  expect(q("od-price-item-total-1").textContent).toContain("2.216.000");
  expect(q("od-price-items-total").textContent).toContain("2.459.760");
  expect(q("od-price-item-row-1").textContent).toContain("Perkiraan laba 25%");
  expect(q("od-price-cost-ganti").textContent).toContain("Mengikuti harga beli di PO (saat dikunci Rp 17.000)");
  expect(q("od-actual-profit").textContent).toContain("Laba nyata Rp 416.000");
  expect(q("od-actual-profit").textContent).not.toMatch(/ongkir/i);
});

test("laba nyata menyebut ongkir yang ditanggung KN", async () => {
  axios.get.mockResolvedValue({ data: { mode: "items", locked: true, total: 5000000, items: [harga(1)],
    actual_profit: { revenue: 2216000, cogs: 1800000, ongkir: 150000, profit: 266000, pct: 14.78 } } });
  await pasang(<SpecialOrderPricingPanel order={OD} currentUser={pengguna} />);
  expect(q("od-actual-profit").textContent).toMatch(/Laba nyata Rp 266\.000.*HPP barang yang sudah dikirim Rp 1\.800\.000 dan ongkir yang ditanggung KN Rp 150\.000/);
  expect(q("od-actual-profit").textContent).not.toMatch(/belum ditagih/);
});

test("laba nyata menyebut ongkir yang belum ditagih ke pelanggan", async () => {
  axios.get.mockResolvedValue({ data: { mode: "items", locked: true, total: 5000000, items: [harga(1)],
    actual_profit: { revenue: 2216000, cogs: 1800000, ongkir: 150000, ongkir_belum_ditagih: 120000, profit: 266000, pct: 14.78 } } });
  await pasang(<SpecialOrderPricingPanel order={OD} currentUser={pengguna} />);
  expect(q("od-actual-profit").textContent).toMatch(/ongkir yang ditanggung KN Rp 150\.000 \(Rp 120\.000 belum ditagih ke pelanggan\)\. Retur belum dihitung/);
});

test("panel harga: tanpa izin biaya tidak ada laba", async () => {
  axios.get.mockResolvedValue({ data: { mode: "items", locked: true, total: 2500000, items: [harga(1)], actual_profit: { profit: 1, pct: 1 } } });
  await pasang(<SpecialOrderPricingPanel order={OD} currentUser={{ permissions: {} }} />);
  expect(document.body.textContent).not.toMatch(/laba/i);
});

test("tombol Buat PR per barang: hanya barang yang belum punya PR, dan mengirim barangnya", async () => {
  const need = (key, isi) => ({ key, line_no: 1, description: key, quantity: 1, unit: "yard", route: "purchase", source_mode: "makloon", status: "blocked", blockers: ["Tekan Buat PR"],
    warnings: [], docs: [], active_docs: [], history_docs: [], state: {}, ...isi });
  const data = { can: { create_pr: true }, items: [need("a", { can_create_pr: true }), need("b", { can_create_pr: false })] };
  axios.get.mockResolvedValue({ data });
  axios.post.mockResolvedValue({ data: {} });
  await pasang(<SpecialOrderFulfillmentPanel order={{ ...OD, linked_pr_id: "pr-lain" }} />);
  expect(q("od-ful-create-pr-b")).toBeNull();
  await act(async () => { q("od-ful-create-pr-a").click(); });
  expect(axios.post).toHaveBeenCalledWith("/api/special-orders/o1/create-pr", { item_key: "a", submit_now: true });
});

test("alasan pemasok hanya untuk PR pesanan khusus; peringatan ikut tampil", async () => {
  await pasang(<><AlasanPemasok prs={[{ source: "manual" }]} value="" onChange={() => {}} testId="biasa" />
    <AlasanPemasok prs={[{ source: "manual", special_order_ids: ["o1"] }]} value="" onChange={() => {}} testId="khusus" /></>);
  expect(q("biasa")).toBeNull();
  expect(q("khusus")).not.toBeNull();
  expect(denganPeringatan("Jadi PO-1.", { warnings: ["Lewat tenggat."] })).toBe("Jadi PO-1. Perhatikan: Lewat tenggat.");
  expect(denganPeringatan("Jadi PO-1.", {})).toBe("Jadi PO-1.");
});

test("daftar dan HP: jumlah, nilai, dan total memakai yang berlaku, bukan nilai awal atau total saat dikunci", async () => {
  const od = { ...OD, custom_item: { ...OD.custom_item, target_price: 60000 }, chain: { phases: [], pricing: { locked: true, unit: "yard", price_per_unit: 25000, total: 2500000 } } };
  axios.get.mockImplementation((u) => Promise.resolve({ data: /special-orders\/o1/.test(u) ? od : { items: [od], total: 1, by_status: {} } }));
  await pasang(<><SpecialOrders currentUser={{}} /><MobileSpecialOrderDetail id="o1" onBack={() => {}} /></>);
  const baris = q("special-order-row-o1").textContent;
  expect(q("special-order-total-o1").textContent).toContain("2.459.760");
  expect(baris).toContain("88,64 yard");
  expect(baris.replace(/\u00a0/g, " ")).toContain("Semula Rp 2.775.000");
  expect(baris).not.toContain("PPN");
  expect(baris).not.toContain("2.500.000");
  expect(q("m-od-item-0-value").textContent).toContain("2.216.000");
  expect(q("m-od-final-price").textContent).toContain("total Rp 2.216.000".replace(" 2", "\u00a02"));
});
