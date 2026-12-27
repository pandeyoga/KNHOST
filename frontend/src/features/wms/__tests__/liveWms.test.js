// DS-T9 — layar gudang (desktop + HP) ikut sinyal "data seketika" (spec §5.6-2/3/5, §5.8 baris Tugas gudang, anti-tujuan
// §2). Tiap layar: sinyal topiknya → daftar dimuat ulang DIAM tepat 1× (digabung 600 ms) — tanpa pemuat/spinner,
// saringan & "Muat berikutnya" tetap, gagal diam tidak mengosongkan daftar, baris baru disorot `kn-live-fresh`.
// Topik per layar (putusan 13): `features/wms/liveWmsTopics.js`. `liveClient` diganti pemancar uji.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import TransferManagement from "../TransferManagement";
import PutawayOrdersPanel from "../PutawayOrdersPanel";
import OutboundView from "../OutboundView";
import LoadingCheckPanel from "../LoadingCheckPanel";
import PickListPanel from "../PickListPanel";
import StokBertab from "../__bantuUji__/stokBertab";
import CycleCount from "../../inventory/CycleCount";
import MobileWarehouseApp from "../../mobile/MobileWarehouseApp";
import MobileOpsApp from "../../mobile/MobileOpsApp";
import InitialRegistration from "../../inventory/registration/InitialRegistration";
import { liveClient } from "../../../services/live/liveClient";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), put: jest.fn(), patch: jest.fn(), delete: jest.fn(),
    defaults: { headers: { common: {} } },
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
// Komponen pendamping yang tidak diuji di sini (memuat datanya sendiri / portal).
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
jest.mock("../inventory/OpeningCostAlert", () => () => null);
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
jest.mock("../../tanya/TanyaKnView", () => () => null);
jest.mock("../../mobile/MobileApprovalInbox", () => ({
  __esModule: true, default: () => null, usePendingApprovals: () => ({ prices: [], specials: [] }),
}));
jest.mock("../../mobile/MobileRoleSummary", () => ({ __esModule: true, default: () => null, roleSummaryKind: () => null }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
// Layar utuh (impor dingin + tabel sungguhan, mis. 230 baris transfer dirender 3×): batas 5 dtk bawaan terlampaui saat
// puluhan suite berjalan sejajar; sendirian tiap uji < 2 dtk.
jest.setTimeout(20000);

const sinyal = (topics, ids = []) => ({
  type: "change",
  signal: { seq: 1, topics, entity_ids: [], exact: false, ids, actor: null, origin: "", kind: "", at: "" },
});
const ditunda = () => {
  let lepas;
  let tolak;
  const janji = new Promise((r, j) => { lepas = r; tolak = j; });
  return { janji, lepas, tolak };
};
const ok = (data, headers = {}) => Promise.resolve({ data, headers });

/** GET tiruan per awalan URL (awalan terpanjang menang); rute lain → `[]`. */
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
async function kirim(topics, ids) { await act(async () => { liveClient.emit(sinyal(topics, ids)); }); }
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
const ketik = async (el, nilai) => {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, nilai);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
};
const enter = async (el) => {
  await act(async () => { el.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true })); });
  await flush();
};
/** Pemuat layar mana pun: EmptyState "memuat", ikon berputar, atau penanda `*-loading`. */
const adaPemuat = (host) => host.querySelector('[data-kind="loading"], .animate-spin, [data-testid$="-loading"]');
const segar = (el) => Boolean(el && el.className && String(el.className).includes("kn-live-fresh"));

let terlihat = "visible";
beforeAll(() => {
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => terlihat });
  if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};   // jsdom: ErrorNotice menggulir diri
});
beforeEach(() => {
  jest.useFakeTimers();
  terlihat = "visible";
  mockGet.mockReset();
  mockPost.mockReset();
  localStorage.clear();
});
afterEach(async () => {
  for (const m of mounted) { await act(async () => { m.root.unmount(); }); m.host.remove(); }
  mounted = [];
  jest.useRealTimers();
});

const trf = (id) => ({ id, code: `TRF-${id}`, status: "waiting_approval", source_warehouse_name: "Gudang A",
  dest_warehouse_name: "Gudang B", items: [], created_at: "2026-12-08T09:00:00+07:00" });

