// G3-B — kotak pindai bersama: ketik manual, pembaca sinar, kamera (tanpa pembaca bawaan = pustaka lokal), dan antrean HP.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import KotakPindai from "../KotakPindai";
import { bukaKamera } from "../kamera";
import usePindai from "../usePindai";
import KartuRoll from "../KartuRoll";
import { pending, removePending } from "../../../../utils/offlineQueue";
import http from "axios";
import axios from "../../../../services/apiClient";

const mockKirim = jest.fn();   // antrean HP mengirim lewat axios langsung
const asli = http.defaults.adapter;
jest.mock("../../../../services/apiClient", () => ({ __esModule: true, API: "/api", setLocationScope: () => {},
  default: { get: jest.fn(() => Promise.resolve({ data: {} })), post: jest.fn(), defaults: { headers: { common: {} } } } }));
jest.mock("../tanda", () => ({ tandaPindai: jest.fn() }));
const mockBaca = jest.fn();
jest.mock("@zxing/browser", () => ({ BrowserMultiFormatReader: class { decodeFromStream(...a) { return mockBaca(...a); } } }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let host; let root;
const pasang = async (el) => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(el); }); };
beforeEach(() => { localStorage.clear(); mockKirim.mockReset(); http.defaults.adapter = (c) => mockKirim(c).then((data) => ({ data, status: 200, statusText: "OK", headers: {}, config: c })); mockBaca.mockReset(); localStorage.setItem("kn_user", JSON.stringify({ id: "u1" })); });
afterAll(() => { http.defaults.adapter = asli; });
afterEach(async () => { await act(async () => { root?.unmount(); }); root = null; document.body.innerHTML = ""; delete navigator.mediaDevices; });
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const ketik = (el, v) => act(async () => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, v); el.dispatchEvent(new Event("input", { bubbles: true })); });
const tekan = (kunci, el = document.body) => act(async () => { [...kunci, "Enter"].forEach((key) => el.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }))); });

test("ketik manual lalu Enter = satu kode, isiannya kosong lagi", async () => {
  const onKode = jest.fn(); await pasang(<KotakPindai onKode={onKode} testId="k" />);
  await ketik(q("k-isian"), "  RL-0001 ");
  await act(async () => { q("k").querySelector("form").dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); });
  expect(onKode.mock.calls).toEqual([["RL-0001"]]); expect(q("k-isian").value).toBe("");
});

test("pembaca sinar terbaca walau kotaknya tidak dipilih; pop-up dan isian lain tidak diganggu", async () => {
  const bawah = jest.fn(); const atas = jest.fn();
  await pasang(<><KotakPindai onKode={bawah} testId="a" /><KotakPindai onKode={atas} testId="b" /><input data-testid="lain" /></>);
  await tekan("RL-0002");
  expect(atas.mock.calls).toEqual([["RL-0002"]]); expect(bawah).not.toHaveBeenCalled();   // satu pindai = satu penerima
  await tekan("RL-0003", q("lain")); expect(atas).toHaveBeenCalledTimes(1);
  const jendela = document.createElement("div"); jendela.setAttribute("aria-modal", "true"); document.body.appendChild(jendela);
  await tekan("RL-0004"); expect(atas).toHaveBeenCalledTimes(1);
});

test("pembaca sinar yang tersendat: kodenya tetap utuh, dan yang terbaca sebagian diberi tahu, bukan hilang diam-diam", async () => {
  const onKode = jest.fn(); await pasang(<KotakPindai onKode={onKode} hasil={{ jenis: "cocok", teks: "RL-1 cocok" }} testId="k" />);
  let jam = 1000;
  const sinar = (kunci, jeda = {}) => act(async () => { [...kunci, "Enter"].forEach((key, i) => {
    const e = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }); jam += jeda[i] || 5; Object.defineProperty(e, "timeStamp", { value: jam }); document.body.dispatchEvent(e); }); });
  await sinar("RL-32205", { 4: 400 }); expect(onKode.mock.calls).toEqual([["RL-32205"]]);   // HP sibuk 0,4 detik di tengah kode
  await sinar("05", { 0: 5000 }); expect(onKode).toHaveBeenCalledTimes(1); expect(q("k-galat").textContent).toContain("Pindai sekali lagi");
  await sinar("RL-32206", { 0: 5000 }); expect(onKode).toHaveBeenCalledTimes(2); expect(q("k-galat")).toBeNull(); expect(q("k-hasil").textContent).toContain("RL-1 cocok");
});

test("tanpa pembaca bawaan (iPhone): kamera memakai pustaka di HP, dan kameranya dilepas saat ditutup", async () => {
  const stop = jest.fn(); const henti = jest.fn();
  navigator.mediaDevices = { getUserMedia: jest.fn(async () => ({ getTracks: () => [{ stop }] })) };
  mockBaca.mockImplementation(async (_s, _v, cb) => { cb({ getText: () => "RL-0005" }); return { stop: henti }; });
  expect(window.BarcodeDetector).toBeUndefined();
  const kode = jest.fn(); const tutup = await bukaKamera(document.createElement("video"), kode);
  expect(kode).toHaveBeenCalledWith("RL-0005");
  expect(navigator.mediaDevices.getUserMedia.mock.calls[0][0].video.facingMode).toEqual({ ideal: "environment" });
  tutup(); expect(stop).toHaveBeenCalled(); expect(henti).toHaveBeenCalled();
});

