// G5-C (S15) — rincian pelanggan: isi komputer dan HP satu komponen; ringkas dulu, bagian dibuka satu per satu; "Pesan lagi".
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true, API: "/api",
  default: { get: (...a) => mockGet(...a), post: jest.fn(), patch: jest.fn(), put: jest.fn(), defaults: { headers: { common: {} } } },
}));
jest.mock("../documents/DocumentActionsBar", () => () => null);
jest.mock("../sales/mobile/MobileArReceipt", () => () => null);
jest.mock("../sales/mobile/MobileCustomerForm", () => () => null);

import Customer360Panel from "../crm/Customer360Panel";
import { CARD_SECTIONS } from "../crm/rincian/BagianRincian";
import RingkasanBelanja from "../crm/rincian/RingkasanBelanja";
import { MobileCustomerDetail } from "../sales/mobile/MobileCustomers";
import { AppNavProvider } from "../../context/AppNavContext";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import { setAccessContext } from "../../config/roles";

if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const flush = async (n = 10) => { for (let i = 0; i < n; i += 1) await act(async () => {}); };
const klik = async (el) => { await act(async () => { el.click(); }); await flush(); };
const layar = (hp) => { window.matchMedia = (m) => ({ matches: hp && /max-width/.test(m), addEventListener() {}, removeEventListener() {} }); };
const diminta = (akhir) => mockGet.mock.calls.filter(([u]) => u.endsWith(akhir)).length;

const SEMUA = ["ringkasan", ...CARD_SECTIONS.map((s) => s.key)];
const BULAN = Array.from({ length: 12 }, (_, i) => ({ bulan: `2026-${String(i + 1).padStart(2, "0")}`, label: `Bln ${i + 1}`,
  jumlah: i === 9 ? 2 : i === 10 ? 1 : 0, nilai: i === 9 ? 3000000 : i === 10 ? 1000000 : 0 }));
const BARANG = [
  { product_id: "p1", product_name: "Denim Biru", sku: "DN-01", satuan: "yard", kali: 3, jumlah: 120, terakhir: "2026-11-02T00:00:00Z", bisa_dipesan: true },
  { product_id: "p2", product_name: "Katun Lama", sku: "KT-02", satuan: "meter", kali: 1, jumlah: 10, terakhir: "2026-10-02T00:00:00Z", bisa_dipesan: false },
];
const RINGKAS = {
  customer_id: "c1",
  belanja: { bulan: BULAN, nilai: 4000000, jumlah: 3, nilai_sebelumnya: 2000000, rata_rata: 1333333, jumlah_semua: 5, nilai_semua: 9000000,
    terakhir: { id: "so1", number: "KSC/SO-1", tanggal: "2026-11-02T00:00:00Z", hari: 52 }, keterangan: "Nilai pesanan tanpa PPN." },
  tagihan: { belum_lunas: 700000, lewat: 200000, lewat_sejak: "2026-12-01", berikutnya: "2026-12-30", berikutnya_jumlah: 500000 },
  barang: BARANG, barang_semua: 9,
};
const PELANGGAN = { id: "c1", name: "Toko Kain", entity_id: "ent_ksc", sections_allowed: SEMUA, credit: { status: "ok", ar_outstanding: 700000 },
  order_history: [{ id: "so1", number: "KSC/SO-1", grand_total: 700000, paid: 0, outstanding: 700000, is_receivable: true, payment_status: "unpaid", entity_id: "ent_ksc", created_at: "2026-11-02T00:00:00Z" }],
  document_history: [], sample_history: [], collection_followups: [], stats: {} };
const IZIN = { customer: ["view", "update"], order: ["view", "create"], credit_profile: ["view"], payment_plan: ["view"], ar_receipt: ["view"],
  sales_return: ["view"], pricelist: ["view"], penalty: ["view"], finance_case: ["view"] };
