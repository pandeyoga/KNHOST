// PP-07 — revisi PO dan Kontrak Pembelian: harga, diskon, dan dasar PPN satu paket; ketikan orang tidak ditimpa; kontrak berharga jual dipastikan dulu.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockApi = { get: jest.fn(), post: jest.fn() };
jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api",
  default: { get: (...a) => mockApi.get(...a), post: (...a) => mockApi.post(...a), defaults: { headers: { common: {} } } } }));
jest.mock("../../components/KNSelect", () => ({ __esModule: true, default: ({ options = [], value, onValueChange, disabled, "data-testid": id }) => (
  <select data-testid={id} value={value} disabled={disabled} onChange={(e) => onValueChange(e.target.value)}><option value="" />{options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>) }));
jest.mock("../../components/SiteSelect", () => ({ __esModule: true, default: ({ testId }) => <span data-testid={testId} /> }));
jest.mock("../../components/ProductSelect", () => ({ __esModule: true,
  default: ({ onSelect, triggerTestId }) => <button type="button" data-testid={triggerTestId} onClick={() => onSelect({ id: "p3", sku: "K-3", name: "Kain 3", base_unit: "yard" })} /> }));

import POAmendModal from "../admin/po/POAmendModal";
import BlanketPOCreateModal from "../purchasing/BlanketPOCreateModal";
import BlanketPODetailPanel from "../purchasing/BlanketPODetailPanel";
import { kalimatLangkah } from "../admin/po/hargaBeli";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const angka = (id) => q(id).value.replace(/\D/g, "");
const tunggu = async () => { for (let i = 0; i < 12; i += 1) await act(async () => { await Promise.resolve(); }); };
let akar = [];
async function pasang(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const r = createRoot(host); akar.push(r);
  await act(async () => { r.render(el); }); await tunggu();
}
const klik = async (id) => { await act(async () => { q(id).click(); }); await tunggu(); };
const isi = async (id, v) => {
  const el = q(id); const K = el.tagName === "SELECT" ? window.HTMLSelectElement : el.tagName === "TEXTAREA" ? window.HTMLTextAreaElement : window.HTMLInputElement;
  await act(async () => { Object.getOwnPropertyDescriptor(K.prototype, "value").set.call(el, v); el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true })); });
  await tunggu();
};
// Pemasok s1: 111.000 sudah termasuk PPN, diskon 10%. Pemasok s2: 80.000 belum termasuk PPN, tanpa diskon.
const cari = (p) => {
  const [asli, ppn, diskon] = p.supplier_id === "s2" ? [80000, false, 0] : [111000, true, 10];
  const minta = p.termasuk_ppn ?? ppn;
  return { price: minta === ppn ? asli : minta ? Math.round(asli * 1.11) : Math.round(asli / 1.11), unit: p.unit, source: "last_po", source_label: "harga terakhir", source_ref: "KSC/PO-1", source_price: asli, source_unit: "yard",
    discount_percent: diskon, price_includes_ppn: minta, source_includes_ppn: ppn, ppn_default: false,
    open_requests: p.product_id === "p3" ? [{ id: "pr7", number: "PR-7", line_no: 1, product_id: "p3", sku: "K-3", sisa: 60, unit: "yard" }] : [] };
};
const PEMASOK = [{ id: "s1", code: "S1", name: "Lama" }, { id: "s2", code: "S2", name: "Baru" }];
const PO = { id: "po1", po_number: "PO-1", status: "pending", version: 1, supplier_id: "s1", supplier_name: "Lama", entity_id: "ent_ksc", ppn_mode: "included", order_discount_percent: 2,
  items: [{ product_id: "p1", sku: "K-1", product_name: "Kain 1", quantity: 100, unit: "yard", price: 111000, discount_percent: 10, price_source: "last_po" },
    { product_id: "p2", sku: "K-2", product_name: "Kain 2", quantity: 10, unit: "yard", price: 7000, discount_percent: 5, price_source: "manual" }] };