test("label yang sama terus di depan kamera hanya dihitung sekali", async () => {
  let baca; navigator.mediaDevices = { getUserMedia: async () => ({ getTracks: () => [] }) };
  mockBaca.mockImplementation(async (_s, _v, cb) => { baca = cb; return { stop() {} }; });
  const onKode = jest.fn(); await pasang(<KotakPindai onKode={onKode} terus testId="k" />);
  await act(async () => { q("k-kamera").click(); }); await act(async () => { await new Promise((r) => setTimeout(r, 20)); });
  await act(async () => { baca({ getText: () => "RL-6" }); baca({ getText: () => "RL-6" }); baca({ getText: () => "RL-7" }); });
  expect(onKode.mock.calls).toEqual([["RL-6"], ["RL-7"]]);
});

test("kamera ditolak: kalimat yang menyebut jalan keluarnya", async () => {
  navigator.mediaDevices = { getUserMedia: async () => { throw new Error("NotAllowedError"); } };
  await pasang(<KotakPindai onKode={() => {}} testId="k" />);
  await act(async () => { q("k-kamera").click(); }); await act(async () => {});
  expect(q("k-galat").textContent).toContain("ketik nomornya"); expect(q("k-video")).toBeNull();
});

function Uji({ simpan }) {
  const p = usePindai({ kirim: (kode) => ({ url: "/api/outbound/tasks/t1/scan-pick", params: { roll_id: kode }, label: `Ambil ${kode}` }),
    cocokAntre: (it) => it.params?.roll_id, berhasil: (d, kode) => ({ teks: `${kode} diambil` }) });
  simpan.current = p; return <p data-testid="hasil">{p.hasil?.jenis}:{p.hasil?.teks}</p>;
}
test("tanpa sinyal: pindaian tersimpan sekali di antrean; dipindai lagi = sudah dipindai, bukan dua kiriman", async () => {
  mockKirim.mockImplementation((c) => Promise.reject(Object.assign(new Error("putus"), { code: "ERR_NETWORK", config: c }))); const p = { current: null }; await pasang(<Uji simpan={p} />);
  await act(async () => { await p.current.terima("RL-8"); });
  expect(q("hasil").textContent).toBe("antre:RL-8 tersimpan di HP"); expect(pending().map((x) => x.params.roll_id)).toEqual(["RL-8"]);
  expect(p.current.belumTerkirim("rl-8")).toBe(true);
  await act(async () => { await p.current.terima("rl-8"); });
  expect(q("hasil").textContent).toBe("ganda:rl-8 sudah dipindai"); expect(pending()).toHaveLength(1); expect(mockKirim).toHaveBeenCalledTimes(1);
});

test("begitu antrean terkirim, kalimat tersimpan di HP hilang; yang masih menunggu tetap ditandai", async () => {
  mockKirim.mockImplementation((c) => Promise.reject(Object.assign(new Error("putus"), { code: "ERR_NETWORK", config: c }))); const p = { current: null }; await pasang(<Uji simpan={p} />);
  await act(async () => { await p.current.terima("RL-8"); await p.current.terima("RL-9"); }); expect(q("hasil").textContent).toBe("antre:RL-9 tersimpan di HP");
  const [a, b] = pending(); await act(async () => { removePending(a.key); }); expect(q("hasil").textContent).toBe("antre:RL-9 tersimpan di HP");
  await act(async () => { removePending(b.key); }); expect(q("hasil").textContent).toBe(":"); expect(p.current.belumTerkirim("RL-9")).toBe(false);
});

test("dua pindai beruntun dikerjakan berurutan, tidak ada yang hilang", async () => {
  const urut = []; mockKirim.mockImplementation(async (c) => { urut.push(c.params.roll_id); return {}; });
  const p = { current: null }; await pasang(<Uji simpan={p} />);
  await act(async () => { await Promise.all([p.current.terima("A-1"), p.current.terima("A-2"), p.current.terima("A-3")]); });
  expect(urut).toEqual(["A-1", "A-2", "A-3"]);
});

test("kartu roll: pekerjaan yang menunggu jadi tombol besar; yang tidak boleh tampil dengan sebabnya", async () => {
  const pilih = jest.fn();
  await pasang(<KartuRoll onTindakan={pilih} kartu={{ product_name: "Katun", gudang: "Woven", rak: "A-01", tagged: true, roll: { id: "r1", roll_no: "RL-9", status: "reserved", length_remaining: 40, unit: "yard" },
    tindakan: [{ key: "ambil", label: "Ambil untuk pesanan", boleh: true, ref: { id: "t1", nama: "SO-1" } }, { key: "rak", label: "Pindah rak", boleh: true }, { key: "transfer", label: "Kirim ke gudang lain", boleh: false, alasan: "Dipesan SO-1" }] }} />);
  expect(q("kartu-roll-ambil").className).toContain("primary-button"); expect(q("kartu-roll-rak").className).not.toContain("primary-button");
  expect(q("kartu-roll-transfer").disabled).toBe(true); expect(q("kartu-roll-transfer").textContent).toContain("Dipesan SO-1");
  await act(async () => { q("kartu-roll-ambil").click(); }); expect(pilih.mock.calls[0][0].ref.id).toBe("t1");
  expect(axios.get).not.toHaveBeenCalled();
});
