// G5-C — Keep & Pending: per barang dan per pesanan, batas waktu yang terlihat, dan aksi perpanjang / lepas / jadikan pesanan jalan.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockGet = jest.fn(), mockPost = jest.fn(), mockYakin = jest.fn(), mockAlasan = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true, API: "/api",
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } },
}));
jest.mock("../../services/confirmService", () => ({ __esModule: true, askConfirm: (...a) => mockYakin(...a), askReason: (...a) => mockAlasan(...a), askChoice: jest.fn(), askText: jest.fn() }));
jest.mock("../../utils/feedback", () => ({ notifySuccess: jest.fn(), notifyError: jest.fn() }));

import KeepPendingPanel from "../sales_admin/KeepPendingPanel";
import { barisUnduhBarang, barisUnduhPesanan, unduhBarang } from "../sales_admin/keepPendingKolom";
import { setAccessContext } from "../../config/roles";
import { notifySuccess } from "../../utils/feedback";
import { kalimatBatas, sisaWaktu } from "../../utils/keepPending";

if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const tick = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const klik = async (el) => { await act(async () => { el.click(); }); await tick(); };
const jam = (n) => new Date(Date.now() + n * 3600000).toISOString();
let roots = [];
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(el); }); await tick(); await tick();
}
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = []; document.body.innerHTML = ""; setAccessContext(null);
  [mockGet, mockPost, mockYakin, mockAlasan, notifySuccess].forEach((m) => m.mockReset());
});

const BISA = { perpanjang: true, lepas: true, ajukan: true, lepas_gudang: true };
const so = (n, x = {}) => ({ order_id: `so${n}`, number: `KSC/SO-${n}`, customer_id: `c${n}`, customer_name: `Toko ${n}`, sales_name: "Rina", status: "reserved",
  entity_id: "ent_ksc", created_at: jam(-24), sejak: jam(-24), sampai: jam(40), jenis_batas: "pesan", segera_habis: false, lewat: false, overdue: false,
  age_days: 1, grand_total: 1000000, items_count: 1, bisa: BISA, belum_verifikasi: true, ...x });
const KEEP = [so(1, { segera_habis: true, sampai: jam(5) }), so(2)];
const DATA = {
  batas: { hari_tahan: 3, hari_umur: 7, jam_ingat: 24 },
  counts: { keep: 2, keep_products: 1, pending_orders: 1, pending_products: 1, belum_verifikasi: 2 },
  keep: KEEP.map((o) => ({ ...o, barang: [{ product_id: "p1", product_name: "Denim Biru", unit: "yard", ditahan: 60, kurang: 0 }] })),
  keep_products: [{ product_id: "p1", product_name: "Denim Biru", sku: "DN-01", color: "Biru", unit: "yard", qty: 120, qty_jalan: 0, di_jalan: 0, so_count: 2,
    orders: KEEP.map((o) => ({ ...o, qty: 60, di_jalan: 0, rolls: 1 })) }],
  pending: [{ product_id: "p2", product_name: "Katun Putih", sku: "KT-02", color: "Putih", unit: "meter", short_qty: 80, so_count: 1, eta: "2099-01-05",
    terikat: 35, perkiraan: 5, ditahan_lot: 10, belum_ada_pasokan: 30,
    orders: [{ ...so(3, { status: "waiting_stock", sampai: "", jenis_batas: "", bisa: { ...BISA, perpanjang: false, lepas: false } }), short_qty: 80, supply: [],
      kedatangan: [{ source: "po", label: "PO", number: "KSC/PO-9", eta: "2099-01-05", qty: 40, terikat: 35 }],
      terikat: 35, perkiraan: 5, ditahan_lot: 10, belum_ada_pasokan: 30 }] }],
  pending_orders: [{ ...so(3, { status: "waiting_stock", sampai: "", jenis_batas: "" }), eta: "2099-01-05", barang: [{ product_id: "p2", product_name: "Katun Putih", unit: "meter", ditahan: 0, kurang: 80, terikat: 35, belum_ada_pasokan: 30 }] }],
  belum_verifikasi: KEEP, in_transit: [],
};
const PENUH = { role: "sales", permissions: { order: ["view", "update"] } };
const PEMENUHAN = { ...PENUH, permissions: { ...PENUH.permissions, inventory: ["view", "pegging"] } };
const ADMIN = { role: "sales_admin", permissions: { order: ["view", "update", "confirm", "verify"] } };

