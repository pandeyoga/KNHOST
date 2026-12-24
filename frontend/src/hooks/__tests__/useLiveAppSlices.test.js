// DS-T8 — data global App ikut sinyal "data seketika" per irisan (spec §5.6-1, §5.6-4, §5.6-6, §5.10):
// * saluran mengikuti token: start sesudah header Authorization terpasang, stop → start tiap token berganti, stop saat
//   keluar;
// * sinyal `notifications` → hanya lonceng (`loadNotifications({keepPages: true})`: halaman "Muat lagi" yang sudah
//   dimuat dipertahankan); `loadAll` tidak pernah dipanggil sinyal;
// * tinjauan (putusan 11): sinyal `wms`/`inventory` TIDAK memuat ulang tugas & mutasi gudang App (tidak ada layar yang
//   menampilkannya); `loadWmsSlice` tetap dipakai `loadAll`;
// * `loadAll` menyemai baseline sirine alarm gate dengan notifikasi yang dimuatnya;
// * lonceng HP: 60 dtk saat tidak tersambung, `LIVE_FALLBACK_MS` (5 menit) selama "live"; penanda Langsung di app bar HP
//   & bilah atas desktop.
// `liveClient` diganti pemancar uji yang mencatat urutan start/stop beserta header Authorization saat start.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { useLiveAppSlices } from "../useLiveAppSlices";
import { loadWmsSlice } from "../appSliceLoaders";
import { useAppActions } from "../useAppActions";
import { LIVE_FALLBACK_MS } from "../useLive";
import MobileShell, { notifPollInterval } from "../../features/mobile/MobileShell";
import { TopBar } from "../../components/CoreWidgets";
import { liveClient } from "../../services/live/liveClient";
import axios from "../../services/apiClient";
import { sirenOnNewAlarms } from "../../utils/sirenAlarm";

jest.mock("../../services/apiClient", () => {
  const ax = { get: jest.fn(), post: jest.fn(), defaults: { headers: { common: {} } } };
  return {
    __esModule: true,
    default: ax,
    API: "/api",
    setAuthToken: (t) => {
      if (t) ax.defaults.headers.common.Authorization = `Bearer ${t}`;
      else delete ax.defaults.headers.common.Authorization;
    },
    setActiveEntity: () => {},
    setLocationScope: () => {},
  };
});
jest.mock("../../utils/sirenAlarm", () => ({ sirenOnNewAlarms: jest.fn() }));
jest.mock("../../services/live/liveClient", () => {
  const pelanggan = new Set();
  const pemantau = new Set();
  const liveClient = {
    status: "off",
    log: [],
    start: jest.fn(), // implementasi dipasang di beforeEach (CRA: resetMocks)
    stop: jest.fn(),
    subscribe: (fn) => { pelanggan.add(fn); return () => { pelanggan.delete(fn); }; },
    onStatus: (fn) => { pemantau.add(fn); return () => { pemantau.delete(fn); }; },
    // khusus uji
    emit: (pesan) => { [...pelanggan].forEach((fn) => fn(pesan)); },
    setStatus: (s) => { liveClient.status = s; [...pemantau].forEach((fn) => fn(s)); },
  };
  return { __esModule: true, liveClient };
});
jest.mock("../../features/sales/mobile/MobilePwa", () => ({ MobilePushCard: () => null, MobileInstallCard: () => null, syncPushSubscription: () => {} }));
jest.mock("../../features/sales/mobile/MobileNotifSheet", () => ({ NotifSheet: () => null }));
jest.mock("../../features/mobile/MobileAccountMenu", () => () => null);
jest.mock("../../features/mobile/OfflineBanner", () => () => null);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const GUDANG = { id: "u_gudang", role: "warehouse", permissions: { wms: ["view"] } };
const sinyal = (topics) => ({
  type: "change",
  signal: { seq: 1, topics, entity_ids: [], exact: false, ids: [], actor: null, origin: "", kind: "", at: "" },
});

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
  const m = {
    host,
    root,
    rerender: async (next) => { await act(async () => { root.render(next); }); await flush(); },
  };
  mounted.push(m);
  return m;
}

