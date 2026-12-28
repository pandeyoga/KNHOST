// T-31 — varian yang warnanya beda dari labdipnya tidak bisa di-ACC: layarnya menyebut sebabnya sebelum tombolnya ditekan, dan form Ubah
// membuka pilihan variannya (biasanya terkunci) supaya bisa dibetulkan.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import KodeSkuAcc, { belumTegas, bolehAccSku } from "../KodeSkuAcc";
import KontrakPemenangModal from "../KontrakPemenangModal";
import { ketKontrak } from "../rndMeta";

jest.mock("../../../services/apiClient", () => ({ __esModule: true, default: { get: () => Promise.resolve({ data: { items: [] } }) }, API: "/api", BACKEND_URL: "" }));
jest.mock("../rndApi", () => ({ ...Object.fromEntries(["listDesigns", "listColors", "createSpec", "patchSpec"].map((k) => [k, () => Promise.resolve([])])), errMsg: (e, t) => t }));
jest.mock("../../catalog/SpecVariantFields", () => ({ SpecVariantFields: ({ initial, mode }) => <pre data-testid="varian">{JSON.stringify({ initial, mode })}</pre> }));
jest.mock("../../../hooks/useCatalogMasters", () => ({ __esModule: true, default: () => ({ categoryOptions: [], unitOptions: [], categories: [] }), useCatalogMasters: () => ({ categoryOptions: [], unitOptions: [], categories: [] }) }));
jest.mock("../../../components/BaseFabricPicker", () => () => null);
jest.mock("../../../components/KNSelect", () => () => null);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const SpecFormModal = require("../SpecFormModal").default;
const TEGAS = { warna_sama: true, contract_valid_to: "" };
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
  expect([bolehAccSku(k, "KODE-1"), bolehAccSku(k, "KODE-1", TEGAS), bolehAccSku({ ...k, warna_beda: BEDA }, "KODE-1", TEGAS)]).toEqual([false, true, false]);
  const klik = [];
  await tampil(<KodeSkuAcc kodeSku={k} testId="acc" onTegas={(v) => klik.push(v)} />);
  expect(q("acc-warna-ragu").textContent).toMatch(/NAVY.*NAVY 5A/);
  expect(q(`acc-${mode}`)).toBeTruthy();
  await act(async () => { q("acc-warna-sama").click(); });
  expect(klik).toEqual([TEGAS]);
});

test("ACC: masa berlaku harga pemenang yang sudah lewat minta tanggal baru dulu", async () => {
  const k = { mode: "otomatis", induk_nama: "Ceruty", induk_kode: "KF", kontrak_lewat: { number: "KSC/SMP-7", valid_to: "2026-12-01" } };
  expect([bolehAccSku(k, ""), bolehAccSku(k, "", { warna_sama: false, contract_valid_to: "2027-03-31" })]).toEqual([false, true]);
  expect(belumTegas(k)).toEqual(["tanggal berlaku harga pemenang"]);
  await tampil(<KodeSkuAcc kodeSku={k} testId="acc" onTegas={() => {}} />);
  expect(q("acc-kontrak-lewat").textContent).toMatch(/KSC\/SMP-7.*lewat/);
  expect(q("acc-berlaku-sampai")).toBeTruthy();
  expect(q("acc-otomatis")).toBeTruthy();
});

test.each([["belum", "", false], ["gagal", "2026-01-01", true]])("tombol Buat kontrak (%s): tanggal wajib hanya bila yang lama sudah lewat", async (_k, semula, wajib) => {
  const kirim = [];
  await tampil(<KontrakPemenangModal sample={{ decision: { supplier_name: "Pencelup A", price: 9000, contract_pending: { valid_to: semula } } }} onClose={() => {}} onConfirm={(b) => kirim.push(b)} />);
  expect(Boolean(q("sample-contract-lewat"))).toBe(wajib);
  expect(q("sample-contract-confirm").disabled).toBe(wajib);
  if (!wajib) { await act(async () => { q("sample-contract-confirm").click(); }); expect(kirim).toEqual([{ valid_to: "" }]); }
});

test("keterangan kontrak tidak menjanjikan yang tidak akan terjadi", () => {
  expect(["bersama_barang", "belum", "mati"].map((s) => ketKontrak(s))).toEqual(["dibuat bersama barangnya", "belum dibuat", "dibuat sendiri, kontrak otomatis dimatikan"]);
  expect(ketKontrak("gagal", { contract_error: "Mitra nonaktif." })).toBe("gagal dibuat: Mitra nonaktif.");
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
