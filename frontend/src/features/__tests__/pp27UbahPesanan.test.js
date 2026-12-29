// PP-27 — layar mengubah pesanan seperti permintaan toko:
//  * pesanan yang dipecah: jumlah diisi per kiriman, dan jumlah pesanannya dijumlahkan sendiri;
//  * barang per roll: roll dilepas atau ditambah (atau ketik jumlah rollnya); yang sudah disiapkan gudang tidak bisa dilepas;
//  * yang sudah disiapkan gudang disebut angkanya, tanpa tombol Ganti dan Hapus, dan tanpa isian alamat;
//  * pengusul menarik permintaannya sendiri; pemutus pesanan membaca perubahan yang menunggu; gudang membaca kenapa barangnya ditahan.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: jest.fn(), delete: jest.fn(), defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../../components/KNSelect", () => { const Sel = () => null; return { __esModule: true, default: Sel, KNSelect: Sel }; });
jest.mock("../../components/KNDatePicker", () => () => null);
jest.mock("../../components/ProductSelect", () => ({ __esModule: true, default: () => null }));
jest.mock("../../hooks/useCanDecide", () => ({ __esModule: true, useCanDecideMap: () => ({}), default: () => ({ allowed: false }) }));

// eslint-disable-next-line import/first
import PermintaanPerubahan from "../orders/perubahan/PermintaanPerubahan";
// eslint-disable-next-line import/first
import AmendmentDetailPanel from "../finance/amendments/AmendmentDetailPanel";
// eslint-disable-next-line import/first
import ApprovalDecisionModal from "../approvals/ApprovalDecisionModal";
// eslint-disable-next-line import/first
import { HeldMark, TahanUbahNote } from "../wms/OutboundScanBadges";
// eslint-disable-next-line import/first
import { sebabBelumBolehKirim } from "../wms/outbound/sebabKirim";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = (id) => q(id).textContent.replace(/\u00a0/g, " ");
const flush = async (n = 6) => { for (let i = 0; i < n; i += 1) await act(async () => {}); };   // eslint-disable-line no-await-in-loop
const tunggu = async () => { await act(async () => { await new Promise((r) => setTimeout(r, 520)); }); await flush(); };
const klik = async (id) => { await act(async () => { q(id).click(); }); await flush(); };
const isi = async (id, v) => { await act(async () => {
  const el = q(id);
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set.call(el, v);
  el.dispatchEvent(new Event("input", { bubbles: true }));
}); await flush(); };
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await flush();
}
beforeEach(() => { mockGet.mockReset(); mockPost.mockReset(); });
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });   // eslint-disable-line no-await-in-loop
  roots = []; document.body.innerHTML = "";
});

const ORDER = { id: "so_1", number: "KSC/SO-1", customer_name: "Toko A", status: "partially_picked", fulfillment_method: "kirim", items: [
  { product_id: "p1", product_name: "Katun Merah", unit: "meter", quantity: 150, price: 10000, discount_percent: 0, disiapkan: 0 },
  { product_id: "p2", product_name: "Sutra", unit: "meter", quantity: 150, price: 20000, discount_percent: 0, purchase_mode: "roll", qty_rolls: 3, disiapkan: 0 }] };
const roll = (n, lain = {}) => ({ id: `r${n}`, roll_no: `R-${n}`, lot: "L1", length: 50, ...lain });
const KONTEKS = { mode: "semua", version: "v1", blocked: null, pending: null, prepared: false, value_locked_reason: "", reasons: [], customer: { id: "c1", addresses: [] }, variants: {},
  can: { terms: false, price: true }, order: { items: ORDER.items },
  kiriman: [{ id: "k1", ke: 1, tanggal: "2026-12-30", baris: [{ product_id: "p1", qty: 100, disiapkan: 100 }] }, { id: "k2", ke: 2, tanggal: "2027-01-02", baris: [{ product_id: "p1", qty: 50, disiapkan: 0 }] }],
  rolls: { p2: { unit: "meter", ditunggu: 0, dipegang: [roll(1, { terkunci: true }), roll(2), roll(3)], tersedia: [roll(4), roll(5, { length: 48 })] } } };