function Harness(props) {
  useLiveAppSlices(props);
  return null;
}
const buatAksi = () => ({
  loadNotifications: jest.fn(() => Promise.resolve()),
  loadAll: jest.fn(() => Promise.resolve()),
});
const panggilanGet = () => axios.get.mock.calls.map((c) => c[0]);

// Kerangka App sungguhan untuk lonceng: `useAppActions` + `useLiveAppSlices`, setter lonceng = jest.fn.
const noop = () => {};
const stateApp = () => ({
  user: GUDANG, token: "tokA", auditFilters: {}, selectedCustomer: null, selectedAddress: "", cart: [], data: {},
  selectedEntity: "all", entities: [],
  setUser: noop, setToken: noop, setActiveView: noop, setNotice: noop, setData: noop, setTemplates: noop, setUoms: noop,
  setMovements: noop, setTasks: noop, setUsers: noop, setPermissions: noop, setAuditLogs: noop, setSelectedCustomer: noop,
  setSelectedAddress: noop, setSelectedProduct: noop, setBreakdown: noop, setCart: noop, setLastDocument: noop,
  setLastLabel: noop, setPreviewHtml: noop, setActiveDetail: noop, setLoading: noop, setEntities: noop,
  setNotifications: jest.fn(), setUnreadCount: jest.fn(), setNotifMeta: jest.fn(), setSettings: noop,
  setPaymentTerms: noop, setEntityContext: noop, setSelectedEntity: noop, setActiveNavId: noop, setLocationChoice: noop,
});
function AppHarness({ state, onActions }) {
  const actions = useAppActions(state);
  onActions(actions);
  useLiveAppSlices({ token: state.token, actions });
  return null;
}
/** GET tiruan: `/notifications` mengembalikan `page_size` baris halaman `page` (id berurutan), belum dibaca = 7. */
function ruteLonceng(url, config) {
  if (url.includes("/notifications/unread-count")) return Promise.resolve({ data: { count: 7 } });
  if (url.endsWith("/notifications")) {
    const { page = 1, page_size: size = 20 } = (config && config.params) || {};
    const items = Array.from({ length: size }, (_, i) => ({ id: `n${(page - 1) * size + i + 1}`, type: "info", read: false }));
    return Promise.resolve({ data: { items, page, page_size: size, total: 500, has_more: true } });
  }
  return Promise.resolve({ data: [] });
}
const getDaftarLonceng = () => axios.get.mock.calls.filter(([u]) => u.endsWith("/notifications"));
const terakhir = (fn) => fn.mock.calls[fn.mock.calls.length - 1][0];
async function bukaApp() {
  axios.get.mockImplementation(ruteLonceng);
  const state = stateApp();
  const ref = {};
  await mount(<AppHarness state={state} onActions={(a) => { ref.actions = a; }} />);
  return { state, ref };
}
async function muatHalaman(ref, sampai) {
  for (let p = 2; p <= sampai; p += 1) await act(async () => { await ref.actions.loadMoreNotifications(p); });
}

let terlihat = "visible";
beforeAll(() => {
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => terlihat });
});
beforeEach(() => {
  jest.useFakeTimers();
  terlihat = "visible";
  liveClient.status = "off";
  liveClient.log = [];
  liveClient.start.mockReset();
  liveClient.stop.mockReset();
  liveClient.start.mockImplementation(() => {
    liveClient.log.push(`start:${axios.defaults.headers.common.Authorization || ""}`);
  });
  liveClient.stop.mockImplementation(() => { liveClient.log.push("stop"); });
  axios.get.mockReset();
  axios.get.mockImplementation((url) => Promise.resolve({ data: url.includes("/wms/tasks") ? { items: [{ id: "t1" }] } : [{ id: "m1" }] }));
  delete axios.defaults.headers.common.Authorization;
});
afterEach(async () => {
  for (const m of mounted) { await act(async () => { m.root.unmount(); }); m.host.remove(); }
  mounted = [];
  jest.useRealTimers();
});

