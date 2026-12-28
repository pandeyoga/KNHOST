// MEJA-16 §5.8 + T-08: Meja Admin Sales di HP = layar yang sama dengan komputer, bertahap, dengan Kembali; huruf ≥ 12 px.
import React, { act } from "react";
import fs from "fs";
import path from "path";
import { createRoot } from "react-dom/client";
import MobileSalesAdminDesk from "../sales/mobile/MobileSalesAdminDesk";
import { SubpageBackContext } from "../sales/mobile/subpageBack";
import { PageHelpButton, PageHelpProvider } from "../../context/PageHelpContext";

const { aksi, layarSempit, pilih } = require("../../../jest/meja");

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: () => Promise.resolve({ data: {} }), patch: () => Promise.resolve({ data: {} }),
    defaults: { headers: { common: {} } } },
  API: "/api",
  setActiveEntity: () => {}, setAuthToken: () => {},
}));
jest.mock("../../hooks/use-toast", () => ({ __esModule: true, toast: () => {} }));
jest.mock("../sales_admin/VerifyOrderDialog", () => (p) => <div data-testid="verify-stub">{p.orderId}</div>);
jest.mock("../sales_admin/FulfillmentDecisionDialog", () => () => null);
jest.mock("../sales_admin/KeepPendingPanel", () => () => null);

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = (el) => (el ? el.textContent.replace(/\s+/g, " ").trim() : "");
let roots = [];
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(el); }); await act(async () => {}); await act(async () => {});
}
const klik = async (id) => act(async () => { q(id).dispatchEvent(new MouseEvent("click", { bubbles: true })); });
function routeGet(peta) {
  mockGet.mockImplementation((u) => {
    const k = Object.keys(peta).find((x) => u.includes(x));
    return Promise.resolve({ data: k ? peta[k] : [] });
  });
}
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = ""; mockGet.mockReset(); sessionStorage.clear();
});

const PANJANG = "Alamat kirim pindah ke gudang baru di Jl. Raya Soekarno-Hatta 117, minta telepon dulu sebelum antar.";
const DESK = { not_my_desk: ["Faktur Pajak keluaran"], queues: [{ id: "perlu_verifikasi", label: "Perlu diperiksa", count: 1, rows: [
  { ref_type: "sales_order", ref_id: "so1", number: "SO-1", title: "Toko A", subtitle: PANJANG, age_days: 1, value: 1000,
    action: "Periksa & lepas", action_kind: "verify", entity_id: "ent_ksc" }] }] };

beforeEach(() => layarSempit());
afterEach(() => layarSempit(false));
const PELAKU = { permissions: { order: ["view", "confirm", "verify"] } };

test("bertahap: daftar antrean → isinya → rinciannya, dan Kembali mundur satu langkah", async () => {
  routeGet({ "/sales-admin/desk": DESK });
  await mount(<MobileSalesAdminDesk selectedEntity="ent_ksc" currentUser={PELAKU} />);
  expect(q("desk-meja").dataset.langkah).toBe("0");
  expect(q("desk-isi")).toBeNull();
  await klik("desk-queue-perlu_verifikasi");
  expect(q("desk-queue-perlu_verifikasi")).toBeNull();
  expect(q("desk-row-so1")).not.toBeNull(); expect(q("desk-kerja")).toBeNull();
  await klik("desk-row-so1");
  expect(q("desk-row-so1")).toBeNull();
  expect(teks(q("verify-stub"))).toBe("so1");                          // form yang sama dengan komputer, sekali
  expect(document.body.querySelectorAll('[data-testid="verify-stub"]')).toHaveLength(1);
  await klik("desk-kerja-kembali");
  expect(q("desk-row-so1")).not.toBeNull();
  await klik("desk-kembali");
  expect(q("desk-queue-perlu_verifikasi")).not.toBeNull();
});

test("di dalam aplikasi HP: Kembali milik kepala layar, tidak ada tombol kembali kedua", async () => {
  routeGet({ "/sales-admin/desk": DESK });
  const lapis = [];
  const ctx = { push: (l) => lapis.push(l), pop: (l) => lapis.splice(lapis.indexOf(l), 1) };
  await mount(<SubpageBackContext.Provider value={ctx}><MobileSalesAdminDesk selectedEntity="ent_ksc" currentUser={PELAKU} /></SubpageBackContext.Provider>);
  expect(lapis).toHaveLength(0);
  await klik("desk-queue-perlu_verifikasi"); await klik("desk-row-so1");
  expect(q("desk-kerja-kembali")).toBeNull(); expect(lapis).toHaveLength(1);
  await act(async () => { lapis[0].jalan(); });
  expect(q("desk-row-so1")).not.toBeNull(); expect(q("desk-kembali")).toBeNull();
  await act(async () => { lapis[0].jalan(); });
  expect(q("desk-queue-perlu_verifikasi")).not.toBeNull(); expect(lapis).toHaveLength(0);
});

test("pekerjaan yang pindah layar: rinciannya dulu, lalu layar HP atau tampilan penuh", async () => {
  const onOpenFull = jest.fn(); const onOpenOrder = jest.fn();
  const baris = (ref_type, ref_id) => ({ ref_type, ref_id, number: `N-${ref_id}`, title: "T", age_days: 1, value: 1, action: "Buka", action_kind: "open" });
  routeGet({ "/sales-admin/desk": { queues: [{ id: "k", label: "K", count: 2, rows: [baris("tax_invoice", "x1"), baris("sales_order", "so9")] }] } });
  await mount(<MobileSalesAdminDesk selectedEntity="ent_ksc" onOpenFull={onOpenFull} onOpenOrder={onOpenOrder} />);
  await pilih("desk", "x1");
  expect(onOpenFull).not.toHaveBeenCalled();
  await klik("desk-detail-action");
  expect(onOpenFull).toHaveBeenCalledTimes(1);
  await aksi("desk", "so9");
  expect(onOpenOrder).toHaveBeenCalledWith("so9");
});

test("? menggantikan kotak 'Meja Finance'", async () => {
  routeGet({ "/sales-admin/desk": DESK });
  await mount(<PageHelpProvider><PageHelpButton /><MobileSalesAdminDesk selectedEntity="ent_ksc" /></PageHelpProvider>);
  expect(q("desk-not-mine")).toBeNull();
  await klik("page-help");
  expect(teks(q("page-help-text"))).toMatch(/Bukan wewenang meja ini: Faktur Pajak keluaran/);
  expect(document.body.textContent).not.toContain("Meja Finance");
});

test("huruf ≥ 12 px di meja HP Admin Sales & HP MD", () => {
  const as = fs.readFileSync(path.join(__dirname, "../sales/mobile/MobileSalesAdminDesk.jsx"), "utf8");
  expect(as).not.toMatch(/text-\[\d/);
  const md = fs.readFileSync(path.join(__dirname, "../sales/mobile/MobileMdViews.jsx"), "utf8");
  const blok = md.slice(md.indexOf("export function MobileMdDesk"), md.indexOf("export const mdRowTarget"));
  expect(blok).not.toMatch(/text-\[(?:\d|1[01])(?:\.\d+)?px\]/);
});