describe("TransferManagement", () => {
  test("sinyal transfers → GET /transfers 1× lagi dengan saringan sama, tanpa pemuat; baris baru disorot 3 dtk", async () => {
    let tunda = null;
    pasangRute({ "/api/transfers": () => (tunda ? tunda.janji : ok([])) });
    const host = await mount(<TransferManagement user={{ name: "Gita" }} />);
    expect(panggilan("/api/transfers")).toHaveLength(1);

    tunda = ditunda();
    await kirim(["transfers", "wms", "inventory"]);
    await kirim(["transfers"]);
    await maju(600);
    expect(panggilan("/api/transfers")).toHaveLength(2);
    expect(panggilan("/api/transfers")[1][1]).toEqual(panggilan("/api/transfers")[0][1]);
    expect(adaPemuat(host)).toBeNull();

    await act(async () => { tunda.lepas({ data: [trf("t1")], headers: {} }); });
    await flush();
    expect(segar(q(host, "transfer-card-t1"))).toBe(true);
    await maju(3000);
    expect(segar(q(host, "transfer-card-t1"))).toBe(false);
  });

  test("putusan 13: sinyal wms/inventory saja (tanpa transfers) tidak memuat ulang daftar transfer", async () => {
    pasangRute({ "/api/transfers": () => ok([trf("t1")]) });
    await mount(<TransferManagement user={{ name: "Gita" }} />);
    await kirim(["wms", "inventory", "sales-orders"]);
    await maju(600);
    expect(panggilan("/api/transfers")).toHaveLength(1);
  });

  test("sinyal interco (transfer antar-PT) juga memuat ulang; muat diam gagal → baris tetap, tanpa galat", async () => {
    let gagal = false;
    pasangRute({ "/api/transfers": () => (gagal ? Promise.reject(new Error("putus")) : ok([trf("t1")])) });
    const host = await mount(<TransferManagement user={{ name: "Gita" }} />);
    gagal = true;
    await kirim(["interco"]);
    await maju(600);
    expect(panggilan("/api/transfers")).toHaveLength(2);
    expect(q(host, "transfer-card-t1")).not.toBeNull();
    expect(q(host, "transfer-error")).toBeNull();
    expect(q(host, "transfer-list-error")).toBeNull();
  });

  test("sinyal rfid (tinjauan gerbang menerima transfer) memuat ulang daftar transfer", async () => {
    pasangRute({ "/api/transfers": () => ok([trf("t1")]) });
    await mount(<TransferManagement user={{ name: "Gita" }} />);
    await kirim(["rfid", "wms", "inventory"]);
    await maju(600);
    expect(panggilan("/api/transfers")).toHaveLength(2);
  });

  test("sesudah 'Muat berikutnya' muat ulang diam meminta sepanjang yang sudah dimuat (limit), bukan kembali ke 200", async () => {
    const banyak = Array.from({ length: 200 }, (_, i) => trf(`a${i}`));
    const sisa = Array.from({ length: 30 }, (_, i) => trf(`b${i}`));
    pasangRute({
      "/api/transfers": (url, config) => {
        const p = (config && config.params) || {};
        if (p.skip) return ok(sisa, { "x-total-count": "230", "x-truncated": "0" });
        if (p.limit) return ok([...banyak, ...sisa], { "x-total-count": "230", "x-truncated": "0" });
        return ok(banyak, { "x-total-count": "230", "x-truncated": "1" });
      },
    });
    const host = await mount(<TransferManagement user={{ name: "Gita" }} />);
    await klik(q(host, "transfer-list-halaman-last"));          // daftar panjang dibagi 25 baris per halaman (INV-UI-19)
    await klik(q(host, "transfer-list-limit-more"));
    expect(q(host, "transfer-card-b0")).not.toBeNull();          // lanjut ke halaman yang memuat baris barunya
    await klik(q(host, "transfer-list-halaman-last"));
    expect(q(host, "transfer-card-b29")).not.toBeNull();

    await kirim(["transfers"]);
    await maju(600);
    const terakhir = panggilan("/api/transfers").slice(-1)[0];
    expect(terakhir[1].params).toEqual({ limit: 230 });
    expect(q(host, "transfer-card-b29")).not.toBeNull();
  });
});