describe("useLiveAppSlices — saluran mengikuti token", () => {
  test("token kosong → tidak start; token ada → start 1× sesudah header Authorization terpasang", async () => {
    const actions = buatAksi();
    const m = await mount(<Harness actions={actions} token="" />);
    expect(liveClient.start).not.toHaveBeenCalled();

    await m.rerender(<Harness actions={actions} token="tokA" />);
    expect(liveClient.start).toHaveBeenCalledTimes(1);
    expect(liveClient.log).toEqual(["start:Bearer tokA"]);

    await m.rerender(<Harness actions={{ ...actions }} token="tokA" />);   // objek aksi baru, token sama
    expect(liveClient.start).toHaveBeenCalledTimes(1);
    expect(liveClient.stop).not.toHaveBeenCalled();
  });

  test("token berganti A→B → stop lalu start dengan header B; keluar (token kosong) → stop tanpa start", async () => {
    const actions = buatAksi();
    const m = await mount(<Harness actions={actions} token="tokA" />);
    await m.rerender(<Harness actions={actions} token="tokB" />);
    expect(liveClient.log).toEqual(["start:Bearer tokA", "stop", "start:Bearer tokB"]);

    await m.rerender(<Harness actions={actions} token="" />);
    expect(liveClient.log).toEqual(["start:Bearer tokA", "stop", "start:Bearer tokB", "stop"]);
    expect(liveClient.start).toHaveBeenCalledTimes(2);
  });
});

describe("useLiveAppSlices — irisan, bukan loadAll", () => {
  test("sinyal notifications → loadNotifications({keepPages}) 1× (digabung 600 ms), loadAll 0×, tanpa GET lain", async () => {
    const actions = buatAksi();
    await mount(<Harness token="tokA" actions={actions} />);
    await kirim(sinyal(["notifications"]));
    await kirim(sinyal(["notifications"]));
    await maju(600);
    expect(actions.loadNotifications).toHaveBeenCalledTimes(1);
    expect(actions.loadNotifications).toHaveBeenCalledWith({ keepPages: true });
    expect(actions.loadAll).not.toHaveBeenCalled();
    expect(panggilanGet()).toEqual([]);
  });

  test("putusan 11: sinyal wms/inventory (pengguna berizin wms.view) → tidak ada GET sama sekali", async () => {
    // Bentuk panggilan lama App (user + setter gudang ikut dikirim): tetap tidak ada muat ulang gudang.
    const actions = buatAksi();
    const setTasks = jest.fn();
    await mount(<Harness token="tokA" user={GUDANG} actions={actions} setMovements={jest.fn()} setTasks={setTasks} />);
    await kirim(sinyal(["wms", "inventory", "sales-orders"]));
    await kirim(sinyal(["wms"]));
    await kirim(sinyal(["inventory"]));
    await maju(600);
    await maju(600);
    expect(panggilanGet()).toEqual([]);
    expect(setTasks).not.toHaveBeenCalled();
    expect(actions.loadAll).not.toHaveBeenCalled();
    expect(actions.loadNotifications).not.toHaveBeenCalled();
  });

  test("tanpa token: sinyal tidak memuat apa pun", async () => {
    const actions = buatAksi();
    await mount(<Harness token="" actions={actions} />);
    await kirim(sinyal(["notifications", "wms"]));
    await maju(600);
    expect(actions.loadNotifications).not.toHaveBeenCalled();
    expect(panggilanGet()).toEqual([]);
  });
});

