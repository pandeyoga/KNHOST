// DS-T17 — semua layar RFID mendengar sinyal (spec §13; inventaris RFID S1-S22, S32).
// Kerangka sama dengan `features/wms/__tests__/liveWmsLintasPt.test.js`: `liveClient` diganti pemancar uji, `axios.get`
// tiruan per awalan URL. Sinyal yang dikirim milik PT LAIN (exact, ent_kanda) sementara tab berada di ent_ksc — gerbang,
// perangkat, kasus, dan printer per gudang (dipakai bersama semua PT), jadi layar wajib `anyEntity`.
// Aturan yang diuji: sinyal `rfid` → pemuat (ringan) dipanggil 1× tanpa spinner, polling yang ada tidak diubah, data lama
// tetap bila muat ulang diam gagal, rincian ber-`ids` hanya memuat bila id-nya ada di sinyal (atau sinyal tanpa ids).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import PrinterQueuePanel, { PrintJobDetail } from "../PrinterQueuePanel";
import GateReviewQueue from "../GateReviewQueue";
import GateReviewDetail from "../GateReviewDetail";
import RfidGateMonitorView from "../RfidGateMonitorView";
import GatePassageHistory from "../GatePassageHistory";
import RfidSecurityPanel from "../RfidSecurityPanel";
import RfidDevicesView from "../RfidDevicesView";
import RfidLocationsView from "../RfidLocationsView";
import CycleCountPanel from "../CycleCountPanel";
import RfidTagsView from "../RfidTagsView";
import RfidPrintVerifyPanel from "../RfidPrintVerifyPanel";
import U300Operations from "../U300Operations";
import PendingCutsPanel from "../../wms/PendingCutsPanel";
import WmsHealthDashboard from "../../wms/WmsHealthDashboard";
import { useGateStatus } from "../GateLiveVerdict";
import PrinterStatusWidget from "../../../components/PrinterStatusWidget";
import { LIVE_TOPICS_WMS } from "../../wms/liveWmsTopics";
import { RFID_TOPICS } from "../useRfidLive";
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
jest.mock("../../../components/KNSelect", () => ({ value, onValueChange, options = [], "data-testid": tid }) => (
  <select data-testid={tid} value={value ?? ""} onChange={(e) => onValueChange?.(e.target.value)}>
    <option value="" />
    {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>
));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
jest.setTimeout(20000);

/** Sinyal tepat (`exact`) milik PT lain — tab berada di ent_ksc. */
const sinyal = (topics, ids = []) => ({
  type: "change",
  signal: { seq: 1, topics, entity_ids: ["ent_kanda"], exact: true, ids, actor: { id: "usr_9", name: "Operator Kanda" },
    origin: "", kind: "", at: "2026-12-09T10:00:00+07:00" },
});
const ok = (data, headers = {}) => Promise.resolve({ data, headers });

function pasangRute(rute) {
  const kunci = Object.keys(rute).sort((a, b) => b.length - a.length);
  mockGet.mockImplementation((url, config) => {
    const k = kunci.find((p) => url === p || url.startsWith(`${p}?`) || url.startsWith(`${p}/`));
    return k ? rute[k](url, config) : ok([]);
  });
}
const panggilan = (url) => mockGet.mock.calls.filter(([u]) => u === url);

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
const adaSpinner = (host) => host.querySelector(".animate-spin, [data-kind=\"loading\"]");

beforeAll(() => {
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "visible" });
  if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
});
beforeEach(() => { jest.useFakeTimers(); mockGet.mockReset(); localStorage.clear(); });
afterEach(async () => {
  for (const m of mounted) { await act(async () => { m.root.unmount(); }); m.host.remove(); }
  mounted = [];
  jest.useRealTimers();
});

/** Satu sinyal `topics` dari PT lain → `url` dimuat ulang tepat `tambah` kali (bawaan 1). */
async function harusMuatUlang(url, topics, ids, tambah = 1) {
  const n0 = panggilan(url).length;
  await kirim(topics, ids);
  await maju(600);
  expect(panggilan(url)).toHaveLength(n0 + tambah);
}
async function tidakMuatUlang(url, topics, ids) {
  const n0 = panggilan(url).length;
  await kirim(topics, ids);
  await maju(600);
  expect(panggilan(url)).toHaveLength(n0);
}

