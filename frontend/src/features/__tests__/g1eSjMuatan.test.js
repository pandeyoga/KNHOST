// G1-E (SJ-1 + SJ-2) — Surat Jalan per muatan di layar (keputusan pemilik §O13: satu SJ = SO × gudang × truk, nomor
// mandiri + "Pengiriman ke-n", packing list = lampiran SJ, cetakan HTML lama dipensiunkan).
//  (a) Rincian pesanan: satu baris per nomor SJ + bar cetak jenis `shipment` per kepala nomor; tanpa `wms.view` tidak dimuat.
//  (b) Satu surat jalan per kiriman dibuat di Pengiriman, Siap dimuat (`logistics/__tests__/gbG4ALogistik.test.js`).
//  (c) Logistik: sopir melihat nomor SJ unik, manifest dicetak sebagai dokumen resmi (`delivery_manifest`).
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true, API: "/api",
  default: {
    get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), put: () => Promise.resolve({ data: {} }),
    patch: () => Promise.resolve({ data: {} }), delete: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } },
  },
}));
jest.mock("../../components/KNSelect", () => {
  const M = ({ value, onValueChange, options = [], "data-testid": tid, disabled }) => (
    <select data-testid={tid} value={value ?? ""} disabled={disabled} onChange={(e) => onValueChange(e.target.value)}>
      {!options.some((o) => o.value === "") && <option value="" />}
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: M, KNSelect: M };
});
jest.mock("../documents/DocumentActionsBar", () => (p) => (
  <span data-testid={`dab-${p.docType}-${p.sourceId}`} data-number={p.number} data-label={p.label} />));
jest.mock("../../utils/feedback", () => ({ notifySuccess: jest.fn(), notifyError: jest.fn() }));

import SuratJalanMuatanList from "../logistics/SuratJalanMuatanList";
import DriverTodayPanel from "../logistics/DriverTodayPanel";
import ManifestPanel from "../logistics/ManifestPanel";
import { uniqueNos } from "../logistics/logisticsApi";
import OrderJourneyPanel from "../orders/OrderJourneyPanel";

if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = (el) => (el ? el.textContent.replace(/\s+/g, " ").trim() : "");
const tick = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await tick(); await tick();
  return host;
}
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = []; document.body.innerHTML = "";
});
beforeEach(() => {
  mockGet.mockReset(); mockPost.mockReset();
});

const LOADS = [
  { id: "shp_a1", head_id: "shp_a1", shipment_no: "KSC/SJ-00101", seq: 1, entity_id: "ent_ksc", warehouse_id: "wh1",
    warehouse_name: "Gudang Soreang", product_name: "Kain Satin + 1 barang lain", qty_rolls: 3, qty_text: "300 yard",
    logistics_id: "lgs1", logistics_number: "KSC/LG-0040", stage: "in_transit", stage_label: "Dalam perjalanan" },
  { id: "shp_b1", head_id: "shp_b1", shipment_no: "KSC/SJ-00102", seq: 2, entity_id: "ent_ksc", warehouse_id: "wh1",
    warehouse_name: "Gudang Soreang", product_name: "Kain Satin", qty_rolls: 2, qty_text: "200 yard",
    logistics_id: "", logistics_number: "", stage: "", stage_label: "Belum diangkut" },
];

test("(a) daftar SJ per muatan: satu baris per nomor, Pengiriman ke-n, cetak jenis shipment per kepala", async () => {
  mockGet.mockImplementation((url) => Promise.resolve({ data: url === "/api/shipments/loads" ? LOADS : [] }));
  await mount(<SuratJalanMuatanList orderId="so1" currentUser={{ permissions: { wms: ["view"] } }} testId="sj" />);
  expect(mockGet).toHaveBeenCalledWith("/api/shipments/loads", { params: { order_id: "so1" } });
  expect(teks(q("sj-seq-shp_a1"))).toBe("Pengiriman ke-1");
  expect(teks(q("sj-seq-shp_b1"))).toBe("Pengiriman ke-2");
  expect(teks(q("sj-isi-shp_a1"))).toBe("Kain Satin + 1 barang lain, Gudang Soreang, 3 roll, 300 yard");
  expect(q("dab-shipment-shp_a1").getAttribute("data-number")).toBe("KSC/SJ-00101");
  expect(q("dab-shipment-shp_b1")).not.toBeNull();
  expect(teks(q("sj-lg-shp_a1"))).toContain("KSC/LG-0040, Dalam perjalanan");
  expect(q("sj-lg-none-shp_b1")).not.toBeNull();
});

test("(a) tanpa izin wms.view daftar SJ tidak dimuat; galat tidak ditelan menjadi 'belum ada'", async () => {
  await mount(<SuratJalanMuatanList orderId="so1" currentUser={{ permissions: { order: ["view"] } }} testId="sj" />);
  expect(mockGet).not.toHaveBeenCalled();
  expect(q("sj")).toBeNull();
  mockGet.mockRejectedValue({ response: { status: 500, data: { detail: "Server sibuk" } } });
  await mount(<SuratJalanMuatanList orderId="so1" currentUser={{ permissions: { wms: ["view"] } }} testId="sj2" />);
  expect(teks(q("sj2-error"))).toContain("Server sibuk");
  expect(q("sj2-empty")).toBeNull();
});