describe("PutawayOrdersPanel", () => {
  const pa = (id) => ({ id, pa_number: `PA-${id}`, status: "open", from_warehouse_name: "A", to_warehouse_name: "B",
    item_count: 2, items: [], total_qty: 10, created_at: `2026-12-08T09:0${id.length}:00+07:00` });
  test("sinyal putaway-orders → saran + PA dimuat ulang diam 1×; PA baru disorot; gagal diam tanpa galat", async () => {
    let live = [pa("p1")];
    let gagal = false;
    pasangRute({
      "/api/putaway-orders/suggest": () => ok({ warehouse_from: { name: "Gudang A" }, ready_count: 0, groups: [] }),
      "/api/putaway-orders": (url, config) => {
        if (gagal) return Promise.reject(new Error("putus"));
        return config.params.status === "live" ? ok({ orders: live }) : ok({ orders: [], total: 0, truncated: false });
      },
    });
    const host = await mount(<PutawayOrdersPanel whId="wh1" selectedEntity="all" />);
    expect(panggilan("/api/putaway-orders")).toHaveLength(2);

    live = [pa("p22"), pa("p1")];
    await kirim(["putaway-orders"]);
    await maju(600);
    expect(panggilan("/api/putaway-orders")).toHaveLength(4);
    expect(panggilan("/api/putaway-orders/suggest")).toHaveLength(2);
    expect(segar(q(host, "pa-row-p22"))).toBe(true);
    expect(segar(q(host, "pa-row-p1"))).toBe(false);

    gagal = true;
    await kirim(["inbound"]);   // draf otomatis lahir dari penyelesaian barang masuk
    await maju(600);
    expect(q(host, "pa-row-p1")).not.toBeNull();
    expect(q(host, "pa-error")).toBeNull();
  });
});

