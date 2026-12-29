// Ulasan akhir data seketika (tahap 1a) — layar gudang desktop + HP:
// * B2 — daftar kerja gudang menampilkan baris lintas PT (tanpa parameter PT), jadi sinyal `exact` milik PT lain TIDAK
//   dibuang di klien (`useLive({anyEntity: true})`); tab berada di PT ent_ksc, sinyal milik ent_kanda.
// * B3 — layar stok: muat ulang diam hanya memuat data tab yang tampil (tab lain ditandai basi, dimuat saat dibuka) dan
//   pemuat berat dijarakkan `LIVE_HEAVY_MIN_MS` (5 dtk; sinyal di dalam jarak dimuat sekali di ujungnya).
// * C1 — layar keluar (desktop & HP) ikut topik pembayaran: `payment-reports` (terima bukti bayar CBD/DP) dan
//   `bank-reconciliation` (penerimaan otomatis rekonsiliasi bank) membuka tahan bayar.
// Kerangka uji sama dengan `liveWms.test.js` (`liveClient` diganti pemancar uji, GET tiruan per awalan URL).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import TransferManagement from "../TransferManagement";
import PutawayOrdersPanel from "../PutawayOrdersPanel";
import OutboundView from "../OutboundView";
import LoadingCheckPanel from "../LoadingCheckPanel";
import StokBertab from "../__bantuUji__/stokBertab";
import CycleCount from "../../inventory/CycleCount";
import MobileWarehouseApp from "../../mobile/MobileWarehouseApp";
import InitialRegistration from "../../inventory/registration/InitialRegistration";
import { LIVE_TOPICS_MOBILE_TASKS, LIVE_TOPICS_WMS } from "../liveWmsTopics";
import { liveClient } from "../../../services/live/liveClient";

const mockGet = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: jest.fn(), put: jest.fn(), patch: jest.fn(), delete: jest.fn(),
    defaults: { headers: { common: { "X-Entity-Id": "ent_ksc" } } },   // tab ini bekerja di PT ent_ksc
  },
  API: "/api",
  setLocationScope: () => {},
}));
jest.mock("../../../services/live/liveClient", () => {
  const pelanggan = new Set();
  const liveClient = {
    status: "off",
    subscribe: (fn) => { pelanggan.add(fn); return () => { pelanggan.delete(fn); }; },
    onStatus: () => () => {},
    emit: (pesan) => { [...pelanggan].forEach((fn) => fn(pesan)); },
  };
  return { __esModule: true, liveClient };
});
jest.mock("../../../components/ExportMenu", () => () => null);
jest.mock("../../../components/SavedViewsMenu", () => () => null);
jest.mock("../../../hooks/useSavedViews", () => () => ({}));
jest.mock("../../../components/LineFilter", () => () => null);
jest.mock("../../../components/KNSelect", () => ({ value, onValueChange, options = [], "data-testid": tid }) => (
  <select data-testid={tid} value={value ?? ""} onChange={(e) => onValueChange?.(e.target.value)}>
    <option value="" />
    {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>
));
jest.mock("../../mobile/MobileShell", () => ({ tabs, tab }) => {
  const t = tabs.find((x) => x.id === tab) || tabs[0];
  return <div data-testid="stub-shell">{t.render({ setTab: () => {} })}</div>;
});
jest.mock("../../mobile/MobileTaskActions", () => ({
  InboundActions: () => null, OutboundActions: () => null, SampleCutActions: () => null,
  printSampleLabel: () => {}, printInboundRollLabels: () => {}, reprintRollLabel: () => {},
}));
jest.mock("../../../components/LocationScopeBar", () => () => null);
jest.mock("../../../components/PrinterStatusWidget", () => () => null);
jest.mock("../../mobile/MobileRegistration", () => () => null);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
jest.setTimeout(20000);   // layar utuh (impor dingin); sendirian tiap uji < 2 dtk

/** Sinyal tepat (`exact`) milik PT lain — dulu dibuang `useLive` karena tab berada di ent_ksc. */
const sinyalPtLain = (topics, ids = []) => ({
  type: "change",
  signal: { seq: 1, topics, entity_ids: ["ent_kanda"], exact: true, ids, actor: { id: "usr_9", name: "Operator Kanda" },
    origin: "", kind: "", at: "2026-12-08T10:00:00+07:00" },
});
const ok = (data, headers = {}) => Promise.resolve({ data, headers });

function pasangRute(rute) {
  const kunci = Object.keys(rute).sort((a, b) => b.length - a.length);
  mockGet.mockImplementation((url, config) => {
    const k = kunci.find((p) => url === p || url.startsWith(`${p}?`) || url.startsWith(`${p}/`));
    return k ? rute[k](url, config) : ok([]);
  });
}
const panggilan = (url) => mockGet.mock.calls.filter(([u]) => u === url || u.startsWith(`${url}?`));

let mounted = [];
async function flush(n = 12) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
async function maju(ms) { await act(async () => { jest.advanceTimersByTime(ms); }); await flush(); }
async function kirim(topics, ids) { await act(async () => { liveClient.emit(sinyalPtLain(topics, ids)); }); }
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => { root.render(el); });
  await flush();
  mounted.push({ host, root });
  return host;
}
const q = (host, id) => host.querySelector(`[data-testid="${id}"]`);
const klik = async (el) => { await act(async () => { el.click(); }); await flush(); };
const adaPemuat = (host) => host.querySelector('[data-kind="loading"], .animate-spin, [data-testid$="-loading"]');

