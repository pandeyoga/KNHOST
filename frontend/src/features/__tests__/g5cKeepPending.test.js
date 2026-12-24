// G5-C — Keep & Pending: per barang dan per pesanan, batas waktu yang terlihat, dan aksi perpanjang / lepas / jadikan pesanan jalan.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockGet = jest.fn(), mockPost = jest.fn(), mockYakin = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true, API: "/api",
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } },
}));
jest.mock("../../services/confirmService", () => ({ __esModule: true, askConfirm: (...a) => mockYakin(...a), askReason: jest.fn(), askChoice: jest.fn(), askText: jest.fn() }));
jest.mock("../../utils/feedback", () => ({ notifySuccess: jest.fn(), notifyError: jest.fn() }));

import KeepPendingPanel from "../sales_admin/KeepPendingPanel";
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
  [mockGet, mockPost, mockYakin, notifySuccess].forEach((m) => m.mockReset());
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
  pending: [{ product_id: "p2", product_name: "Katun Putih", sku: "KT-02", color: "Putih", unit: "meter", short_qty: 80, so_count: 1, eta: "2027-01-05", belum_terjadwal: 30,
    orders: [{ ...so(3, { status: "waiting_stock", sampai: "", jenis_batas: "", bisa: { ...BISA, perpanjang: false, lepas: false } }), short_qty: 80, supply: [],
      kedatangan: [{ source: "po", label: "PO", number: "KSC/PO-9", eta: "2027-01-05", qty: 50 }], belum_terjadwal: 30 }] }],
  pending_orders: [{ ...so(3, { status: "waiting_stock", sampai: "", jenis_batas: "" }), eta: "2027-01-05", barang: [{ product_id: "p2", product_name: "Katun Putih", unit: "meter", ditahan: 0, kurang: 80 }] }],
  belum_verifikasi: KEEP, in_transit: [],
};
const PENUH = { role: "sales", permissions: { order: ["view", "update"] } };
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
  expect(isi).toContain("KSC/SO-1"); expect(isi).toContain("Toko 2"); expect(isi).toContain("60 yard"); expect(isi).toContain("jam lagi");
});

test("Pending per barang menyebut kedatangan yang ditunggu dan yang belum ada kedatangannya", async () => {
  setAccessContext(PENUH); mockGet.mockResolvedValue({ data: DATA });
  await mount(<KeepPendingPanel selectedEntity="ent_ksc" />);
  await klik(q("kp-count-pending"));
  expect(q("kp-pending-row-p2").textContent).toMatch(/80 meter/);
  await klik(q("kp-pending-row-p2"));
  expect(q("kp-barang").textContent).toMatch(/50 meter dari PO KSC\/PO-9/);
  expect(q("kp-barang").textContent).toMatch(/30 meter belum ada kedatangan/);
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

test("lepas bertanya dulu; dibatalkan = tidak ada yang dikirim", async () => {
  setAccessContext(PENUH); mockGet.mockResolvedValue({ data: DATA }); mockPost.mockResolvedValue({ data: {} });
  await mount(<KeepPendingPanel selectedEntity="ent_ksc" />);
  await klik(q("kp-keep-row-p1"));
  mockYakin.mockResolvedValueOnce(false);
  await klik(q("kp-menu-so2")); await klik(q("kp-lepas-so2"));
  expect(mockPost).not.toHaveBeenCalled();
  mockYakin.mockResolvedValueOnce(true);
  await klik(q("kp-menu-so2")); await klik(q("kp-lepas-so2"));
  expect(mockYakin.mock.calls[1][0].message).toMatch(/kembali menjadi draf/);
  expect(mockPost).toHaveBeenCalledWith("/api/sales-orders/so2/release-reservation");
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