const job = (extra = {}) => ({ id: "job1", job_number: "PJ-001", kind: "rfid_tag", status: "queued", item_count: 1, items: [], ...extra });

describe("Antrean printer (S3-S5)", () => {
  const rute = () => ({
    "/api/rfid/printers/queue": () => ok({ jobs: [job()] }),
    "/api/rfid/printers/follow-up": () => ok({ items: [] }),
    "/api/rfid/printer-status": () => ok({ warehouses: [] }),
  });

  test("sinyal rfid dari PT lain → antrean + tindak lanjut + status dimuat ulang 1×, tanpa spinner", async () => {
    pasangRute(rute());
    const host = await mount(<PrinterQueuePanel whId="wh1" />);
    expect(q(host, "printer-job-job1")).not.toBeNull();
    const n0 = panggilan("/api/rfid/printers/queue").length;
    await kirim(["rfid"]);
    await maju(300);
    expect(adaSpinner(host)).toBeNull();
    await maju(400);
    expect(panggilan("/api/rfid/printers/queue")).toHaveLength(n0 + 1);
    expect(panggilan("/api/rfid/printers/follow-up")).toHaveLength(n0 + 1);
    expect(panggilan("/api/rfid/printer-status")).toHaveLength(n0 + 1);
    expect(adaSpinner(host)).toBeNull();
  });

  test("muat ulang diam gagal → daftar lama tetap, tanpa banner galat", async () => {
    pasangRute(rute());
    const host = await mount(<PrinterQueuePanel whId="wh1" />);
    mockGet.mockImplementation(() => Promise.reject(new Error("GAGAL_MUAT_DIAM")));
    await kirim(["rfid"]);
    await maju(600);
    expect(q(host, "printer-job-job1")).not.toBeNull();
    expect(host.textContent).not.toContain("GAGAL_MUAT_DIAM");
  });

  test("topik lain tidak memuat ulang", async () => {
    pasangRute(rute());
    await mount(<PrinterQueuePanel whId="wh1" />);
    await tidakMuatUlang("/api/rfid/printers/queue", ["sales-orders"]);
  });

  test("rincian job: hanya memuat bila id job ada di sinyal atau sinyal tanpa ids", async () => {
    pasangRute({ "/api/rfid/print-jobs": () => ok(job()) });
    await mount(<PrintJobDetail jobId="job1" onClose={() => {}} />);
    await harusMuatUlang("/api/rfid/print-jobs/job1", ["rfid"], ["job1"]);
    await tidakMuatUlang("/api/rfid/print-jobs/job1", ["rfid"], ["job_lain"]);
    await harusMuatUlang("/api/rfid/print-jobs/job1", ["rfid"], []);
  });
});

describe("Antrean periksa & rincian kasus (S11-S12)", () => {
  test("GateReviewQueue: sinyal rfid → GET /rfid/v2/ops/reviews 1×", async () => {
    pasangRute({
      "/api/rfid/v2/ops/reviews/summary": () => ok({ open: 0, red: 0, review: 0 }),
      "/api/rfid/v2/ops/reviews": () => ok({ reviews: [] }),
    });
    await mount(<GateReviewQueue whId="wh1" devices={[]} />);
    await harusMuatUlang("/api/rfid/v2/ops/reviews", ["rfid"]);
  });

  test("GateReviewDetail: memuat bila id kasus ada di sinyal / tanpa ids; abaikan id lain", async () => {
    pasangRute({ "/api/rfid/v2/ops/reviews": () => ok({ case_id: "c1", status: "open", rolls: [], sources: [] }) });
    await mount(<GateReviewDetail caseId="c1" onClose={() => {}} />);
    await harusMuatUlang("/api/rfid/v2/ops/reviews/c1", ["rfid"], ["c1"]);
    await tidakMuatUlang("/api/rfid/v2/ops/reviews/c1", ["rfid"], ["c2"]);
    await harusMuatUlang("/api/rfid/v2/ops/reviews/c1", ["rfid"], []);
  });
});