let terlihat = "visible";
beforeAll(() => {
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => terlihat });
  if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
});
beforeEach(() => {
  jest.useFakeTimers();
  terlihat = "visible";
  mockGet.mockReset();
  localStorage.clear();
});
afterEach(async () => {
  for (const m of mounted) { await act(async () => { m.root.unmount(); }); m.host.remove(); }
  mounted = [];
  jest.useRealTimers();
});

/** Satu sinyal PT lain bertopik `topics` → `url` dimuat ulang tepat `tambah` kali lagi (bawaan 1). */
async function harusMuatUlang(url, topics, ids, tambah = 1) {
  const n0 = panggilan(url).length;
  await kirim(topics, ids);
  await maju(600);
  expect(panggilan(url)).toHaveLength(n0 + tambah);
}

describe("B2 — sinyal exact PT lain tetap memuat ulang layar gudang (tab di ent_ksc)", () => {
  test("Transfer", async () => {
    pasangRute({ "/api/transfers": () => ok([]) });
    await mount(<TransferManagement user={{ name: "Gita" }} />);
    await harusMuatUlang("/api/transfers", ["transfers", "wms"]);
  });

  test("Putaway (saran + daftar PA)", async () => {
    pasangRute({
      "/api/putaway-orders/suggest": () => ok({ warehouse_from: { name: "Gudang A" }, ready_count: 0, groups: [] }),
      "/api/putaway-orders": () => ok({ orders: [], total: 0, truncated: false }),
    });
    await mount(<PutawayOrdersPanel whId="wh1" selectedEntity="all" />);
    await harusMuatUlang("/api/putaway-orders", ["putaway-orders"], [], 2);
  });

  test("Barang Keluar, picking list yang dibuka, dan cek muat", async () => {
    const PL = { order_id: "so1", rencana_id: "rk", warehouse_id: "wh1", order_number: "SO-1", customer_name: "Toko", status: "belum_diambil", status_label: "Belum diambil", roll: { total: 1, diambil: 0, dibawa: 0, tiba: 0 }, task_ids: ["t1"], menunggu_lain: [] };
    pasangRute({
      "/api/picking-list": () => ok({ gudang: [{ warehouse_id: "wh1", gudang: "Gudang A", jalur: {}, picking_list: [PL] }] }),
      "/api/picking-list/wh1/so1/rk": () => ok({ ...PL, gudang: "Gudang A", jalur: { cara: "langsung" }, barang: [], rolls: [], bawaan: [], aksi: { bawa: null } }),
      "/api/outbound/so/so1/loading-check": () => ok({ open_session: null, last_result: null, last_scan_log: [], by_warehouse: [] }),
    });
    const host = await mount(<OutboundView user={{ name: "Gita", permissions: {} }} />);
    await klik(q(host, "pl-wh1-so1"));
    await mount(<LoadingCheckPanel orderId="so1" soNumber="SO-1" warehouseId="wh1" />);
    const alamat = ["/api/picking-list", "/api/picking-list/wh1/so1/rk", "/api/outbound/so/so1/loading-check"];
    const n0 = alamat.map((u) => panggilan(u).length);
    await kirim(["outbound", "wms", "inventory"]);
    await maju(600);
    expect(alamat.map((u) => panggilan(u).length)).toEqual(n0.map((n) => n + 1));
  });

  test("Stock opname", async () => {
    pasangRute({ "/api/cycle-count/sessions": () => ok([]) });
    await mount(<CycleCount token="tok" warehouses={[]} products={[]} userRole="warehouse" />);
    await harusMuatUlang("/api/cycle-count/sessions", ["cycle-count"]);
  });

  test("Pendaftaran awal gedung: daftar sesi & rincian sesi", async () => {
    const sesi = { id: "cc_1", number: "REG-1", name: "Gedung A", status: "running", warehouse_name: "Gudang A",
      registration: { node_labels: ["Zona 1"] }, freeze: { active: false }, created_at: "2026-12-08T09:00:00+07:00",
      progress: { racks_done: 0, racks_total: 0, lines: 0, unmapped: 0, unverified_length: 0, racks: [] } };
    pasangRute({
      "/api/registration/sessions": () => ok([sesi], { "x-total-count": "1" }),
      "/api/registration/sessions/cc_1": () => ok(sesi),
    });
    const host = await mount(<InitialRegistration warehouses={[]} />);
    await harusMuatUlang("/api/registration/sessions", ["registration", "handheld"]);
    await klik(q(host, "reg-session-cc_1"));
    await harusMuatUlang("/api/registration/sessions/cc_1", ["handheld", "cycle-count"], ["cc_1"]);
  });

  test("Stok: saldo (tab Stok), roll (tab Roll), mutasi (tab Mutasi)", async () => {
    pasangRute({
      "/api/inventory/balances": () => ok([]),
      "/api/pegging/rolls": () => ok([]),
      "/api/inventory/low-stock-summary": () => ok({ count: 0, threshold: 100 }),
      "/api/inventory/rolls": () => ok({ items: [], total: 0, page: 1, page_size: 100, has_more: false }),
      // ADAPTASI P2 — tab Mutasi = Laporan Mutasi (ringkasan + rincian berhalaman)
      "/api/inventory/movement-report/summary": () => ok({ periode: {}, per: "produk", rows: [], peringatan: [] }),
      "/api/inventory/movement-report/rows": () => ok({ total: 0, skip: 0, limit: 50, rows: [] }),
    });
    const host = await mount(<StokBertab warehouses={[]} products={[]} entities={[]} customers={[]}
      selectedEntity="all" user={{ permissions: {} }} />);
    await harusMuatUlang("/api/inventory/balances", ["inventory"]);
    await klik(q(host, "inventory-tab-rolls"));
    await harusMuatUlang("/api/inventory/rolls", ["inventory"]);
    await klik(q(host, "inventory-tab-ledger"));
    await harusMuatUlang("/api/inventory/movement-report/rows", ["inventory"]);
    expect(panggilan("/api/inventory/movement-report/summary")).toHaveLength(2);   // ringkasan ikut dimuat ulang
  });

  test("HP gudang: tugas keluar & roll belum bertag", async () => {
    pasangRute({ "/api/picking-list": () => ok({ gudang: [] }), "/api/rfid/untagged-rolls": () => ok([]) });
    await mount(<MobileWarehouseApp user={{ id: "u1", name: "Gita", role: "warehouse" }} initialTab="outbound" />);
    await harusMuatUlang("/api/picking-list", ["outbound", "wms"]);
    const host = await mount(<MobileWarehouseApp user={{ id: "u1", name: "Gita", role: "warehouse" }} initialTab="scan" />);
    await klik(q(host, "mw-pindai-tabs-untagged"));
    expect(panggilan("/api/rfid/untagged-rolls")).toHaveLength(1);
    await harusMuatUlang("/api/rfid/untagged-rolls", ["inventory"]);
  });
});

