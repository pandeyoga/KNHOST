// DS-T7 — `useLive` (gabung sinyal 600 ms, satu muat ulang berjalan, tab tersembunyi, saring topik/id/PT),
// `useLiveStatus` dan `<LiveStatusDot />` (spec §5.6-2, §5.6-6). `liveClient` diganti pemancar uji; entitas aktif
// dibaca dari header axios tiruan (`defaults.headers.common["X-Entity-Id"]`).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { LIVE_CALL_TIMEOUT_MS, LIVE_HEAVY_MIN_MS, useLive } from "../useLive";
import LiveStatusDot from "../../components/LiveStatusDot";
import { liveClient } from "../../services/live/liveClient";
import axios from "../../services/apiClient";

jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: () => Promise.resolve({ data: [] }), defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../../services/live/liveClient", () => {
  const pelanggan = new Set();
  const pemantau = new Set();
  const liveClient = {
    status: "off",
    subscribe: (fn) => { pelanggan.add(fn); return () => { pelanggan.delete(fn); }; },
    onStatus: (fn) => { pemantau.add(fn); return () => { pemantau.delete(fn); }; },
    // khusus uji
    emit: (pesan) => { [...pelanggan].forEach((fn) => fn(pesan)); },
    setStatus: (s) => { liveClient.status = s; [...pemantau].forEach((fn) => fn(s)); },
    get jumlahPelanggan() { return pelanggan.size; },
  };
  return { __esModule: true, liveClient };
});
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const sinyal = (over = {}) => ({
  type: "change",
  signal: {
    seq: 1, topics: ["sales-orders"], entity_ids: ["ent_ksc"], exact: true, ids: ["so_1"],
    actor: { id: "usr_1", name: "Hendra" }, origin: "tab_lain", kind: "", at: "2026-12-08T10:00:00+07:00", ...over,
  },
});
const umum = (over = {}) => sinyal({ entity_ids: [], exact: false, ids: [], actor: null, origin: "", ...over });

let mounted = [];
async function flush(n = 12) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
async function maju(ms) { await act(async () => { jest.advanceTimersByTime(ms); }); await flush(); }
async function kirim(pesan) { await act(async () => { liveClient.emit(pesan); }); }
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => { root.render(el); });
  await flush();
  const m = { host, root };
  mounted.push(m);
  return m;
}

function Pendengar({ topics, onChange, opsi }) {
  useLive(topics, onChange, opsi);
  return null;
}

let terlihat = "visible";
async function setTerlihat(v) {
  terlihat = v;
  await act(async () => { document.dispatchEvent(new Event("visibilitychange")); });
}

beforeAll(() => {
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => terlihat });
});
beforeEach(() => {
  jest.useFakeTimers();
  terlihat = "visible";
  axios.defaults.headers.common["X-Entity-Id"] = "ent_ksc";
  liveClient.status = "off";
});
afterEach(async () => {
  for (const m of mounted) { await act(async () => { m.root.unmount(); }); m.host.remove(); }
  mounted = [];
  delete axios.defaults.headers.common["X-Entity-Id"];
  jest.useRealTimers();
});

test("3 sinyal dalam 600 ms → onChange 1×", async () => {
  const onChange = jest.fn();
  await mount(<Pendengar topics={["sales-orders"]} onChange={onChange} />);
  await kirim(sinyal({ seq: 1 }));
  await maju(200);
  await kirim(sinyal({ seq: 2 }));
  await maju(200);
  await kirim(sinyal({ seq: 3 }));
  expect(onChange).not.toHaveBeenCalled();
  await maju(200); // 600 ms sejak sinyal pertama
  expect(onChange).toHaveBeenCalledTimes(1);
  expect(onChange.mock.calls[0][0]).toMatchObject({ quiet: true, signal: { seq: 3 } });
  await maju(2000);
  expect(onChange).toHaveBeenCalledTimes(1);
});

test("aliran sinyal terus-menerus tidak menunda muat ulang tanpa batas", async () => {
  const onChange = jest.fn();
  await mount(<Pendengar topics={["sales-orders"]} onChange={onChange} />);
  for (let i = 0; i < 10; i += 1) {
    await kirim(sinyal({ seq: i + 1 }));
    await maju(300);
  }
  // Sinyal tiap 300 ms selama 3 dtk: tetap dimuat ulang berkala (paling lambat 600 ms sesudah sinyal pertama).
  expect(onChange.mock.calls.length).toBeGreaterThanOrEqual(4);
  expect(onChange.mock.calls.length).toBeLessThanOrEqual(6);
});