describe("Monitor gerbang (S7-S10)", () => {
  const rute = () => ({
    "/api/warehouses": () => ok([{ id: "wh1", name: "Gudang 1" }]),
    "/api/rfid/devices": () => ok({ devices: [{ id: "g1", type: "gate", code: "G1", direction: "in", protocol: "legacy" }] }),
    "/api/rfid/tags": () => ok({ tags: [] }),
    "/api/rfid/reads": () => ok({ reads: [] }),
    "/api/rfid/summary": () => ok({}),
    "/api/rfid/gate": () => ok({ device: { status: "online", enabled: true, heartbeat_age_s: 1 }, passage: null }),
    "/api/rfid/passages": () => ok({ passages: [], next_before: null }),
  });

  test("sinyal rfid → pemuat ringan (bacaan + ringkasan), BUKAN /rfid/tags / /rfid/devices; sinyal PT lain tetap memicu", async () => {
    pasangRute(rute());
    await mount(<RfidGateMonitorView currentUser={{ role: "admin" }} selectedEntity="ent_ksc" />);
    const tags0 = panggilan("/api/rfid/tags").length;
    const dev0 = panggilan("/api/rfid/devices").length;
    const reads0 = panggilan("/api/rfid/reads").length;
    const sum0 = panggilan("/api/rfid/summary").length;
    await kirim(["rfid"]);
    await maju(600);
    expect(mockGet.mock.calls.filter(([u]) => u === "/api/rfid/reads")).toHaveLength(reads0 + 1);
    expect(panggilan("/api/rfid/summary")).toHaveLength(sum0 + 1);
    expect(panggilan("/api/rfid/tags")).toHaveLength(tags0);
    expect(panggilan("/api/rfid/devices")).toHaveLength(dev0);
  });

  test("GatePassageHistory: sinyal rfid memuat halaman pertama diam dan menggabungkannya ke baris yang ada", async () => {
    let urut = 0;
    pasangRute({ "/api/rfid/passages": () => ok({ passages: [{ id: `p${urut += 1}`, verdict: "green", started_at: "2026-12-09T10:00:00+07:00" }], next_before: "x" }) });
    const host = await mount(<GatePassageHistory gateId="g1" whId="wh1" refreshKey="a" />);
    expect(q(host, "rfid-passage-row-p1")).not.toBeNull();
    await harusMuatUlang("/api/rfid/passages", ["rfid"]);
    expect(q(host, "rfid-passage-row-p1")).not.toBeNull();   // baris lama tidak hilang
    expect(q(host, "rfid-passage-row-p2")).not.toBeNull();
  });
});

function GateStatusHarness({ gateId, enabled = true }) {
  const st = useGateStatus(gateId, enabled, undefined, "v2");
  return <span data-testid="gate-state">{st.state}</span>;
}

describe("Lampu putusan gerbang (S8-S9)", () => {
  test("useGateStatus: sinyal rfid mempercepat status (selain polling 4 dtk); tanpa gerbang tidak memuat", async () => {
    pasangRute({ "/api/rfid/v2/ops/devices": () => ok({ device: { status: "online", enabled: true, heartbeat_age_s: 1 }, passage: null }) });
    await mount(<GateStatusHarness gateId="g1" />);
    await harusMuatUlang("/api/rfid/v2/ops/devices/g1/kiosk", ["rfid"]);
  });

  test("useGateStatus tanpa gerbang: sinyal tidak memuat apa pun", async () => {
    pasangRute({});
    await mount(<GateStatusHarness gateId="" />);
    await kirim(["rfid"]);
    await maju(600);
    expect(mockGet).not.toHaveBeenCalled();
  });
});