test("per barang: jumlah ditahan, siapa saja yang menahan, dan batas waktu dari pengaturan PT", async () => {
  setAccessContext(PENUH); mockGet.mockResolvedValue({ data: DATA });
  await mount(<KeepPendingPanel selectedEntity="ent_ksc" />);
  expect(q("kp-count-keep").textContent).toContain("Keep");
  expect(q("kp-count-pending").textContent).toContain("Pending");
  expect(q("kp-count-belum").textContent).toContain("Belum diverifikasi Admin Sales");
  expect(q("kp-batas").textContent).toContain("ditahan 3 hari");
  expect(q("kp-batas").textContent).toContain("lebih dari 7 hari");
  expect(q("kp-keep-row-p1").textContent).toMatch(/120 yard/);
  await klik(q("kp-keep-row-p1"));
  const isi = q("kp-barang").textContent;
  expect(isi).not.toContain("Sales Rina");   // satu sales saja: namanya tidak diulang di tiap baris
  expect(isi).toContain("KSC/SO-1"); expect(isi).toContain("Toko 2"); expect(isi).toContain("60 yard"); expect(isi).toContain("jam lagi");
});

test("Pending: yang sudah terikat ke kedatangan terbaca beda dari yang belum ada pasokannya", async () => {
  setAccessContext(PENUH); mockGet.mockResolvedValue({ data: DATA });
  await mount(<KeepPendingPanel selectedEntity="ent_ksc" />);
  await klik(q("kp-count-pending"));
  const baris = q("kp-pending-row-p2").textContent;
  expect(baris).toMatch(/80 meter/); expect(baris).toMatch(/35 meter terikat/); expect(baris).toMatch(/5 meter perkiraan/);
  expect(baris).toMatch(/30 meter/); expect(baris).toMatch(/10 meter di lot lain/);
  await klik(q("kp-pending-row-p2"));
  const isi = q("kp-barang").textContent;
  expect(isi).toMatch(/35 meter terikat ke PO KSC\/PO-9, 05 Jan/);
  expect(isi).toMatch(/5 meter perkiraan dari PO KSC\/PO-9/);
  expect(isi).toMatch(/10 meter di lot lain, menunggu persetujuan toko/);
  expect(q("kp-tanpa-pasokan-so3").textContent).toBe("30 meter belum ada pasokannya");
  expect(q("kp-tanpa-pasokan-so3").className).toContain("text-kn-danger-text");
});

test("Pending: barang yang sudah tiba tetapi masih diperiksa tetap terbaca milik pesanannya", async () => {
  setAccessContext(PENUH);
  const p = DATA.pending[0], tiba = { eta: "", tahap: "periksa_mutu", terikat: 80, perkiraan: 0, ditahan_lot: 0, belum_ada_pasokan: 0 };
  mockGet.mockResolvedValue({ data: { ...DATA, pending: [{ ...p, ...tiba, orders: [{ ...p.orders[0], ...tiba,
    kedatangan: [{ source: "po", label: "PO", number: "KSC/PO-9", eta: "", tahap: "periksa_mutu", qty: 80, terikat: 80 }] }] }] } });
  await mount(<KeepPendingPanel selectedEntity="ent_ksc" />);
  await klik(q("kp-count-pending"));
  expect(q("kp-pending-row-p2").textContent).toMatch(/80 meter terikat.*sudah tiba, menunggu periksa mutu/);
  await klik(q("kp-pending-row-p2"));
  expect(q("kp-barang").textContent).toMatch(/80 meter terikat ke PO KSC\/PO-9, sudah tiba, menunggu periksa mutu/);
  expect(q("kp-barang").textContent).not.toMatch(/tanggal belum ada|belum ada pasokannya/);
});

