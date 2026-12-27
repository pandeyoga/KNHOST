// T-31 — Buat sample: tombol "Warna baru dari labdip" dulu diam bila kotaknya sudah terbuka, dan kotak kosongnya tidak menjelaskan jalannya.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import axios from "../../../services/apiClient";
import { SpecVariantFields } from "../SpecVariantFields";
import SampleSpecFields, { EMPTY_SPEC } from "../../rnd/SampleSpecFields";

const INDUK = {
  id: "tpl_1", name: "Ceruty 15 A", status: "active", stage: "pfd", fabric_type: "woven",
  axes: [{ key: "color", label: "Warna", options: [{ code: "HTM", label: "Hitam", value: "HTM" }] }],
  variants: [{ id: "prd_1", sku: "CRT-HTM", name: "Ceruty 15 A Hitam", lifecycle: "produksi", variant_options: { color: "HTM" } }],
};
jest.mock("../../../services/apiClient", () => ({ __esModule: true, default: { get: jest.fn() }, API: "/api", BACKEND_URL: "" }));
jest.mock("../catalogApi", () => ({ catalogApi: { list: jest.fn(), detail: jest.fn() }, catalogError: (e) => String(e) }));
jest.mock("../../../components/KNSelect", () => ({ __esModule: true, default: ({ options = [], value, onValueChange, ...p }) => (
  <select data-testid={p["data-testid"]} value={value} disabled={p.disabled} onChange={(e) => onValueChange(e.target.value)}>
    {options.map((o) => <option key={o.value} value={o.value} disabled={o.disabled}>{o.label}</option>)}
  </select>) }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const { catalogApi } = require("../catalogApi");
let host; let root;
const q = (id) => host.querySelector(`[data-testid="${id}"]`);
const klik = (id) => act(async () => { q(id).click(); });
const pilih = (id, v) => act(async () => { const e = q(id); e.value = v; e.dispatchEvent(new Event("change", { bubbles: true })); });
const labdipAcc = (items) => axios.get.mockImplementation(() => Promise.resolve({ data: { items } }));
beforeEach(() => {
  catalogApi.list.mockImplementation(() => Promise.resolve([INDUK])); catalogApi.detail.mockImplementation(() => Promise.resolve(INDUK)); labdipAcc([]);
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
});
afterEach(async () => { await act(async () => { root.unmount(); }); host.remove(); });
const pasang = async (el) => { await act(async () => { root.render(el); }); await pilih("spec-family-select", "tpl_1"); };

test("tombol Warna baru dari labdip hilang begitu kotaknya terbuka, dan kembali saat kotaknya ditutup", async () => {
  await pasang(<SpecVariantFields onChange={() => {}} onInherit={() => {}} />);
  expect(q("spec-exit-new-color")).not.toBeNull();
  await klik("spec-exit-new-color");
  expect(q("spec-labdip-colors")).not.toBeNull();
  expect(q("spec-exit-new-color")).toBeNull();
  expect(q("spec-variant-exits").textContent).toMatch(/Jalan keluar:\s*Tambah nilai sumbu/);   // tidak menggantung "atau …"
  await klik("spec-axis-color-from-labdip");
  expect(q("spec-labdip-colors")).toBeNull();
  expect(q("spec-exit-new-color")).not.toBeNull();
});

test("nama menu yang disebut adalah nama yang sekarang", async () => {
  await pasang(<SpecVariantFields onChange={() => {}} onInherit={() => {}} />);
  expect(q("spec-variant-exits").textContent).not.toMatch(/Master Katalog/);
  expect(q("spec-variant-exits").textContent).toMatch(/Produk & Harga, Produk & Varian/);
});

const formSample = (jenis) => <SampleSpecFields sp={EMPTY_SPEC} setSp={() => {}} catalog={{}} setCatalog={() => {}} f={{ sample_types: jenis }} set={() => {}}
  sampleTypes={jenis} types={[]} colors={[]} designs={[]} colorTargets={[]} setColorTargets={() => {}} />;

test("Buat sample, belum ada labdip yang ACC: kotaknya menyebut jalannya, sesuai keadaan centang Labdip", async () => {
  await pasang(formSample(["handfeel"]));
  await klik("spec-axis-color-from-labdip");
  expect(q("spec-labdip-colors").textContent).toMatch(/Centang Labdip di atas.*Warna yang dituju.*induk/);
  await act(async () => { root.render(formSample(["labdip"])); });
  expect(q("spec-labdip-colors").textContent).not.toMatch(/Centang/);
  expect(q("spec-labdip-colors").textContent).toMatch(/Warna yang dituju/);
});

test("form spesifikasi (tanpa centang Labdip) menunjuk ke permintaan sample, bukan ke isian yang tidak ada di layarnya", async () => {
  await pasang(<SpecVariantFields onChange={() => {}} onInherit={() => {}} />);
  await klik("spec-axis-color-from-labdip");
  expect(q("spec-labdip-colors").textContent).toMatch(/sample labdip/i);
  expect(q("spec-labdip-colors").textContent).not.toMatch(/di atas|Warna yang dituju/);
});

test("labdip yang sudah ACC tetap bisa dipilih", async () => {
  labdipAcc([{ number: "SMP-1", color_target: { color_id: "clr_1", code: "NVY", name: "Navy", hex: "#001f5b" } }]);
  const berubah = jest.fn();
  await pasang(<SpecVariantFields onChange={berubah} onInherit={() => {}} />);
  await klik("spec-exit-new-color"); await klik("spec-labdip-color-clr_1");
  expect(q("spec-labdip-colors")).toBeNull();
  expect(berubah.mock.calls.at(-1)[0]).toMatchObject({ invalid: "", color_target: { color_id: "clr_1" } });
});
