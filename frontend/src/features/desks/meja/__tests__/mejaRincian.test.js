// Tinjauan MEJA-PERAN temuan 5 dan 7: rincian tiap antrean cukup untuk memutuskan, dan di HP tidak ada kolom yang terpotong.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import PelangganRingkas from "../../PelangganRingkas";
import { panelFor } from "../../deskPanels";
import PeriksaPesananRingkas from "../../../sales_admin/PeriksaPesananRingkas";
import { PreviewLines } from "../../../documents/preview/previewParts";
import { layarSempit } from "../../../../../jest/meja";

const mockGet = jest.fn();
jest.mock("../../../../services/apiClient", () => ({ __esModule: true, API: "/api", rememberDocEntities: () => {}, docEntityHeaders: () => ({}),
  default: { get: (...a) => mockGet(...a), defaults: { headers: { common: {} } } } }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const GUDANG = { id: "u1", role: "wh_admin", permissions: { wms: ["view", "scan"], logistics: ["view"], customer: ["view"], order: ["view"] } };
let roots = []; let kembaliLebar;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = (el) => (el?.textContent || "").replace(/\s+/g, " ").trim();
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => root.render(el));
  for (let i = 0; i < 4; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
}
const jawab = (peta) => mockGet.mockImplementation((u) => {
  const k = Object.keys(peta).find((x) => String(u).endsWith(x));
  return k ? Promise.resolve({ data: peta[k] }) : Promise.reject(new Error(`tidak dikenal: ${u}`));
});
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = ""; mockGet.mockReset(); kembaliLebar?.(); kembaliLebar = null;
});

const rincian = async (id, row) => {
  const queue = { id }; const Panel = panelFor(row, queue);
  await mount(<Panel row={row} queue={queue} currentUser={GUDANG} testPrefix="wh" diPanel />);
  return teks(document.body);
};

test("Surat jalan belum diangkut: barang, roll, jumlah, alamat, dan pesanannya", async () => {
  jawab({ "/shipments/loads": [{ id: "sj1", shipment_no: "KSC/SJ-1", order_id: "so1", order_number: "KSC/SO-1", customer_name: "Toko Ani", shipping_address: "Jl. Cibaduyut 12, Bandung",
    delivery_date: "2026-12-30", warehouse_name: "Gudang Soreang", seq: 1, products: [{ product_id: "p1", product_name: "Kain Satin", sku: "ST", qty: 200, unit: "yard", rolls: 2 }], ditolak: [] }] });
  const t = await rincian("sj_belum_diangkut", { ref_type: "shipment", ref_id: "sj1", number: "KSC/SJ-1", title: "Toko Ani", subtitle: "Kain Satin", order_number: "KSC/SO-1" });
  expect(mockGet).toHaveBeenCalledWith("/api/shipments/loads", { params: { shipment_id: "sj1" } });
  for (const x of ["Toko Ani", "Pesanan", "KSC/SO-1", "Jl. Cibaduyut 12, Bandung", "Kain Satin", "2 roll", "200 yard"]) expect(t).toContain(x);
  expect(t).not.toContain("Keterangan");
});

test("Siapkan barang keluar: pelanggan, alamat, tiap roll beserta raknya; rak kosong ditulis", async () => {
  jawab({ "/outbound/tasks/t1/pick-list": { task_id: "t1", unit: "yard", tugas: { order_id: "so1", order_number: "KSC/SO-1", customer_name: "Toko Ani", alamat_tujuan: "Jl. Cibaduyut 12", penerima: "Bu Ani",
    tanggal_kirim: "2026-12-30", product_name: "Kain Satin", sku: "ST", quantity: 100, picked_qty: 50, unit: "yard" },
    rolls: [{ id: "r1", roll_no: "RL-1", bin_code: "A-03-1", length_remaining: 50, unit: "yard", picked: true }, { id: "r2", roll_no: "RL-2", length_remaining: 50, unit: "yard" }], pending_cuts: [] } });
  const t = await rincian("outbound", { ref_type: "wms_task", ref_id: "t1", number: "KSC/SO-1", title: "Toko Ani", subtitle: "Kain Satin" });
  for (const x of ["Toko Ani", "Bu Ani, Jl. Cibaduyut 12", "Kain Satin", "RL-1", "A-03-1", "RL-2", "Belum diisi", "50 dari 100 yard"]) expect(t).toContain(x);
});

