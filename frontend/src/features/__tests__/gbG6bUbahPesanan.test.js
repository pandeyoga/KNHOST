// G6-B (keputusan pemilik 6) — satu pintu "Permintaan perubahan" pesanan, dipakai komputer dan HP:
//  * ganti warna, hapus, dan tambah barang dikirim dalam bentuk yang dibaca server; hanya yang berubah yang dikirim;
//  * barang yang dipegang di kota lain: pilihan lepas/pegang tampil bersama dampaknya dan pilihannya ikut dikirim (ambil sendiri: `gbG1dGantiKota`);
//  * barang sudah disiapkan → sebab dan saran, tanpa isian; sebagian → hanya harga dan diskon;
//  * penyetuju membaca dampak yang sama dengan pengusul, dan bukti dibuka di halaman yang sama;
//  * riwayat di rincian pesanan dibuka sebagai jendela.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: jest.fn(), delete: jest.fn(), defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../../components/KNSelect", () => {
  const Sel = ({ value, onValueChange, options = [], "data-testid": tid }) => (
    <select data-testid={tid} value={value || ""} onChange={(e) => onValueChange?.(e.target.value)}>
      <option value="" />
      {options.map((o) => <option key={`${o.value}`} value={o.value} disabled={!!o.disabled}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: Sel, KNSelect: Sel };
});
jest.mock("../../components/KNDatePicker", () => () => null);
jest.mock("../../components/AttachmentThumb", () => ({ __esModule: true,
  default: ({ items, testId }) => <span data-testid={`${testId}-galeri`}>{items.map((i) => `${i.url} ${i.filename}`).join("; ")}</span> }));
jest.mock("../../components/ProductSelect", () => ({ __esModule: true, default: ({ onSelect, triggerTestId, params, kecuali }) => (
  <button type="button" data-testid={triggerTestId} data-params={JSON.stringify(params)} data-kecuali={(kecuali || []).join(",")}
    onClick={() => onSelect({ id: "p9", name: "Linen", base_unit: "meter" })}>Tambah</button>) }));
jest.mock("../../hooks/useCanDecide", () => ({ __esModule: true, useCanDecideMap: () => ({ amd1: { allowed: true, loading: false } }), default: () => ({ allowed: true }) }));

// eslint-disable-next-line import/first
import PermintaanPerubahan from "../orders/perubahan/PermintaanPerubahan";
// eslint-disable-next-line import/first
import { bolehAjukanPerubahan } from "../orders/perubahan/perubahanApi";
// eslint-disable-next-line import/first
import AmendmentTrailPanel from "../finance/amendments/AmendmentTrailPanel";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = (id) => q(id).textContent.replace(/\u00a0/g, " ");   // "Rp" + spasi tak terputus
const flush = async (n = 6) => { for (let i = 0; i < n; i += 1) await act(async () => {}); };   // eslint-disable-line no-await-in-loop
const tunggu = async () => { await act(async () => { await new Promise((r) => setTimeout(r, 520)); }); await flush(); };
const klik = async (id) => { await act(async () => { q(id).click(); }); await flush(); };
const isi = async (id, v) => act(async () => {
  const el = q(id);
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set.call(el, v);
  el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
});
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

const ORDER = { id: "so_1", number: "KSC/SO-1", customer_name: "Toko A", status: "confirmed", fulfillment_method: "kirim", fulfillment_city: "jakarta",
  items: [{ product_id: "p1", product_name: "Katun Merah", unit: "meter", quantity: 100, price: 10000, discount_percent: 0 },
    { product_id: "p2", product_name: "Sutra", unit: "meter", quantity: 40, price: 20000, discount_percent: 0, purchase_mode: "roll" }] };
const KONTEKS = { mode: "semua", blocked: null, pending: null, value_locked_reason: "", reasons: [], customer: { id: "c1", addresses: [] },
  variants: { p1: [{ id: "p3", name: "Katun Biru", color: "Biru", price: 10000 }] },
  can: { terms: false, loosen_term: false, price: true, line_discount: false, order_discount: false } };