describe("Keamanan, perangkat, lokasi, sapu (S13, S17-S19)", () => {
  test("RfidSecurityPanel: sinyal rfid → insiden dimuat ulang 1×", async () => {
    pasangRute({ "/api/rfid/incidents": () => ok({ incidents: [] }), "/api/rfid/shrinkage-report": () => ok({ totals: {}, per_warehouse: [] }),
      "/api/rfid/device-health": () => ok({ devices: [] }) });
    await mount(<RfidSecurityPanel whId="wh1" selectedEntity="ent_ksc" />);
    await harusMuatUlang("/api/rfid/incidents", ["rfid"]);
  });

  test("RfidDevicesView: mendengar rfid dan handheld", async () => {
    pasangRute({ "/api/warehouses": () => ok([]), "/api/rfid/devices": () => ok({ devices: [] }) });
    await mount(<RfidDevicesView currentUser={{ role: "admin" }} />);
    await harusMuatUlang("/api/rfid/devices", ["rfid"]);
    await harusMuatUlang("/api/rfid/devices", ["handheld"]);
  });

  test("RfidLocationsView: sinyal rfid → lokasi 1×", async () => {
    pasangRute({ "/api/warehouses": () => ok([]), "/api/rfid/locations": () => ok({ items: [] }), "/api/rfid/devices": () => ok({ devices: [] }) });
    await mount(<RfidLocationsView currentUser={{ role: "admin" }} selectedEntity="ent_ksc" />);
    await harusMuatUlang("/api/rfid/locations", ["rfid"]);
  });

  test("CycleCountPanel: rfid dan cycle-count", async () => {
    pasangRute({ "/api/rfid/cycle-counts": () => ok({ counts: [] }) });
    await mount(<CycleCountPanel whId="wh1" selectedEntity="ent_ksc" />);
    await harusMuatUlang("/api/rfid/cycle-counts", ["rfid"]);
    await harusMuatUlang("/api/rfid/cycle-counts", ["cycle-count"]);
  });

  test("U300Operations: sinyal rfid → status perangkat dimuat ulang (selain polling)", async () => {
    pasangRute({ "/api/rfid/v2/ops/devices": () => ok({ config: { logical_gates: [] }, passages: [], health: [] }) });
    await mount(<U300Operations device={{ id: "g1", code: "G1" }} isAdmin />);
    await harusMuatUlang("/api/rfid/v2/ops/devices/g1", ["rfid"]);
  });
});

describe("Tag & cetak (S1-S2), potong tertunda, kesehatan printer (S20-S21, S32)", () => {
  const ruteTag = () => ({
    "/api/warehouses": () => ok([]),
    "/api/rfid/summary": () => ok({}),
    "/api/rfid/tags": () => ok({ tags: [] }),
    "/api/rfid/untagged-rolls": () => ok({ rolls: [] }),
    "/api/rfid/print-jobs": () => ok({ jobs: [] }),
  });

  test("RfidTagsView: rfid, handheld, inventory memuat ulang diam; jarak minimum 5 dtk; hanya daftar tab yang tampil", async () => {
    pasangRute(ruteTag());
    const host = await mount(<RfidTagsView currentUser={{ role: "admin" }} selectedEntity="ent_ksc" />);
    const u0 = panggilan("/api/rfid/untagged-rolls").length;
    await harusMuatUlang("/api/rfid/tags", ["rfid"]);
    expect(panggilan("/api/rfid/untagged-rolls")).toHaveLength(u0);          // tab "tags": roll belum bertag dilewati
    // sinyal kedua dalam jarak 5 dtk ditunda ke ujung jarak (tidak langsung)
    const n1 = panggilan("/api/rfid/tags").length;
    await kirim(["handheld"]);
    await maju(600);
    expect(panggilan("/api/rfid/tags")).toHaveLength(n1);
    await maju(5000);
    expect(panggilan("/api/rfid/tags")).toHaveLength(n1 + 1);
    await maju(5000);
    await tidakMuatUlang("/api/rfid/tags", ["sales-orders"]);
    // pindah ke tab "Belum Ber-tag" → muat diam sekali untuk daftar itu
    await maju(5000);
    await act(async () => { q(host, "rfid-tab-untagged").click(); });
    await maju(10);
    expect(panggilan("/api/rfid/untagged-rolls")).toHaveLength(u0 + 1);
  });

  test("RfidTagsView di tab Cetak: sinyal hanya ringkasan; roll belum bertag dimuat SEKALI (oleh panel anak), tag tidak", async () => {
    pasangRute(ruteTag());
    const host = await mount(<RfidTagsView currentUser={{ role: "admin" }} selectedEntity="ent_ksc" />);
    await act(async () => { q(host, "rfid-tab-print").click(); });
    await maju(10);
    await maju(6000);
    const t0 = panggilan("/api/rfid/tags").length;
    const u0 = panggilan("/api/rfid/untagged-rolls").length;
    const s0 = panggilan("/api/rfid/summary").length;
    await kirim(["inventory"]);
    await maju(600);
    expect(panggilan("/api/rfid/tags")).toHaveLength(t0);
    expect(panggilan("/api/rfid/untagged-rolls")).toHaveLength(u0 + 1);
    expect(panggilan("/api/rfid/summary")).toHaveLength(s0 + 1);
  });

  test("RfidPrintVerifyPanel: sinyal rfid → roll belum bertag + job dimuat ulang", async () => {
    pasangRute(ruteTag());
    await mount(<RfidPrintVerifyPanel whId="wh1" selectedEntity="ent_ksc" />);
    const j0 = panggilan("/api/rfid/print-jobs").length;
    await harusMuatUlang("/api/rfid/untagged-rolls", ["handheld"]);
    expect(panggilan("/api/rfid/print-jobs")).toHaveLength(j0 + 1);
  });

  test("PendingCutsPanel: rfid dan inventory", async () => {
    pasangRute({ "/api/inventory/pending-cuts": () => ok({ items: [] }), "/api/inventory/cut-children-unverified": () => ok({ items: [] }) });
    await mount(<PendingCutsPanel whId="wh1" />);
    await harusMuatUlang("/api/inventory/pending-cuts", ["rfid"]);
    await maju(5000);   // ulasan akhir I1 — pemuat berat: jarak minimum 5 dtk antar-muat ulang sinyal
    await harusMuatUlang("/api/inventory/pending-cuts", ["inventory"]);
  });

  test("PrinterStatusWidget: sinyal rfid memuat ulang diam (data lama tetap, tanpa 'Memuat…')", async () => {
    pasangRute({ "/api/rfid/printer-status": () => ok({ warehouses: [{ warehouse_id: "wh1", warehouse_name: "G1", printers: [],
      online_printers: 0, queued_labels: 0, queued_jobs: 0 }] }) });
    const host = await mount(<PrinterStatusWidget warehouseId="wh1" />);
    expect(q(host, "printer-status-wh-wh1")).not.toBeNull();
    await kirim(["rfid"]);
    await maju(300);
    expect(q(host, "printer-status-loading")).toBeNull();
    await maju(400);
    expect(panggilan("/api/rfid/printer-status")).toHaveLength(2);
    expect(q(host, "printer-status-wh-wh1")).not.toBeNull();
  });

  test("WmsHealthDashboard: sinyal rfid → dasbor kesehatan dimuat ulang", async () => {
    pasangRute({ "/api/wms/health-dashboard": () => ok({ totals: {}, warehouses: [] }), "/api/rfid/printer-status": () => ok({ warehouses: [] }) });
    await mount(<WmsHealthDashboard selectedEntity="ent_ksc" />);
    await harusMuatUlang("/api/wms/health-dashboard", ["rfid"]);
  });
});