describe("B3 — layar stok: hanya tab yang tampil, pemuat berat dijarakkan", () => {
  const rute = () => pasangRute({
    "/api/inventory/balances": () => ok([]),
    "/api/pegging/rolls": () => ok([]),
    "/api/inventory/low-stock-summary": () => ok({ count: 0, threshold: 100 }),
    "/api/inventory/rolls": () => ok({ items: [], total: 0, page: 1, page_size: 100, has_more: false }),
    "/api/inventory/movement-report/summary": () => ok({ periode: {}, per: "produk", rows: [], peringatan: [] }),
    "/api/inventory/movement-report/rows": () => ok({ total: 0, skip: 0, limit: 50, rows: [] }),
  });
  const pasang = () => mount(<StokBertab warehouses={[]} products={[]} entities={[]} customers={[]}
    selectedEntity="all" user={{ permissions: {} }} />);

  test("tab Roll tampil → saldo tidak dimuat (roll & pegging saja); saldo basi dimuat diam sekali saat tab Stok dibuka", async () => {
    rute();
    const host = await pasang();
    expect(panggilan("/api/inventory/balances")).toHaveLength(1);
    expect(panggilan("/api/pegging/rolls")).toHaveLength(1);
    await klik(q(host, "inventory-tab-rolls"));
    expect(panggilan("/api/inventory/rolls")).toHaveLength(1);

    await kirim(["inventory"]);
    await maju(600);
    expect(panggilan("/api/inventory/rolls")).toHaveLength(2);
    expect(panggilan("/api/pegging/rolls")).toHaveLength(2);
    expect(panggilan("/api/inventory/balances")).toHaveLength(1);
    expect(panggilan("/api/inventory/low-stock-summary")).toHaveLength(1);

    await klik(q(host, "inventory-tab-balances"));
    expect(panggilan("/api/inventory/balances")).toHaveLength(2);
    expect(panggilan("/api/inventory/low-stock-summary")).toHaveLength(2);
    expect(adaPemuat(host)).toBeNull();
    await klik(q(host, "inventory-tab-rolls"));
    await klik(q(host, "inventory-tab-balances"));
    expect(panggilan("/api/inventory/balances")).toHaveLength(2);   // tidak basi lagi: tidak dimuat ulang
  });

  test("tab Mutasi tampil → sinyal hanya memuat mutasi; saldo & pegging basi", async () => {
    rute();
    const host = await pasang();
    await klik(q(host, "inventory-tab-ledger"));
    expect(panggilan("/api/inventory/movement-report/rows")).toHaveLength(1);
    await kirim(["inventory"]);
    await maju(600);
    expect(panggilan("/api/inventory/movement-report/rows")).toHaveLength(2);
    expect(panggilan("/api/inventory/movement-report/summary")).toHaveLength(2);
    expect(panggilan("/api/inventory/balances")).toHaveLength(1);
    expect(panggilan("/api/pegging/rolls")).toHaveLength(1);
    await klik(q(host, "inventory-tab-rolls"));
    expect(panggilan("/api/pegging/rolls")).toHaveLength(2);
    expect(panggilan("/api/inventory/balances")).toHaveLength(1);
  });

  test("dua sinyal berjarak 1 dtk → satu muat ulang saldo segera + satu di 5 dtk (tidak dibuang)", async () => {
    rute();
    await pasang();
    expect(panggilan("/api/inventory/balances")).toHaveLength(1);
    await kirim(["inventory"]);
    await maju(600);
    expect(panggilan("/api/inventory/balances")).toHaveLength(2);   // segera (jeda gabung 600 ms)
    await maju(400);
    await kirim(["sales-orders"]);                                  // 1 dtk sesudah sinyal pertama
    await maju(4599);
    expect(panggilan("/api/inventory/balances")).toHaveLength(2);
    await maju(1);                                                  // 5 dtk sesudah muat ulang pertama
    expect(panggilan("/api/inventory/balances")).toHaveLength(3);
    await maju(10000);
    expect(panggilan("/api/inventory/balances")).toHaveLength(3);
  });
});