const DAMPAK = { lines: [], changes: [], before: { grand_total: 1000 }, after: { grand_total: 1200 }, impact: { delta: 200 }, requires_approval: true,
  approvers: ["Manajer", "Admin"], changes_value: true, stock: { lines: [] }, payment: { paid: 0 }, invoice: null, pending: null };
const layani = (ctx, dampak = DAMPAK) => {
  mockGet.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/change-context") ? ctx : [] }));
  mockPost.mockResolvedValue({ data: dampak });
};
const terkirim = () => mockPost.mock.calls[mockPost.mock.calls.length - 1][1];

test("ganti warna, hapus, dan tambah barang: hanya yang berubah yang dikirim, barang yang sudah ada tidak ditawarkan lagi", async () => {
  layani(KONTEKS);
  await mount(<PermintaanPerubahan order={ORDER} onClose={() => {}} />);
  expect(q("ubah-jumlah-p1").disabled).toBe(false);
  expect(q("ubah-jumlah-p2").disabled).toBe(true);            // dibeli per roll: jumlah mengikuti roll
  expect(q("ubah-kirim").disabled).toBe(true);
  await klik("ubah-tombol-ganti-p1");
  await isi("ubah-warna-p1", "p3");
  expect(q("ubah-pengganti-p1").textContent).toContain("Katun Biru");
  await klik("ubah-hapus-p2");
  expect(q("ubah-tambah-barang").dataset.kecuali).toBe("p1,p2");
  expect(JSON.parse(q("ubah-tambah-barang").dataset.params)).toEqual({ orderable_only: true });
  await klik("ubah-tambah-barang");
  await isi("ubah-tambahan-jumlah-p9", "12,5");
  await tunggu();
  expect(terkirim()).toEqual(expect.objectContaining({ header: {}, lines: [{ product_id: "p1", replace_with: "p3" }, { product_id: "p2", remove: true }],
    add_items: [{ product_id: "p9", quantity: 12.5 }] }));
  expect(q("ubah-kirim").textContent).toBe("Minta persetujuan");
  expect(q("ubah-dampak-persetujuan").textContent).toContain("Manajer atau Admin");
  await klik("ubah-batal-ganti-p1");
  await klik("ubah-batal-hapus-p2");
  await klik("ubah-tambahan-hapus-p9");
  expect(q("ubah-belum-ada")).not.toBeNull();                 // dikembalikan semua → tidak ada yang bisa dikirim
  expect(q("ubah-kirim").disabled).toBe(true);
});

test("alamat ke kota lain: barang yang dipegang disebut, pengguna memilih lepas atau pegang, pilihannya ikut dikirim", async () => {
  const kota = (choice) => ({ ...DAMPAK, requires_approval: false, changes_value: false, impact: { delta: 0 }, approvers: [],
    changes: [{ field: "fulfillment_method", label: "Cara kirim", from: "Ambil sendiri", to: "Dikirim" }],
    stock: { lines: [{ product_id: "p1", product_name: "Katun Merah", unit: "meter", held_after: 100, released: 60, reserved_more: 60, waiting: 0 }],
      other_city: { city: "Jakarta", can_choose: true, pickup: false, choice, lines: [{ product_id: "p1", product_name: "Katun Merah", unit: "meter", quantity: 60, cities: ["Bandung"] }] } } });
  layani(KONTEKS, kota("pegang"));
  await mount(<PermintaanPerubahan order={{ ...ORDER, fulfillment_method: "ambil" }} onClose={() => {}} />);
  await isi("ubah-cara-kirim", "kirim");
  await tunggu();
  expect(terkirim()).toEqual(expect.objectContaining({ header: { fulfillment_method: "kirim" }, other_city_rolls: "" }));
  expect(q("dampak-kota-lain").textContent).toContain("Katun Merah 60 meter di Bandung");
  expect(q("dampak-kota-pilih").value).toBe("pegang");
  expect(q("ubah-dampak-stok").textContent).toContain("60 meter dilepas, 60 meter dicadangkan");
  expect(q("ubah-dampak-persetujuan").textContent).toContain("langsung berlaku");
  expect(q("ubah-kirim").textContent).toBe("Simpan perubahan");
  await isi("dampak-kota-pilih", "lepas");
  expect(q("ubah-kirim").disabled).toBe(true);                // dampak lama tidak boleh dipakai untuk pilihan baru
  await tunggu();
  expect(terkirim().other_city_rolls).toBe("lepas");
});

