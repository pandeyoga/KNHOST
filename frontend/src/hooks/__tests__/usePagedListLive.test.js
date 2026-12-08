// DS-T7 — `usePagedList({live})`: muat ulang DIAM saat sinyal cocok (tanpa spinner; halaman, pencarian, saringan tetap;
// respons basi diabaikan), sorot baris baru lewat `freshIds` selama 3 dtk, dan gagal diam tidak mengosongkan daftar
// (spec §5.6-3, anti-tujuan §2). `liveClient` diganti pemancar uji.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { usePagedList } from "../usePagedList";
import { liveClient } from "../../services/live/liveClient";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), defaults: { headers: { common: { "X-Entity-Id": "ent_ksc" } } } },
  API: "/api",
}));
jest.mock("../../services/live/liveClient", () => {
  const pelanggan = new Set();
  const liveClient = {
    status: "off",
    subscribe: (fn) => { pelanggan.add(fn); return () => { pelanggan.delete(fn); }; },
    onStatus: () => () => {},
    emit: (pesan) => { [...pelanggan].forEach((fn) => fn(pesan)); },
    get jumlahPelanggan() { return pelanggan.size; },
  };
  return { __esModule: true, liveClient };
});
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const sinyal = () => ({
  type: "change",
  signal: { seq: 7, topics: ["sales-orders"], entity_ids: ["ent_ksc"], exact: true, ids: ["so_x"],
    actor: { id: "usr_1", name: "Hendra" }, origin: "tab_lain", kind: "", at: "2026-12-08T10:00:00+07:00" },
});
const jawab = (ids, total = ids.length, extra = {}) => ({
  data: { items: ids.map((id) => ({ id, no: id.toUpperCase() })), total, page: 1, page_size: 20,
    has_more: total > ids.length, ...extra },
});
const ditunda = () => {
  let lepas;
  let tolak;
  const janji = new Promise((r, j) => { lepas = r; tolak = j; });
  return { janji, lepas, tolak };
};

let terakhir = null;
let riwayat = [];
function Daftar({ search = "", live, params, liveAnyEntity }) {
  const st = usePagedList("/sales-orders", { search, live, params, liveAnyEntity });
  terakhir = st;
  riwayat.push({ loading: st.loading, page: st.page, n: st.items.length, error: st.error });
  return null;
}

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
  await maju(400); // jeda pencarian bawaan 350 ms
  const m = { host, root };
  mounted.push(m);
  return m;
}
const idDaftar = () => terakhir.items.map((x) => x.id);

beforeEach(() => {
  jest.useFakeTimers();
  terakhir = null;
  riwayat = [];
});
afterEach(async () => {
  for (const m of mounted) { await act(async () => { m.root.unmount(); }); m.host.remove(); }
  mounted = [];
  jest.useRealTimers();
});

test("usePagedList live: halaman 3 + q 'kain' tetap; loading tidak pernah true selama muat ulang diam", async () => {
  mockGet.mockImplementation((url, cfg) => Promise.resolve(
    jawab([`so_p${cfg.params.page}_1`, `so_p${cfg.params.page}_2`], 100)));
  const m = await mount(<Daftar live={["sales-orders"]} params={{ status: "open" }} />);
  await act(async () => { m.root.render(<Daftar live={["sales-orders"]} params={{ status: "open" }} search="kain" />); });
  await maju(400);
  await act(async () => { terakhir.setPage(3); });
  await flush();
  expect(terakhir.page).toBe(3);
  expect(idDaftar()).toEqual(["so_p3_1", "so_p3_2"]);

  const sebelum = mockGet.mock.calls.length;
  const t = ditunda();
  mockGet.mockImplementation(() => t.janji);
  riwayat = [];
  await kirim(sinyal());
  await maju(600);
  expect(mockGet.mock.calls.length).toBe(sebelum + 1);
  const [url, cfg] = mockGet.mock.calls[mockGet.mock.calls.length - 1];
  expect(url).toBe("/api/sales-orders");
  expect(cfg.params).toEqual({ status: "open", page: 3, page_size: 20, q: "kain" });
  expect(terakhir.loading).toBe(false);
  expect(idDaftar()).toEqual(["so_p3_1", "so_p3_2"]); // daftar lama tetap tampil selama memuat

  await act(async () => { t.lepas(jawab(["so_baru", "so_p3_1", "so_p3_2"], 101)); });
  await flush();
  expect(idDaftar()).toEqual(["so_baru", "so_p3_1", "so_p3_2"]);
  expect(terakhir.total).toBe(101);
  expect(terakhir.page).toBe(3);
  expect(riwayat.length).toBeGreaterThan(0);
  expect(riwayat.every((r) => r.loading === false && r.page === 3 && r.n > 0)).toBe(true);
});

