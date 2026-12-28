// PP-05 — daftar panjang di HP menulis "menampilkan N dari M" dan bisa dilanjutkan; opname besar dihitung server, tidak dimuat semuanya.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import http from "axios";
import MobileWarehouseApp from "../../MobileWarehouseApp";
import RollReconcileTable from "../../../inventory/RollReconcileTable";
import { CatatanOpname } from "../../../inventory/OpnamePerPt";
import { setAccessContext } from "../../../../config/roles";
import { EntityScopeProvider } from "../../../../context/EntityScopeContext";

const mockGet = jest.fn(); const mockPost = jest.fn(); const mockTanya = jest.fn(async () => true);
jest.mock("../../../../services/apiClient", () => ({ __esModule: true, API: "/api", setLocationScope: () => {},
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: jest.fn(), delete: jest.fn(), defaults: { headers: { common: {} } } } }));
jest.mock("../../../../services/live/liveClient", () => ({ __esModule: true, liveClient: { status: "off", subscribe: () => () => {}, onStatus: () => () => {}, emit: () => {} } }));
jest.mock("../../../sales/mobile/MobilePwa", () => ({ MobilePushBanner: () => null, MobilePushCard: () => null, MobileInstallCard: () => null, syncPushSubscription: () => {}, dropPushSubscription: async () => {} }));
jest.mock("../../../../services/confirmService", () => ({ ...jest.requireActual("../../../../services/confirmService"), askConfirm: (...a) => mockTanya(...a) }));
jest.mock("../../../documents/DocumentActionsBar", () => () => null);
jest.mock("../../pindai/tanda", () => ({ tandaPindai: () => {} }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const user = { id: "u1", name: "Sari", role: "warehouse", permissions: { wms: ["*"], transfer: ["view", "create"], inventory: ["view", "cycle_count"], bs: ["view"], task: ["view"] }, allowed_entity_ids: ["ent_ksc"], view_resources: null };
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const teks = (id) => q(id)?.textContent.replace(/\s+/g, " ").trim() || "";
const tunggu = async (ms = 0) => { for (let i = 0; i < 6; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, i ? 0 : ms)); }); };
const klik = async (id) => { if (!q(id)) throw new Error(`tidak ada ${id}`); await act(async () => { q(id).click(); }); await tunggu(); };
const ketik = async (el, v) => { await act(async () => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, v); el.dispatchEvent(new Event("input", { bubbles: true })); }); };
const semua = (awalan) => [...document.querySelectorAll(`[data-testid^="${awalan}"]`)];
/** Server tiruan: isi per alamat, dipotong menurut `skip/limit` atau `page/page_size` seperti server sebenarnya. */
let isi;
const panggilan = (url) => mockGet.mock.calls.filter(([u]) => u === url).map(([, c]) => c?.params || {});
beforeEach(() => {
  localStorage.clear(); window.history.replaceState(null, "", "/"); Element.prototype.scrollTo = () => {}; Element.prototype.scrollIntoView = () => {};
  window.matchMedia = (m) => ({ matches: /max-width/.test(m), addEventListener() {}, removeEventListener() {} });
  isi = {}; mockGet.mockReset(); mockPost.mockReset(); mockTanya.mockClear();
  mockGet.mockImplementation((url, c = {}) => {
    const p = c.params || {}; const dapat = typeof isi[url] === "function" ? isi[url](p) : isi[url];
    if (dapat === undefined) return Promise.resolve({ data: [], headers: {} });
    if (dapat.utuh) return Promise.resolve({ data: dapat.utuh, headers: {} });
    if (p.page) { const n = p.page_size; return Promise.resolve({ data: { items: dapat.slice((p.page - 1) * n, p.page * n), total: dapat.length, page: p.page, page_size: n, has_more: p.page * n < dapat.length }, headers: {} }); }
    const lewat = p.skip || 0; return Promise.resolve({ data: dapat.slice(lewat, lewat + (p.limit || 200)), headers: { "x-total-count": String(dapat.length) } });
  });
});
let host; let root;
const render = async (el) => { setAccessContext(user); host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(<EntityScopeProvider entities={[]}>{el}</EntityScopeProvider>); }); await tunggu(); };
const pasang = (tab) => render(<MobileWarehouseApp user={user} entities={[]} initialTab={tab} />);
afterEach(async () => { await act(async () => { root?.unmount(); }); document.body.innerHTML = ""; setAccessContext(null); });

test("Transfer: jumlah di chip dari server, yang selesai ditulis 60 dari 75 dan bisa dilanjutkan", async () => {
  const tr = (n, status) => ({ id: `${status}${n}`, code: `TR-${status}-${n}`, status, items: [], source_warehouse_id: "w1", dest_warehouse_id: "w2" });
  isi["/api/transfers"] = (p) => (p.kelompok === "aktif" ? [...Array(3)].map((_, i) => tr(i, "dispatched")) : p.kelompok === "selesai" ? [...Array(75)].map((_, i) => tr(i, "received")) : []);
  await pasang("transfer");
  const chip = semua("hp-transfer-bagian").find((b) => b.textContent.startsWith("Selesai")) || [...q("hp-transfer").querySelectorAll("button")].find((b) => b.textContent.startsWith("Selesai"));
  expect(chip.textContent).toContain("75");
  await act(async () => { chip.click(); }); await tunggu();
  expect(teks("hp-transfer-lagi-teks")).toBe("Menampilkan 60 dari 75 transfer");
  await klik("hp-transfer-lagi-tombol");
  expect(q("hp-transfer-lagi")).toBeNull(); expect(document.body.textContent).toContain("TR-received-74");
});