describe("Barang Keluar (OutboundView › OutboundScanInterface)", () => {
  const tugas = (id, x = {}) => ({ id, order_number: `SO-${id}`, status: "created", quantity: 10, picked_qty: 0, unit: "meter",
    customer_name: "Toko", sku: "K1", warehouse_name: "Gudang A", warehouse_id: "wh1", ...x });

  test("tinjauan: ambil roll sendiri tidak tertimpa muat ulang diam yang membaca sebelum ambil; isian kode roll bertahan", async () => {
    let picked = 0;
    let tunda = null;
    const o1 = (n) => tugas("o1", { order_id: "so1", quantity: 100, picked_qty: n });
    pasangRute({
      "/api/outbound/tasks": () => {
        if (tunda) { const t = tunda; tunda = null; return t.janji; }
        return ok([o1(picked)]);
      },
      "/api/outbound/tasks/o1/pick-list": () => ok({ unit: "meter", rolls: [], pending_cuts: [] }),
      "/api/inventory/rolls": () => ok({ items: [{ id: "r1", roll_no: "R-1", length_remaining: 30, unit: "meter",
        warehouse_id: "wh1", reserved_ref: { id: "so1" }, status: "reserved" }] }),
      "/api/wms/my-location-scope": () => ok({}),
    });
    mockPost.mockImplementation(() => Promise.resolve({ data: o1(30) }));
    const host = await mount(<OutboundView user={{ name: "Gita", permissions: {} }} />);
    await klik(q(host, "outbound-task-o1"));

    await ketik(q(document.body, "outbound-roll-code"), "R-1");
    await kirim(["outbound"]);
    await maju(600);
    expect(panggilan("/api/outbound/tasks")).toHaveLength(2);
    expect(q(document.body, "outbound-roll-code").value).toBe("R-1");   // isian operator tidak tersentuh muat ulang diam
    await enter(q(document.body, "outbound-roll-code"));
    expect(q(document.body, "outbound-roll-info")).not.toBeNull();

    const lama = ditunda();
    tunda = lama;                                   // muat ulang diam berikutnya membaca SEBELUM ambil, jawabannya tertahan
    await kirim(["wms"]);
    await maju(600);
    expect(panggilan("/api/outbound/tasks")).toHaveLength(3);
    picked = 30;
    await klik(q(document.body, "scan-task-o1"));            // POST scan-pick → server: picked 30
    await act(async () => { lama.lepas({ data: [o1(0)], headers: {} }); });
    await flush();
    expect(q(host, "outbound-task-o1").textContent).toMatch(/30\/100/);
  });

  test("sinyal ar-receipts (pembayaran membuka/menahan kirim) memuat ulang tugas keluar", async () => {
    pasangRute({ "/api/outbound/tasks": () => ok([tugas("o1")]), "/api/wms/my-location-scope": () => ok({}) });
    await mount(<OutboundView user={{ name: "Gita", permissions: {} }} />);
    await kirim(["ar-receipts"]);
    await maju(600);
    expect(panggilan("/api/outbound/tasks")).toHaveLength(2);
  });
  test("sinyal outbound → GET /outbound/tasks 1× lagi tanpa pemuat; tugas baru disorot", async () => {
    let tunda = null;
    pasangRute({ "/api/outbound/tasks": () => (tunda ? tunda.janji : ok([])), "/api/wms/my-location-scope": () => ok({}) });
    const host = await mount(<OutboundView user={{ name: "Gita", permissions: {} }} />);
    expect(panggilan("/api/outbound/tasks")).toHaveLength(1);

    tunda = ditunda();
    await kirim(["outbound"]);
    await maju(600);
    expect(panggilan("/api/outbound/tasks")).toHaveLength(2);
    expect(panggilan("/api/outbound/tasks")[1][0]).toBe("/api/outbound/tasks");
    expect(adaPemuat(host)).toBeNull();
    await act(async () => { tunda.lepas({ data: [tugas("o1")], headers: {} }); });
    await flush();
    expect(segar(q(host, "outbound-task-o1"))).toBe(true);
  });

  test("muat ulang diam yang berhasil tidak menghapus galat aksi yang sedang dibaca (cari roll gagal)", async () => {
    pasangRute({
      "/api/outbound/tasks": () => ok([tugas("o1")]), "/api/wms/my-location-scope": () => ok({}),
      "/api/inventory/rolls": () => ok({ items: [] }),
    });
    const host = await mount(<OutboundView user={{ name: "Gita", permissions: {} }} />);
    await klik(q(host, "outbound-task-o1"));
    const kode = q(document.body, "outbound-roll-code");
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(kode, "R-404");
      kode.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => { kode.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true })); });
    await flush();
    expect(q(document.body, "outbound-scan-error").textContent).toMatch(/R-404/);

    await kirim(["outbound"]);
    await maju(600);
    expect(panggilan("/api/outbound/tasks")).toHaveLength(2);
    expect(q(document.body, "outbound-scan-error").textContent).toMatch(/R-404/);
  });

  test("sinyal wms (SO dikonfirmasi → tugas keluar) juga memuat ulang", async () => {
    pasangRute({ "/api/outbound/tasks": () => ok([tugas("o1")]), "/api/wms/my-location-scope": () => ok({}) });
    await mount(<OutboundView user={{ name: "Gita", permissions: {} }} />);
    await kirim(["sales-orders", "approvals", "wms", "deliveries"]);
    await maju(600);
    expect(panggilan("/api/outbound/tasks")).toHaveLength(2);
  });
});

