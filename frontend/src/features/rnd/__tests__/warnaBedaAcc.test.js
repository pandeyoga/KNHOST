// T-31 — varian yang warnanya beda dari labdipnya tidak bisa di-ACC: layarnya menyebut sebabnya sebelum tombolnya ditekan, dan form Ubah
// membuka pilihan variannya (biasanya terkunci) supaya bisa dibetulkan.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import KodeSkuAcc, { bolehAccSku } from "../KodeSkuAcc";

jest.mock("../../../services/apiClient", () => ({ __esModule: true, default: { get: () => Promise.resolve({ data: { items: [] } }) }, API: "/api", BACKEND_URL: "" }));
jest.mock("../rndApi", () => ({ ...Object.fromEntries(["listDesigns", "listColors", "createSpec", "patchSpec"].map((k) => [k, () => Promise.resolve([])])), errMsg: (e, t) => t }));
jest.mock("../../catalog/SpecVariantFields", () => ({ SpecVariantFields: ({ initial, mode }) => <pre data-testid="varian">{JSON.stringify({ initial, mode })}</pre> }));
jest.mock("../../../hooks/useCatalogMasters", () => ({ __esModule: true, default: () => ({ categoryOptions: [], unitOptions: [], categories: [] }), useCatalogMasters: () => ({ categoryOptions: [], unitOptions: [], categories: [] }) }));
jest.mock("../../../components/BaseFabricPicker", () => () => null);
jest.mock("../../../components/KNSelect", () => () => null);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const SpecFormModal = require("../SpecFormModal").default;
const BEDA = "Warna labdip “Biru Dongker” (KN-BIR-01) berbeda dari varian yang dipilih, “Hitam” (HTM).";
let host; let root;
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const tampil = (el) => act(async () => { root.render(el); });
beforeEach(() => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); });
afterEach(async () => { await act(async () => { root.unmount(); }); host.remove(); });

test.each(["otomatis", "wajib", "konsep"])("ACC mode %s: sebabnya tampil dan tombolnya mati", async (mode) => {
  const k = { mode, sku: "X-1", induk_nama: "Ceruty", induk_kode: "KF", warna_beda: BEDA };
  expect(bolehAccSku(k, "KODE-1")).toBe(false);
  expect(bolehAccSku({ ...k, warna_beda: "" }, "KODE-1")).toBe(true);
  await tampil(<KodeSkuAcc kodeSku={k} testId="acc" />);
  expect(q("acc-warna-beda").textContent).toMatch(/Biru Dongker.*Hitam/);
});

test.each(["otomatis", "wajib", "konsep"])("ACC mode %s: warna yang mungkin sama ditegaskan orangnya dulu, isian kodenya tetap ada", async (mode) => {
  const k = { mode, sku: "X-1", induk_nama: "Ceruty", induk_kode: "KF", warna_ragu: "Warna labdip “NAVY”, sedangkan varian yang dipilih “NAVY 5A” (N5AX). Pastikan keduanya memang warna yang sama." };
  expect([bolehAccSku(k, "KODE-1"), bolehAccSku(k, "KODE-1", true), bolehAccSku({ ...k, warna_beda: BEDA }, "KODE-1", true)]).toEqual([false, true, false]);
  const klik = [];
  await tampil(<KodeSkuAcc kodeSku={k} testId="acc" onWarnaSama={(v) => klik.push(v)} />);
  expect(q("acc-warna-ragu").textContent).toMatch(/NAVY.*NAVY 5A/);
  expect(q(`acc-${mode}`)).toBeTruthy();
  await act(async () => { q("acc-warna-sama").click(); });
  expect(klik).toEqual([true]);
});

const SPEK = { id: "spec_1", number: "SPEC-1", title: "Uji", template_id: "tpl_1", target_product_id: "prd_1", variant_options: { color: "HTM" }, variant_attrs: { color: "Hitam" },
  new_axis_values: {}, target: {}, color_target: { name: "Biru Dongker" } };

test("form Ubah: varian yang tersimpan terkunci, kecuali warnanya beda dari labdipnya", async () => {
  await tampil(<SpecFormModal spec={SPEK} onClose={() => {}} onSaved={() => {}} />);
  expect(q("varian")).toBeNull();
  await act(async () => { root.unmount(); }); root = createRoot(host);
  await tampil(<SpecFormModal spec={SPEK} gantiVarian onClose={() => {}} onSaved={() => {}} />);
  const { initial, mode } = JSON.parse(q("varian").textContent);
  expect(mode).toBe("edit");
  expect(initial).toEqual({ specId: "spec_1", templateId: "tpl_1", variantOptions: { color: "HTM" }, newAxisValues: {} });   // SKU konsepnya dilepas supaya bisa dipilih lagi
});