test("BS: dicari dan dihitung server atas semua karung, bukan dari yang sudah termuat", async () => {
  const bs = (n, bentuk) => ({ id: `${bentuk}${n}`, nomor: `${bentuk}-${n}`, bentuk, produk: "Rayon", gudang: "Woven", pt: "KSC", panjang: 1, satuan: "yard" });
  const karung = [...Array(230)].map((_, i) => bs(i, "karung")); const roll = [...Array(12)].map((_, i) => bs(i, "roll"));
  isi["/api/bs/stok"] = (p) => [...karung, ...roll].filter((x) => (!p.bentuk || x.bentuk === p.bentuk) && (!p.q || x.nomor === p.q));
  await pasang("bs");
  expect(document.body.textContent).toContain("230"); expect(document.body.textContent).toContain("12");
  expect(teks("hp-bs-lagi-teks")).toBe("Menampilkan 60 dari 230 barang BS");
  await ketik(document.querySelector('[data-testid="hp-bs"] input') || document.querySelector("input"), "karung-229"); await tunggu(400);
  expect(document.body.textContent).toContain("karung-229");
  expect(panggilan("/api/bs/stok").some((p) => p.q === "karung-229")).toBe(true);
});

const BESAR = { enabled: true, node_label: "Seluruh gudang", expected_rolls: 5000, scanned_rolls: 1200, labels: {}, lines: [], missing: [], moved_after_cutoff: [],
  baris: { total: 5000, has_more: true }, kelompok: { selisih: 4, hilang: 3800, catatan: 0, cocok: 1196 }, belum_diisi: 2 };
const SESI = { id: "cb1", name: "Opname besar", status: "open", warehouse_id: "w1", warehouse_name: "Woven", items: [], roll_count: { potret: "terpisah" } };
const opnameBesar = () => {
  isi["/api/cycle-count/sessions"] = (p) => (String(p.status).includes("open") ? [SESI] : []);
  isi["/api/cycle-count/sessions/cb1"] = { utuh: SESI };
  isi["/api/warehouses/w1/locations"] = { utuh: { zones: [], bins: [{ bin_id: "b1", code: "A-01" }] } };
  const hilang = [...Array(3800)].map((_, i) => ({ roll_id: `h${i}`, roll_no: `HL-${i}`, asal: "missing", expected_qty: 50, unit: "yard", kinds: ["missing"] }));
  const beda = [...Array(4)].map((_, i) => ({ id: `s${i}`, roll_id: `b${i}`, roll_no: `BD-${i}`, code: `BD-${i}`, asal: "lines", kinds: ["qty_diff"], measured_qty: 5, live_qty: 50, unit: "yard" }));
  isi["/api/cycle-count/sessions/cb1/roll-reconcile"] = (p) => (p.page ? (p.kelompok === "hilang" ? hilang : p.kelompok === "selisih" ? beda : p.keadaan ? beda : [...beda, ...hilang]) : { utuh: BESAR });
};

test("Opname 5.000 roll di HP: angka dari server, barisnya per halaman, dan memindai tidak memuat ulang semuanya", async () => {
  opnameBesar(); http.defaults.adapter = async (c) => ({ data: { duplicate: false, scanned_rolls: 1201, expected_rolls: 5000, scan: { roll_no: "HL-9", kinds: ["matched"], live_qty: 50, unit: "yard" } }, status: 200, statusText: "OK", headers: {}, config: c });
  await pasang("opname"); await klik("hp-opname-cb1-buka");
  expect(document.body.textContent).toContain("1.200 dari 5.000");
  const chip = [...document.querySelectorAll("button")].find((b) => b.textContent.startsWith("Belum ketemu"));
  expect(chip.textContent).toContain("3.800".replace(".", "")); await act(async () => { chip.click(); }); await tunggu();
  expect(teks("hp-opname-lagi-besar-teks")).toMatch(/^Menampilkan \d+ dari 3\.800 roll$/);
  const sebelum = panggilan("/api/cycle-count/sessions/cb1/roll-reconcile").length;
  const i = q("hp-opname-pindai").querySelector("input");
  for (const kode of ["A-01", "HL-9"]) {
    await ketik(i, kode); await act(async () => { i.closest("form").dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); }); await tunggu();   // eslint-disable-line no-await-in-loop
  }
  expect(document.body.textContent).toContain("1.201 dari 5.000");
  expect(panggilan("/api/cycle-count/sessions/cb1/roll-reconcile")).toHaveLength(sebelum);
});

test("hasil opname besar di komputer: baris per halaman, saringannya dikerjakan server", async () => {
  opnameBesar();
  await render(<RollReconcileTable sid="cb1" rec={BESAR} binName={() => ""} />); await tunggu(400);
  expect(document.body.textContent).toContain("BD-0"); expect(document.body.textContent).not.toContain("HL-300");
  expect(teks("roll-reconcile-halaman-bar")).toContain("dari 3804 roll");
  expect(q("roll-reconcile-halaman-export")).not.toBeNull();   // seluruh hasilnya bisa diunduh, bukan hanya halaman ini
  expect(panggilan("/api/cycle-count/sessions/cb1/roll-reconcile").every((p) => p.page)).toBe(true);
});

test("roll yang berubah sesudah dihitung disebut nomornya di opnamenya, yang panjang diringkas", async () => {
  const roll = [...Array(23)].map((_, i) => `RL-${i}`);
  await render(<CatatanOpname session={{ status: "open", roll_count: {}, hitung_ulang: { jumlah: 23, roll } }} />);
  expect(teks("opname-catatan-hitung-lagi")).toContain("23 roll berubah sesudah dihitung dan harus dihitung lagi: RL-0, RL-1,");
  expect(teks("opname-catatan-hitung-lagi")).toMatch(/RL-19, dan 3 lagi\. Pindai lagi/);
});