test("Kiriman belum ditutup: alamat, penerima beserta teleponnya, dan barang per surat jalan", async () => {
  jawab({ "/logistics/deliveries/lg1": { id: "lg1", number: "KSC/LG-1", mode: "expedition", courier_name: "JNE", tracking_no: "JT1", destination: "Jl. Cibaduyut 12", receiver_name_hint: "Bu Ani", receiver_phone: "0812",
    orders: [{ order_id: "so1", order_number: "KSC/SO-1", customer_name: "Toko Ani" }] },
  "/logistics/deliveries/lg1/manifest": { orders: [{ order_id: "so1", shipments: [{ shipment_id: "sj1", shipment_no: "KSC/SJ-1", products: [{ product_id: "p1", product_name: "Kain Satin", qty: 200, unit: "yard", rolls: 2 }] }] }] } });
  const t = await rincian("logistik", { ref_type: "logistics_delivery", ref_id: "lg1", number: "KSC/LG-1", title: "Toko Ani" });
  for (const x of ["Toko Ani", "Jl. Cibaduyut 12", "Bu Ani, 0812", "JNE", "resi JT1", "KSC/SJ-1", "Kain Satin", "2 roll"]) expect(t).toContain(x);
});

test("Retur terima & periksa: petugas gudang tanpa izin sales_return.view tetap membaca barang dan alasannya", async () => {
  jawab({ "/sales-returns/rt1": { id: "rt1", number: "KSC/RJ-1", status: "approved", order_id: "so1", order_number: "KSC/SO-1", customer_name: "Toko Ani", reason: "Warna belang",
    items: [{ product_id: "p1", product_name: "Kain Satin", quantity_returned: 25, unit: "yard", reason: "Warna belang" }] } });
  const t = await rincian("retur_terima_qc", { ref_type: "sales_return", ref_id: "rt1", number: "KSC/RJ-1", title: "Toko Ani" });
  for (const x of ["Kain Satin", "25", "Warna belang", "KSC/SO-1"]) expect(t).toContain(x);
});

test("Pelanggan tanpa sales: kontak, alamat, riwayat pesanan, dan siapa yang terakhir melayani; tanpa izin kartu hanya barisnya", async () => {
  jawab({ "/customers/c1/360": { id: "c1", pic_name: "Pak Hendra", phone: "0813", addresses: [{ address: "Jl. Lama 1", city: "Bogor", is_primary: true, archived_at: "2026-01-01" }, { address: "Jl. Mangga 45", city: "Jakarta" }],
    stats: { total_orders: 6, lifetime_value: 22588765, last_order_date: "2026-12-23", last_order_number: "KSC/SO-72" }, order_history: [{ sales_name: "Budi" }] } });
  await mount(<PelangganRingkas id="c1" nama="Toko Kain" kota="Jakarta" perms={GUDANG.permissions} testPrefix="d" />);
  for (const x of ["Pak Hendra, 0813", "Jl. Mangga 45, Jakarta", "6 pesanan", "22.588.765", "KSC/SO-72", "Budi"]) expect(teks(q("d-customer-panel"))).toContain(x);
  expect(teks(q("d-customer-panel"))).not.toContain("Jl. Lama 1");   // alamat yang diarsipkan tidak ditawarkan (`utils/alamatPelanggan`)
  mockGet.mockClear();
  await mount(<PelangganRingkas id="c1" nama="Toko Kain" kota="Bandung" perms={{}} testPrefix="tanpa" />);
  expect(mockGet).not.toHaveBeenCalled(); expect(teks(q("tanpa-customer-panel"))).toContain("Bandung");
});