describe("LoadingCheckPanel & PickListPanel", () => {
  const status = { open_session: null, last_result: null, last_scan_log: [], by_warehouse: [] };
  test("cek muat: sinyal outbound → status dimuat ulang 1×; selama aksi berjalan ditahan lalu dimuat sekali sesudahnya", async () => {
    pasangRute({ "/api/outbound/so/so1/loading-check": () => ok(status) });
    const host = await mount(<LoadingCheckPanel orderId="so1" soNumber="SO-1" warehouseId="wh1" />);
    expect(panggilan("/api/outbound/so/so1/loading-check")).toHaveLength(1);
    await kirim(["outbound"]);
    await maju(600);
    expect(panggilan("/api/outbound/so/so1/loading-check")).toHaveLength(2);

    const mulai = ditunda();
    mockPost.mockImplementation(() => mulai.janji);
    await klik(q(host, "lc-start"));
    await kirim(["outbound"]);
    await maju(600);
    expect(panggilan("/api/outbound/so/so1/loading-check")).toHaveLength(2);   // aksi sedang berjalan → ditahan
    await act(async () => { mulai.lepas({ data: { id: "lc1", expected: [], scan_log: [] } }); });
    await flush();
    expect(panggilan("/api/outbound/so/so1/loading-check")).toHaveLength(3);
  });

  test("roll yang harus diambil: sinyal outbound → pick-list 1× lagi; gagal diam → daftar tetap tanpa galat", async () => {
    let gagal = false;
    pasangRute({
      "/api/outbound/tasks/o1/pick-list": () => (gagal ? Promise.reject(new Error("putus"))
        : ok({ unit: "meter", pending_cuts: [], rolls: [{ id: "r1", roll_no: "R-1", length_remaining: 30, picked: false }] })),
    });
    const host = await mount(<PickListPanel task={{ id: "o1", picked_qty: 0 }} onPick={() => {}} currentUser={{}} />);
    expect(q(host, "outbound-pick-roll-R-1")).not.toBeNull();
    gagal = true;
    await kirim(["outbound"]);
    await maju(600);
    expect(panggilan("/api/outbound/tasks/o1/pick-list")).toHaveLength(2);
    expect(q(host, "outbound-pick-roll-R-1")).not.toBeNull();
    expect(q(host, "outbound-pick-list-error")).toBeNull();
  });
});

describe("Stock Opname (CycleCount)", () => {
  test("sinyal cycle-count → GET sesi 1× lagi tanpa ikon berputar; sesi baru disorot", async () => {
    let tunda = null;
    pasangRute({ "/api/cycle-count/sessions": () => (tunda ? tunda.janji : ok([])) });
    const host = await mount(<CycleCount token="tok" warehouses={[]} products={[]} userRole="warehouse" />);
    expect(panggilan("/api/cycle-count/sessions")).toHaveLength(1);

    tunda = ditunda();
    await kirim(["cycle-count", "wms", "inventory"]);
    await maju(600);
    expect(panggilan("/api/cycle-count/sessions")).toHaveLength(2);
    expect(adaPemuat(host)).toBeNull();
    await act(async () => {
      tunda.lepas({ data: [{ id: "c1", name: "Opname A", status: "open", warehouse_name: "A", item_count: 0,
        created_at: "2026-12-08T09:00:00+07:00" }], headers: {} });
    });
    await flush();
    expect(segar(q(host, "cycle-count-session-c1"))).toBe(true);
  });
});

