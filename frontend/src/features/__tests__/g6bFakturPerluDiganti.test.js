// G6-B putaran 5 — faktur terbit yang harga pesanannya dikoreksi: tanda "Perlu diganti" + selisih PPN di daftar (komputer dan HP),
// saringannya, tombol gantinya, dan angka pop-up terbit dari server (sesudah koreksi), bukan nilai pesanan yang lama.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockGet = jest.fn();
const mockPost = jest.fn(() => Promise.resolve({ data: {} }));
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: () => Promise.resolve({ data: {} }),
    defaults: { headers: { common: {} } } },
  API: "/api",
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../components/KNSelect", () => {
  const S = (p) => (
    <select data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onValueChange?.(e.target.value)}>
      {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: S, KNSelect: S };
});
jest.mock("../../components/KNDatePicker", () => () => null);
jest.mock("../documents/DocumentActionsBar", () => () => null);

// eslint-disable-next-line import/first
import TaxInvoices from "../finance/TaxInvoices";
// eslint-disable-next-line import/first
import TaxIssueDialog from "../finance/TaxIssueDialog";
// eslint-disable-next-line import/first
import { EntityScopeProvider } from "../../context/EntityScopeContext";
// eslint-disable-next-line import/first
import { AppNavProvider } from "../../context/AppNavContext";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = (id) => (q(id)?.textContent || "").replace(/\s+/g, " ");
const flush = async (n = 6) => { for (let i = 0; i < n; i += 1) await act(async () => {}); };
const lebar = (hp) => { window.matchMedia = (m) => ({ matches: hp && /max-width/.test(m), addEventListener() {}, removeEventListener() {} }); };
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(
    <EntityScopeProvider entities={[{ id: "ent_ksc", name: "PT Kain" }]} selectedEntity="ent_ksc"><AppNavProvider value={{}}>{el}</AppNavProvider></EntityScopeProvider>); });
  await flush();
}
const click = async (el) => { await act(async () => { el.click(); }); await flush(); };
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = []; document.body.innerHTML = ""; mockGet.mockReset(); mockPost.mockClear(); delete window.matchMedia;
});

const DASAR = { doc_kind: "faktur", trigger: "pesanan", order_id: "so1", order_number: "SO-1", entity_id: "ent_ksc", kode_transaksi: "04",
  customer_id: "c1", customer_name: "Toko Uji", nsfp: "0100002612345678", ppn_amount: 220_000, grand_total: 2_220_000, dpp: 1_833_333,
  net_subtotal: 2_000_000, dpp_nilai_lain: true, faktur_date: "2026-12-01", items: [] };
const NAIK = { ...DASAR, id: "f1", number: "FKT-1", status: "normal",
  perlu_diganti: { ppn_seharusnya: 242_000, selisih_ppn: 22_000, nota: ["DN-7"], sejak: "2026-12-02" } };
const TURUN = { ...DASAR, id: "f2", number: "FKT-2", status: "pengganti", perlu_diganti: { ppn_seharusnya: 198_000, selisih_ppn: -22_000, nota: [] } };
const BIASA = { ...DASAR, id: "f3", number: "FKT-3", status: "normal" };
const PERMS = { tax_invoice: ["view", "create", "update", "replace", "cancel"] };
const daftar = () => mockGet.mockImplementation((url, cfg) => {
  if (!url.endsWith("/tax-invoices")) return Promise.resolve({ data: {} });
  const semua = [NAIK, TURUN, BIASA], st = cfg?.params?.status;
  const items = semua.filter((f) => !st || (st === "perlu_diganti" ? f.perlu_diganti : f.status === st));
  return Promise.resolve({ data: { items, total: items.length, page: 1, page_size: 20, counts: { normal: 2, pengganti: 1, perlu_diganti: 2 } } });
});
const buka = (hp = false) => { lebar(hp); daftar(); return mount(<TaxInvoices currentUser={{ role: "finance", permissions: PERMS }} />); };