test("usePagedList live: id baru masuk freshIds lalu hilang setelah 3000 ms", async () => {
  mockGet.mockImplementation(() => Promise.resolve(jawab(["so_a", "so_b"])));
  await mount(<Daftar live={["sales-orders"]} />);
  expect(terakhir.freshIds).toBeInstanceOf(Set);
  expect(terakhir.freshIds.size).toBe(0); // muat biasa tidak menyorot

  mockGet.mockImplementation(() => Promise.resolve(jawab(["so_c", "so_a", "so_b"])));
  await kirim(sinyal());
  await maju(600);
  expect([...terakhir.freshIds]).toEqual(["so_c"]);
  await maju(2000);
  expect(terakhir.freshIds.has("so_c")).toBe(true);

  // muat ulang diam berikutnya membawa id baru lain → digabung, jam 3 dtk diulang
  mockGet.mockImplementation(() => Promise.resolve(jawab(["so_d", "so_c", "so_a", "so_b"])));
  await kirim(sinyal());
  await maju(600);
  expect([...terakhir.freshIds].sort()).toEqual(["so_c", "so_d"]);
  await maju(2999);
  expect(terakhir.freshIds.size).toBe(2);
  await maju(1);
  expect(terakhir.freshIds.size).toBe(0);
});

test("usePagedList live: muat ulang diam gagal → items lama tetap, error tidak dikosongkan ke daftar kosong", async () => {
  mockGet.mockImplementation(() => Promise.resolve(jawab(["so_a", "so_b"], 2, { totals: { amount: 5 } })));
  await mount(<Daftar live={["sales-orders"]} />);
  const rawLama = terakhir.raw;
  const panggil = mockGet.mock.calls.length;
  riwayat = [];
  mockGet.mockImplementation(() => Promise.reject({ response: { data: { detail: "Server sibuk" } } }));
  await kirim(sinyal());
  await maju(600);
  expect(mockGet.mock.calls.length).toBe(panggil + 1);
  expect(idDaftar()).toEqual(["so_a", "so_b"]);
  expect(terakhir.total).toBe(2);
  expect(terakhir.raw).toBe(rawLama);
  expect(terakhir.error).toBe("");
  expect(terakhir.loading).toBe(false);
  expect(terakhir.isEmpty).toBe(false);
  expect(riwayat.every((r) => r.n === 2 && r.loading === false)).toBe(true);
});

test("usePagedList live: respons diam basi diabaikan saat pengguna pindah halaman", async () => {
  mockGet.mockImplementation((url, cfg) => Promise.resolve(jawab([`so_p${cfg.params.page}`], 60)));
  await mount(<Daftar live={["sales-orders"]} />);
  const t = ditunda();
  mockGet.mockImplementationOnce(() => t.janji);
  await kirim(sinyal());
  await maju(600);
  await act(async () => { terakhir.setPage(2); });
  await flush();
  expect(idDaftar()).toEqual(["so_p2"]);
  await act(async () => { t.lepas(jawab(["so_lama"], 60)); });
  await flush();
  expect(terakhir.page).toBe(2);
  expect(idDaftar()).toEqual(["so_p2"]);
  expect(terakhir.freshIds.size).toBe(0);
});

test("tinjauan: muat diam gagal sesudah menggantikan muat halaman lain → galat tampil, bukan baris halaman lama", async () => {
  mockGet.mockImplementation((url, cfg) => Promise.resolve(jawab([`p${cfg.params.page}_a`, `p${cfg.params.page}_b`], 60)));
  await mount(<Daftar live={["sales-orders"]} />);
  expect(idDaftar()).toEqual(["p1_a", "p1_b"]);
  await kirim(sinyal());
  await maju(300); // jendela gabung masih berjalan
  const t2 = ditunda();
  mockGet
    .mockImplementationOnce(() => t2.janji) // muat biasa halaman 2 (tergantikan)
    .mockImplementationOnce(() => Promise.reject({ response: { data: { detail: "Server sibuk" } } })); // muat diam
  await act(async () => { terakhir.setPage(2); });
  await flush();
  expect(terakhir.loading).toBe(true);
  await maju(300); // jendela gabung berakhir → muat diam untuk halaman 2 → gagal
  const [, cfg] = mockGet.mock.calls[mockGet.mock.calls.length - 1];
  expect(cfg.params.page).toBe(2);
  await act(async () => { t2.lepas(jawab(["p2_a", "p2_b"], 60)); }); // basi → diabaikan
  await flush();
  expect(terakhir.page).toBe(2);
  expect(idDaftar()).not.toEqual(["p1_a", "p1_b"]);
  expect(terakhir.error).toBe("Server sibuk");
  expect(terakhir.loading).toBe(false);
});