test("barang sudah disiapkan: sebab dan saran tampil, tanpa isian; hanya harga → jumlah, ganti, dan hapus tidak ditawarkan", async () => {
  const blocked = { code: "sudah_disiapkan", message: "Barang pesanan ini sudah disiapkan gudang.", price_only: false,
    suggestions: [{ code: "retur", label: "Retur", text: "Barang yang sudah dikirim dikembalikan lewat Retur Penjualan." }] };
  layani({ ...KONTEKS, mode: "tertutup", blocked });
  await mount(<PermintaanPerubahan order={ORDER} onClose={() => {}} />);
  expect(q("ubah-terkunci").textContent).toContain("sudah disiapkan gudang");
  expect(q("ubah-terkunci").textContent).toContain("Retur:");
  expect(q("ubah-barang")).toBeNull();
  expect(q("ubah-kirim")).toBeNull();
  await act(async () => { roots.pop().unmount(); });

  layani({ ...KONTEKS, mode: "harga_saja", blocked: { ...blocked, price_only: true } });
  await mount(<PermintaanPerubahan order={ORDER} onClose={() => {}} />);
  expect(q("ubah-jumlah-p1").disabled).toBe(true);
  expect(q("ubah-hapus-p1")).toBeNull();
  expect(q("ubah-tambah-barang")).toBeNull();
  expect(q("ubah-pengiriman")).toBeNull();
  expect(q("ubah-harga-p1-preview")).toBeNull();
  await isi("ubah-harga-p1", "9000");
  expect(teks("ubah-harga-p1-preview")).toBe("Rp 9.000");      // nol-nya terbaca begitu harga diketik
  await tunggu();
  expect(terkirim()).toEqual(expect.objectContaining({ header: {}, lines: [{ product_id: "p1", price: 9000 }] }));
});

test("ada permintaan yang menunggu atau dampak ditolak server: tidak bisa dikirim, sebabnya tampil", async () => {
  layani({ ...KONTEKS, pending: { id: "amd0", number: "AMD-7", proposed_by: "Sari" } });
  mockPost.mockRejectedValue({ response: { status: 409, data: { detail: { code: "menunggu", message: "Permintaan AMD-7 masih menunggu persetujuan." } } } });
  await mount(<PermintaanPerubahan order={ORDER} onClose={() => {}} />);
  expect(q("ubah-menunggu").textContent).toContain("AMD-7");
  await isi("ubah-jumlah-p1", "90");
  await tunggu();
  expect(q("ubah-galat-dampak").textContent).toContain("masih menunggu persetujuan");
  expect(q("ubah-kirim").disabled).toBe(true);
});

test("diubah orang lain lebih dulu: ditolak, muat ulang mengambil isi terbaru, isian pengguna tetap ada", async () => {
  const kini = (quantity, version) => ({ ...KONTEKS, version, order: { items: [{ ...ORDER.items[0], quantity }] } });
  layani(kini(80, "v1"));                                     // daftar masih menulis 100, isi terbaru 80
  await mount(<PermintaanPerubahan order={ORDER} onClose={() => {}} />);
  expect(q("ubah-jumlah-p1").value).toBe("80");
  await isi("ubah-jumlah-p1", "90");
  await tunggu();
  expect(terkirim()).toEqual(expect.objectContaining({ version: "v1", lines: [{ product_id: "p1", quantity: 90 }] }));
  const pesan = "Pesanan ini baru saja diubah orang lain. Muat ulang lalu coba lagi.";
  mockPost.mockRejectedValue({ response: { status: 409, data: { detail: { code: "pesanan_berubah", message: pesan } } } });
  await klik("ubah-kirim");
  expect(q("ubah-galat-dampak").textContent).toContain(pesan);
  expect(q("ubah-kirim").disabled).toBe(true);
  layani(kini(70, "v2"));
  await act(async () => { [...q("ubah-galat-dampak").querySelectorAll("button")].find((b) => b.textContent.includes("Muat ulang")).click(); });
  await tunggu();
  expect(q("ubah-baris-p1").textContent).toContain("Semula 70 meter");
  expect(terkirim()).toEqual(expect.objectContaining({ version: "v2", lines: [{ product_id: "p1", quantity: 90 }] }));
  expect(q("ubah-kirim").disabled).toBe(false);
});