describe("C1 — topik pembayaran untuk layar keluar (desktop & HP)", () => {
  test("daftar topik keluar memuat payment-reports & bank-reconciliation", () => {
    for (const daftar of [LIVE_TOPICS_WMS.outbound, LIVE_TOPICS_MOBILE_TASKS.outbound]) {
      expect(daftar).toEqual(expect.arrayContaining(["payment-reports", "bank-reconciliation"]));
    }
  });

  test("Barang Keluar desktop: terima bukti bayar & rekonsiliasi bank memuat ulang tugas keluar", async () => {
    pasangRute({ "/api/picking-list": () => ok({ gudang: [] }) });
    await mount(<OutboundView user={{ name: "Gita", permissions: {} }} />);
    await harusMuatUlang("/api/picking-list", ["payment-reports"]);
    await harusMuatUlang("/api/picking-list", ["bank-reconciliation"]);
  });

  test("HP gudang tab Keluar: terima bukti bayar & rekonsiliasi bank memuat ulang tugas", async () => {
    pasangRute({ "/api/picking-list": () => ok({ gudang: [] }) });
    await mount(<MobileWarehouseApp user={{ id: "u1", name: "Gita", role: "warehouse" }} initialTab="outbound" />);
    await harusMuatUlang("/api/picking-list", ["payment-reports"]);
    await harusMuatUlang("/api/picking-list", ["bank-reconciliation"]);
  });
});