/** Janji yang diselesaikan uji: tiap GET dikembalikan lewat `tunda()` supaya urutan jawaban bisa dibalik. */
function tunda() {
  const antre = [];
  const fn = () => new Promise((resolve, reject) => { antre.push({ resolve, reject }); });
  return { fn, antre };
}

describe("Fix ronde 1 — jawaban tidak berurutan", () => {
  test("lampu kios: jawaban poll lama yang tiba terakhir tidak menurunkan MERAH", async () => {
    const d = tunda();
    mockGet.mockImplementation(() => d.fn());
    const host = await mount(<GateStatusHarness gateId="g1" />);           // poll awal = permintaan #1 (menggantung)
    await kirim(["rfid"]);
    await maju(600);                                                       // sinyal = permintaan #2
    expect(d.antre).toHaveLength(2);
    const dev = { status: "online", enabled: true, heartbeat_age_s: 1 };
    await act(async () => { d.antre[1].resolve({ data: { device: dev, latched: true, passage: { id: "p9", verdict: "red", red_count: 1, expired: false } } }); });
    await flush();
    expect(q(host, "gate-state").textContent).toBe("red");
    await act(async () => { d.antre[0].resolve({ data: { device: dev, latched: false, passage: null } }); });
    await flush();
    expect(q(host, "gate-state").textContent).toBe("red");                 // jawaban lama diabaikan
  });

  test("riwayat lintasan: jawaban diam gerbang lama tidak digabung ke daftar gerbang baru", async () => {
    const d = tunda();
    let mode = "awal";
    mockGet.mockImplementation((url, cfg) => (mode === "awal"
      ? ok({ passages: [{ id: "a1", verdict: "green", started_at: "2026-12-09T10:00:00+07:00" }], next_before: null })
      : cfg.params.device_id === "g2"
        ? ok({ passages: [{ id: "b1", verdict: "green", started_at: "2026-12-09T10:00:00+07:00" }], next_before: null })
        : d.fn()));
    const host = await mount(<GatePassageHistory gateId="g1" whId="wh1" refreshKey="a" />);
    mode = "sinyal";
    await kirim(["rfid"]);
    await maju(600);                                                       // muat diam gerbang g1 menggantung
    expect(d.antre).toHaveLength(1);
    const { root } = mounted[mounted.length - 1];
    await act(async () => { root.render(<GatePassageHistory gateId="g2" whId="wh1" refreshKey="a" />); });
    await flush();
    expect(q(host, "rfid-passage-row-b1")).not.toBeNull();
    await act(async () => { d.antre[0].resolve({ data: { passages: [{ id: "a2", verdict: "red", started_at: "2026-12-09T10:00:00+07:00" }], next_before: null } }); });
    await flush();
    expect(q(host, "rfid-passage-row-a2")).toBeNull();
    expect(q(host, "rfid-passage-row-b1")).not.toBeNull();
  });

  test("antrean periksa: jawaban diam saringan lama dibuang", async () => {
    const d = tunda();
    let tahan = false;
    mockGet.mockImplementation((url, cfg) => {
      if (url === "/api/rfid/v2/ops/reviews/summary") return ok({ open: 0, red: 0, review: 0 });
      if (url === "/api/rfid/v2/ops/reviews") {
        if (tahan && cfg.params.status === "open") return d.fn();
        return ok({ reviews: cfg.params.status === "open" ? [] : [{ case_id: "baru", status: "closed", verdict: "RED", rolls: [] }] });
      }
      return ok([]);
    });
    const host = await mount(<GateReviewQueue whId="wh1" devices={[]} />);
    tahan = true;
    await kirim(["rfid"]);
    await maju(600);                                                       // muat diam saringan "open" menggantung
    const pilih = q(host, "gate-review-status");
    const opsi = [...pilih.options].map((o) => o.value).find((v) => v && v !== "open");
    await act(async () => { pilih.value = opsi; pilih.dispatchEvent(new Event("change", { bubbles: true })); });
    await flush();
    await act(async () => { d.antre[0].resolve({ data: { reviews: [{ case_id: "lama", status: "open", verdict: "RED", rolls: [] }] } }); });
    await flush();
    expect(q(host, "gate-review-row-lama")).toBeNull();
  });

  test("muatJobAktif: dialog yang sudah ditutup tidak dibuka lagi; job lain tidak ditimpa", async () => {
    const d = tunda();
    let tahan = false;
    const j1 = { id: "j1", job_number: "PJ-1", kind: "rfid_tag", status: "queued", item_count: 0, items: [] };
    mockGet.mockImplementation((url) => {
      if (url === "/api/rfid/print-jobs/j1") return tahan ? d.fn() : ok(j1);
      if (url === "/api/rfid/print-jobs") return ok({ jobs: [j1] });
      if (url === "/api/rfid/untagged-rolls") return ok({ rolls: [] });
      return ok([]);
    });
    const host = await mount(<RfidPrintVerifyPanel whId="wh1" selectedEntity="ent_ksc" />);
    await act(async () => { q(host, "rfid-job-j1").click(); });
    await flush();
    expect(q(document, "rfid-job-detail-modal-close")).not.toBeNull();
    tahan = true;
    await kirim(["rfid"], ["j1"]);
    await maju(600);                                                       // GET rincian j1 menggantung
    expect(d.antre).toHaveLength(1);
    await act(async () => { q(document, "rfid-job-detail-modal-close").click(); });
    await flush();
    expect(q(document, "rfid-job-detail-modal-close")).toBeNull();
    await act(async () => { d.antre[0].resolve({ data: j1 }); });
    await flush();
    expect(q(document, "rfid-job-detail-modal-close")).toBeNull();                          // tetap tertutup
  });
});

describe("Topik", () => {
  test("layar keluar gudang ikut rfid (G9)", () => {
    expect(LIVE_TOPICS_WMS.outbound).toContain("rfid");
  });
  test("tabel topik Task 17", () => {
    expect(RFID_TOPICS.tags).toEqual(["rfid", "handheld", "inventory"]);
    expect(RFID_TOPICS.devices).toEqual(["rfid", "handheld"]);
    expect(RFID_TOPICS.cycleCount).toEqual(["rfid", "cycle-count"]);
    expect(RFID_TOPICS.pendingCuts).toEqual(["rfid", "inventory"]);
  });
});