const DAMPAK = { lines: [], changes: [], before: { grand_total: 1000 }, after: { grand_total: 1200 }, impact: { delta: 200 }, requires_approval: true, approvers: ["Manajer"], changes_value: true,
  stock: { lines: [] }, payment: { paid: 0 }, invoice: null, pending: null };
const layani = (ctx) => {
  mockGet.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/change-context") ? ctx : [] }));
  mockPost.mockResolvedValue({ data: DAMPAK });
};
const terkirim = () => mockPost.mock.calls.filter((c) => c[0].endsWith("/change-preview")).pop()[1];

test("kiriman lusa dikurangi: jumlah per kiriman dan jumlah pesanannya dikirim bersama", async () => {
  layani(KONTEKS);
  await mount(<PermintaanPerubahan order={ORDER} />);
  expect(q("ubah-jumlah-p1")).toBeNull();
  expect(teks("ubah-kiriman-p1")).toContain("100 meter sudah disiapkan gudang");
  await isi("ubah-kiriman-p1-2", "30");
  await tunggu();
  expect(teks("ubah-kiriman-p1")).toContain("Jumlah pesanan menjadi 130 meter");
  expect(terkirim().lines).toEqual([{ product_id: "p1", kiriman: { k1: 100, k2: 30 }, quantity: 130 }]);
});

test("barang per roll: centang dilepas, ditambah, atau ketik jumlah rollnya; yang sudah disiapkan terkunci", async () => {
  layani(KONTEKS);
  await mount(<PermintaanPerubahan order={ORDER} />);
  expect(q("ubah-roll-r1").disabled).toBe(true);
  await klik("ubah-roll-r2");
  expect(teks("ubah-panjang-roll-p2")).toContain("2 roll, 100 meter");
  await klik("ubah-roll-r5");
  await tunggu();
  expect(teks("ubah-panjang-roll-p2")).toContain("3 roll, 148 meter");
  expect(terkirim().lines).toEqual([{ product_id: "p2", roll_lepas: ["r2"], roll_tambah: ["r5"] }]);
  await isi("ubah-jumlah-roll-p2", "1");       // terkunci tetap ikut, dua lainnya dilepas
  await tunggu();
  expect(terkirim().lines).toEqual([{ product_id: "p2", roll_lepas: ["r2", "r3"] }]);
  await isi("ubah-jumlah-roll-p2", "");        // dikosongkan untuk mengetik ulang: bukan nol roll
  expect(q("ubah-jumlah-roll-p2").value).toBe("");
  await isi("ubah-jumlah-roll-p2", "9");       // lebih banyak daripada yang bebas
  expect(teks("ubah-panjang-roll-p2")).toContain("5 roll, 248 meter, paling banyak 5 roll sekarang");
  await isi("ubah-jumlah-roll-p2", "4");
  await tunggu();
  expect(terkirim().lines).toEqual([{ product_id: "p2", roll_tambah: ["r4"] }]);
});

test("roll di jalan dan kendala ambil disebut dengan sebabnya sendiri", async () => {
  const rolls = { p2: { ...KONTEKS.rolls.p2, dipegang: [roll(1, { terkunci: true, di_jalan: true }), roll(2, { terkunci: true, kendala: true }), roll(3)] } };
  layani({ ...KONTEKS, kiriman: [], rolls, order: { items: [{ ...ORDER.items[0], di_jalan: 50 }, { ...ORDER.items[1], kendala: true }] } });
  await mount(<PermintaanPerubahan order={ORDER} />);
  expect(teks("ubah-di-jalan-p1")).toContain("50 meter masih di jalan antar gudang");
  expect(teks("ubah-kendala-p2")).toContain("sesudah kendalanya diputus");
  expect([q("ubah-hapus-p1"), q("ubah-hapus-p2"), q("ubah-disiapkan-p1")]).toEqual([null, null, null]);
  expect(teks("ubah-roll-dipegang-p2")).toContain("Masih di jalan antar gudang");
  expect(teks("ubah-roll-dipegang-p2")).toContain("Menunggu keputusan kendala ambil");
});