const PV = { id: "so1", number: "KSC/SO-1", customer_name: "Toko Ani", created_at: "2026-12-20T03:00:00+00:00", fulfillment_method: "kirim", grand_total: 950000,
  shipping_address: { recipient_name: "Bu Ani", address: "Jl. Cibaduyut 12", city: "Bandung", phone: "0812" },
  items: [{ product_id: "p1", product_name: "Kain Satin", sku: "ST", quantity: 40, unit: "yard", price: 25000, discount_percent: 5, line_total: 950000, stock_ok: true, available_qty: 90 }] };
const ISI = (daftar) => ({ data: { order_preview: { ...PV, kiriman: daftar }, checks: [], blocking_gaps: [] }, note: "", setNote: () => {}, hold: "", setHold: () => {}, bisa: true });
const kiriman = (ke, x) => ({ rencana_id: `k${ke}`, kiriman_ke: ke, cara: "kirim", penerima: "Bu Ani", telepon: "0812", alamat_tujuan: `Alamat ${ke}`, tanggal: `2026-12-3${ke - 1}`, kurir: "Armada sendiri", baris: [{ product_name: `Kain ${ke}`, qty: 20, unit: "yard" }], ...x });

test("Periksa & lepas: tanggal kirim, kurir, telepon, tanggal pesanan, harga satuan, dan diskon terbaca tanpa menyorot", async () => {
  await mount(<PeriksaPesananRingkas {...ISI([kiriman(1)])} />);
  const t = teks(document.body);
  for (const x of ["Tanggal pesanan", "20 Des 2026", "Telepon penerima", "0812", "30 Des 2026", "Armada sendiri", "25.000 per yard", "diskon 5%"]) expect(t).toContain(x);
  expect(q("verify-preview-kiriman")).toBeNull();
});

test("Periksa & lepas, pesanan dipecah: isi, alamat, tanggal, dan kurir tiap kiriman; yang kosong ditulis", async () => {
  await mount(<PeriksaPesananRingkas {...ISI([kiriman(1), kiriman(2, { telepon: "", kurir: "", tanggal: "" })])} />);
  expect(teks(q("verify-preview-kiriman"))).toContain("Dikirim 2 kali");
  for (const x of ["Alamat 1", "30 Des 2026", "Armada sendiri", "Kain 1 20 yard"]) expect(teks(q("verify-kiriman-1"))).toContain(x);
  for (const x of ["Alamat 2", "Tanggal belum ditentukan", "kurir belum ditentukan", "telepon belum diisi"]) expect(teks(q("verify-kiriman-2"))).toContain(x);
});

test("HP: baris rincian menjadi kartu dengan semua kolomnya; komputer tetap tabel", async () => {
  const kolom = [{ key: "a", label: "Barang", render: (r) => r.a }, { key: "b", label: "Jumlah", align: "right", render: (r) => r.b }, { key: "c", label: "Alasan", render: (r) => r.c },
    { key: "d", label: "Harga", align: "right", render: (r) => r.d }, { key: "e", label: "Subtotal", align: "right", render: (r) => r.e }];
  const rows = [{ id: "1", a: "Kain Satin", b: "40 yard", c: "Warna belang di ujung roll", d: "Rp 25.000", e: "Rp 950.000" }];
  await mount(<PreviewLines columns={kolom} rows={rows} testId="lebar" />);
  expect(q("lebar").querySelector("table") || q("lebar").closest("table") || (q("lebar").tagName === "TABLE")).toBeTruthy();
  kembaliLebar = layarSempit();
  await mount(<PreviewLines columns={kolom} rows={rows} testId="hp" />);
  expect(q("hp").querySelector("table")).toBeNull();
  for (const x of ["Kain Satin", "40 yard", "Warna belang di ujung roll", "Rp 25.000", "Rp 950.000"]) expect(teks(q("hp"))).toContain(x);
});
