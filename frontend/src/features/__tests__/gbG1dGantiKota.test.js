// G1-D (tinjauan 3) — Ubah Pesanan jadi ambil sendiri: roll kota lain yang akan dilepas disebut SEBELUM disimpan, dan
// hasilnya disebut lagi sesudahnya. Kalimatnya dari server.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import SalesOrderOverrideDialog from "../orders/SalesOrderOverrideDialog";

jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: jest.fn(), post: jest.fn() } }));
jest.mock("../../components/KNSelect", () => (props) => (
  <select data-testid={props["data-testid"]} value={props.value} disabled={props.disabled} onChange={(e) => props.onValueChange(e.target.value)}>
    <option value="">-</option>
    {(props.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>
));
jest.mock("../../components/KNDatePicker", () => () => null);
jest.mock("../crm/alamat/PilihAlamatKirim", () => () => null);
jest.mock("../orders/OverrideLinesEditor", () => ({ OverrideLinesEditor: ({ setLines }) => (
  <button data-testid="naikkan" onClick={() => setLines({ p1: { quantity: "100" } })} />) }));

const axios = require("../../services/apiClient").default;
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const wait = (ms) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const isi = (id, v) => act(async () => {
  const el = q(id);
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set.call(el, v);
  el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
});
const klik = (id) => act(async () => { q(id).click(); });

const SITES = [{ id: "s_rcm", name: "Rancamalang", city_key: "bandung", city_name: "Bandung" },
  { id: "s_srg", name: "Soreang", city_key: "bandung", city_name: "Bandung" }, { id: "s_jkt", name: "Cideng", city_key: "jakarta", city_name: "Jakarta" }];
const SEBELUM = "Kain A: 60 yard dari Jakarta akan dilepas, 40 tersedia di Bandung, 20 menunggu barang.";
const SESUDAH = "Kain A: 60 yard dari Jakarta dilepas, 40 diganti dari Bandung, 20 menunggu barang.";
const PESANAN = { id: "so1", number: "SO-1", customer_name: "Toko", fulfillment_method: "kirim", fulfillment_city: "bandung", items: [{ product_id: "p1", quantity: 60 }] };
let root; let selesai;
const pratinjau = () => axios.post.mock.calls.filter(([u]) => u.endsWith("/override-preview")).map(([, b]) => b);
const buka = async (order = PESANAN) => {
  const host = document.createElement("div"); document.body.appendChild(host);
  selesai = jest.fn();
  root = createRoot(host);
  await act(async () => { root.render(<SalesOrderOverrideDialog order={order} onClose={() => {}} onDone={selesai} />); });
  await wait(5);
};
beforeEach(() => {
  jest.clearAllMocks();
  axios.get.mockImplementation((u) => Promise.resolve({ data: u.endsWith("/warehouse-sites") ? { sites: SITES }
    : u.endsWith("/override-context") ? { locked_reason: "", customer: { id: "c1", addresses: [] } } : [] }));
  axios.post.mockImplementation((u) => Promise.resolve({ data: u.endsWith("/override-preview")
    ? { city_impact: [{ product_id: "p1", message: SEBELUM }] } : { changes: [{}], city_impact: [{ product_id: "p1", message: SESUDAH }] } }));
});
afterEach(() => { act(() => root?.unmount()); root = null; document.body.innerHTML = ""; });

test("dampak tampil sebelum disimpan, mengikuti jumlah yang diubah, dan disebut lagi sesudah disimpan", async () => {
  await buka();
  await isi("override-method", "ambil");
  await wait(420);
  expect(pratinjau()).toEqual([]);                       // dua tempat di Bandung: belum dipilih, belum ditanyakan
  await isi("override-pickup-site", "s_rcm");
  await wait(420);
  expect(q("override-city-impact").textContent).toBe(SEBELUM);
  await klik("naikkan");
  await wait(420);
  expect(pratinjau().map((b) => [b.header, b.lines.map((l) => l.quantity)])).toEqual([
    [{ fulfillment_method: "ambil", fulfillment_site_id: "s_rcm" }, []], [{ fulfillment_method: "ambil", fulfillment_site_id: "s_rcm" }, [100]]]);
  await isi("override-reason", "toko mau ambil sendiri");
  await klik("so-override-submit");
  expect(selesai.mock.calls[0][0]).toContain(SESUDAH);
});

test("tetap dikirim atau memang sudah ambil sendiri: tidak ada yang ditanyakan", async () => {
  await buka();
  await wait(420);
  act(() => root.unmount());
  await buka({ ...PESANAN, fulfillment_method: "ambil", fulfillment_site_id: "s_rcm" });
  await wait(420);
  expect(pratinjau()).toEqual([]);
  expect(q("override-city-impact")).toBeNull();
});

test("pemeriksaan gagal disebut, bukan disembunyikan", async () => {
  axios.post.mockImplementation(() => Promise.reject({ response: { data: { detail: "Server sedang sibuk." } } }));
  await buka();
  await isi("override-method", "ambil"); await isi("override-pickup-site", "s_rcm");
  await wait(420);
  expect(q("override-city-error").textContent).toContain("Server sedang sibuk.");
});