test("sebagian sudah disiapkan: angkanya disebut, tanpa Hapus dan Ganti, tanpa isian alamat", async () => {
  layani({ ...KONTEKS, prepared: true, kiriman: [], order: { items: [{ ...ORDER.items[0], disiapkan: 50 }, { ...ORDER.items[1], purchase_mode: "qty" }] } });
  await mount(<PermintaanPerubahan order={ORDER} />);
  expect(teks("ubah-disiapkan-p1")).toContain("50 meter sudah disiapkan gudang");
  expect([q("ubah-hapus-p1"), q("ubah-tombol-ganti-p1"), q("ubah-alamat")]).toEqual([null, null, null]);
  expect(q("ubah-hapus-p2")).not.toBeNull();
  expect(teks("ubah-sebagian-disiapkan")).toContain("logistik");
});

test("pengusul menarik permintaannya sendiri; orang lain tidak melihat tombolnya", async () => {
  const pending = { id: "amd1", number: "KSC/AMD-1", proposed_by: "Sari", can_withdraw: true };
  layani({ ...KONTEKS, pending });
  await mount(<PermintaanPerubahan order={ORDER} />);
  await klik("ubah-tarik");
  expect(mockPost).toHaveBeenCalledWith("/api/amendments/amd1/tarik", { note: "" });
  const amd = { id: "amd1", number: "KSC/AMD-1", status: "pending_approval", proposed_by: "Sari", proposed_by_id: "u1", impact: { delta: 1 }, changes: [], jenis: "perubahan_pesanan", approvers: ["Manajer"] };
  mockGet.mockResolvedValue({ data: amd });
  await mount(<AmendmentDetailPanel amdId="amd1" currentUser={{ id: "u1", role: "sales", permissions: {} }} />);
  expect(q("amd-tarik-btn")).not.toBeNull();
  await act(async () => { roots.pop().unmount(); });
  await mount(<AmendmentDetailPanel amdId="amd1" currentUser={{ id: "u2", role: "sales", permissions: {} }} />);
  expect(q("amd-tarik-btn")).toBeNull();
});

test("pemutus pesanan membaca perubahan yang masih menunggu", async () => {
  mockGet.mockResolvedValue({ data: { ...ORDER, status: "waiting_approval", grand_total: 1000, pending_approvals: [{ id: "ap1", type: "order_value", status: "pending" }],
    perubahan_menunggu: { id: "amd1", number: "KSC/AMD-5", proposed_by: "Sari", delta: 47952000, changes: [{ product_name: "Katun", label: "Jumlah", from: 240, to: 2400 }] } } });
  await mount(<ApprovalDecisionModal item={{ isSO: true, orderId: "so_1", id: "ap1", title: "KSC/SO-1" }} currentUser={{ id: "m", role: "manager", permissions: {} }} onClose={() => {}} />);
  expect(teks("decision-perubahan-menunggu")).toContain("Sari sudah meminta pesanan ini diubah (KSC/AMD-5)");
  expect(teks("decision-perubahan-menunggu")).toContain("Katun: Jumlah 240 menjadi 2.400");
});

test("gudang: barang yang diminta dikurangi bertanda dan sebabnya terbaca; yang sudah diambil tetap boleh dikirim", async () => {
  const t = { id: "t1", held_reason: "Ditahan: menunggu persetujuan perubahan", tahan_ubah: "Toko minta barang ini diubah (KSC/AMD-1). Jangan diambil dulu." };
  await mount(<><HeldMark task={t} /><TahanUbahNote task={t} /></>);
  expect(teks("held-mark-t1")).toContain("menunggu persetujuan perubahan");
  expect(teks("tahan-ubah-t1")).toContain("Jangan diambil dulu");
  expect(sebabBelumBolehKirim({ task: t })).toBe("");
});