function jawab(ringkas = RINGKAS, pelanggan = PELANGGAN) {
  mockGet.mockImplementation(async (u) => {
    if (u.endsWith("/360")) return { data: pelanggan };
    if (u.endsWith("/card/summary")) return { data: ringkas };
    if (u.endsWith("/card/products")) return { data: { items: BARANG, total: 2 } };
    if (u.endsWith("/statement")) return { data: { rows: [], opening_balance: 0, closing_balance: 0 } };
    return { data: { items: [], rows: [], total: 0, totals: {} } };
  });
}
let roots = [];
async function mount(el, nav = {}) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(
    <AppNavProvider role="sales" {...nav}><EntityScopeProvider selectedEntity="ent_ksc" entities={[{ id: "ent_ksc", short_name: "Sukacita" }]}>{el}</EntityScopeProvider></AppNavProvider>); });
  await flush();
}
beforeEach(() => { layar(false); setAccessContext({ role: "sales", permissions: IZIN }); jawab(); });
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = []; document.body.innerHTML = ""; mockGet.mockReset(); setAccessContext(null); delete window.matchMedia;
});
const USER = { role: "sales", permissions: IZIN };
const komputer = (x = {}, nav) => mount(<Customer360Panel customerId="c1" currentUser={USER} selectedEntity="ent_ksc" variant="card" {...x} />, nav);
const ponsel = (x = {}) => mount(<MobileCustomerDetail customer={{ id: "c1", name: "Toko Kain", entity_id: "ent_ksc" }} user={USER} selectedEntity="ent_ksc" onBack={() => {}} {...x} />);
const judul = () => [...q("customer-360-section").querySelectorAll('[data-testid^="customer-360-tab-"]')].map((e) => e.textContent);

test("HP dan komputer menampilkan bagian yang sama dengan urutan yang sama", async () => {
  await komputer();
  const pc = judul();
  await act(async () => { roots[0].unmount(); }); roots = []; document.body.innerHTML = "";
  layar(true);
  await ponsel();
  expect(judul()).toEqual(pc);
  expect(pc).toEqual(CARD_SECTIONS.map((s) => s.label));
});

test("bagian terlipat baru dimuat saat dibuka; di HP semuanya terlipat dulu", async () => {
  layar(true);
  await ponsel();
  expect(diminta("/card/orders")).toBe(0);
  expect(diminta("/card/products")).toBe(0);
  await klik(q("customer-360-tab-barang"));
  expect(q("customer-360-tab-barang").getAttribute("aria-expanded")).toBe("true");
  expect(diminta("/card/products")).toBe(1);
  expect(q("customer-card-products").textContent).toContain("Denim Biru");
  await klik(q("customer-360-tab-barang"));
  expect(q("customer-card-products")).toBeNull();
});

test("retur menulis jumlah dan satuan tiap barang; tagihan tidak mengulang jenisnya dan menulis yang sudah dibayar", async () => {
  const dasar = mockGet.getMockImplementation();
  const tagihan = { order_id: "so1", order_number: "KSC/SO-1", kind_label: "Surat jalan", due_date: "2026-12-30", days_late: -6 };
  mockGet.mockImplementation(async (u) => {
    if (u.endsWith("/card/returns")) return { data: { total: 1, items: [{ id: "r1", number: "SRET-1", status: "approved", created_at: "2026-11-02T00:00:00Z",
      items: [{ product_id: "p1", product_name: "Denim Biru", quantity: 52.37, unit: "yard" }, { product_id: "p2", product_name: "Katun Lama", quantity: 3, unit: "meter" }] }] } };
    if (u.endsWith("/billing-schedule")) return { data: { total: 2, totals: { outstanding: 900000 }, items: [
      { ...tagihan, seq: 1, label: "Surat jalan KSC/SJ-1", amount: 1000000, paid_amount: 100000, outstanding: 900000 },
      { ...tagihan, seq: 2, label: "KSC/SJ-2", amount: 500000, paid_amount: 0, outstanding: 500000 }] } };
    return dasar(u);
  });
  await komputer();
  await klik(q("customer-360-tab-retur"));
  const retur = q("customer-card-returns-r1").textContent;
  expect(retur).toContain("52,37 yard"); expect(retur).toContain("3 meter");
  await klik(q("customer-360-tab-tagihan"));
  const [satu, dua] = [1, 2].map((n) => q(`customer-billing-row-so1-${n}`).textContent.replace(/\u00a0/g, " "));
  expect(satu).toContain("Surat jalan KSC/SJ-1"); expect(satu).not.toContain("Surat jalan · Surat jalan");
  expect(satu).toContain("dibayar Rp 100.000"); expect(satu).toContain("6 hari lagi");
  expect(dua).toContain("Surat jalan · KSC/SJ-2"); expect(dua).not.toContain("dibayar");
});

test("komputer: Pesanan & Surat Jalan langsung terbuka, bagian lain menunggu", async () => {
  await komputer();
  expect(q("customer-360-tab-pesanan_sj").getAttribute("aria-expanded")).toBe("true");
  expect(diminta("/card/orders")).toBe(1);
  expect(diminta("/card/invoices")).toBe(0);
});

