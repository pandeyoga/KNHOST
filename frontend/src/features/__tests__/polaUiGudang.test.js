// Pola UI gelombang Gudang (pemilik 16 Nov — docs/blueprint/masukan-pemilik/2026-11-16_UI_MEJA_DAN_MENU.md):
// M26 Operasi Gudang › Barang Masuk / Barang Keluar / Cutting = SATU pola (bilah Cari → Status ▾ → Jenis ▾ → Gudang ▾ →
//     jumlah → aksi; daftar berbaris; rincian di panel kanan hanya saat dibuka; keadaan daftar = EmptyState).
// M29 Lokasi Rak — kepala satu baris + ?, paling banyak empat tab tanpa kartu yang mengulang isinya (GUDANG-2), roll yang belum punya rak = tabel berkolom.
// M24 SPK Inspeksi — 9 chip jenis + 7 chip status → dropdown; kartu angka = saringan cepat.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

import BarangKeluar from "../wms/outbound/BarangKeluar";
import GoodsReceiptsView from "../wms/grn/GoodsReceiptsView";
import CuttingOpsView from "../wms/CuttingOpsView";
import LocationPutawayView from "../wms/LocationPutawayView";
import InspectionsView from "../inspections/InspectionsView";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true, API: "/api",
  default: {
    get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), put: () => Promise.resolve({ data: {} }),
    patch: () => Promise.resolve({ data: {} }), delete: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } },
  },
}));
const mockListPage = jest.fn();
jest.mock("../wms/grn/grnApi", () => ({
  __esModule: true,
  grnApi: { listPage: (...a) => mockListPage(...a) },
  errText: () => "gagal",
  STATUS: { draft: { label: "Draf" }, review: { label: "Tinjau SJ" }, counting: { label: "Hitung" }, closed: { label: "Ditutup" } },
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
jest.mock("../../hooks/useDomainEnums", () => () => ({ options: () => [], loading: false }));
jest.mock("../../hooks/useReceivingMode", () => () => ({ data: { entities: [] }, isGrn: () => false, entityOf: () => null }));
jest.mock("../../hooks/useReceivingUom", () => () => ({ options: null, runPreview: () => {} }));
jest.mock("../wms/inbound/InboundTaskPanel", () => ({
  __esModule: true, default: () => <div data-testid="inbound-panel-stub" />, TaskBadge: ({ status }) => <span>{status}</span>,
}));
jest.mock("../wms/inbound/ScanLabelStatsCard", () => () => null);
jest.mock("../wms/grn/SupplierVariancePanel", () => () => null);
jest.mock("../wms/grn/GrnCreateWizard", () => () => null);
jest.mock("../wms/grn/GrnDetail", () => () => <div data-testid="grn-detail-stub" />);
jest.mock("../wms/LoadingCheckPanel", () => () => null);
jest.mock("../wms/SampleCutPanel", () => () => <div data-testid="sample-cut-stub" />);
jest.mock("../orders/DispatchPaymentGatePanel", () => () => null);
jest.mock("../wms/PutawayOrdersPanel", () => () => <div data-testid="pa-stub" />);
jest.mock("../wms/location/OrphanPanel", () => () => <div data-testid="orphans-stub" />);
jest.mock("../wms/location/StockTreePanel", () => () => <div data-testid="stock-stub" />);
jest.mock("../inspections/InspectionFormModal", () => () => null);
jest.mock("../inspections/RandomCheckModal", () => () => null);
jest.mock("../inspections/InspectionDetailPanel", () => () => null);
jest.mock("../../utils/feedback", () => ({ notifySuccess: jest.fn(), notifyError: jest.fn() }));
jest.mock("../../utils/rollLabels", () => ({ printSampleLabel: jest.fn(), printSampleLabels: jest.fn() }));
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const all = (sel) => [...document.body.querySelectorAll(sel)];
const tick = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await tick();
  await tick();
  return host;
}
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = [];
  document.body.innerHTML = "";
  mockGet.mockReset(); mockPost.mockReset(); mockListPage.mockReset();
});
const pilih = async (el, v) => act(async () => {
  Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(el, v);
  el.dispatchEvent(new Event("change", { bubbles: true }));
});
const typeIn = async (el, v) => act(async () => {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, v);
  el.dispatchEvent(new Event("input", { bubbles: true }));
});
/** Urutan saringan di bilah daftar (cari/dropdown) menurut DOM. */
const toolbarOrder = (toolbarId) => [...q(toolbarId).querySelectorAll("input[data-testid], select[data-testid]")]
  .map((e) => e.dataset.testid);

