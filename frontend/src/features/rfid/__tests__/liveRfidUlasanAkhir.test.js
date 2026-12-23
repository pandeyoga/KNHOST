// Ulasan akhir perluasan RFID (gelombang perbaikan DS-FR2): I1 jarak minimum pemuat berat, I2 rincian kasus periksa
// cocok dengan id lintasan & dokumen sumber, I3 galat aksi tidak dihapus muat diam, M3 rincian job cetak cocok dengan
// sesi verifikasi terakhir. Kerangka sama dengan `liveRfid.test.js` (pemancar uji, `axios` tiruan per awalan URL;
// sinyal milik PT lain → `anyEntity`).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { PrintJobDetail } from "../PrinterQueuePanel";
import GateReviewQueue from "../GateReviewQueue";
import GateReviewDetail from "../GateReviewDetail";
import RfidSecurityPanel from "../RfidSecurityPanel";
import RfidLocationsView from "../RfidLocationsView";
import RfidTagsView from "../RfidTagsView";
import RfidPrintVerifyPanel from "../RfidPrintVerifyPanel";
import U300Operations from "../U300Operations";
import PendingCutsPanel from "../../wms/PendingCutsPanel";
import WmsHealthDashboard from "../../wms/WmsHealthDashboard";
import { LIVE_HEAVY_MIN_MS } from "../../../hooks/useLive";
import { RFID_TOPICS } from "../useRfidLive";
import { liveClient } from "../../../services/live/liveClient";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), put: jest.fn(), patch: jest.fn(), delete: jest.fn(),
    defaults: { headers: { common: { "X-Entity-Id": "ent_ksc" } } },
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
jest.mock("../../../config/roles", () => ({ ...jest.requireActual("../../../config/roles"), canCurrent: () => true }));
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

const sinyal = (topics, ids = []) => ({
  type: "change",
  signal: { seq: 1, topics, entity_ids: ["ent_kanda"], exact: true, ids, actor: { id: "usr_9", name: "Operator Kanda" },
    origin: "", kind: "", at: "2026-12-09T10:00:00+07:00" },
});
const ok = (data) => Promise.resolve({ data, headers: {} });
const gagal = (detail) => Promise.reject(Object.assign(new Error(detail), { response: { data: { detail } } }));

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
async function klik(el) { await act(async () => { el.click(); }); await flush(); }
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
const tombol = (host, teks) => [...host.querySelectorAll("button")].find((b) => b.textContent.includes(teks));

beforeAll(() => {
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "visible" });
  if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
});
beforeEach(() => { jest.useFakeTimers(); mockGet.mockReset(); mockPost.mockReset(); localStorage.clear(); });
afterEach(async () => {
  for (const m of mounted) { await act(async () => { m.root.unmount(); }); m.host.remove(); }
  mounted = [];
  jest.useRealTimers();
});

async function harusMuatUlang(url, topics, ids, tambah = 1) {
  const n0 = panggilan(url).length;
  await kirim(topics, ids);
  await maju(600);
  expect(panggilan(url)).toHaveLength(n0 + tambah);
}