test("tinjauan: muat diam untuk halaman lain berhasil → sorot halaman lama dibuang", async () => {
  mockGet.mockImplementation(() => Promise.resolve(jawab(["so_a", "so_b"], 60)));
  await mount(<Daftar live={["sales-orders"]} />);
  mockGet.mockImplementation(() => Promise.resolve(jawab(["so_c", "so_a", "so_b"], 60)));
  await kirim(sinyal());
  await maju(600);
  expect([...terakhir.freshIds]).toEqual(["so_c"]);
  await kirim(sinyal());
  await maju(300);
  const t2 = ditunda();
  mockGet
    .mockImplementationOnce(() => t2.janji) // muat biasa halaman 2 (tergantikan)
    .mockImplementationOnce(() => Promise.resolve(jawab(["p2_x"], 60))); // muat diam halaman 2
  await act(async () => { terakhir.setPage(2); });
  await flush();
  await maju(300);
  expect(terakhir.page).toBe(2);
  expect(idDaftar()).toEqual(["p2_x"]);
  expect(terakhir.freshIds.size).toBe(0);
  expect(terakhir.loading).toBe(false);
  await act(async () => { t2.lepas(jawab(["p2_basi"], 60)); });
  await flush();
  expect(idDaftar()).toEqual(["p2_x"]);
});

test("usePagedList live: data sama → identitas items tetap (tanpa render ulang daftar)", async () => {
  mockGet.mockImplementation(() => Promise.resolve(jawab(["so_a", "so_b"])));
  await mount(<Daftar live={["sales-orders"]} />);
  const itemsLama = terakhir.items;
  const panggil = mockGet.mock.calls.length;
  await kirim(sinyal());
  await maju(600);
  expect(mockGet.mock.calls.length).toBe(panggil + 1);
  expect(terakhir.items).toBe(itemsLama);
});

test("tanpa opsi live → tidak berlangganan; refresh() tanpa argumen tetap memuat biasa", async () => {
  mockGet.mockImplementation(() => Promise.resolve(jawab(["so_a"])));
  await mount(<Daftar />);
  expect(liveClient.jumlahPelanggan).toBe(0);
  const t = ditunda();
  mockGet.mockImplementation(() => t.janji);
  await act(async () => { terakhir.refresh(); });
  expect(terakhir.loading).toBe(true);
  await act(async () => { t.lepas(jawab(["so_b", "so_a"])); });
  await flush();
  expect(terakhir.loading).toBe(false);
  expect(idDaftar()).toEqual(["so_b", "so_a"]);
  expect(terakhir.freshIds.size).toBe(0);
});

test("refresh({quiet: true}) memuat ulang diam tanpa spinner", async () => {
  mockGet.mockImplementation(() => Promise.resolve(jawab(["so_a"])));
  await mount(<Daftar live={["sales-orders"]} />);
  expect(liveClient.jumlahPelanggan).toBe(1);
  const t = ditunda();
  mockGet.mockImplementation(() => t.janji);
  riwayat = [];
  await act(async () => { terakhir.refresh({ quiet: true }); });
  expect(terakhir.loading).toBe(false);
  await act(async () => { t.lepas(jawab(["so_b", "so_a"])); });
  await flush();
  expect(idDaftar()).toEqual(["so_b", "so_a"]);
  expect([...terakhir.freshIds]).toEqual(["so_b"]);
  expect(riwayat.every((r) => r.loading === false)).toBe(true);
});

test("ulasan akhir B2: liveAnyEntity → sinyal exact PT lain (tab di ent_ksc) memuat ulang diam; tanpa opsi dibuang", async () => {
  mockGet.mockImplementation(() => Promise.resolve(jawab(["so_a"])));
  const m = await mount(<Daftar live={["sales-orders"]} />);
  const ptLain = { type: "change", signal: { ...sinyal().signal, entity_ids: ["ent_kanda"] } };
  const n0 = mockGet.mock.calls.length;
  await kirim(ptLain);
  await maju(600);
  expect(mockGet.mock.calls.length).toBe(n0);   // bawaan: sinyal exact PT lain dibuang
  await act(async () => { m.root.render(<Daftar live={["sales-orders"]} liveAnyEntity />); });
  await flush();
  riwayat = [];
  await kirim(ptLain);
  await maju(600);
  expect(mockGet.mock.calls.length).toBe(n0 + 1);
  expect(riwayat.every((r) => r.loading === false)).toBe(true);
});
