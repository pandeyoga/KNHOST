// Catatan lapangan pemilik no. 11 — petugas potong melihat contohnya jenis apa, di komputer, HP, dan labelnya; katanya sama dengan di layar sales.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import CuttingOpsView from "../wms/CuttingOpsView";
import Keluar from "../mobile/gudang/Keluar";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import { SAMPLE_KINDS, namaJenisSample, ringkasJenisPotong } from "../../utils/sampleOrder";

const mockGet = jest.fn(); const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api", setLocationScope: () => {},
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: jest.fn(), delete: jest.fn(), defaults: { headers: { common: {} } } } }));
jest.mock("../../services/live/liveClient", () => ({ __esModule: true, liveClient: { status: "off", subscribe: () => () => {}, onStatus: () => () => {}, emit: () => {} } }));
jest.mock("qrcode", () => ({ __esModule: true, default: { toDataURL: async () => "" }, toDataURL: async () => "" }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const potong = (jenis, label, ukuran) => ({ jenis, label, potong: [{ ukuran, unit: "yard", soft: false }], teks: `${label}, 1 potong ${String(ukuran).replace(".", ",")} yard` });
const tugas = (id, nama, qty, sample_potong) => ({ id, task_subtype: "sample_cut", status: "created", picked_qty: 0, order_id: "so5", order_number: "KSC/SOS-5", customer_name: "Toko Uji", warehouse_id: "wh1",
  warehouse_name: "Gudang Woven", product_name: nama, quantity: qty, unit: "yard", suggested_roll_id: "r1", suggested_roll_no: "RL-1", sample_potong });
const TUGAS = [tugas("c1", "Katun", 0.5, potong("hanger", "Hanger", 0.5)), tugas("c2", "Katun", 3, potong("standard", "Standar", 3))];
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
let host; let root;
const tunggu = async () => { for (let i = 0; i < 8; i += 1) await act(async () => { await Promise.resolve(); }); };
const pasang = async (el) => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(<EntityScopeProvider entities={[]}>{el}</EntityScopeProvider>); }); await tunggu(); };
const teks = (id) => q(id).textContent.replace(/\u00a0/g, " ");
const klik = async (id) => { await act(async () => { q(id).click(); }); await tunggu(); };
beforeEach(() => {
  localStorage.clear(); Element.prototype.scrollTo = () => {}; Element.prototype.scrollIntoView = () => {};
  window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
  mockGet.mockReset(); mockPost.mockReset();
  mockGet.mockImplementation((url) => Promise.resolve({ data: ["/api/outbound/tasks", "/api/wms/tasks"].includes(url) ? TUGAS : url === "/api/picking-list" ? { gudang: [] } : url.startsWith("/api/inventory") ? { items: [] } : [], headers: {} }));
});
afterEach(async () => { await act(async () => { root?.unmount(); }); root = null; document.body.innerHTML = ""; });

test("satu nama jenis untuk semua layar, dan ringkasan paketnya", () => {
  expect(["standard", "hanger", "catalogue", ""].map(namaJenisSample)).toEqual([SAMPLE_KINDS.standard.label, SAMPLE_KINDS.hanger.label, "Katalog", "Standar"]);
  expect(ringkasJenisPotong(TUGAS)).toBe("1\u00a0Hanger, 1\u00a0Standar");
  expect(ringkasJenisPotong([{ sample_potong: { label: "Katalog", potong: [{}, {}] } }, { sample_potong: { label: "Katalog", potong: [{}] } }, {}])).toBe("3\u00a0Katalog");
});

test("komputer: daftar menyebut jenis paketnya, jendelanya menyebut jenis dan ukuran tiap potongan", async () => {
  await pasang(<CuttingOpsView />);
  expect(teks("cutting-pkg-so5")).toContain("1 Hanger, 1 Standar");
  await klik("cutting-pkg-so5");
  expect(teks("cutting-line-c1")).toContain("Hanger, 1 potong 0,5 yard");
  expect(teks("cutting-line-c2")).toContain("Standar, 1 potong 3 yard");
  await klik("cutting-line-manual-c2");
  expect(teks("sample-cut-jenis-c2")).toBe("Standar, 1 potong 3 yard");
});

test("HP: kartu, rincian, dan label potongnya menyebut jenis dan ukurannya", async () => {
  await pasang(<Keluar user={{ id: "u1" }} buka={() => {}} />);
  await klik("mw-keluar-tabs-potong");
  expect(teks("mw-task-c1")).toContain("Hanger, 1 potong 0,5 yard dari RL-1");
  expect(teks("mw-task-c2")).toContain("Standar, 1 potong 3 yard dari RL-1");
  await klik("mw-task-c1-buka");
  expect(teks("mw-sample-actions-c1")).toContain("Hanger, 1 potong 0,5 yard");
});

test("label potongan menulis jenis dan ukurannya; potongan lama tanpa jenis menulis ukurannya", async () => {
  const { printSampleLabels } = jest.requireActual("../../utils/rollLabels");
  let html = ""; const asli = window.open;
  window.open = () => ({ document: { open() {}, write(h) { html += h; }, close() {} } });
  try { await printSampleLabels([{ child_roll_no: "RL-1-A", length: 0.5, unit: "yard", cut_roll_no: "RL-1", sample_potong: TUGAS[0].sample_potong }, { child_roll_no: "RL-2-A", length: 2, unit: "yard", cut_roll_no: "RL-2" }]); } finally { window.open = asli; }
  const hal = html.split("<section>").slice(1);
  expect(hal[0]).toContain("Hanger, 1 potong 0,5 yard"); expect(hal[1]).toContain("2 yard");
});