describe("useLiveAppSlices — lonceng tetap memakai saringan PT bawaan (ulasan akhir B2)", () => {
  test("tab di ent_ksc: sinyal notifications exact milik ent_kanda dibuang; milik ent_ksc memuat lonceng", async () => {
    const actions = buatAksi();
    axios.defaults.headers.common["X-Entity-Id"] = "ent_ksc";
    try {
      await mount(<Harness token="tokA" actions={actions} />);
      const tepat = (pt) => ({ type: "change", signal: { ...sinyal(["notifications"]).signal, exact: true, entity_ids: [pt] } });
      await kirim(tepat("ent_kanda"));
      await maju(600);
      expect(actions.loadNotifications).not.toHaveBeenCalled();
      await kirim(tepat("ent_ksc"));
      await maju(600);
      expect(actions.loadNotifications).toHaveBeenCalledTimes(1);
    } finally {
      delete axios.defaults.headers.common["X-Entity-Id"];
    }
  });
});

describe("loadWmsSlice — blok wms.view lama dari loadAll", () => {
  test("berizin: dua panggilan, galat → [], tugas berbentuk {items} dinormalkan", async () => {
    axios.get.mockImplementation((url) => (url.includes("/inventory/movements")
      ? Promise.reject(new Error("putus")) : Promise.resolve({ data: { items: [{ id: "t9" }] } })));
    const setMovements = jest.fn();
    const setTasks = jest.fn();
    await loadWmsSlice({ permissions: { wms: ["*"] }, setMovements, setTasks });
    expect(setMovements).toHaveBeenCalledWith([]);
    expect(setTasks).toHaveBeenCalledWith([{ id: "t9" }]);

    axios.get.mockImplementation(() => Promise.reject(new Error("putus")));
    await loadWmsSlice({ permissions: { wms: ["view"] }, setMovements, setTasks });
    expect(setTasks).toHaveBeenLastCalledWith([]);
    expect(setMovements).toHaveBeenLastCalledWith([]);
  });

  test("tanpa izin wms.view: tidak memanggil apa pun", async () => {
    const setTasks = jest.fn();
    await loadWmsSlice({ permissions: undefined, setMovements: jest.fn(), setTasks });
    await loadWmsSlice({ permissions: { inventory: ["view"] }, setMovements: jest.fn(), setTasks });
    expect(axios.get).not.toHaveBeenCalled();
    expect(setTasks).not.toHaveBeenCalled();
  });
});

describe("Lonceng App — putusan 12 (halaman dipertahankan) & baseline sirine", () => {
  test("3 halaman termuat → sinyal notifications: satu GET page 1 page_size 60, daftar 60 baris, notifMeta.page tetap 3", async () => {
    const { state, ref } = await bukaApp();
    await muatHalaman(ref, 3);
    axios.get.mockClear();
    state.setNotifications.mockClear();
    state.setNotifMeta.mockClear();
    state.setUnreadCount.mockClear();

    await kirim(sinyal(["notifications"]));
    await maju(600);
    const daftar = getDaftarLonceng();
    expect(daftar).toHaveLength(1);
    expect(daftar[0][1].params).toEqual({ page: 1, page_size: 60 });
    expect(terakhir(state.setNotifications)).toHaveLength(60);
    expect(terakhir(state.setNotifMeta)).toMatchObject({ page: 3, total: 500, has_more: true });
    expect(axios.get.mock.calls.filter(([u]) => u.includes("/notifications/unread-count"))).toHaveLength(1);
    expect(terakhir(state.setUnreadCount)).toBe(7);

    // "Muat lagi" berikutnya berlanjut di halaman 4 → panggilan biasa (tanpa opsi) tetap halaman 1 ukuran 20.
    axios.get.mockClear();
    await act(async () => { await ref.actions.loadNotifications(); });
    expect(getDaftarLonceng()[0][1].params).toEqual({ page: 1, page_size: 20 });
    expect(terakhir(state.setNotifMeta)).toMatchObject({ page: 1 });

    // Sesudah kembali ke 1 halaman, muat ulang seketika juga cukup 1 halaman.
    axios.get.mockClear();
    await kirim(sinyal(["notifications"]));
    await maju(600);
    expect(getDaftarLonceng()[0][1].params).toEqual({ page: 1, page_size: 20 });
    expect(terakhir(state.setNotifMeta)).toMatchObject({ page: 1 });
  });

  test("12 halaman termuat → muat ulang seketika dibatasi 200 baris; notifMeta.page = 10 (Muat lagi lanjut di baris 201)", async () => {
    const { state, ref } = await bukaApp();
    await muatHalaman(ref, 12);
    axios.get.mockClear();
    await kirim(sinyal(["notifications"]));
    await maju(600);
    expect(getDaftarLonceng()[0][1].params).toEqual({ page: 1, page_size: 200 });
    expect(terakhir(state.setNotifications)).toHaveLength(200);
    expect(terakhir(state.setNotifMeta)).toMatchObject({ page: 10 });
  });

  test("loadAll menyemai sirine dengan notifikasi yang dimuatnya; muat ulang seketika berikutnya membandingkan dengannya", async () => {
    await bukaApp();
    expect(sirenOnNewAlarms).toHaveBeenCalledTimes(1);
    expect(sirenOnNewAlarms.mock.calls[0][0].map((n) => n.id)).toEqual(Array.from({ length: 20 }, (_, i) => `n${i + 1}`));

    await kirim(sinyal(["notifications"]));
    await maju(600);
    expect(sirenOnNewAlarms).toHaveBeenCalledTimes(2);
  });
});

