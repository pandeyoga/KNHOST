/** P1-D S-12 — pemilih warna pesanan khusus meminta ke server hanya warna yang boleh dipakai pemesannya, dan warna milik pelanggan
 *  sebelumnya tidak terbawa saat pelanggannya diganti. */
import { act } from "react-dom/test-utils";
import { createRoot } from "react-dom/client";
import axios from "../../services/apiClient";
import PantoneFinder from "../../components/PantoneFinder";
import WarnaDiminta, { lepasWarnaMilikLain, warnaKosong } from "../sales/WarnaDiminta";

global.IS_REACT_ACT_ENVIRONMENT = true;
jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api", errorText: (e, d) => d,
  default: { get: jest.fn(), post: jest.fn(), interceptors: { request: { use: jest.fn() }, response: { use: jest.fn() } } } }));

const MILIK = { id: "c1", code: "KN-SJT-01", name: "Merah Toko", hex: "#AA1111", system: "KN", exclusive_customer_id: "cusA" };
let akar = [];
const el = (id) => document.querySelector(`[data-testid="${id}"]`);
async function pasang(ui) {
  const h = document.createElement("div"); document.body.appendChild(h);
  const r = createRoot(h); akar.push([r, h]);
  await act(async () => { r.render(ui); });
}
const klik = (id) => act(async () => { el(id).click(); await new Promise((r) => setTimeout(r, 0)); });
beforeEach(() => { axios.get.mockResolvedValue({ data: [MILIK] }); });
afterEach(async () => { for (const [r, h] of akar) { await act(async () => r.unmount()); h.remove(); } akar = []; });
const paramsPustaka = () => axios.get.mock.calls.filter(([u]) => u.endsWith("/color-library")).pop()[1].params;

test("pemilih warna menyebut pemesannya; tanpa pemesan disebut kosong; layar lain tetap semua warna", async () => {
  const onChange = jest.fn();
  await pasang(<WarnaDiminta value={[warnaKosong()]} onChange={onChange} customerId="cusA" testId="w" />);
  await klik("w-dari-pustaka");
  expect(paramsPustaka()).toEqual({ status: "active", customer_id: "cusA" });
  expect(document.body.textContent).toContain("warna milik pelanggan lain tidak ditampilkan");
  await klik("pantone-finder-swatch-c1");
  expect(onChange.mock.calls[0][0][0]).toMatchObject({ color_id: "c1", milik: "cusA" });
});

test("sebelum pelanggan dipilih, warna milik pelanggan mana pun tidak ditawarkan", async () => {
  await pasang(<WarnaDiminta value={[warnaKosong()]} onChange={() => {}} customerId="" testId="w" />);
  await klik("w-dari-pustaka");
  expect(paramsPustaka()).toEqual({ status: "active", customer_id: "" });
});

test("pemilih warna di layar lain tidak berubah", async () => {
  await pasang(<PantoneFinder triggerTestId="p" onSelect={() => {}} />);
  await klik("p");
  expect(paramsPustaka()).toEqual({ status: "active" });
});

test("ganti pelanggan melepas warna milik pelanggan sebelumnya saja", () => {
  const milik = { k: "1", color_id: "c1", teks: "KN-SJT-01", hex: "#AA1111", milik: "cusA" };
  const umum = { k: "2", color_id: "c2", teks: "KN-1", hex: "#111111", milik: "" };
  expect(lepasWarnaMilikLain([milik, umum], "cusB")).toEqual([umum]);
  expect(lepasWarnaMilikLain([milik, umum], "cusA")).toEqual([milik, umum]);
  const sisa = lepasWarnaMilikLain([milik], "");
  expect(sisa).toHaveLength(1);
  expect(sisa[0]).toMatchObject({ color_id: "", teks: "" });
});