test("topik tak beririsan → 0×; ids tak beririsan → 0×; sinyal umum (ids []) dengan filter ids → 1×", async () => {
  const onChange = jest.fn();
  await mount(<Pendengar topics={["sales-orders"]} onChange={onChange} opsi={{ ids: ["so_9"] }} />);
  await kirim(sinyal({ topics: ["purchase-orders"], ids: ["so_9"] }));
  await maju(1000);
  expect(onChange).toHaveBeenCalledTimes(0);
  await kirim(sinyal({ ids: ["so_1"] }));
  await maju(1000);
  expect(onChange).toHaveBeenCalledTimes(0);
  await kirim(umum());
  await maju(1000);
  expect(onChange).toHaveBeenCalledTimes(1);
  await kirim(sinyal({ topics: ["approvals", "sales-orders"], ids: ["so_2", "so_9"] }));
  await maju(1000);
  expect(onChange).toHaveBeenCalledTimes(2);
});

test("entitas aktif ent_ksc + sinyal exact ent_kanda → 0×; entitas aktif 'all' → 1×", async () => {
  const onChange = jest.fn();
  await mount(<Pendengar topics={["sales-orders"]} onChange={onChange} />);
  await kirim(sinyal({ entity_ids: ["ent_kanda"] }));
  await maju(1000);
  expect(onChange).toHaveBeenCalledTimes(0);
  // sinyal umum (exact=false) tidak disaring PT
  await kirim(umum());
  await maju(1000);
  expect(onChange).toHaveBeenCalledTimes(1);
  // antar-PT: salah satu PT = PT aktif → cocok
  await kirim(sinyal({ entity_ids: ["ent_kanda", "ent_ksc"] }));
  await maju(1000);
  expect(onChange).toHaveBeenCalledTimes(2);
  axios.defaults.headers.common["X-Entity-Id"] = "all";
  await kirim(sinyal({ entity_ids: ["ent_kanda"] }));
  await maju(1000);
  expect(onChange).toHaveBeenCalledTimes(3);
});

test("ulasan akhir B2: anyEntity → sinyal exact PT lain (ent_kanda, tab di ent_ksc) tetap memuat; tanpa opsi dibuang", async () => {
  const biasa = jest.fn();
  const lintasPt = jest.fn();
  await mount(<Pendengar topics={["transfers"]} onChange={biasa} />);
  await mount(<Pendengar topics={["transfers"]} onChange={lintasPt} opsi={{ anyEntity: true }} />);
  await kirim(sinyal({ topics: ["transfers"], entity_ids: ["ent_kanda"], ids: ["trn_1"] }));
  await maju(1000);
  expect(biasa).toHaveBeenCalledTimes(0);
  expect(lintasPt).toHaveBeenCalledTimes(1);
  expect(lintasPt.mock.calls[0][0]).toMatchObject({ quiet: true, signal: { entity_ids: ["ent_kanda"] } });
  // topik tetap menyaring
  await kirim(sinyal({ topics: ["sales-orders"], entity_ids: ["ent_kanda"] }));
  await maju(1000);
  expect(lintasPt).toHaveBeenCalledTimes(1);
});

test("ulasan akhir B2: anyEntity tetap menghormati saringan ids layar", async () => {
  const onChange = jest.fn();
  await mount(<Pendengar topics={["registration"]} onChange={onChange} opsi={{ anyEntity: true, ids: ["cc_1"] }} />);
  await kirim(sinyal({ topics: ["registration"], entity_ids: ["ent_kanda"], ids: ["cc_9"] }));
  await maju(1000);
  expect(onChange).toHaveBeenCalledTimes(0);
  await kirim(sinyal({ topics: ["registration"], entity_ids: ["ent_kanda"], ids: ["cc_1"] }));
  await maju(1000);
  expect(onChange).toHaveBeenCalledTimes(1);
});