test.each([["komputer", false], ["HP", true]])("%s: baris bertanda, selisih PPN, dan tombol gantinya", async (_n, hp) => {
  await buka(hp);
  expect(teks("fkt-ganti-f1")).toMatch(/Perlu diganti.*PPN kurang Rp 22\.000/);
  expect(teks("fkt-ganti-f2")).toMatch(/Perlu diganti.*PPN lebih Rp 22\.000/);
  expect(q("fkt-ganti-f3")).toBeNull();
  expect(q("fkt-replace-f3")).toBeNull();                       // faktur yang benar: ganti tetap di menu
  await click(q("fkt-replace-f1"));                             // tombol langsung di baris
  expect(teks("fkt-ganti-angka")).toMatch(/DN-7.*Rp 220\.000, seharusnya Rp 242\.000: kurang Rp 22\.000/);
  await click(q("fkt-modal-submit"));
  expect(mockPost.mock.calls[0][0]).toBe("/api/tax-invoices/f1/replace");
});

test("saringan Perlu diganti dari server; tidak menggandakan hitungan Semua status", async () => {
  await buka();
  const pilihan = [...q("fkt-filter").querySelectorAll("option")].map((o) => o.textContent);
  expect(pilihan).toEqual(expect.arrayContaining(["Semua status (3)", "Perlu diganti (2)", "Normal (2)"]));
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(q("fkt-filter"), "perlu_diganti");
    q("fkt-filter").dispatchEvent(new Event("change", { bubbles: true }));
  });
  await flush();
  expect(q("fkt-row-f3")).toBeNull();
  expect(q("fkt-row-f1")).not.toBeNull();
});

test("rincian faktur menerangkan sebab dan angkanya", async () => {
  await buka();
  await click(q("fkt-row-f1"));
  expect(teks("fkt-detail-ganti")).toMatch(/faktur ini masih memuat nilai lama \(DN-7\)/);
  expect(q("fkt-detail-aksi-replace")).not.toBeNull();
});

test("terbit per pesanan: angka dari server, sudah termasuk koreksi harga", async () => {
  mockGet.mockImplementation((url) => Promise.resolve({ data: url === "/api/sales-orders/so1/tax-invoice"
    ? { dpp: 2_016_666, ppn_amount: 242_000, grand_total: 2_442_000, nota_koreksi: ["DN-7"] } : {} }));
  await mount(<TaxIssueDialog submit={jest.fn()} onClose={() => {}} target={{ kind: "order", id: "so1", number: "SO-1", orderNumber: "SO-1",
    customerName: "Toko Uji", entityId: "ent_ksc", dpp: 1_833_333, ppnAmount: 220_000, total: 2_220_000 }} />);
  expect(teks("fkt-issue-preview")).toMatch(/Rp 242\.000.*Rp 2\.442\.000/);
  expect(teks("fkt-issue-confirm")).toMatch(/Rp 242\.000/);
  expect(teks("fkt-issue-koreksi")).toMatch(/koreksi harga DN-7/);
});

test("P2-C: dokumen retur yang notanya batal bertanda Perlu dibatalkan, tombol barisnya Batalkan faktur", async () => {
  lebar(false);
  const f = { ...DASAR, id: "r1", number: "RTR-1", status: "normal", doc_kind: "retur", nsfp: "",
    perlu_diganti: { ppn_seharusnya: 0, selisih_ppn: -22_000, nota: [], batal: "Nota kredit CN-3" } };
  mockGet.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/tax-invoices") ? { items: [f], total: 1, page: 1, page_size: 20, counts: {} } : {} }));
  await mount(<TaxInvoices currentUser={{ role: "finance", permissions: PERMS }} />);
  expect(teks("fkt-row-r1")).toMatch(/Perlu dibatalkan/);
  expect(q("fkt-cancel-r1")).not.toBeNull();
  await click(q("fkt-row-r1"));
  expect(teks("fkt-detail-ganti")).toMatch(/Nota kredit CN-3 sudah dibatalkan.*Coretax/);
});
