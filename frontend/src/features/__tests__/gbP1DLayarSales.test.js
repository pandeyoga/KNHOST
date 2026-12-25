/**
 * P1-D butir 5 — layar Sales di HP dan checkout.
 *  S-3  hasil cari langsung terlihat: deretan rekomendasi hilang saat ada kata cari atau kategori.
 *  S-5  angka di layar memakai koma, satu pembentuk angka bersama.
 *  S-6  nama barang di langkah 2 terbaca utuh.
 *  S-9  satu kata untuk satu status, sama dengan kamus status bersama.
 *  S-14 jumlah keranjang = jumlah barang, satu kotak tanggal, pengingat tagih dihitung benar, menu tanpa pintu dobel.
 */
import { act } from "react-dom/test-utils";
import { createRoot } from "react-dom/client";
import fs from "fs";
import path from "path";
import axios from "../../services/apiClient";
import kamus from "../../utils/kamusStatus.json";

global.IS_REACT_ACT_ENVIRONMENT = true;
jest.mock("react-markdown", () => () => null);
jest.mock("remark-gfm", () => () => null);
jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api", errorText: (e, d) => d,
  default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), interceptors: { request: { use: jest.fn() }, response: { use: jest.fn() } } } }));
jest.mock("../pos/PosHighlightStrips", () => ({
  PosRecommended: () => <div data-testid="uji-rekomendasi" />, DeretanEtalase: () => <div data-testid="uji-etalase" /> }));
jest.mock("../../hooks/useKatalog", () => ({
  useKatalog: () => ({ items: [], siteStock: {}, total: 0, totalVarian: 0, loading: false, error: "", hasMore: false, muatUlang: () => {}, muatLagi: () => {} }),
  useSaringanKatalog: () => ({ categories: ["Katun"], grades: [], colors: [], colorHex: {}, designCodes: [], patternCats: [], designCats: [] }) }));

const MobileCatalog = require("../sales/mobile/MobileCatalog").default;
const { CheckoutItemCard } = require("../pos/CheckoutItemCard");
const KNDatePicker = require("../../components/KNDatePicker").default;

let akar = [];
const el = (id, h = document.body) => h.querySelector(`[data-testid="${id}"]`);
const tunggu = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
async function pasang(ui) {
  const h = document.createElement("div"); document.body.appendChild(h);
  const r = createRoot(h); akar.push([r, h]);
  await act(async () => { r.render(ui); }); await tunggu();
  return h;
}
async function ketik(input, nilai) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(input, nilai);
    input.dispatchEvent(new Event("input", { bubbles: true }));
    await new Promise((r) => setTimeout(r, 450));
  });
}
beforeEach(() => { axios.get.mockResolvedValue({ data: [] }); axios.post.mockResolvedValue({ data: {} }); });
afterEach(async () => { for (const [r, h] of akar) { await act(async () => r.unmount()); h.remove(); } akar = []; });

const KAIN = { id: "p1", name: "DENIM TENCEL HALUS WARNA BIRU MUDA", sku: "INT-DEN-01", base_unit: "yard", price: 25000, roll_count: 3 };
const katalog = (lain = {}) => <MobileCatalog data={{}} loading={false} onAdd={() => {}} cart={[]} onOpenCart={() => {}} entityId="ent_ksc" {...lain} />;

test("S-3 HP: tanpa kata cari deretan tampil, begitu mengetik deretan hilang", async () => {
  const h = await pasang(katalog());
  expect(el("uji-rekomendasi", h)).not.toBeNull();
  const kotak = el("mobile-catalog-search", h);
  await ketik(kotak.matches("input") ? kotak : kotak.querySelector("input"), "DENIM");
  expect(el("uji-rekomendasi", h)).toBeNull();
  expect(el("uji-etalase", h)).toBeNull();
});

test("S-3 komputer: katalog Sales memakai aturan yang sama", () => {
  const isi = fs.readFileSync(path.join(__dirname, "../sales/SalesPortal.jsx"), "utf8");
  for (const n of ["ReorderStrip", "PosRecommended", "DeretanEtalase"]) expect(isi).toMatch(new RegExp(`\\{!sedangMencari && <${n} `));
});

test("S-14: tombol keranjang menulis jumlah barang, bukan jumlah yard", async () => {
  const h = await pasang(katalog({ cart: [{ product: KAIN, quantity: 233.37, unit: "yard" }] }));
  expect(el("mobile-catalog-cart-bar", h).textContent).toContain("Lihat keranjang (1 barang)");
  expect(el("mobile-catalog-cart-bar", h).textContent).not.toContain("233");
});