describe("Stok (InventoryStockView)", () => {
  const bal = { id: "b1", product_id: "p1", warehouse_id: "wh1", sku: "K1", product_name: "Katun", on_hand_qty: 10,
    available_qty: 10, reserved_qty: 0, base_unit: "meter" };
  const roll = (id) => ({ id, roll_no: `R-${id}`, product_name: "Katun", sku: "K1", status: "available",
    length_remaining: 30, unit: "meter" });
  test("sinyal inventory → saldo dimuat ulang diam (tanpa pemuat); tab Roll: daftar roll (bukan saldo), roll baru disorot", async () => {
    let tunda = null;
    let rolls = [roll("r1")];
    pasangRute({
      "/api/inventory/balances": () => (tunda ? tunda.janji : ok([bal])),
      "/api/pegging/rolls": () => ok([]),
      "/api/inventory/low-stock-summary": () => ok({ count: 0, threshold: 100 }),
      "/api/inventory/rolls": () => ok({ items: rolls, total: rolls.length, page: 1, page_size: 100, has_more: false }),
    });
    const host = await mount(<StokBertab warehouses={[]} products={[]} entities={[]} customers={[]}
      selectedEntity="all" user={{ permissions: {} }} />);
    expect(panggilan("/api/inventory/balances")).toHaveLength(1);

    tunda = ditunda();
    await kirim(["inventory"]);
    await maju(600);
    expect(panggilan("/api/inventory/balances")).toHaveLength(2);
    expect(adaPemuat(host)).toBeNull();
    await act(async () => { tunda.lepas({ data: [bal], headers: {} }); });
    await flush();
    tunda = null;

    await klik(q(host, "inventory-tab-rolls"));
    expect(panggilan("/api/inventory/rolls")).toHaveLength(1);
    rolls = [roll("r2"), roll("r1")];
    await kirim(["sales-orders", "approvals", "wms", "deliveries"]);   // SO dikonfirmasi → roll dipesan
    await maju(600);
    expect(panggilan("/api/inventory/rolls")).toHaveLength(2);
    expect(panggilan("/api/inventory/balances")).toHaveLength(2);   // ulasan akhir B3: saldo hanya saat tab Stok tampil
    expect(segar(q(host, "roll-row-r2"))).toBe(true);
    expect(segar(q(host, "roll-row-r1"))).toBe(false);
  });

  test("tinjauan: jawaban 'stok rendah' dari muat ulang yang sudah basi tidak menimpa hasil muat terbaru", async () => {
    const antre = [];   // jawaban /low-stock-summary per panggilan (null = langsung count 1)
    pasangRute({
      "/api/inventory/balances": () => ok([bal]),
      "/api/pegging/rolls": () => ok([]),
      "/api/inventory/low-stock-summary": () => (antre.length ? antre.shift() : ok({ count: 1, threshold: 100 })),
    });
    const host = await mount(<StokBertab warehouses={[]} products={[]} entities={[]} customers={[]}
      selectedEntity="all" user={{ permissions: {} }} />);
    const basi = ditunda();
    antre.push(basi.janji);
    await kirim(["inventory"]);                     // muat ulang diam A: stok rendah tertahan
    await maju(600);
    antre.push(ok({ count: 9, threshold: 100 }));
    await klik(q(host, "inventory-refresh"));       // muat B (lebih baru) selesai lebih dulu
    expect(q(host, "summary-card-stok-rendah").textContent).toMatch(/9/);
    await act(async () => { basi.lepas({ data: { count: 5, threshold: 100 } }); });
    await flush();
    expect(q(host, "summary-card-stok-rendah").textContent).toMatch(/9/);
    expect(q(host, "summary-card-stok-rendah").textContent).not.toMatch(/5/);
  });
});

describe("Pendaftaran awal gedung (InitialRegistration)", () => {
  const sesi = (id, x = {}) => ({ id, number: `REG-${id}`, name: "Gedung A", status: "running", warehouse_name: "Gudang A",
    registration: { node_labels: ["Zona 1"] }, freeze: { active: false }, created_at: "2026-12-08T09:00:00+07:00", ...x });
  const rinci = (lines) => sesi("cc_1", { progress: { racks_done: 0, racks_total: 1, lines, unmapped: 0, unverified_length: 0,
    racks: [{ rack_id: "k1", rack: "R1", zone: "Z1", bins: 2, lines, done: false }] } });

  test("daftar sesi: sinyal registration → dimuat ulang diam 1× (tanpa pemuat), sesi baru disorot; sinyal handheld tidak", async () => {
    let tunda = null;
    pasangRute({ "/api/registration/sessions": () => (tunda ? tunda.janji : ok([])) });
    const host = await mount(<InitialRegistration warehouses={[]} />);
    expect(panggilan("/api/registration/sessions")).toHaveLength(1);

    await kirim(["handheld", "wms", "cycle-count", "inventory"]);
    await maju(600);
    expect(panggilan("/api/registration/sessions")).toHaveLength(1);

    tunda = ditunda();
    await kirim(["registration"]);
    await maju(600);
    expect(panggilan("/api/registration/sessions")).toHaveLength(2);
    expect(adaPemuat(host)).toBeNull();
    await act(async () => { tunda.lepas({ data: [sesi("cc_1")], headers: { "x-total-count": "1" } }); });
    await flush();
    expect(segar(q(host, "reg-session-cc_1"))).toBe(true);
  });

  test("rincian sesi: sinyal handheld ber-ids sesi ini → progres rak dimuat ulang diam; ids sesi lain → tidak", async () => {
    let lines = 3;
    pasangRute({
      "/api/registration/sessions": () => ok([sesi("cc_1")], { "x-total-count": "1" }),
      "/api/registration/sessions/cc_1": () => ok(rinci(lines)),
    });
    const host = await mount(<InitialRegistration warehouses={[]} />);
    await klik(q(host, "reg-session-cc_1"));
    expect(q(document, "reg-rack-k1").textContent).toMatch(/3/);
    expect(panggilan("/api/registration/sessions/cc_1")).toHaveLength(1);

    lines = 7;
    await kirim(["handheld", "cycle-count", "inventory"], ["cc_9"]);   // sesi lain
    await maju(600);
    expect(panggilan("/api/registration/sessions/cc_1")).toHaveLength(1);

    await kirim(["handheld", "cycle-count", "inventory"], ["cc_1"]);
    await maju(600);
    expect(panggilan("/api/registration/sessions/cc_1")).toHaveLength(2);
    expect(q(document, "reg-detail")).not.toBeNull();
    expect(q(document, "reg-rack-k1").textContent).toMatch(/7/);
    expect(panggilan("/api/registration/sessions")).toHaveLength(1);   // daftar tidak ikut sinyal handheld
  });
});