let kontrak; let pajak = {};
beforeEach(() => {
  pajak = {};
  window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} });
  mockApi.get.mockImplementation((u, c) => Promise.resolve({ data: u.endsWith("/suppliers") ? PEMASOK : u.endsWith("/resolve-sourcing") ? cari(c.params) : u.endsWith("/supplier-tax") ? pajak[c.params.supplier_id] || {} : u.endsWith("/warehouses") ? [{ id: "w1", name: "Gudang" }]
    : u.endsWith("/purchase-orders/k1") ? kontrak : u.endsWith("/purchase-orders/po1/price-without-ppn") ? { items: [{ product_id: "p1", before: 111000, after: 100000 }, { product_id: "p2", before: 7000, after: 6306.31 }] } : u.endsWith("/payment-terms") ? [] : {} }));
  mockApi.post.mockResolvedValue({ data: { id: "k9", po_number: "K-9" } });
});
afterEach(async () => { for (const r of akar) await act(async () => { r.unmount(); }); akar = []; document.body.innerHTML = ""; jest.clearAllMocks(); });

test("revisi, ganti pemasok: harga dan diskon pemasok lama diganti di dasar PPN PO-nya; ketikan orang tetap; kembali = seperti semula", async () => {
  const kirim = jest.fn();
  await pasang(<POAmendModal po={PO} suppliers={PEMASOK} onSubmit={kirim} onClose={() => {}} />);
  expect(q("po-amend-price-incl").value).toBe("yes");   // PO lama tanpa tanda: dari hitungan pajaknya
  await isi("po-amend-supplier-select", "s2");
  expect([angka("po-amend-item-price-0"), q("po-amend-item-disc-0").value]).toEqual(["88800", "0"]);   // 80.000 belum → 88.800 sudah termasuk PPN
  expect([angka("po-amend-item-price-1"), q("po-amend-item-disc-1").value]).toEqual(["7000", "5"]);
  expect(q("po-amend-order-discount-note").textContent).toContain("Lama");
  await isi("po-amend-supplier-select", "s1");
  expect([angka("po-amend-item-price-0"), q("po-amend-item-disc-0").value]).toEqual(["111000", "10"]);
  await isi("po-amend-supplier-select", "s2");
  await isi("po-amend-reason", "pemasok lama kehabisan");
  await klik("po-amend-submit");
  expect(kirim.mock.calls[0][0]).toMatchObject({ supplier_id: "s2", items: [{ product_id: "p1", price: 88800, discount_percent: 0 }, { product_id: "p2", price: 7000, discount_percent: 5 }] });
});

test("revisi: barang tambahan yang sudah diminta diperingatkan, diskonnya ikut, dan jumlah kosong disebut", async () => {
  const kirim = jest.fn();
  await pasang(<POAmendModal po={PO} suppliers={PEMASOK} onSubmit={kirim} onClose={() => {}} />);
  await klik("po-amend-new-product");
  expect([angka("po-amend-new-price"), q("po-amend-new-disc").value]).toEqual(["111000", "10"]);
  expect(q("po-amend-open-requests").textContent).toContain("PR-7 K-3 60 yard");
  await isi("po-amend-new-qty", "8");
  await klik("po-amend-add-item");
  expect(q("po-amend-open-requests").textContent).toContain("PR-7");
  await isi("po-amend-reason", "tambah");
  await isi("po-amend-item-qty-2", "");
  await klik("po-amend-submit");
  expect(kirim).not.toHaveBeenCalled();
  expect(document.body.textContent).toContain("Isi jumlah K-3");
  await isi("po-amend-item-qty-2", "8");
  await klik("po-amend-submit");
  expect(kirim.mock.calls[0][0].items[2]).toMatchObject({ product_id: "p3", quantity: 8, price: 111000, discount_percent: 10 });
});