test("ulasan akhir B3: minIntervalMs = LIVE_HEAVY_MIN_MS → 2 sinyal berjarak 1 dtk: 1× segera + 1× di ujung jarak 5 dtk", async () => {
  expect(LIVE_HEAVY_MIN_MS).toBe(5000);
  const onChange = jest.fn();
  await mount(<Pendengar topics={["inventory"]} onChange={onChange} opsi={{ minIntervalMs: LIVE_HEAVY_MIN_MS }} />);
  await kirim(sinyal({ topics: ["inventory"], seq: 1 }));
  await maju(600);
  expect(onChange).toHaveBeenCalledTimes(1); // segera: jeda gabung biasa (600 ms)
  await maju(400);
  await kirim(sinyal({ topics: ["inventory"], seq: 2 })); // 1 dtk sesudah sinyal pertama
  await maju(1000);
  await kirim(sinyal({ topics: ["inventory"], seq: 3 })); // masih di dalam jarak: digabung, tidak dibuang
  await maju(3599); // 4999 ms sesudah muat ulang pertama
  expect(onChange).toHaveBeenCalledTimes(1);
  await maju(1); // 5000 ms sesudah muat ulang pertama
  expect(onChange).toHaveBeenCalledTimes(2);
  expect(onChange.mock.calls[1][0]).toMatchObject({ quiet: true, signal: { seq: 3 } });
  await maju(10000);
  expect(onChange).toHaveBeenCalledTimes(2);
  // sinyal jauh sesudah jarak lewat → kembali jeda gabung biasa
  await kirim(sinyal({ topics: ["inventory"], seq: 4 }));
  await maju(600);
  expect(onChange).toHaveBeenCalledTimes(3);
});

test("tab tersembunyi → 0×; visibilitychange ke visible → 1×", async () => {
  const onChange = jest.fn();
  await mount(<Pendengar topics={["sales-orders"]} onChange={onChange} />);
  await setTerlihat("hidden");
  await kirim(sinyal({ seq: 1 }));
  await maju(1000);
  await kirim(sinyal({ seq: 2 }));
  await maju(5000);
  expect(onChange).toHaveBeenCalledTimes(0);
  await setTerlihat("visible");
  await maju(1);
  expect(onChange).toHaveBeenCalledTimes(1);
  expect(onChange.mock.calls[0][0]).toMatchObject({ quiet: true, signal: { seq: 2 } });
  await maju(5000);
  expect(onChange).toHaveBeenCalledTimes(1);
  // terlihat lagi tanpa sinyal selama tersembunyi → tidak memuat
  await setTerlihat("hidden");
  await setTerlihat("visible");
  await maju(1000);
  expect(onChange).toHaveBeenCalledTimes(1);
});

test("tab disembunyikan saat jeda gabung berjalan → dimuat sekali saat terlihat lagi", async () => {
  const onChange = jest.fn();
  await mount(<Pendengar topics={["sales-orders"]} onChange={onChange} />);
  await kirim(sinyal());
  await maju(300);
  await setTerlihat("hidden");
  await maju(2000);
  expect(onChange).toHaveBeenCalledTimes(0);
  await setTerlihat("visible");
  await maju(1);
  expect(onChange).toHaveBeenCalledTimes(1);
});

test("sinyal saat onChange (promise) belum selesai → tepat 1 susulan", async () => {
  let selesai = null;
  const onChange = jest.fn(() => new Promise((r) => { selesai = r; }));
  await mount(<Pendengar topics={["sales-orders"]} onChange={onChange} />);
  await kirim(sinyal({ seq: 1 }));
  await maju(600);
  expect(onChange).toHaveBeenCalledTimes(1);
  await kirim(sinyal({ seq: 2 }));
  await maju(700);
  await kirim(sinyal({ seq: 3 }));
  await maju(700);
  await kirim(sinyal({ seq: 4 }));
  await maju(700);
  expect(onChange).toHaveBeenCalledTimes(1); // masih memuat
  const pertama = selesai;
  await act(async () => { pertama(); });
  await flush();
  await maju(600);
  expect(onChange).toHaveBeenCalledTimes(2);
  expect(onChange.mock.calls[1][0]).toMatchObject({ quiet: true, signal: { seq: 4 } });
  await act(async () => { selesai(); });
  await flush();
  await maju(5000);
  expect(onChange).toHaveBeenCalledTimes(2);
});