// ── M26 · Barang Keluar ───────────────────────────────────────────────────────────────────────────────────────────
const PL = (x) => ({ rencana_id: "rk", order_number: "KSC/SO-1", customer_name: "Toko A", entity_name: "Sukacita", status: "belum_diambil", status_label: "Belum diambil", cara: "kirim", tanggal: "2026-12-30",
  roll: { total: 4, diambil: 1, dibawa: 0, tiba: 0 }, jumlah: [{ qty: 200, unit: "yard" }], menunggu_lain: [], task_ids: ["t1"], jalur: { cara: "langsung" }, ...x });
const PL_GUDANG = [
  { warehouse_id: "wh1", gudang: "Gudang Bandung", jalur: { cara: "transit", transit_nama: "Gedung Transit" }, picking_list: [PL({ order_id: "so1", warehouse_id: "wh1" })] },
  { warehouse_id: "wh2", gudang: "Gudang Jakarta", jalur: { cara: "langsung" }, picking_list: [PL({ order_id: "so1", warehouse_id: "wh2" }), PL({ order_id: "so2", warehouse_id: "wh2", order_number: "KSC/SO-2", customer_name: "Toko B", tahan: { kode: "bayar", kalimat: "Pesanan ini belum dibayar." } })] },
];

describe("M26 — Barang Keluar: satu bilah, picking list per gudang, dan rinciannya", () => {
  beforeEach(() => {
    mockGet.mockImplementation(async (url) => (url === "/api/picking-list" ? { data: { gudang: PL_GUDANG } }
      : url.startsWith("/api/picking-list/") ? { data: { ...PL_GUDANG[0].picking_list[0], gudang: "Gudang Bandung", jalur: PL_GUDANG[0].jalur, barang: [], bawaan: [], rolls: [], aksi: { bawa: { boleh: false, sebab: "Belum ada roll yang diambil.", roll: 0, roll_ids: [] } } } }
      : { data: url.includes("saved-views") || url.includes("tertahan") ? [] : { items: [] } }));
  });

  test("urutan Cari → Keadaan → Gudang; pesanan yang sama di dua gudang tampil di kelompok gudangnya masing-masing", async () => {
    await mount(<BarangKeluar user={{ permissions: {} }} />);
    expect(toolbarOrder("pl-bilah").slice(0, 3)).toEqual(["pl-cari", "pl-status", "pl-gudang"]);
    expect(q("pl-bilah-count").textContent).toBe("3 picking list");
    expect(all('[data-testid^="pl-gudang-wh"]').map((g) => g.querySelectorAll("button").length)).toEqual([1, 2]);
    expect(q("pl-gudang-wh1").contains(q("pl-wh1-so1"))).toBe(true); expect(q("pl-gudang-wh2").contains(q("pl-wh2-so1"))).toBe(true);
    expect(q("pl-wh1-so1").textContent).toMatch(/Toko A.*KSC\/SO-1.*1 dari 4 roll/);
    expect(q("pl-wh2-so2").textContent).toMatch(/Ditahan.*Pesanan ini belum dibayar\./);      // sebabnya terbaca di daftar, tanpa membukanya dulu
    expect(q("pl-belum-pilih")).not.toBeNull();
    await act(async () => { q("pl-wh1-so1").click(); }); await tick();
    expect(q("pl-rinci")).not.toBeNull(); expect(q("pl-belum-pilih")).toBeNull();
  });

  test("Keadaan ▾ dan Gudang ▾ menyaring di server", async () => {
    await mount(<BarangKeluar user={{ permissions: {} }} />);
    const terakhir = () => mockGet.mock.calls.filter(([url]) => url === "/api/picking-list").pop()[1].params;
    await pilih(q("pl-status"), "diambil"); await tick();
    expect(terakhir()).toMatchObject({ status: "diambil" });
    await pilih(q("pl-status"), ""); await tick();
    expect([...q("pl-gudang").options].map((o) => o.textContent)).toEqual(["Semua gudang", "Gudang Bandung", "Gudang Jakarta"]);
    await pilih(q("pl-gudang"), "wh1"); await tick();
    expect(terakhir()).toMatchObject({ gudang: "wh1" });
  });
});