describe("Lonceng HP & penanda Langsung", () => {
  const Ikon = () => null;
  const shell = (onPoll) => (
    <MobileShell user={{ id: "u1", name: "Gita Gudang", role: "warehouse" }} tabs={[{ id: "home", label: "Beranda", icon: Ikon, render: () => null }]}
      onPollNotifications={onPoll} />
  );

  test("irama: LIVE_FALLBACK_MS (300000) saat live, 60000 selain itu", () => {
    expect(LIVE_FALLBACK_MS).toBe(300000);
    expect(notifPollInterval("live")).toBe(LIVE_FALLBACK_MS);
    expect(notifPollInterval("connecting")).toBe(60000);
    expect(notifPollInterval("off")).toBe(60000);
  });

  test("MobileShell status live → polling 5 menit; terputus → kembali 60 dtk tanpa muat ulang seketika", async () => {
    liveClient.status = "live";
    const onPoll = jest.fn();
    const m = await mount(shell(onPoll));
    expect(onPoll).toHaveBeenCalledTimes(1);   // saat dibuka (seperti dulu)
    await maju(60000);
    expect(onPoll).toHaveBeenCalledTimes(1);
    await maju(240000);
    expect(onPoll).toHaveBeenCalledTimes(2);   // 300000 ms

    await act(async () => { liveClient.setStatus("connecting"); });
    await flush();
    expect(onPoll).toHaveBeenCalledTimes(2);
    await maju(60000);
    expect(onPoll).toHaveBeenCalledTimes(3);
    const bar = m.host.querySelector('[data-testid="mobile-appbar"]');
    expect(bar.querySelector('[data-testid="live-status"]').textContent).toBe("Menyambung ulang…");
  });

  test("MobileShell tidak tersambung → polling 60 dtk (irama lama)", async () => {
    const onPoll = jest.fn();
    await mount(shell(onPoll));
    await maju(60000);
    expect(onPoll).toHaveBeenCalledTimes(2);
  });

  test("app bar HP & bilah atas desktop: penanda Langsung tepat di samping lonceng", async () => {
    liveClient.status = "live";
    const hp = await mount(shell(jest.fn()));
    const bar = hp.host.querySelector('[data-testid="mobile-appbar"]');
    const titikHp = bar.querySelector('[data-testid="live-status"]');
    expect(titikHp.textContent).toBe("Langsung");
    expect(titikHp.nextElementSibling.getAttribute("data-testid")).toBe("mobile-notif-btn");

    const desktop = await mount(<TopBar title="Beranda" notificationCenter={<button type="button" data-testid="lonceng-uji" />} />);
    const titik = desktop.host.querySelector('[data-testid="live-status"]');
    expect(titik.textContent).toBe("Langsung");
    expect(titik.nextElementSibling.getAttribute("data-testid")).toBe("lonceng-uji");
  });
});