test("S-6 & S-5: langkah 2 menulis nama barang utuh; batas sample memakai koma; sample gratis ditulis Gratis", async () => {
  const h = await pasang(<CheckoutItemCard item={{ product: { ...KAIN, base_unit: "kg", fabric_type: "knitting" }, quantity: 1.5, is_sample: true, sample_kind: "standard" }}
    sp={{ source: "sampel_gratis", price: 0 }} allowItemDiscount onRemove={() => {}} onUpdateQty={() => {}} onToggleSample={() => {}} onUpdateSample={() => {}} />);
  const nama = el("cart-item-name-p1", h);
  expect(nama.textContent).toBe(KAIN.name);
  expect(nama.className).not.toMatch(/truncate/);
  const kepala = nama.parentElement.parentElement;
  expect(kepala.contains(el("toggle-sample-p1", h))).toBe(false);          // tombolnya di baris sendiri
  expect(el("remove-cart-item-button-p1", h)).not.toBeNull();
  expect(h.textContent).not.toMatch(/\bFree\b/);
  expect(h.textContent).toContain("Gratis");
});

test("S-14: isian tanggal bergaya sentuh hanya satu kotak", async () => {
  const h = await pasang(<KNDatePicker className="kn-input-touch mt-1" value="" onChange={() => {}} data-testid="tgl" />);
  expect(el("tgl", h).className).toMatch(/kn-input-touch/);
  expect(el("tgl", h).parentElement.className).not.toMatch(/kn-input-touch/);
  expect(el("tgl", h).parentElement.className).toMatch(/mt-1/);
});

test("S-14: yang perlu diingatkan = lewat tempo, belum diingatkan, dan tagihan sendiri", async () => {
  const MobileCollectionTargets = require("../sales/mobile/MobileCollectionTargets").default;
  const baris = (order_id, lain) => ({ order_id, order_number: order_id, customer_id: "c", customer_name: "Toko", outstanding: 1000, days_late: 3, due_date: "2026-12-01", ...lain });
  axios.get.mockImplementation((u) => Promise.resolve({ data: u.includes("collection-reminders") ? [
    baris("a", { overdue: true, reminded: true }), baris("b", { overdue: false, due_soon: true, reminded: false, days_late: -2 }),
    baris("c", { overdue: true, reminded: false, peran_tagih: "co_sales" })] : [] }));
  const h = await pasang(<MobileCollectionTargets selectedEntity="ent_ksc" />);
  await tunggu();
  expect(el("m-collection-overdue", h).textContent).not.toMatch(/[1-9]\d* perlu diingatkan/);
  expect(h.textContent).toContain("1 segera jatuh tempo");
});

test("S-14: menu Lainnya Sales tidak mengulang layar yang sama; versi komputernya tetap bisa dicari", async () => {
  const MobileMore = require("../sales/mobile/MobileMore").default;
  const h = await pasang(<MobileMore user={{ role: "sales", permissions: {} }} sub={null} setSub={() => {}} entities={[]} onOpenFull={() => {}} />);
  for (const b of h.querySelectorAll('[data-testid^="mobile-more-section-toggle-"][aria-expanded="false"]')) await act(async () => b.click());
  for (const v of ["price-approvals", "special-orders", "sample-orders", "returns", "sales"]) expect(el(`mobile-full-${v}`, h)).toBeNull();
  const kotak = el("menu-hp-cari", h);
  await ketik(kotak.matches("input") ? kotak : kotak.querySelector("input"), "pesanan khusus");
  expect(el("menu-hp-hasil-special-orders-", h).textContent).toContain("Tampilan lengkap");
});

test("S-9: kata status pesanan sama dengan kamus bersama di semua layar", () => {
  const { docStatusLabel } = require("../../utils/docStatus");
  const { badgeLabel } = require("../sales_admin/workDeskApi");
  const { STAGE_META } = require("../../utils/soStatus");
  const { STATUS_LABEL } = require("../finance/interco/intercoApi");
  const kata = kamus.ranah.sales_order.confirmed;
  expect(kata).toBe("Terkonfirmasi");
  expect([docStatusLabel("confirmed"), badgeLabel("confirmed"), STAGE_META.Confirmed.label, STATUS_LABEL.confirmed]).toEqual([kata, kata, kata, kata]);
  const salah = [];
  (function jalan(d) {
    for (const f of fs.readdirSync(d, { withFileTypes: true })) {
      const p = path.join(d, f.name);
      if (f.isDirectory()) { if (f.name !== "__tests__") jalan(p); }
      else if (/\.jsx?$/.test(f.name) && /confirmed: ?["']dikonfirmasi["']|["']confirmed["'], label: ["']dikonfirmasi["']/i.test(fs.readFileSync(p, "utf8"))) salah.push(path.relative(path.join(__dirname, "../.."), p));
    }
  })(path.join(__dirname, "../.."));
  expect(salah).toEqual(["config/auditLabels.js"]);   // kata kerja peristiwa di jejak audit ("dikonfirmasi oleh …"), bukan status
});