// ── M26 · Barang Masuk (Kedatangan + Scan Terima per PO) ─────────────────────────────────────────────────────────
const GRNS = [
  { id: "g1", number: "KSC/GRN-1", status: "counting", partner_type: "supplier", partner_name: "PT Benang",
    warehouse_id: "wh1", warehouse_name: "Gudang Bandung", lines: 2, pages: 1, open_blockers: 0, created_at: "2026-11-16T03:00:00Z" },
  { id: "g2", number: "KSC/GRN-2", status: "review", partner_type: "makloon", partner_name: "CV Celup",
    warehouse_id: "wh2", warehouse_name: "Gudang Jakarta", lines: 1, pages: 1, open_blockers: 1, created_at: "2026-11-16T04:00:00Z" },
];

describe("M26 — Barang Masuk: bilah daftar sama, tombol buat di bilah, kartu berpetak → baris", () => {
  const ADMIN = { permissions: { goods_receipt: ["view", "create"], wms: ["view", "update"] } };
  beforeEach(() => {
    mockListPage.mockImplementation(async () => ({ rows: GRNS, res: { headers: { "x-total-count": "2" } } }));
    mockGet.mockImplementation(async (url) => (url === "/api/inbound/tasks" || url.startsWith("/api/inbound/tasks?")
      ? { data: [{ id: "it1", po_id: "po1", po_number: "KSC/PO-9", status: "receiving", sku: "LRK", product_name: "Lurik",
        supplier_name: "PT Benang", warehouse_id: "wh1", warehouse_name: "Gudang Bandung", expected_qty: 10, received_qty: 4, unit: "yard" }] }
      : { data: [] }));
  });

  test("Kedatangan: Cari → Status → Jenis → Gudang; satu tombol 'Kedatangan baru' di ujung bilah", async () => {
    await mount(<GoodsReceiptsView currentUser={ADMIN} selectedEntity="all" />);
    expect(all('[data-testid^="grn-filter-"]').map((e) => e.dataset.testid)).toEqual(["grn-filter-bar", "grn-filter-bar-count"]);   // tanpa chip
    expect(toolbarOrder("grn-filter-bar")).toEqual(["grn-search", "grn-status", "grn-kind", "grn-wh"]);
    expect(q("grn-filter-bar").contains(q("grn-new-button"))).toBe(true);
    expect(all("button").filter((b) => /Kedatangan baru/.test(b.textContent))).toHaveLength(1);
    expect(q("grn-list").contains(q("grn-card-g1"))).toBe(true);
    expect(q("grn-filter-bar-count").textContent).toBe("2 kedatangan");
    expect([...q("grn-list").querySelectorAll("thead th")].map((e) => e.textContent)).toContain("Pemasok atau mitra");   // G7-L3 — kepala kolom
  });

  test("Status ▾ memakai nilai chip lama (server); Jenis ▾ & Gudang ▾ menyaring kedatangan termuat", async () => {
    await mount(<GoodsReceiptsView currentUser={ADMIN} selectedEntity="all" />);
    expect([...q("grn-status").options].map((o) => o.value))
      .toEqual(["", "draft,review", "counting", "reconcile,closing", "closed", "rejected,cancelled"]);
    await pilih(q("grn-status"), "draft,review");
    await tick();
    expect(mockListPage).toHaveBeenLastCalledWith({ status: "draft,review", q: "" });
    await pilih(q("grn-kind"), "makloon");
    expect(q("grn-card-g1")).toBeNull();
    expect(q("grn-card-g2")).not.toBeNull();
    expect(q("grn-filter-bar-count").textContent).toBe("1 kedatangan");
    await pilih(q("grn-kind"), "");
    await pilih(q("grn-wh"), "wh1");
    expect(q("grn-card-g1")).not.toBeNull();
    expect(q("grn-card-g2")).toBeNull();
    await act(async () => { q("grn-card-g1").click(); });
    expect(q("grn-detail-stub")).not.toBeNull();   // rincian kedatangan = halaman sendiri (templat C)
  });

  test("Scan Terima per PO: bilah sama (Cari → Status → Gudang), panel hanya saat tugas dibuka", async () => {
    await mount(<GoodsReceiptsView currentUser={ADMIN} selectedEntity="all" />);
    await act(async () => { q("grn-view-tab-legacy").click(); });
    await tick();
    expect(all('[data-testid^="filter-status-"]')).toHaveLength(0);
    expect(toolbarOrder("inbound-filters")).toEqual(["inbound-search", "inbound-status", "inbound-wh"]);
    expect(q("inbound-filters-count").textContent).toBe("1 tugas");
    expect(document.body.textContent).not.toMatch(/Pilih tugas dari daftar/);
    expect(q("inbound-panel-stub")).toBeNull();
    await act(async () => { q("inbound-task-it1").click(); });
    expect(q("inbound-panel-stub")).not.toBeNull();
    await pilih(q("inbound-status"), "qc_check");
    await tick();
    expect(mockGet.mock.calls.some(([url]) => url === "/api/inbound/tasks?status=qc_check")).toBe(true);
    await typeIn(q("inbound-search"), "tidak-ada");
    expect(q("inbound-list-empty")).not.toBeNull();
  });
});

