// P1-B — rincian pengiriman: sopir berakun dan kendaraan bisa diganti (G-5), dan simpanannya hanya isian yang berubah (D4).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import DeliveryDetailModal from "../DeliveryDetailModal";
import PerjalananForm from "../rencana/PerjalananForm";
import { bentrokJalan, pilihanKendaraan } from "../ArmadaIsian";
import { carrierText } from "../logisticsApi";

jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: jest.fn(), post: jest.fn(), patch: jest.fn() }, rememberDocEntities: () => {}, docEntityOf: () => "" }));
jest.mock("../../../components/KNSelect", () => (props) => (
  <select data-testid={props["data-testid"]} value={props.value} disabled={props.disabled} onChange={(e) => props.onValueChange(e.target.value)}>
    {(props.options || []).map((o) => <option key={o.value} value={o.value} disabled={o.disabled}>{o.label}</option>)}
  </select>));
jest.mock("../../../components/KNDatePicker", () => ({ __esModule: true, formatDateId: (x) => x,
  default: (props) => <input data-testid={props["data-testid"]} value={props.value || ""} onChange={(e) => props.onChange(e.target.value)} /> }));
jest.mock("../PositionMap", () => () => null);
jest.mock("../ManifestPanel", () => () => null);
jest.mock("../../kerja/Obrolan", () => () => null);
const axios = require("../../../services/apiClient").default;
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const tunggu = () => act(async () => { await new Promise((r) => setTimeout(r, 15)); });
const klik = async (id) => { await act(async () => { q(id).click(); }); await tunggu(); };
const ubah = (id, v) => act(async () => {
  const el = q(id);
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set.call(el, v);
  el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
});
const KIRIM = { id: "lg1", number: "LG-12", mode: "own_fleet", mode_label: "Armada sendiri", status: "prepared", status_label: "Disiapkan", customer_name: "Toko Maju", shipment_nos: ["SJ-1"], order_number: "SO-1", photos: [], positions: [],
  timeline: [], vehicle_id: "", vehicle_plate: "", driver_user_id: "", driver_name: "", eta: "2030-01-02", destination: "Jl. Braga 1", receiver_phone: "0812" };
const ARMADA = { vehicles: [{ id: "v1", plate: "D 1 AB", type_label: "Pick-up", status: "available" }, { id: "v2", plate: "D 2 AB", status: "on_trip", jalan_sampai: "2030-01-02" }, { id: "v3", plate: "D 3 AB", status: "maintenance", status_label: "Perawatan" }],
  drivers: [{ id: "u1", name: "Pak Asep", status: "available" }, { id: "u2", name: "Pak Ujang", status: "on_trip", jalan_sampai: "2030-01-02" }] };
let root; let doc;
const pasang = async (el) => {
  const host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(el); }); await tunggu();
};
beforeEach(() => {
  jest.clearAllMocks(); doc = { ...KIRIM };
  axios.get.mockImplementation((url) => Promise.resolve({ data: url.includes("availability") ? ARMADA : url.includes("/deliveries/") ? { ...doc } : url.includes("/kendaraan") ? ARMADA.vehicles : url.includes("/drivers") ? ARMADA.drivers : [], headers: {} }));
  axios.patch.mockImplementation((url, isi) => { doc = { ...doc, ...isi }; return Promise.resolve({ data: doc }); });
});
afterEach(() => { act(() => root?.unmount()); root = null; document.body.innerHTML = ""; });
const rinci = () => pasang(<DeliveryDetailModal id="lg1" canManage canUpdate onClose={() => {}} onChanged={() => {}} />);

test("sopir berakun dan kendaraan dipilih di rincian; yang terkirim hanya yang diubah beserta nilai yang dilihat", async () => {
  await rinci();
  await klik("logistics-save-info");
  expect(axios.patch).not.toHaveBeenCalled(); expect(q("logistics-detail-error").textContent).toContain("Belum ada isian yang diubah");
  await ubah("logistics-edit-vehicle_id", "v1"); await ubah("logistics-edit-driver_user_id", "u1");
  expect(q("logistics-edit-driver_name")).toBeNull();
  await klik("logistics-save-info");
  expect(axios.patch).toHaveBeenCalledWith("/api/logistics/deliveries/lg1", { vehicle_id: "v1", vehicle_plate: "D 1 AB", driver_user_id: "u1", driver_name: "Pak Asep",
    dilihat: { vehicle_id: "", vehicle_plate: "", driver_user_id: "", driver_name: "" } });
  await ubah("logistics-edit-eta", "2030-01-05"); await klik("logistics-save-info");     // sopir dan platnya tidak ikut dikirim lagi
  expect(axios.patch.mock.calls[1][1]).toEqual({ eta: "2030-01-05", dilihat: { eta: "2030-01-02" } });
});