test("(c) sopir melihat nomor SJ unik; manifest dicetak sebagai dokumen resmi", async () => {
  expect(uniqueNos({ shipment_nos: ["SJ-9", "SJ-9", "SJ-10"] })).toEqual(["SJ-9", "SJ-10"]);
  mockGet.mockImplementation(() => Promise.resolve({ data: [{ id: "lgs1", number: "KSC/LG-0040", status: "loaded",
    customer_name: "Toko P", shipment_nos: ["SJ-9", "SJ-9", "SJ-10"], eta: "2026-11-30" }] }));
  await mount(<DriverTodayPanel params={{}} onOpen={() => {}} refreshKey={0} />);
  expect(teks(q("driver-task-lgs1"))).toContain("SJ SJ-9, SJ-10");
  expect(teks(q("driver-task-lgs1"))).not.toContain("SJ-9, SJ-9");
  document.body.innerHTML = "";
  mockGet.mockImplementation(() => Promise.resolve({ data: {
    number: "KSC/LG-0040", mode_label: "Ekspedisi", totals: { orders: 1, shipments: 1, rolls: 2 },
    orders: [{ order_id: "so1", order_number: "KSC/SO-1", customer_name: "Toko P", shipments: [
      { shipment_id: "shp_b1", shipment_no: "KSC/SJ-00102", product_name: "Kain Satin + 1 barang lain", qty_text: "200 yard",
        warehouse_name: "Gudang Soreang", rolls: [{ roll_id: "r1", roll_no: "RL-1" }, { roll_id: "r2", roll_no: "RL-2" }] }] }] } }));
  // G3-A — bar manifest digambar bila `document.view` dipegang (daftar jenis dokumen `GET /pdf/doc-types`); editor peran
  // selalu menyertakan Lihat bersama Cetak, jadi prasyarat uji ini dilengkapi (harapan tidak berubah).
  await mount(<ManifestPanel deliveryId="lgs1" currentUser={{ permissions: { document: ["view", "print"] } }} />);
  expect(q("dab-delivery_manifest-lgs1").getAttribute("data-label")).toBe("Manifest Kendaraan");
  await act(async () => { q("logistics-manifest-toggle").click(); });
  await tick();
  expect(teks(q("logistics-manifest-sj-shp_b1"))).toContain("KSC/SJ-00102 Kain Satin + 1 barang lain, 200 yard");
  expect(q("logistics-manifest-print")).toBeNull();            // dulu cetak layar peramban (window.print)
});

test("(a) Perjalanan Pesanan: satu baris per nomor SJ dengan Pengiriman ke-n", async () => {      // C6 — dari posisi pesanannya, sama dengan rincian pesanan
  const x = (roll, qty) => ({ roll, jumlah: [{ qty, unit: "yard" }] });
  mockGet.mockImplementation(() => Promise.resolve({ data: { steps: [], progress: { percent: 50 }, fulfillment: {},
    warehouse_tasks: [], logistics: [], receipts: [], tax_invoices: [], shipments: [], posisi: { order_id: "so1", dipesan: x(6, 600), terkirim: x(5, 500), belum_terkirim: x(1, 100), barang: [],
      bagian: [{ kunci: "jalan", label: "Di jalan", ...x(5, 500) }, { kunci: "gudang", label: "Disiapkan gudang", ...x(1, 100) }], kiriman: [
      { id: "shp_a1", shipment_no: "KSC/SJ-00101", ke: 1, roll: 3, qty_text: "300 yard + 20 kg", kunci: "diterima", label: "Sudah diterima", barang: [{ product_name: "Kain Satin", roll: 2, qty: 300, unit: "yard" }, { product_name: "Rib", roll: 1, qty: 20, unit: "kg" }] },
      { id: "shp_b1", shipment_no: "KSC/SJ-00102", ke: 2, roll: null, qty_text: "200 yard", kunci: "jalan", label: "Di jalan", barang: [{ product_name: "Kain Satin", roll: null, qty: 200, unit: "yard" }] }] } } }));
  await mount(<OrderJourneyPanel orderId="so1" orderNumber="KSC/SO-1" />);
  expect(teks(q("journey-shipments-1"))).toContain("Pengiriman ke-1: 3 roll"); expect(teks(q("journey-shipments-1"))).toContain("KSC/SJ-00101"); expect(teks(q("journey-shipments-1"))).toContain("Kain Satin 2 roll, Rib 1 roll");
  expect(teks(q("journey-shipments-2"))).toContain("Pengiriman ke-2: 200 yard"); expect(teks(q("journey-shipments-2"))).toContain("Di jalan");
  expect(teks(q("journey-posisi-isi-terkirim"))).toContain("5 roll"); expect(teks(q("journey-posisi-isi-sisa"))).toContain("1 roll");
  expect(q("journey-tasks")).toBeNull();      // hitungan tugas gudang yang lama tidak tampil lagi
});