test("tinjauan: onChange yang menggantung dianggap selesai sesudah 30 dtk → sinyal berikutnya memuat lagi", async () => {
  expect(LIVE_CALL_TIMEOUT_MS).toBe(30000);
  const janji = [];
  const onChange = jest.fn(() => new Promise((r) => { janji.push(r); }));
  await mount(<Pendengar topics={["sales-orders"]} onChange={onChange} />);
  await kirim(sinyal({ seq: 1 }));
  await maju(600); // panggilan pertama mulai (menggantung)
  expect(onChange).toHaveBeenCalledTimes(1);
  await kirim(sinyal({ seq: 2 }));
  await maju(29000);
  expect(onChange).toHaveBeenCalledTimes(1); // masih dianggap berjalan
  await maju(1000); // 30 dtk sejak panggilan pertama → dianggap selesai, susulan digabung 600 ms
  await maju(600);
  expect(onChange).toHaveBeenCalledTimes(2);
  expect(onChange.mock.calls[1][0]).toMatchObject({ signal: { seq: 2 } });
  // panggilan pertama akhirnya selesai: tidak memicu apa pun dan tidak mengakhiri panggilan kedua
  await act(async () => { janji[0](); });
  await flush();
  await kirim(sinyal({ seq: 3 }));
  await maju(600);
  expect(onChange).toHaveBeenCalledTimes(2); // panggilan kedua masih berjalan → seq 3 menunggu susulan
  await act(async () => { janji[1](); });
  await flush();
  await maju(600);
  expect(onChange).toHaveBeenCalledTimes(3);
  await maju(60000);
  expect(onChange).toHaveBeenCalledTimes(3);
});

test("resync → 1×", async () => {
  const onChange = jest.fn();
  await mount(<Pendengar topics={["sales-orders"]} onChange={onChange} />);
  await kirim({ type: "resync" });
  await kirim({ type: "resync" });
  await maju(600);
  expect(onChange).toHaveBeenCalledTimes(1);
  expect(onChange.mock.calls[0][0]).toEqual({ quiet: true, signal: undefined });
});

test("onChange terbaru dipakai tanpa berlangganan ulang; lepas langganan & jeda saat dilepas", async () => {
  const lama = jest.fn();
  const baru = jest.fn();
  const m = await mount(<Pendengar topics={["sales-orders"]} onChange={lama} />);
  expect(liveClient.jumlahPelanggan).toBe(1);
  await act(async () => { m.root.render(<Pendengar topics={["sales-orders"]} onChange={baru} />); });
  expect(liveClient.jumlahPelanggan).toBe(1);
  await kirim(sinyal());
  await maju(600);
  expect(lama).not.toHaveBeenCalled();
  expect(baru).toHaveBeenCalledTimes(1);
  await kirim(sinyal());
  await act(async () => { m.root.unmount(); });
  mounted = mounted.filter((x) => x !== m);
  m.host.remove();
  expect(liveClient.jumlahPelanggan).toBe(0);
  await maju(1000);
  await setTerlihat("hidden");
  await setTerlihat("visible");
  await maju(1000);
  expect(baru).toHaveBeenCalledTimes(1);
});

test("enabled=false atau topik kosong → tidak berlangganan", async () => {
  const onChange = jest.fn();
  await mount(<Pendengar topics={["sales-orders"]} onChange={onChange} opsi={{ enabled: false }} />);
  await mount(<Pendengar topics={[]} onChange={onChange} />);
  expect(liveClient.jumlahPelanggan).toBe(0);
  await kirim(sinyal());
  await maju(1000);
  expect(onChange).not.toHaveBeenCalled();
});

test("LiveStatusDot: teks per status", async () => {
  liveClient.status = "live";
  const { host } = await mount(<LiveStatusDot />);
  const el = () => host.querySelector('[data-testid="live-status"]');
  expect(el().textContent).toBe("Langsung");
  expect(el().getAttribute("role")).toBe("status");
  expect(el().getAttribute("aria-live")).toBe("polite");
  await act(async () => { liveClient.setStatus("connecting"); });
  expect(el().textContent).toBe("Menyambung ulang…");
  await act(async () => { liveClient.setStatus("off"); });
  expect(el()).toBeNull();
  expect(host.innerHTML).toBe("");
  await act(async () => { liveClient.setStatus("live"); });
  expect(el().textContent).toBe("Langsung");
});