test("kontrak baru: harganya sesudah diskon beserta dasar PPN-nya, dan dihitung ulang bila pilihan PPN atau pemasoknya diganti", async () => {
  await pasang(<BlanketPOCreateModal open selectedEntity="ent_ksc" onClose={() => {}} onCreated={() => {}} />);
  await isi("blanket-supplier-select", "s1");
  await klik("blanket-item-product-0");
  expect([angka("blanket-item-price-0"), q("blanket-price-incl").value]).toEqual(["99900", "yes"]);
  await isi("blanket-price-incl", "no");
  expect(angka("blanket-item-price-0")).toBe("90000");
  await isi("blanket-supplier-select", "s2");
  expect([angka("blanket-item-price-0"), q("blanket-price-incl").value]).toEqual(["80000", "no"]);
  await isi("blanket-warehouse-select", "w1");
  await klik("blanket-submit");
  expect(document.body.textContent).toContain("Isi jumlah kontrak");
  await isi("blanket-item-qty-0", "50");
  await klik("blanket-submit");
  expect(mockApi.post.mock.calls[0][1]).toMatchObject({ price_includes_ppn: false, items: [{ product_id: "p3", contract_qty: 50, contract_price: 80000 }] });
});

test("kontrak lama yang harganya sama dengan harga jual dipastikan dari rinciannya", async () => {
  kontrak = { id: "k1", po_number: "K-1", contract_status: "active", harga_ragu: 1, contract_items: [{ product_id: "p1", sku: "K-1", unit: "yard", contract_price: 95000, contract_qty: 10, harga_ragu: true }] };
  await pasang(<BlanketPODetailPanel blanketId="k1" currentUser={{ permissions: { purchase_order: ["view", "update"] } }} onClose={() => {}} />);
  expect(q("blanket-pastikan-harga").textContent).toContain("sama persis dengan harga jualnya");
  await isi("blanket-pastikan-p1", "60000");
  await klik("blanket-pastikan-simpan");
  expect(mockApi.post.mock.calls[0]).toEqual(["/api/purchase-orders/k1/contract-prices", { items: [{ product_id: "p1", contract_price: 60000 }] }]);
});

test("revisi: ganti ke pemasok bukan PKP ikut tanpa PPN; kembali ke pemasok semula = pilihan PO-nya semula", async () => {
  pajak = { s2: { tax_mode: "non_ppn", note: "Pemasok ini tercatat bukan PKP, jadi PO-nya tanpa PPN." } };
  const kirim = jest.fn();
  await pasang(<POAmendModal po={PO} suppliers={PEMASOK} onSubmit={kirim} onClose={() => {}} />);
  await isi("po-amend-supplier-select", "s2");
  expect([q("po-amend-tax-mode").value, q("po-amend-price-incl"), angka("po-amend-item-price-0")]).toEqual(["non_ppn", null, "80000"]);
  expect(q("po-amend-tax-note").textContent).toContain("bukan PKP");
  await isi("po-amend-reason", "ganti");
  await klik("po-amend-submit");
  expect(kirim.mock.calls[0][0]).toMatchObject({ tax_mode: "non_ppn", supplier_id: "s2" });
  expect(kirim.mock.calls[0][0].price_includes_ppn).toBeUndefined();
  await isi("po-amend-supplier-select", "s1");
  expect([q("po-amend-tax-mode").value, q("po-amend-price-incl").value, angka("po-amend-item-price-0")]).toEqual(["", "yes", "111000"]);
});

test("revisi menjadi tanpa PPN: harga PO-nya dilepas PPN-nya dan angka sebelumnya terlihat; yang diketik tetap; kembali = semula", async () => {
  const kirim = jest.fn();
  await pasang(<POAmendModal po={PO} suppliers={PEMASOK} onSubmit={kirim} onClose={() => {}} />);
  await isi("po-amend-tax-mode", "non_ppn");
  expect(angka("po-amend-item-price-0")).toBe("100000");
  expect(q("po-amend-item-ppn-note-0").textContent.replace(/\u00a0/g, " ")).toBe("semula Rp 111.000");
  expect(q("po-amend-ppn-lepas").textContent).toContain("tanpa PPN");
  await isi("po-amend-tax-mode", "");
  expect([angka("po-amend-item-price-0"), q("po-amend-item-ppn-note-0")]).toEqual(["111000", null]);
  await isi("po-amend-tax-mode", "non_ppn");
  await isi("po-amend-item-price-0", "111000");   // diketik lagi: memang 111.000 tanpa PPN
  expect(q("po-amend-item-ppn-note-0")).toBe(null);
  await isi("po-amend-reason", "bukan PKP");
  await klik("po-amend-submit");
  expect(kirim.mock.calls[0][0]).toMatchObject({ tax_mode: "non_ppn", items: [{ product_id: "p1", price: 111000, price_typed: true }, { product_id: "p2", price: 7000 }] });
  expect(kirim.mock.calls[0][0].items[1].price_typed).toBeUndefined();   // harga PO-nya: dihitung server saat disimpan
});