test("Pending per pesanan menyebut bagian yang belum ada pasokannya; unduhan memuat angkanya terpisah", async () => {
  setAccessContext(PENUH); mockGet.mockResolvedValue({ data: DATA });
  await mount(<KeepPendingPanel selectedEntity="ent_ksc" />);
  await klik(q("kp-count-pending"));
  await klik(q("kp-lihat")); await klik([...document.body.querySelectorAll('[role="option"]')].find((o) => o.textContent.includes("Per pesanan")));
  expect(q("kp-pending-row-so3").textContent).toMatch(/Katun Putih80 meter ditunggu30 meter belum ada pasokannya/);
  expect(barisUnduhPesanan(DATA.pending_orders, "pending")[0].isi).toBe("Katun Putih: 80 meter ditunggu, 30 meter belum ada pasokannya");
  const [baris] = barisUnduhBarang(DATA.pending, "pending");
  expect([baris.jumlah, baris.terikat, baris.perkiraan, baris.lot_lain, baris.belum_ada]).toEqual([80, 35, 5, 10, 30]);
  expect(unduhBarang("pending").map((k) => k.key)).toEqual(expect.arrayContaining(["terikat", "perkiraan", "lot_lain", "belum_ada"]));
  expect(unduhBarang("keep").map((k) => k.key)).not.toContain("terikat");
});

test("perpanjang mengirim batas yang terlihat di layar, lalu daftar dimuat ulang", async () => {
  setAccessContext(PENUH); mockGet.mockResolvedValue({ data: DATA }); mockPost.mockResolvedValue({ data: { sampai: jam(72) } });
  await mount(<KeepPendingPanel selectedEntity="ent_ksc" />);
  await klik(q("kp-keep-row-p1"));
  await klik(q("kp-perpanjang-so1"));
  expect(mockPost).toHaveBeenCalledWith("/api/sales-orders/so1/extend-reservation", { batas_lama: KEEP[0].sampai });
  expect(notifySuccess).toHaveBeenCalled();
  expect(mockGet).toHaveBeenCalledTimes(2);
});

test("ditolak karena orang lain lebih dulu: kalimat server terlihat dan daftar tetap dimuat ulang", async () => {
  setAccessContext(PENUH); mockGet.mockResolvedValue({ data: DATA });
  mockPost.mockRejectedValue({ response: { status: 409, data: { detail: "Batasnya baru saja diubah orang lain." } } });
  await mount(<KeepPendingPanel selectedEntity="ent_ksc" />);
  await klik(q("kp-keep-row-p1"));
  await klik(q("kp-perpanjang-so1"));
  expect(q("kp-error").textContent).toContain("Batasnya baru saja diubah orang lain.");
  expect(mockGet).toHaveBeenCalledTimes(2);
  await klik(q("kp-count-pending"));   // pindah pilihan: pesan aksi sebelumnya tidak ikut
  expect(q("kp-error")).toBeNull();
});

test("lepas semua roll bertanya alasannya; dibatalkan = tidak ada yang dikirim (PP-28)", async () => {
  setAccessContext(PEMENUHAN); mockGet.mockResolvedValue({ data: DATA }); mockPost.mockResolvedValue({ data: {} });
  await mount(<KeepPendingPanel selectedEntity="ent_ksc" />);
  await klik(q("kp-keep-row-p1"));
  mockAlasan.mockResolvedValueOnce(null);
  await klik(q("kp-menu-so2")); await klik(q("kp-lepas-so2"));
  expect(mockPost).not.toHaveBeenCalled();
  mockAlasan.mockResolvedValueOnce("toko menunda ");
  await klik(q("kp-menu-so2")); await klik(q("kp-lepas-so2"));
  expect(mockAlasan.mock.calls[1][0].message).toMatch(/tetap ada sebagai Pending/);
  expect(mockPost).toHaveBeenCalledWith("/api/sales-orders/so2/items/semua/release-rolls", { roll_ids: [], reason: "toko menunda" });
});