describe("HP gudang & HP operasional", () => {
  const tugasHp = (id) => ({ id, flow_type: "outbound", status: "created", product_name: "Katun", quantity: 10,
    unit: "meter", warehouse_id: "wh1" });
  test("MobileWarehouseApp: sinyal outbound → pemuat tugas (/wms/tasks) 1×; gagal diam → kartu tetap tanpa galat", async () => {
    let tugas = [tugasHp("w1")];
    let gagal = false;
    pasangRute({ "/api/wms/tasks": () => (gagal ? Promise.reject(new Error("putus")) : ok(tugas)) });
    const host = await mount(<MobileWarehouseApp user={{ id: "u1", name: "Gita", role: "warehouse" }} initialTab="outbound" />);
    expect(q(host, "mw-task-w1")).not.toBeNull();
    expect(panggilan("/api/wms/tasks")).toHaveLength(1);

    tugas = [tugasHp("w2"), tugasHp("w1")];
    await kirim(["outbound"]);
    await maju(600);
    expect(panggilan("/api/wms/tasks")).toHaveLength(2);
    expect(segar(q(host, "mw-task-w2"))).toBe(true);

    gagal = true;
    await kirim(["wms"]);
    await maju(600);
    expect(panggilan("/api/wms/tasks")).toHaveLength(3);
    expect(q(host, "mw-task-w1")).not.toBeNull();
    expect(q(host, "mw-task-error")).toBeNull();
  });

  test("MobileWarehouseApp tab Keluar: sinyal ar-receipts (tahan bayar) memuat ulang tugas", async () => {
    pasangRute({ "/api/wms/tasks": () => ok([tugasHp("w1")]) });
    await mount(<MobileWarehouseApp user={{ id: "u1", name: "Gita", role: "warehouse" }} initialTab="outbound" />);
    await kirim(["ar-receipts"]);
    await maju(600);
    expect(panggilan("/api/wms/tasks")).toHaveLength(2);
  });

  test("MobileWarehouseApp: layar galat muat pulih sendiri begitu muat ulang seketika berhasil", async () => {
    let gagal = true;
    pasangRute({ "/api/wms/tasks": () => (gagal ? Promise.reject(new Error("putus")) : ok([tugasHp("w1")])) });
    const host = await mount(<MobileWarehouseApp user={{ id: "u1", name: "Gita", role: "warehouse" }} initialTab="outbound" />);
    expect(q(host, "mw-task-error")).not.toBeNull();
    gagal = false;
    await kirim(["wms"]);
    await maju(600);
    expect(q(host, "mw-task-error")).toBeNull();
    expect(q(host, "mw-task-w1")).not.toBeNull();
  });

  test("MobileOpsApp: sinyal approvals → antrean lintas tahap (/approvals/my-queue) dimuat ulang 1×", async () => {
    pasangRute({ "/api/approvals/my-queue": () => ok({ items: [] }) });
    await mount(<MobileOpsApp user={{ id: "u2", name: "Manajer", role: "manager" }} />);
    expect(panggilan("/api/approvals/my-queue")).toHaveLength(1);
    await kirim(["approvals"]);
    await maju(600);
    expect(panggilan("/api/approvals/my-queue")).toHaveLength(2);
  });
});
