// DS-T8 — data global App ikut sinyal "data seketika" per irisan (spec §5.6-1, §5.6-4, §5.6-6, §5.10):
// * saluran mengikuti token: start sesudah header Authorization terpasang, stop → start tiap token berganti, stop saat
//   keluar;
// * sinyal `notifications` → hanya lonceng (`loadNotifications`), sinyal `wms`/`inventory` → hanya tugas & mutasi gudang
//   (`loadWmsSlice`, dipagari izin `wms.view`); `loadAll` tidak pernah dipanggil sinyal;
// * lonceng HP: 60 dtk saat tidak tersambung, 5 menit selama "live"; penanda Langsung di app bar HP & bilah atas desktop.
// `liveClient` diganti pemancar uji yang mencatat urutan start/stop beserta header Authorization saat start.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { useLiveAppSlices } from "../useLiveAppSlices";
import { loadWmsSlice } from "../appSliceLoaders";
import MobileShell, { notifPollInterval } from "../../features/mobile/MobileShell";
import { TopBar } from "../../components/CoreWidgets";
import { liveClient } from "../../services/live/liveClient";
import axios from "../../services/apiClient";

jest.mock("../../services/apiClient", () => {
  const ax = { get: jest.fn(), defaults: { headers: { common: {} } } };
  return {
    __esModule: true,
    default: ax,
    API: "/api",
    setAuthToken: (t) => {
      if (t) ax.defaults.headers.common.Authorization = `Bearer ${t}`;
      else delete ax.defaults.headers.common.Authorization;
    },
  };
});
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
jest.mock("../../features/sales/mobile/MobilePwa", () => ({ syncPushSubscription: () => {} }));
jest.mock("../../features/sales/mobile/MobileNotifSheet", () => ({ NotifSheet: () => null }));
jest.mock("../../features/mobile/MobileAccountMenu", () => () => null);
jest.mock("../../features/mobile/OfflineBanner", () => () => null);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const GUDANG = { id: "u_gudang", role: "warehouse", permissions: { wms: ["view"] } };
const SALES = { id: "u_sales", role: "sales", permissions: { order: ["view"], inventory: ["view"] } };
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
    const props = { user: GUDANG, actions, setMovements: jest.fn(), setTasks: jest.fn() };
    const m = await mount(<Harness {...props} token="" />);
    expect(liveClient.start).not.toHaveBeenCalled();

    await m.rerender(<Harness {...props} token="tokA" />);
    expect(liveClient.start).toHaveBeenCalledTimes(1);
    expect(liveClient.log).toEqual(["start:Bearer tokA"]);

    await m.rerender(<Harness {...props} user={{ ...GUDANG }} token="tokA" />);   // objek user baru, token sama
    expect(liveClient.start).toHaveBeenCalledTimes(1);
    expect(liveClient.stop).not.toHaveBeenCalled();
  });

  test("token berganti A→B → stop lalu start dengan header B; keluar (token kosong) → stop tanpa start", async () => {
    const actions = buatAksi();
    const props = { user: GUDANG, actions, setMovements: jest.fn(), setTasks: jest.fn() };
    const m = await mount(<Harness {...props} token="tokA" />);
    await m.rerender(<Harness {...props} user={SALES} token="tokB" />);
    expect(liveClient.log).toEqual(["start:Bearer tokA", "stop", "start:Bearer tokB"]);

    await m.rerender(<Harness {...props} user={null} token="" />);
    expect(liveClient.log).toEqual(["start:Bearer tokA", "stop", "start:Bearer tokB", "stop"]);
    expect(liveClient.start).toHaveBeenCalledTimes(2);
  });
});

describe("useLiveAppSlices — irisan, bukan loadAll", () => {
  test("sinyal notifications → loadNotifications 1× (digabung 600 ms), loadAll 0×, gudang tidak dimuat", async () => {
    const actions = buatAksi();
    await mount(<Harness token="tokA" user={GUDANG} actions={actions} setMovements={jest.fn()} setTasks={jest.fn()} />);
    await kirim(sinyal(["notifications"]));
    await kirim(sinyal(["notifications"]));
    await maju(600);
    expect(actions.loadNotifications).toHaveBeenCalledTimes(1);
    expect(actions.loadAll).not.toHaveBeenCalled();
    expect(panggilanGet()).toEqual([]);
  });

  test("sinyal wms dengan izin wms.view → hanya tugas & mutasi gudang dimuat ulang", async () => {
    const actions = buatAksi();
    const setMovements = jest.fn();
    const setTasks = jest.fn();
    await mount(<Harness token="tokA" user={GUDANG} actions={actions} setMovements={setMovements} setTasks={setTasks} />);
    await kirim(sinyal(["wms", "inventory", "sales-orders"]));
    await maju(600);
    expect(panggilanGet().sort()).toEqual(["/api/inventory/movements", "/api/wms/tasks"]);
    expect(setTasks).toHaveBeenCalledWith([{ id: "t1" }]);
    expect(setMovements).toHaveBeenCalledWith([{ id: "m1" }]);
    expect(actions.loadAll).not.toHaveBeenCalled();
    expect(actions.loadNotifications).not.toHaveBeenCalled();
  });

  test("sinyal wms tanpa izin wms.view → tidak memanggil /wms/tasks", async () => {
    const actions = buatAksi();
    const setTasks = jest.fn();
    await mount(<Harness token="tokA" user={SALES} actions={actions} setMovements={jest.fn()} setTasks={setTasks} />);
    await kirim(sinyal(["wms"]));
    await kirim(sinyal(["inventory"]));
    await maju(600);
    expect(panggilanGet()).not.toContain("/api/wms/tasks");
    expect(panggilanGet()).toEqual([]);
    expect(setTasks).not.toHaveBeenCalled();
    expect(actions.loadAll).not.toHaveBeenCalled();
  });

  test("tanpa token: sinyal tidak memuat apa pun", async () => {
    const actions = buatAksi();
    await mount(<Harness token="" user={GUDANG} actions={actions} setMovements={jest.fn()} setTasks={jest.fn()} />);
    await kirim(sinyal(["notifications", "wms"]));
    await maju(600);
    expect(actions.loadNotifications).not.toHaveBeenCalled();
    expect(panggilanGet()).toEqual([]);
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

describe("Lonceng HP & penanda Langsung", () => {
  const Ikon = () => null;
  const shell = (onPoll) => (
    <MobileShell user={{ id: "u1", name: "Gita Gudang", role: "warehouse" }} tabs={[{ id: "home", label: "Beranda", icon: Ikon, render: () => null }]}
      onPollNotifications={onPoll} />
  );

  test("irama: 300000 saat live, 60000 selain itu", () => {
    expect(notifPollInterval("live")).toBe(300000);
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