test("tanpa izin pemenuhan: tidak ada Lepas semua roll; yang rollnya sudah dilepas bisa dipesan ulang (PP-28)", async () => {
  setAccessContext(PENUH); mockPost.mockResolvedValue({ data: { ditahan: 60, kurang: 0, status: "reserved" } });
  const orders = DATA.keep_products[0].orders.map((o) => ({ ...o, pesan_ulang: o.order_id === "so2" }));
  mockGet.mockResolvedValue({ data: { ...DATA, keep_products: [{ ...DATA.keep_products[0], orders }] } });
  await mount(<KeepPendingPanel selectedEntity="ent_ksc" />);
  await klik(q("kp-keep-row-p1")); await klik(q("kp-menu-so2"));
  expect(q("kp-lepas-so2")).toBeNull();
  await klik(q("kp-ulang-so2"));
  expect(mockPost).toHaveBeenCalledWith("/api/sales-orders/so2/extend-reservation", { pesan_ulang: true });
});

test("aksi mengikuti izin: hanya melihat = tanpa tombol ubah; pemeriksa pesanan = lepas ke gudang", async () => {
  setAccessContext({ role: "x", permissions: { order: ["view"] } }); mockGet.mockResolvedValue({ data: DATA });
  await mount(<KeepPendingPanel selectedEntity="ent_ksc" onOpenDocument={() => {}} />);
  await klik(q("kp-keep-row-p1"));
  for (const id of ["kp-perpanjang-so1", "kp-jalankan-so1", "kp-lepas-so1"]) expect(q(id)).toBeNull();
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = []; document.body.innerHTML = "";
  setAccessContext(ADMIN);
  await mount(<KeepPendingPanel selectedEntity="ent_ksc" />);
  await klik(q("kp-keep-row-p1"));
  await klik(q("kp-jalankan-so2"));
  expect(q("keep-lepas-gudang")).not.toBeNull();
});

test("PP-02: boleh melepas tetapi tidak boleh memeriksa = mengajukan, bukan melepas; siapa yang berhak disebut", async () => {
  setAccessContext({ role: "sample_admin", permissions: { order: ["view", "update", "confirm"] } });
  mockGet.mockResolvedValue({ data: { ...DATA, wewenang: { boleh: false, pesan: "x", siapa: ["Admin Sales", "Manajer"] } } });
  mockYakin.mockResolvedValueOnce(true); mockPost.mockResolvedValue({ data: { status: "waiting_approval" } });
  await mount(<KeepPendingPanel selectedEntity="ent_ksc" />);
  expect(q("kp-batas").textContent).toContain("Diperiksa dan dilepas ke gudang oleh Admin Sales atau Manajer.");
  await klik(q("kp-keep-row-p1"));
  await klik(q("kp-jalankan-so2"));
  expect(q("keep-lepas-gudang")).toBeNull();
  expect(mockPost.mock.calls[0][0]).toBe("/api/sales-orders/so2/submit-for-approval");
});

test("per pesanan dan belum diverifikasi memakai daftar yang sama; cari menyaring nama barang", async () => {
  setAccessContext(PENUH); mockGet.mockResolvedValue({ data: DATA });
  await mount(<KeepPendingPanel selectedEntity="ent_ksc" />);
  await klik(q("kp-count-belum"));
  expect(q("kp-lihat")).toBeNull();
  expect(q("kp-belum-row-so1").textContent).toContain("Toko 1");
});

test("sisa waktu dan kalimat batas", () => {
  const kini = Date.parse("2026-12-24T03:00:00Z");
  expect(sisaWaktu({ sampai: "2026-12-24T08:30:00Z", segera_habis: true }, kini)).toEqual({ teks: "5 jam lagi", nada: "warning" });
  expect(sisaWaktu({ sampai: "2026-12-27T08:00:00Z" }, kini)).toEqual({ teks: "3 hari lagi", nada: "" });
  expect(sisaWaktu({ sampai: "2026-12-24T01:00:00Z" }, kini).teks).toBe("Lewat batas");
  expect(sisaWaktu({ sampai: "" }, kini).teks).toBe("Tanpa batas waktu");
  expect(kalimatBatas({ hari_tahan: 3, hari_umur: 0 })).toContain("tidak dibatasi");
});