test("ringkasan: nilai 12 bulan, terakhir beli, jatuh tempo, dan bulan yang ditekan dibacakan", async () => {
  await mount(<RingkasanBelanja customerId="c1" selectedEntity="ent_ksc" />);
  expect(q("customer-belanja-nilai").textContent).toMatch(/4\.000\.000/);
  expect(q("customer-belanja-terakhir").textContent).toBeTruthy();
  expect(q("customer-belanja-angka").textContent).toContain("52 hari lalu");
  expect(q("customer-belanja-angka").textContent).toContain("Lewat tempo sejak");
  expect(q("customer-belanja-angka").textContent).not.toContain("Belum lunas");   // totalnya hanya di kepala kartu
  expect(q("customer-belanja-bulan-terpilih").textContent).toContain("Bln 11");
  await klik(q("customer-belanja-bulan-2026-10"));
  expect(q("customer-belanja-bulan-terpilih").textContent).toMatch(/Bln 10.*3\.000\.000 dari 2 pesanan/);
  await klik(q("customer-belanja-bulan-2026-01"));
  expect(q("customer-belanja-bulan-terpilih").textContent).toContain("tidak ada pesanan");
});

test("pesan lagi: hanya untuk barang yang masih dijual, membawa pelanggan dan barangnya", async () => {
  const onPesanLagi = jest.fn();
  await komputer({}, { onPesanLagi });
  expect(q("customer-belanja-barang-pesan-p2")).toBeNull();
  expect(q("customer-belanja-barang-p2").textContent).toContain("Sudah tidak dijual");
  await klik(q("customer-belanja-barang-pesan-p1"));
  expect(onPesanLagi).toHaveBeenCalledTimes(1);
  expect(onPesanLagi.mock.calls[0][0].id).toBe("c1");
  expect(onPesanLagi.mock.calls[0][1].sku).toBe("DN-01");
});

test("tanpa izin membuat pesanan → tidak ada tombol Pesan lagi", async () => {
  await komputer({ currentUser: { role: "sales", permissions: { ...IZIN, order: ["view"] } } }, { onPesanLagi: jest.fn() });
  expect(q("customer-belanja-barang-p1")).not.toBeNull();
  expect(q("customer-belanja-barang-pesan-p1")).toBeNull();
});

test("HP: pesan lagi membuka katalog untuk toko itu dengan barangnya", async () => {
  layar(true);
  const onStartOrder = jest.fn();
  await ponsel({ onStartOrder });
  await klik(q("customer-belanja-barang-pesan-p1"));
  expect(onStartOrder.mock.calls[0][0].id).toBe("c1");
  expect(onStartOrder.mock.calls[0][1].sku).toBe("DN-01");
});

test("Lihat semua barang membuka bagiannya", async () => {
  await komputer();
  expect(q("customer-belanja-semua-barang").textContent).toContain("9");
  await klik(q("customer-belanja-semua-barang"));
  expect(q("customer-card-products")).not.toBeNull();
});

test("akun tanpa izin pengaturan tidak memanggil aturan khusus pelanggan", async () => {
  await mount(<Customer360Panel customerId="c1" currentUser={USER} selectedEntity="ent_ksc" variant="page" />);
  expect(q("customer-360-panel")).not.toBeNull();
  expect(mockGet.mock.calls.filter(([u]) => u.includes("/config/"))).toEqual([]);
});

test("nilai yang disembunyikan tetap tersamar; ringkasan kosong tidak digambar", async () => {
  const m = "••••";
  jawab({ ...RINGKAS, belanja: { ...RINGKAS.belanja, nilai: m, rata_rata: m, nilai_sebelumnya: m, bulan: BULAN.map((b) => ({ ...b, nilai: m })) },
    tagihan: { ...RINGKAS.tagihan, belum_lunas: m, lewat: m, berikutnya_jumlah: m } });
  await mount(<RingkasanBelanja customerId="c1" selectedEntity="ent_ksc" />);
  expect(q("customer-belanja-nilai").textContent).toContain(m);
  expect(q("customer-belanja-angka").textContent).not.toMatch(/NaN|\d\.000/);
  expect(q("customer-belanja-bulan-terpilih").textContent).toContain(m);
  await act(async () => { roots[0].unmount(); }); roots = []; document.body.innerHTML = "";
  jawab({ customer_id: "c1", belanja: null, tagihan: null, barang: [], barang_semua: 0 });
  await mount(<RingkasanBelanja customerId="c1" selectedEntity="ent_ksc" />);
  expect(q("customer-belanja")).toBeNull();
});