describe("I1 — pemuat berat berjarak minimum LIVE_HEAVY_MIN_MS (5 dtk)", () => {
  const job = { id: "j1", job_number: "PJ-1", kind: "rfid_tag", status: "queued", item_count: 0, items: [] };
  const kasus = [
    ["RfidPrintVerifyPanel", () => <RfidPrintVerifyPanel whId="wh1" selectedEntity="ent_ksc" />, "/api/rfid/untagged-rolls",
      ["inventory"]],
    ["RfidSecurityPanel", () => <RfidSecurityPanel whId="wh1" selectedEntity="ent_ksc" />, "/api/rfid/shrinkage-report", ["rfid"]],
    ["RfidLocationsView", () => <RfidLocationsView currentUser={{ role: "admin" }} selectedEntity="ent_ksc" />,
      "/api/rfid/locations", ["rfid"]],
    ["WmsHealthDashboard", () => <WmsHealthDashboard selectedEntity="ent_ksc" />, "/api/wms/health-dashboard", ["rfid"]],
    ["PendingCutsPanel", () => <PendingCutsPanel whId="wh1" />, "/api/inventory/pending-cuts", ["inventory"]],
    ["U300Operations (M5: GET menulis checked_at)", () => <U300Operations device={{ id: "g1", code: "G1" }} isAdmin />,
      "/api/rfid/v2/ops/devices/g1", ["rfid"]],
  ];
  const rute = () => ({
    "/api/warehouses": () => ok([]),
    "/api/rfid/untagged-rolls": () => ok({ rolls: [] }),
    "/api/rfid/print-jobs": () => ok({ jobs: [job] }),
    "/api/rfid/incidents": () => ok({ incidents: [] }),
    "/api/rfid/shrinkage-report": () => ok({ totals: {}, per_warehouse: [] }),
    "/api/rfid/device-health": () => ok({ devices: [] }),
    "/api/rfid/locations": () => ok({ items: [] }),
    "/api/rfid/devices": () => ok({ devices: [] }),
    "/api/wms/health-dashboard": () => ok({ totals: {}, warehouses: [] }),
    "/api/rfid/printer-status": () => ok({ warehouses: [] }),
    "/api/inventory/pending-cuts": () => ok({ items: [] }),
    "/api/inventory/cut-children-unverified": () => ok({ items: [] }),
    "/api/rfid/v2/ops/devices": () => ok({ config: { logical_gates: [] }, passages: [], health: [] }),
  });

  test.each(kasus)("%s: sinyal kedua di dalam jarak dimuat SEKALI di ujung jarak", async (_n, el, url, topics) => {
    expect(LIVE_HEAVY_MIN_MS).toBe(5000);
    pasangRute(rute());
    await mount(el());
    const n0 = panggilan(url).length;
    await kirim(topics);
    await maju(600);                                   // sinyal pertama sesudah sepi: segera (gabung 600 ms)
    expect(panggilan(url)).toHaveLength(n0 + 1);
    await kirim(topics);
    await kirim(topics);
    await maju(600);
    expect(panggilan(url)).toHaveLength(n0 + 1);       // di dalam jarak: ditunda, tidak dibuang
    await maju(4300);                                  // t = 4,9 dtk sejak muat ulang pertama dimulai (t0 + 600 ms)
    expect(panggilan(url)).toHaveLength(n0 + 1);
    await maju(200);                                   // lewat ujung jarak 5 dtk: dua sinyal → satu muat
    expect(panggilan(url)).toHaveLength(n0 + 2);
  });

  test("RfidPrintVerifyPanel: rincian job aktif (1 GET ringan) tetap segera walau daftar sedang dalam jarak", async () => {
    pasangRute({ ...rute(), "/api/rfid/print-jobs/j1": () => ok(job) });
    const host = await mount(<RfidPrintVerifyPanel whId="wh1" selectedEntity="ent_ksc" />);
    await klik(q(host, "rfid-job-j1"));
    await harusMuatUlang("/api/rfid/print-jobs/j1", ["rfid"], []);       // muat daftar pertama + rincian job
    await harusMuatUlang("/api/rfid/print-jobs/j1", ["rfid"], ["j1"]);   // daftar dalam jarak, rincian tidak
    await harusMuatUlang("/api/rfid/print-jobs/j1", ["rfid"], ["j_lain"], 0);
  });

  test("kunci topik sesuai makna (U300 = gerbang, lokasi & kesehatan punya kunci sendiri)", () => {
    expect(RFID_TOPICS.gate).toEqual(["rfid"]);
    expect(RFID_TOPICS.locations).toEqual(["rfid"]);
    expect(RFID_TOPICS.health).toEqual(["rfid"]);
  });
});

