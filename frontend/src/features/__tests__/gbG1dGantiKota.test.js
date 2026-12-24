// G1-D (tinjauan 3) — pesanan jadi ambil sendiri: roll kota lain yang akan dilepas disebut SEBELUM disimpan, dan hasilnya
// disebut lagi sesudahnya. Kalimatnya dari server. G6-B: layarnya kini "Permintaan perubahan" (komputer dan HP), jadi uji
// ini dipindah ke sana; yang dijaga sama.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import PermintaanPerubahan from "../orders/perubahan/PermintaanPerubahan";

jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: jest.fn(), post: jest.fn() } }));
jest.mock("../../components/KNSelect", () => (props) => (
  <select data-testid={props["data-testid"]} value={props.value} disabled={props.disabled} onChange={(e) => props.onValueChange(e.target.value)}>
    <option value="">-</option>
    {(props.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>
));
jest.mock("../../components/KNDatePicker", () => () => null);
jest.mock("../../components/ProductSelect", () => () => null);
jest.mock("../crm/alamat/PilihAlamatKirim", () => () => null);

const axios = require("../../services/apiClient").default;
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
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
const SARAN = "Stok di kota lain: Jakarta 60 yard.";
const PESANAN = { id: "so1", number: "SO-1", customer_name: "Toko", status: "reserved", fulfillment_method: "kirim", fulfillment_city: "bandung",
  items: [{ product_id: "p1", product_name: "Kain A", unit: "yard", quantity: 60, price: 1000 }] };
const KONTEKS = { mode: "semua", customer: { id: "c1", addresses: [] }, variants: {}, reasons: [], can: {}, version: "v1" };
const DAMPAK = { lines: [], changes: [], before: {}, after: {}, impact: { delta: 0 }, changes_value: false, requires_approval: false, approvers: [],
  stock: { lines: [{ product_id: "p1", product_name: "Kain A", unit: "yard", released: 60, reserved_more: 40, waiting: 20, stock_elsewhere: [{ city: "Jakarta", qty: 60 }] }],
    other_city: { city: "Bandung", pickup: true, can_choose: false, choice: "lepas", lines: [{ product_id: "p1", message: SEBELUM }] } } };
const HASIL = { ...DAMPAK, id: "amd1", number: "AMD-1", status: "auto_applied", stock_impact: DAMPAK.stock, city_result: [{ product_id: "p1", message: SESUDAH }] };
const TOLAK = (status, detail) => () => Promise.reject({ response: { status, data: { detail } } });
let root;
const pratinjau = () => axios.post.mock.calls.filter(([u]) => u.endsWith("/change-preview")).map(([, b]) => b);
const buka = async (order = PESANAN) => {
  const host = document.createElement("div"); document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<PermintaanPerubahan order={order} onClose={() => {}} />); });
  await wait(5);
};
const jadiAmbil = async () => { await isi("ubah-cara-kirim", "ambil"); await isi("ubah-tempat-ambil", "s_rcm"); await wait(520); };
beforeEach(() => {
  jest.clearAllMocks();
  axios.get.mockImplementation((u) => Promise.resolve({ data: u.endsWith("/warehouse-sites") ? { sites: SITES }
    : u.endsWith("/change-context") ? KONTEKS : [] }));
  axios.post.mockImplementation((u) => Promise.resolve({ data: u.endsWith("/change-preview") ? DAMPAK : HASIL }));
});
afterEach(() => { act(() => root?.unmount()); root = null; document.body.innerHTML = ""; });

test("dampak tampil sebelum disimpan, mengikuti jumlah yang diubah, dan disebut lagi sesudah disimpan", async () => {
  await buka();
  await jadiAmbil();
  expect(q("dampak-kota-lain").textContent).toBe(`${SEBELUM} ${SARAN}`);
  expect(q("dampak-kota-lain").className).toContain("warning");
  expect(q("dampak-kota-pilih")).toBeNull();                  // ambil sendiri tidak boleh memegang roll kota lain
  expect(q("ubah-dampak-stok")).toBeNull();                   // angkanya sudah disebut di peringatan
  await isi("ubah-jumlah-p1", "100");
  expect(q("ubah-kirim").disabled).toBe(true);                // dampak lama tidak boleh dipakai
  await wait(520);
  expect(pratinjau().slice(-2).map((b) => [b.header, b.lines.map((l) => l.quantity)])).toEqual([
    [{ fulfillment_method: "ambil", fulfillment_site_id: "s_rcm" }, []], [{ fulfillment_method: "ambil", fulfillment_site_id: "s_rcm" }, [100]]]);
  await klik("ubah-kirim");
  await wait(5);
  expect(q("dampak-kota-hasil").textContent).toBe(SESUDAH);
  expect(q("dampak-kota-lain")).toBeNull();
});

test("tetap dikirim atau memang sudah ambil sendiri: tidak ada yang ditanyakan", async () => {
  await buka();
  await wait(520);
  act(() => root.unmount());
  await buka({ ...PESANAN, fulfillment_method: "ambil", fulfillment_site_id: "s_rcm" });
  await wait(520);
  expect(pratinjau()).toEqual([]);
  expect(q("dampak-kota-lain")).toBeNull();
});

test("pemeriksaan gagal disebut dan tidak bisa disimpan, bukan disembunyikan", async () => {
  axios.post.mockImplementation(TOLAK(500, "Server sedang sibuk."));
  await buka();
  await jadiAmbil();
  expect(q("ubah-galat-dampak").textContent).toContain("Server sedang sibuk.");
  expect(q("ubah-kirim").disabled).toBe(true);
});

test("kalah dari penyimpan lain: pesannya tampil dan pesanan bisa dimuat ulang di layar yang sama", async () => {
  const pesan = "Pesanan ini baru saja diubah orang lain. Muat ulang lalu coba lagi.";
  await buka();
  await jadiAmbil();
  axios.post.mockImplementation((u) => (u.endsWith("/changes") ? TOLAK(409, { code: "STATE_CHANGED", message: pesan })() : Promise.resolve({ data: DAMPAK })));
  await klik("ubah-kirim");
  await wait(5);
  expect(q("ubah-galat-dampak").textContent).toContain(pesan);
  const muat = axios.get.mock.calls.length;
  await act(async () => { [...q("ubah-galat-dampak").querySelectorAll("button")].find((b) => b.textContent.includes("Muat ulang")).click(); });
  expect(axios.get.mock.calls.length).toBeGreaterThan(muat);
});
