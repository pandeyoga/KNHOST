// G7-T2 — hitungan opname yang lama tersimpan di HP: umurnya ikut dikirim, dan yang ditolak server digantikan pindaian baru.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import http from "axios";
import usePindai from "../usePindai";
import DaftarAntrean, { useAntrean } from "../../antrean/DaftarAntrean";
import { enqueue, pending, syncQueue } from "../../../../utils/offlineQueue";

const mockKirim = jest.fn();
const asli = http.defaults.adapter;
jest.mock("../../../../services/apiClient", () => ({ __esModule: true, API: "/api", setLocationScope: () => {},
  default: { get: jest.fn(() => Promise.resolve({ data: {} })), post: jest.fn(), defaults: { headers: { common: {} } } } }));
jest.mock("../tanda", () => ({ tandaPindai: jest.fn() }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const URL = "/api/cycle-count/sessions/s1/roll-scans";
const KALIMAT = "RL-1 diminta dihitung lagi sesudah hitungan ini dibuat, jadi hitungan ini tidak dipakai. Hitung lagi barangnya.";
let host; let root;
const pasang = async (el) => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(el); }); };
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const kepala = (i) => { const h = mockKirim.mock.calls[i][0].headers; return (n) => (typeof h.get === "function" ? h.get(n) : h[n]); };
const putus = (c) => Promise.reject(Object.assign(new Error("putus"), { code: "ERR_NETWORK", config: c }));
const tolak = (c) => Promise.reject(Object.assign(new Error("tolak"), { config: c, response: { status: 409, headers: {}, config: c, data: { detail: { code: "HITUNG_LAGI", message: KALIMAT } } } }));

beforeEach(() => {
  localStorage.clear(); localStorage.setItem("kn_user", JSON.stringify({ id: "u1" })); mockKirim.mockReset();
  http.defaults.headers.common["X-Entity-Id"] = "ent_ksc";
  http.defaults.adapter = (c) => mockKirim(c).then((data) => ({ data, status: 200, statusText: "OK", headers: {}, config: c }));
});
afterAll(() => { http.defaults.adapter = asli; delete http.defaults.headers.common["X-Entity-Id"]; });
afterEach(async () => { await act(async () => { root?.unmount(); }); root = null; document.body.innerHTML = ""; jest.restoreAllMocks(); });

function Uji({ simpan }) {
  const p = usePindai({ kirim: (kode) => ({ url: URL, data: { code: kode, bin_id: "b1", tag: "ok" }, label: `Hitung ${kode}` }),
    cocokAntre: (it) => (String(it.url).includes(URL) ? it.data?.code : ""), berhasil: (d, kode) => ({ teks: `${kode} cocok` }) });
  simpan.current = p; const daftar = useAntrean();
  return <><p data-testid="hasil">{p.hasil?.jenis}:{p.hasil?.teks}</p><DaftarAntrean q={daftar} /></>;
}

test("kiriman antrean menyebut umurnya dalam detik; kiriman langsung tidak", async () => {
  const p = { current: null }; await pasang(<Uji simpan={p} />);
  mockKirim.mockImplementationOnce(putus);
  await act(async () => { await p.current.terima("RL-1"); });
  expect(kepala(0)("X-Antre-Detik")).toBeFalsy();
  const kini = Date.now(); jest.spyOn(Date, "now").mockReturnValue(kini + 3600 * 1000);
  mockKirim.mockResolvedValue({});
  await act(async () => { await syncQueue(); });
  const umur = Number(kepala(1)("X-Antre-Detik"));
  expect(umur).toBeGreaterThanOrEqual(3599); expect(umur).toBeLessThanOrEqual(3602); expect(pending()).toHaveLength(0);
});

test("umur dihitung sejak dipindai, bukan sejak sinyal dinyatakan putus; antrean versi lama memakai saat disimpannya", async () => {
  const p = { current: null }; await pasang(<Uji simpan={p} />);
  const mulai = Date.now();
  mockKirim.mockImplementationOnce(async (c) => { await new Promise((r) => setTimeout(r, 1200)); return putus(c); });
  await act(async () => { await p.current.terima("RL-1"); });
  expect(Date.parse(pending()[0].dibuat_at)).toBeLessThan(mulai + 600);
  localStorage.setItem("kn_offline_queue", JSON.stringify([{ key: "lama", method: "post", url: URL, data: { code: "RL-2" }, entity_id: "ent_ksc", user_id: "u1",
    queued_at: new Date(Date.now() - 7200 * 1000).toISOString() }]));
  mockKirim.mockReset(); mockKirim.mockResolvedValue({});
  await act(async () => { await syncQueue(); });
  expect(Number(kepala(0)("X-Antre-Detik"))).toBeGreaterThanOrEqual(7199);
});

test("ditolak karena harus dihitung lagi: tidak menawarkan Kirim lagi, dan pindaian baru menggantikannya", async () => {
  const p = { current: null }; await pasang(<Uji simpan={p} />);
  mockKirim.mockImplementation(tolak);
  await act(async () => { enqueue({ key: "k1", method: "post", url: URL, data: { code: "RL-1" }, label: "Hitung RL-1" }); await syncQueue(); });
  expect(q("antrean-galat-k1").textContent).toBe(KALIMAT); expect(q("antrean-label-k1").textContent).toContain("Perlu dihitung lagi");
  expect(q("antrean-ulang-k1")).toBeNull(); expect(q("antrean-hapus-k1")).not.toBeNull();
  mockKirim.mockReset(); mockKirim.mockResolvedValue({});
  await act(async () => { await p.current.terima("rl-1"); });
  expect(mockKirim).toHaveBeenCalledTimes(1); expect(q("hasil").textContent).toBe("cocok:rl-1 cocok"); expect(pending()).toHaveLength(0);
});

test("pindaian baru yang juga tertahan sinyal tetap menggantikan yang ditolak", async () => {
  const p = { current: null }; await pasang(<Uji simpan={p} />);
  mockKirim.mockImplementation(tolak);
  await act(async () => { enqueue({ key: "k1", method: "post", url: URL, data: { code: "RL-1" }, label: "Hitung RL-1" }); await syncQueue(); });
  mockKirim.mockReset(); mockKirim.mockImplementation(putus);
  await act(async () => { await p.current.terima("RL-1"); });
  expect(pending()).toHaveLength(1); expect(pending()[0].galat).toBeUndefined();
});
