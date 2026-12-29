// G4-A putaran 3 — sopir melihat seluas PT-nya: layar hanya menawarkan tombol pada kiriman yang boleh ia urus.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import DeliveryDetailModal from "../DeliveryDetailModal";
import HistoryPanel from "../HistoryPanel";
import PerjalananRinci from "../rencana/PerjalananRinci";

jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: jest.fn(), post: jest.fn(), put: jest.fn() }, rememberDocEntities: () => {}, docEntityOf: () => "" }));
jest.mock("../DeliveryPhoto", () => () => null);
jest.mock("../PositionMap", () => () => null);
jest.mock("../ManifestPanel", () => () => null);
jest.mock("../../kerja/Obrolan", () => () => null);
jest.mock("../../../components/ExportMenu", () => () => null);
const axios = require("../../../services/apiClient").default;
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
let root; let jawab;
const pasang = async (el) => {
  const host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(el); });
  await act(async () => { await new Promise((r) => setTimeout(r, 20)); });
};
beforeEach(() => {
  jawab = {};
  axios.get.mockImplementation((url) => { const k = Object.keys(jawab).find((x) => String(url).includes(x)); return Promise.resolve({ data: k ? jawab[k] : {}, headers: {} }); });
});
afterEach(() => { act(() => root?.unmount()); root = null; document.body.innerHTML = ""; });

const SOPIR = { id: "u1", permissions: { logistics: ["view", "update"] } };
const KIRIM = { id: "lg1", number: "LGS-1", order_id: "so1", order_number: "SO-1", customer_name: "Toko Maju", mode: "own_fleet", mode_label: "Armada", status: "in_transit", status_label: "Dalam perjalanan",
  shipment_nos: ["SJ-1"], positions: [], timeline: [], driver_user_id: "u9", photos: [{ id: "f1", kind: "pod", at: "2030-01-02T03:00:00+00:00", by: "Beni" }] };
const rincian = (x) => { jawab["/logistics/deliveries/lg1"] = { ...KIRIM, ...x }; return pasang(<DeliveryDetailModal id="lg1" canManage={false} canUpdate canOpenOrder={false} currentUser={SOPIR} onClose={() => {}} onChanged={() => {}} />); };
const TOMBOL = ["logistics-actions", "logistics-act-failed", "logistics-pos-submit", "logistics-upload-pod-label", "logistics-photo-del-f1"];

test("kiriman sopir lain hanya bisa dilihat, dan layarnya menyebut sebabnya", async () => {
  await rincian({ boleh_diurus: false });
  expect(q("logistics-photo-f1")).not.toBeNull();
  TOMBOL.forEach((id) => expect(q(id)).toBeNull());
  expect(q("logistics-bukan-tugas").textContent).toMatch(/bukan tugas Anda/);
});

test("kiriman yang ditugaskan kepadanya tetap bisa diurus", async () => {
  await rincian({ boleh_diurus: true });
  TOMBOL.forEach((id) => expect(q(id)).not.toBeNull());
  expect(q("logistics-bukan-tugas")).toBeNull();
});

test("rincian ekspedisi: biaya yang tidak dikirim server tidak ditulis seolah nol", async () => {
  await rincian({ mode: "expedition", boleh_diurus: false });
  expect(q("logistics-val-courier_name")).not.toBeNull(); expect(q("logistics-info").textContent).not.toMatch(/Biaya kirim/);
  act(() => root.unmount()); document.body.innerHTML = "";
  await rincian({ mode: "expedition", boleh_diurus: false, shipping_cost: 90000 });
  expect(q("logistics-val-shipping_cost").textContent).toMatch(/90\.000/);
});

test("pengirimannya sendiri: sopir melihat isinya, tetapi tidak menekan Berangkat atau menyerahkan dengan kode", async () => {
  const p = { id: "p1", number: "JLN-1", status: "disusun", mode: "own_fleet", tanggal: "2030-01-02", photos: [{ id: "f1" }], pengiriman: [], jemput: [], tombol: { aksi: "berangkat", label: "Berangkat", boleh: true, sebab: "" },
    muatan: [{ id: "m1", urut: 1, order_number: "SO-1", customer_name: "Toko Maju", barang: [], surat_jalan: [], rolls: [], surat: { nomor: "SJ-1", berlaku: false, roll: 2, jumlah: [] } }] };
  for (const [role, ada] of [["driver", false], ["warehouse", true]]) {
    jawab["/logistics/perjalanan/p1"] = p;
    await pasang(<PerjalananRinci id="p1" currentUser={{ ...SOPIR, role }} canUpdate onClose={() => {}} />);
    expect(q("rinci-surat-1").textContent).toContain("SJ-1"); expect(Boolean(q("perjalanan-berangkat"))).toBe(ada);
    act(() => root.unmount()); document.body.innerHTML = "";
  }
});

test("riwayat: biaya ekspedisi tidak tampil bagi yang tidak berhak melihatnya", async () => {
  jawab["/logistics/history"] = { rows: [], total: 0, stats: { total: 3, delivered: 2, failed: 1, avg_lead_days: 1 } };
  await pasang(<HistoryPanel params={{}} onOpen={() => {}} />);
  expect(q("history-stats").textContent).toMatch(/Terkirim atau selesai/); expect(q("history-stats").textContent).not.toMatch(/Biaya/);
  act(() => root.unmount()); document.body.innerHTML = "";
  jawab["/logistics/history"].stats.shipping_cost_total = 90000;
  await pasang(<HistoryPanel params={{}} onOpen={() => {}} />);
  expect(q("history-stats").textContent).toMatch(/Biaya ekspedisi/);
});