// ── M26 · Cutting ────────────────────────────────────────────────────────────────────────────────────────────────
const CUT_TASKS = [
  { id: "c1", task_subtype: "sample_cut", status: "created", picked_qty: 0, order_id: "so5", order_number: "KSC/SOS-5",
    customer_name: "Toko Uji", warehouse_id: "wh1", warehouse_name: "Gudang Bandung", product_name: "Katun", quantity: 1, unit: "yard" },
  { id: "c2", task_subtype: "sample_cut", status: "created", picked_qty: 0, order_id: "so5", order_number: "KSC/SOS-5",
    customer_name: "Toko Uji", warehouse_id: "wh1", warehouse_name: "Gudang Bandung", product_name: "Rayon", quantity: 1, unit: "yard" },
];

describe("G7-L3 — Cutting: satu daftar, satu bilah, isi dibuka di jendela", () => {
  beforeEach(() => {
    mockGet.mockImplementation(async (url) => (url === "/api/outbound/tasks" ? { data: CUT_TASKS }
      : url === "/api/warehouses" ? { data: [{ id: "wh1", name: "Gudang Bandung" }, { id: "wh2", name: "Gudang Jakarta" }] }
        : url === "/api/inventory/pending-cuts" ? { data: { items: [{ reservation_id: "rv1", roll_id: "r9", roll_no: "RL-9", qty: 20, parent_length: 25,
          unit: "kg", warehouse_id: "wh2", order_number: "KSC/SO-62", product_name: "Rayon Navy" }] } }
          : url === "/api/inventory/cut-children-unverified" ? { data: { items: [] } } : { data: [] }));
  });

  test("bilah Cari → Tahap → Jenis → Gudang; satu daftar untuk paket contoh & roll pesanan", async () => {
    await mount(<CuttingOpsView />);
    expect(all('[data-testid^="cutting-ops-stage-"]')).toHaveLength(0);
    expect(toolbarOrder("cutting-ops-toolbar")).toEqual(["cutting-ops-search", "cutting-ops-stage", "cutting-ops-kind", "cutting-ops-wh"]);
    expect(q("cutting-ops-cut-wh")).toBeNull();
    expect(q("cutting-ops-toolbar-count").textContent).toBe("2 potongan");   // G7-L3 — dua antrean jadi satu daftar
    expect(q("cutting-pkg-so5").textContent).toContain("Katun dan 1 kain lain");
    expect(q("cutting-roll-rv1").textContent).toContain("Rayon Navy");
    await pilih(q("cutting-ops-kind"), "so");
    expect(q("cutting-pkg-so5")).toBeNull();
    expect(q("cutting-roll-rv1")).not.toBeNull();
    await pilih(q("cutting-ops-wh"), "wh1");
    expect(q("cutting-ops-empty")).not.toBeNull();   // saringan tanpa hasil = EmptyState baku, kepala kolom tetap
    expect(q("cutting-ops").querySelectorAll("thead th").length).toBeGreaterThan(5);
  });

  test("klik baris roll pesanan → isian potong di jendela", async () => {
    await mount(<CuttingOpsView />);
    await act(async () => { q("cutting-roll-rv1").click(); });
    expect(q("pending-cut-actual-rv1")).not.toBeNull();
    expect(q("pending-cut-confirm-rv1")).not.toBeNull();
  });

  test("klik paket → jendela rincian berisi baris potong", async () => {
    await mount(<CuttingOpsView />);
    expect(q("cutting-line-c1")).toBeNull();
    expect(all("button").some((b) => b.textContent === "Rincian")).toBe(false);
    await act(async () => { q("cutting-pkg-so5").click(); });
    expect(q("cutting-detail-so5")).not.toBeNull();
    expect(q("cutting-line-c1")).not.toBeNull();
    expect(q("cutting-detail-cut-all-so5").textContent).toMatch(/Potong semua \(2\)/);
    await act(async () => { q("cutting-line-manual-c2").click(); });
    expect(q("sample-cut-stub")).not.toBeNull();
    await act(async () => { q("cutting-detail-so5-close").click(); });
    expect(q("cutting-detail-so5")).toBeNull();
  });
});