describe("I2 — rincian kasus periksa cocok dengan id lintasan & dokumen sumbernya", () => {
  test("sinyal exact ber-id putaway / Makloon (doc_id) / lintasan kasus memuat ulang; dokumen lain tidak", async () => {
    pasangRute({ "/api/rfid/v2/ops/reviews": () => ok({ case_id: "c1", status: "open", rolls: [], passage: "rp_1",
      sources: [{ source_type: "putaway", source_id: "pa_1" }, { source_type: "makloon_order", source_id: "mko_1:2", doc_id: "mko_1" }] }) });
    await mount(<GateReviewDetail caseId="c1" onClose={() => {}} />);
    const url = "/api/rfid/v2/ops/reviews/c1";
    await harusMuatUlang(url, ["rfid", "wms", "inventory", "putaway-orders"], ["pa_1"]);
    await harusMuatUlang(url, ["rfid"], ["mko_1"]);
    await harusMuatUlang(url, ["rfid"], ["rp_1"]);
    await harusMuatUlang(url, ["rfid"], ["c1"]);
    await harusMuatUlang(url, ["rfid"], ["pa_lain"], 0);
    await harusMuatUlang(url, ["rfid"], []);
  });
});

describe("I3 — galat aksi tetap tampil sampai ditutup / aksi lain; muat diam tidak menghapusnya", () => {
  test("U300Operations: 'Akui kunci' gagal → sinyal + muat diam sukses → galat tetap; tombol tutup menghapus", async () => {
    pasangRute({ "/api/rfid/v2/ops/devices": () => ok({ config: { logical_gates: [{ logical_gate_id: "lg1" }] }, passages: [],
      health: [], gate_latch: { latch_id: "l1", since: "2026-12-09T09:00:00+07:00", passages: [], reason_codes: [] } }) });
    mockPost.mockImplementation(() => gagal("KUNCI_GAGAL_DIAKUI"));
    const host = await mount(<U300Operations device={{ id: "g1", code: "G1" }} isAdmin />);
    const catatan = host.querySelector('input[aria-label="Catatan pemeriksaan kunci gate"]');
    const setNilai = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
    await act(async () => { setNilai.call(catatan, "cek fisik ok"); catatan.dispatchEvent(new Event("input", { bubbles: true })); });
    await klik(q(host, "u300-latch-ack"));
    expect(host.textContent).toContain("KUNCI_GAGAL_DIAKUI");
    await harusMuatUlang("/api/rfid/v2/ops/devices/g1", ["rfid"]);
    expect(host.textContent).toContain("KUNCI_GAGAL_DIAKUI");
    await klik(host.querySelector('[data-testid="u300-action-error"] button[aria-label="Tutup pesan"]'));
    expect(host.textContent).not.toContain("KUNCI_GAGAL_DIAKUI");
  });

  test("RfidTagsView: encode gagal → muat diam sukses → galat tetap; aksi berikutnya menghapusnya", async () => {
    pasangRute({ "/api/warehouses": () => ok([]), "/api/rfid/summary": () => ok({}), "/api/rfid/tags": () => ok({ tags: [] }),
      "/api/rfid/untagged-rolls": () => ok({ rolls: [{ id: "r1", roll_no: "R-1", sku: "S1", length_remaining: 10, unit: "m" }] }) });
    mockPost.mockImplementationOnce(() => gagal("ENCODE_GAGAL"));
    const host = await mount(<RfidTagsView currentUser={{ role: "admin" }} selectedEntity="ent_ksc" />);
    await klik(q(host, "rfid-tab-untagged"));
    await klik(q(host, "rfid-encode-r1"));
    expect(host.textContent).toContain("ENCODE_GAGAL");
    await harusMuatUlang("/api/rfid/untagged-rolls", ["rfid"]);
    expect(host.textContent).toContain("ENCODE_GAGAL");
    mockPost.mockImplementationOnce(() => ok({}));
    await klik(q(host, "rfid-encode-r1"));
    expect(host.textContent).not.toContain("ENCODE_GAGAL");
  });

  test("GateReviewQueue: 'Muat lebih lama' gagal → muat diam sukses → galat tetap", async () => {
    pasangRute({
      "/api/rfid/v2/ops/reviews/summary": () => ok({ open: 1, red: 0, review: 1 }),
      "/api/rfid/v2/ops/reviews": (url, cfg) => (cfg.params.before ? gagal("LAMA_GAGAL")
        : ok({ reviews: [{ case_id: "k1", status: "open", verdict: "REVIEW", rolls: [] }], next_before: "x" })),
    });
    const host = await mount(<GateReviewQueue whId="wh1" devices={[]} />);
    await klik(q(host, "gate-review-more-btn"));
    expect(host.textContent).toContain("LAMA_GAGAL");
    await harusMuatUlang("/api/rfid/v2/ops/reviews", ["rfid"]);
    expect(host.textContent).toContain("LAMA_GAGAL");
  });

  test("GateReviewDetail: 'Ulangi transaksi' gagal → sinyal + muat diam sukses → galat tetap", async () => {
    pasangRute({ "/api/rfid/v2/ops/reviews": () => ok({ case_id: "c1", status: "open", passage: "rp_1", sources: [],
      rolls: [{ key: "k1", roll_no: "R-1", state: "open", codes: ["TXN_FAILED"] }] }) });
    mockPost.mockImplementation(() => gagal("ULANG_GAGAL"));
    const host = await mount(<GateReviewDetail caseId="c1" onClose={() => {}} />);
    await klik(tombol(host, "Ulangi transaksi"));
    expect(host.textContent).toContain("ULANG_GAGAL");
    await harusMuatUlang("/api/rfid/v2/ops/reviews/c1", ["rfid"], []);
    expect(host.textContent).toContain("ULANG_GAGAL");
  });

  test("PrintJobDetail: pratinjau gagal → sinyal + muat diam sukses → galat tetap", async () => {
    pasangRute({ "/api/rfid/print-jobs": () => ok({ id: "job1", job_number: "PJ-001", kind: "rfid_tag", status: "printed",
      item_count: 1, items: [{ item_id: "it1", roll_no: "R-1", status: "confirmed" }] }) });
    mockPost.mockImplementation(() => gagal("PRATINJAU_GAGAL"));
    const host = await mount(<PrintJobDetail jobId="job1" onClose={() => {}} />);
    await klik(q(host, "print-item-preview-it1"));
    expect(host.textContent).toContain("PRATINJAU_GAGAL");
    await harusMuatUlang("/api/rfid/print-jobs/job1", ["rfid"], ["job1"]);
    expect(host.textContent).toContain("PRATINJAU_GAGAL");
  });
});

describe("M3 — rincian job cetak cocok dengan sesi verifikasi terakhirnya", () => {
  test("sinyal /rfid/verify-sessions/{sid}/… (ids=[sid]) memuat ulang rincian job yang last_verify-nya sesi itu", async () => {
    pasangRute({ "/api/rfid/print-jobs": () => ok({ id: "job1", job_number: "PJ-001", kind: "rfid_tag", status: "verified_with_issues",
      item_count: 0, items: [], last_verify: { session_id: "rvs_1", result: "with_issues", at: "2026-12-09T10:00:00+07:00" } }) });
    await mount(<PrintJobDetail jobId="job1" onClose={() => {}} />);
    await harusMuatUlang("/api/rfid/print-jobs/job1", ["rfid", "wms", "inventory"], ["rvs_1"]);
    await harusMuatUlang("/api/rfid/print-jobs/job1", ["rfid"], ["job1"]);
    await harusMuatUlang("/api/rfid/print-jobs/job1", ["rfid"], ["rvs_lain"], 0);
  });
});