test("revisi sesudah ada barang diterima: pemasok dan seluruh pilihan PPN terkunci", async () => {
  await pasang(<POAmendModal po={{ ...PO, pemasok_terkunci: "Sebagian barang PO ini sudah diterima, jadi pemasoknya tidak bisa diganti. Tutup sisa PO ini, lalu buat PO baru.", items: [{ ...PO.items[0], received_qty: 40 }, PO.items[1]] }} suppliers={PEMASOK} onSubmit={() => {}} onClose={() => {}} />);
  expect([q("po-amend-tax-mode").disabled, q("po-amend-price-incl").disabled]).toEqual([true, true]);
  expect(q("po-amend-tax-note").textContent).toContain("sudah diterima");
  expect(q("po-amend-supplier-select").disabled).toBe(true);
  expect(q("po-amend-supplier-note").textContent).toContain("buat PO baru");
  expect([q("po-amend-order-discount").disabled, Number(q("po-amend-order-discount").value)]).toEqual([true, 2]);   // PP-12 — sama dengan harga dan diskon barisnya
  expect(q("po-amend-order-discount-locked").textContent).toContain("terkunci");
});

test("sakelar diskon dimatikan: diskon yang sudah disepakati tetap dihitung, barang tambahan tidak", async () => {
  const dulu = mockApi.get.getMockImplementation();
  mockApi.get.mockImplementation((u, c) => (u.endsWith("/settings/effective") ? Promise.resolve({ data: { purchasing: { allow_item_discount: false, allow_order_discount: false }, tax: { is_pkp: false } } }) : dulu(u, c)));
  await pasang(<POAmendModal po={PO} suppliers={PEMASOK} onSubmit={() => {}} onClose={() => {}} />);
  // 100 × 111.000 − 10 % + 10 × 7.000 − 5 %, lalu diskon pesanan 2 %
  expect(q("po-amend-est-net").textContent.replace(/\D/g, "")).toBe(String(Math.round((9990000 + 66500) * 0.98)));
  expect(q("po-amend-discount-off").textContent).toContain("Yang sudah disepakati di PO ini tetap berlaku");
});

test("revisi selama barangnya sedang dihitung: pemasok terkunci dengan alasannya, PPN belum", async () => {
  await pasang(<POAmendModal po={{ ...PO, pemasok_terkunci: "Kedatangan Barang GRN-1 untuk PO ini sedang dibuka." }} suppliers={PEMASOK} onSubmit={() => {}} onClose={() => {}} />);
  expect([q("po-amend-supplier-select").disabled, q("po-amend-supplier-note").textContent, q("po-amend-tax-mode").disabled]).toEqual([true, "Kedatangan Barang GRN-1 untuk PO ini sedang dibuka.", false]);
});

test("jejak harga: isian terpisah menjadi kalimat, kalimat PO lama tetap, dan yang tersamar tidak menyebut angka", () => {
  expect(kalimatLangkah({ teks: "Harga diubah lewat revisi", harga: 1000, per: "yard", ke_harga: 950, ke_per: "yard" }).replace(/\u00a0/g, " ")).toBe("Harga diubah lewat revisi: Rp 1.000 per yard menjadi Rp 950 per yard");
  expect(kalimatLangkah("Harga diisi manual")).toBe("Harga diisi manual");
  expect(kalimatLangkah({ teks: "Harga diisi manual", harga: "••••", per: "yard" })).toBe("Harga diisi manual: Rp •••• per yard");
});