// ── M29 · Lokasi Rak ─────────────────────────────────────────────────────────────────────────────────────────────
// GUDANG-2 (pemilik, 28 Des): empat kartu angka dan tujuh tab yang isinya sama diganti empat tab; angkanya sekali saja, di daftar zona.
describe("M29 — Lokasi Rak: kepala satu baris, empat tab, roll yang belum punya rak berbentuk tabel", () => {
  beforeEach(() => {
    mockGet.mockImplementation(async (url) => {
      if (url === "/api/wms/my-location-scope") return { data: {} };
      if (url === "/api/warehouses/isi-rak") return { data: { items: [{ id: "wh1", nama: "Gudang Utama", kota: "Bandung", rak_terisi: 0, rak_total: 1, roll_total: 2, roll_belum_dirak: 2, roll_tak_terdaftar: 0 }] } };
      if (url === "/api/warehouses/wh1/locations") return { data: { warehouse: { name: "Gudang Utama" }, rev: 0, total_rolls: 2,
        zones: [{ id: "z1", name: "Zona A", racks: [{ id: "k1", name: "Lemari A1", levels: [{ id: "l1", name: "Tingkat 1", bins: [{ id: "b1", code: "A1-01" }] }] }] }],
        bins: [{ bin_id: "b1", code: "A1-01", path: "Zona A, Lemari A1, Tingkat 1", roll_count: 0 }],
        bin_count: 1, bins_without_capacity: 1, binned_rolls: 0, unassigned: { rolls: 2, by_unit: { kg: 51 } }, orphan: { rolls: 0 } } };
      if (url === "/api/inventory/putaway/arrivals") return { data: { items: [] } };
      if (url === "/api/inventory/rolls") return { data: { items: [
        { id: "r1", roll_no: "RL-1", sku: "KNT-1", product_name: "Chikita", length_remaining: 26, unit: "kg", status: "available" },
        { id: "r2", roll_no: "RL-2", sku: "KNT-1", product_name: "Chikita", length_remaining: 25, unit: "kg", status: "available", length_reserved: 5 }], total: 2, page: 1, page_size: 25 } };
      return { data: [] };
    });
  });

  test("tanpa baris hierarki, paragraf, dan kartu angka; empat tab; roll yang belum punya rak = tabel berkolom", async () => {
    await mount(<LocationPutawayView currentUser={{ permissions: { warehouse: ["update"] } }} selectedEntity="all" />);
    await act(async () => { q("lp-gudang-wh1").click(); });
    await tick(); await tick();
    expect(q("lp-hierarchy")).toBeNull();
    expect(document.body.textContent).not.toMatch(/Saran bin hanya menampilkan bin/);   // pindah ke ?
    expect(q("lp-kpis")).toBeNull();
    expect(all('[role="tab"]').map((t) => t.textContent)).toEqual(["Denah gudang", "Stok per rak", "Simpan antar gedung", "Antrean potong"]);
    expect(q("lp-pilih-belum").textContent).toMatch(/Belum punya rak51 kg2 roll/);
    expect(q("lp-pilih-yatim")).toBeNull();   // hanya muncul bila ada
    await act(async () => { q("lp-pilih-belum").click(); });
    await tick(); await tick();
    expect(q("lp-isi-tabel").textContent).toMatch(/Roll.*Barang.*Jumlah.*Pemeriksaan/);
    expect(q("lp-isi-r1")).not.toBeNull();
    expect(q("lp-isi-r2").textContent).toMatch(/Ada potongan yang belum dikonfirmasi/);
    expect(q("lp-isi-pilih-r2").disabled).toBe(true);
    await act(async () => { all('[role="tab"]')[1].click(); });
    expect(q("stock-stub")).not.toBeNull();
  });
});