test("isian yang baru diubah orang lain memakai nilai terbarunya, ketikan lain tetap ada", async () => {
  await rinci();
  await ubah("logistics-edit-destination", "Jl. Asia 9"); await ubah("logistics-edit-receiver_phone", "0899");
  axios.patch.mockImplementationOnce(() => { doc = { ...doc, destination: "Jl. Riau 3" };
    return Promise.reject({ response: { status: 409, data: { detail: { code: "ISIAN_USANG", message: "Alamat tujuan sudah diubah Budi (10.15).", isian: [{ field: "destination" }], terkini: { destination: "Jl. Riau 3" } } } } }); });
  await klik("logistics-save-info");
  expect(q("logistics-detail-error").textContent).toContain("sudah diubah Budi");
  expect(q("logistics-edit-destination").value).toBe("Jl. Riau 3"); expect(q("logistics-edit-receiver_phone").value).toBe("0899");
  await klik("logistics-save-info");
  expect(axios.patch.mock.calls[1][1]).toEqual({ receiver_phone: "0899", dilihat: { receiver_phone: "0812" } });
});

test("yang sedang di jalan bisa dipilih dan bentroknya disebut; yang dirawat tidak bisa", async () => {
  await rinci();
  await ubah("logistics-edit-driver_user_id", "u2");
  expect(q("logistics-edit-driver_user_id-bentrok").textContent).toContain("Pak Ujang sedang di jalan sampai 2030-01-02");
  await ubah("logistics-edit-eta", "2030-01-03");
  expect(q("logistics-edit-driver_user_id-bentrok")).toBeNull();
  expect(pilihanKendaraan(ARMADA.vehicles).map((x) => [x.label, x.disabled])).toEqual([["D 1 AB, Pick-up", false], ["D 2 AB (di jalan sampai 2030-01-02)", false], ["D 3 AB (Perawatan)", true]]);
  expect(bentrokJalan(ARMADA.vehicles[1], "")).toContain("D 2 AB sedang di jalan"); expect(bentrokJalan(ARMADA.vehicles[1], "2030-01-03")).toBe("");
});

test("perjalanan memakai pilihan dan peringatan yang sama untuk kendaraan dan sopir", async () => {
  await pasang(<PerjalananForm kiriman={[{ order_id: "so1", rencana_id: "rk1", customer_name: "Toko", versi: 1, tanggal: "2030-01-02", keadaan: "gagal", baris: [] }]} onClose={() => {}} />);
  await ubah("perjalanan-kendaraan", "v2"); expect(q("perjalanan-kendaraan-bentrok").textContent).toContain("D 2 AB");
  await ubah("perjalanan-kendaraan", "v1"); await ubah("perjalanan-sopir", "u2"); expect(q("perjalanan-kendaraan-bentrok")).toBeNull(); expect(q("perjalanan-sopir-bentrok").textContent).toContain("Pak Ujang");
  await ubah("perjalanan-tanggal", "2030-01-03"); expect(q("perjalanan-sopir-bentrok")).toBeNull();
});

test("kiriman yang ikut perjalanan: armadanya hanya dibaca; yang belum bersopir ditulis apa adanya", async () => {
  doc = { ...KIRIM, perjalanan_id: "pjl1", vehicle_plate: "D 1 AB", driver_name: "Pak Asep" };
  await rinci();
  expect(q("logistics-edit-vehicle_id")).toBeNull(); expect(q("logistics-val-driver_name").textContent).toBe("Pak Asep"); expect(q("logistics-ikut-perjalanan")).not.toBeNull();
  expect(carrierText(KIRIM)).toBe("Kendaraan dan sopir belum dipilih"); expect(carrierText({ ...KIRIM, vehicle_plate: "D 1 AB" })).toBe("D 1 AB · sopir belum dipilih");
});