test("riwayat dibuka sebagai jendela: penyetuju melihat dampak yang sama, bukti, dan siapa yang memutus; izin harga ikut disyaratkan", async () => {
  const amd = { ...DAMPAK, stock: undefined, payment: undefined, invoice: undefined, id: "amd1", number: "AMD-1", jenis: "perubahan_pesanan", status: "pending_approval", doc_number: "KSC/SO-1", reason_label: "Permintaan toko",
    lines: [{ product_id: "p1", product_name: "Katun Merah", action: "ganti", to_product_name: "Katun Hijau", before: { quantity: 100, unit: "meter", price: 10000 },
      after: { quantity: 100, unit: "meter", price: 12000 }, delta: 222000 }], stock_impact: { lines: [] }, payment_impact: { paid: 500000, due_after: 700000, overpaid_after: 0 },
    invoice_impact: { number: "KSC/INV-1", note_kind: "debit_note", note_amount: 222000 }, extra_permission: "order.approve_price_edit",
    attachments: [{ id: "att1", filename: "chat.jpg", content_type: "image/jpeg" }], proposed_by: "Sari", proposed_by_id: "u1", policy_snapshot: {} };
  mockGet.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/amendments/doc/sales_order/so_1") ? { amendments: [amd], notes: [] }
    : url.endsWith("/amendments/amd1") ? amd : [] }));
  const user = (order) => ({ id: "u2", role: "manager", permissions: { finance_amendment: ["propose", "approve"], order } });
  await mount(<AmendmentTrailPanel order={ORDER} currentUser={user(["view"])} />);
  expect(q("amd-trail-row-amd1").textContent).toContain("Ganti Katun Merah → Katun Hijau");
  await klik("amd-trail-row-amd1");
  expect(q("amd-detail-dampak-baris-p1").textContent).toContain("Katun Hijau");
  expect(teks("amd-detail-dampak-faktur")).toContain("Nota Debit Rp 222.000");
  expect(teks("amd-detail-dampak-bayar")).toContain("Sisa tagihan menjadi Rp 700.000");
  expect(q("amd-detail-attachments-galeri").textContent).toBe("/api/amendments/amd1/attachments/att1 chat.jpg");
  expect(q("amd-decision-box").textContent).toContain("Keputusan diperlukan (Manajer atau Admin)");
  expect(q("amd-approve-btn")).toBeNull();                    // tanpa izin harga: hanya memantau
  expect(q("amd-noperm-warning").textContent).toContain("keputusan dilakukan oleh Manajer atau Admin");
  expect(q("amd-detail-policy")).toBeNull();
  await act(async () => { roots.pop().unmount(); });
  await mount(<AmendmentTrailPanel order={ORDER} currentUser={user(["view", "approve_price_edit"])} />);
  await klik("amd-trail-row-amd1");
  expect(q("amd-approve-btn").disabled).toBe(false);
});

test("tombol Ubah pesanan mengikuti izin, bukan nama peran; pesanan contoh dan yang batal tidak punya tombolnya", () => {
  expect(bolehAjukanPerubahan({ finance_amendment: ["propose"] }, ORDER)).toBe(true);
  expect(bolehAjukanPerubahan({ order: ["override"] }, ORDER)).toBe(true);
  expect(bolehAjukanPerubahan({ order: ["view"] }, ORDER)).toBe(false);
  expect(bolehAjukanPerubahan({ order: ["override"] }, { ...ORDER, status: "cancelled" })).toBe(false);
  expect(bolehAjukanPerubahan({ order: ["override"] }, { ...ORDER, order_type: "sample" })).toBe(false);
});