// ── M24 · SPK Inspeksi ───────────────────────────────────────────────────────────────────────────────────────────
describe("M24 — SPK Inspeksi: chip jenis & status → dropdown, kartu angka = saringan cepat", () => {
  const listCalls = () => mockGet.mock.calls.filter(([url]) => url === "/api/inspections").map(([, cfg]) => cfg?.params || {});
  beforeEach(() => {
    mockGet.mockImplementation(async (url) => (url.includes("meta")
      ? { data: { kinds: [{ value: "po_receipt", label: "Penerimaan PO" }, { value: "random_check", label: "Random Check" }], policy: {} } }
      : url === "/api/inspections" ? { data: { items: [], total: 0, stats: { total: 4, draft: 1, in_progress: 2, hold: 1 } } }
        : { data: [] }));
  });

  test("tanpa chip; bilah Cari → Status → Jenis; status/jenis dikirim ke server", async () => {
    await mount(<InspectionsView currentUser={{ role: "manager", permissions: { inspection: ["create"] } }} />);
    expect(all('[data-testid^="ins-chip-"]')).toHaveLength(0);
    expect(toolbarOrder("ins-filters")).toEqual(["ins-search", "ins-status-filter", "ins-kind-filter"]);
    expect(q("ins-filters").contains(q("ins-create-button"))).toBe(true);
    expect(q("ins-policy-note")).toBeNull();   // kebijakan di ? kepala, bukan paragraf permanen
    expect([...q("ins-kind-filter").options].map((o) => o.textContent)).toEqual(["Semua jenis", "Penerimaan PO", "Cek Acak"]);
    // G7-L2 — bawaan layar = yang belum selesai (dulu semua status, SPK selesai menutupi yang masih harus dikerjakan).
    expect(listCalls()[0].status).toBe("draft,assigned,in_progress");
    await pilih(q("ins-kind-filter"), "random_check");
    await pilih(q("ins-status-filter"), "assigned");
    await tick();
    expect(listCalls().some((p) => p.kind === "random_check" && p.status === "assigned")).toBe(true);
  });

  test("kartu angka: Belum ditugaskan → status draft; Barang DITAHAN → hold_only (klik lagi = lepas)", async () => {
    await mount(<InspectionsView currentUser={{ role: "manager", permissions: {} }} />);
    expect(all('[data-testid="ins-kpis"] > button')).toHaveLength(4);
    await act(async () => { q("ins-kpi-draft").click(); });
    await tick();
    expect(q("ins-kpi-draft").getAttribute("aria-pressed")).toBe("true");
    expect(q("ins-status-filter").value).toBe("draft");
    await act(async () => { q("ins-kpi-hold").click(); });
    await tick();
    // G7-L2 — barang ditahan bisa ada di SPK yang sudah ditutup, jadi statusnya dibuka ke semua.
    expect(listCalls().some((p) => p.hold_only === true && !p.status)).toBe(true);
    await act(async () => { q("ins-kpi-hold").click(); });
    expect(q("ins-kpi-hold").getAttribute("aria-pressed")).toBe("false");
    expect(q("ins-status-filter").value).toBe("draft,assigned,in_progress");
  });
});
