// G2-C2 T4 (12-DP-03, keputusan pemilik M43 c) — "Buka layar penuh" DISEMBUNYIKAN bila layar tujuannya tidak boleh
// dibuka pelaku (`useAppNav().canOpen` = jalur menu/deep-link yang sama dengan sidebar). Di luar penyedia navigasi
// (HP, uji lama) perilaku lama: tombol tetap ada.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import DeskRowDetail from "../desks/DeskRowDetail";
import SalesAdminDesk from "../sales_admin/SalesAdminDesk";
import DocPreviewModal from "../documents/preview/DocPreviewModal";
import { AppNavProvider } from "../../context/AppNavContext";
import { EntityScopeProvider } from "../../context/EntityScopeContext";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: jest.fn(), defaults: { headers: { common: {} } } },
  API: "/api",
  setActiveEntity: () => {}, setAuthToken: () => {},
}));
jest.mock("../../hooks/use-toast", () => ({ __esModule: true, toast: jest.fn() }));
jest.mock("../sales_admin/SoTrackerCard", () => () => <div data-testid="so-tracker-stub" />);
jest.mock("../sales_admin/KeepPendingPanel", () => () => <div />);
jest.mock("../sales_admin/CustomerGradeRulesCard", () => () => <div />);
jest.mock("../documents/preview/useDocStack", () => ({
  __esModule: true,
  default: () => ({ top: { docType: "sales_order", docId: "so1", number: "SO-1" },
    entry: { label: "Pesanan", Body: () => <div data-testid="body-stub" />, full: () => ({ view: "orders", nav_id: "sales-orders" }) },
    doc: { id: "so1", number: "SO-1" }, loading: false, error: "", push: () => {}, back: () => {}, canPush: false, depth: 1,
    retry: () => {} }),
}));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
let roots = [];
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(
    <EntityScopeProvider selectedEntity="ent_ksc" entities={[{ id: "ent_ksc", short_name: "KSC" }]}>{el}</EntityScopeProvider>); });
  for (let i = 0; i < 4; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
  return host;
}
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = ""; mockGet.mockReset(); sessionStorage.clear();
});

const ROW = { ref_type: "sales_order", ref_id: "so1", number: "SO-1", title: "Toko A", value: 1000, age_days: 1,
  entity_id: "ent_ksc", action: "Lihat", action_kind: "view" };

test("DeskRowDetail: canOpenFull false → tanpa tombol; true / tanpa prop → ada", async () => {
  await mount(<DeskRowDetail row={ROW} queue={{ id: "q" }} testPrefix="a" onOpenFull={() => {}} canOpenFull={() => false} onClose={() => {}} />);
  expect(q("a-detail-open-full")).toBeNull();
  await mount(<DeskRowDetail row={ROW} queue={{ id: "q" }} testPrefix="b" onOpenFull={() => {}} canOpenFull={() => true} onClose={() => {}} />);
  expect(q("b-detail-open-full")).not.toBeNull();
  await mount(<DeskRowDetail row={ROW} queue={{ id: "q" }} testPrefix="c" onOpenFull={() => {}} onClose={() => {}} />);
  expect(q("c-detail-open-full")).not.toBeNull();
});

test("DocPreviewModal: tujuan tak boleh dibuka → tanpa 'Buka layar penuh'; boleh → ada; di luar penyedia → ada", async () => {
  await mount(<AppNavProvider role="peran_tanpa_menu"><DocPreviewModal target={{ docType: "sales_order", docId: "so1" }} onClose={() => {}} /></AppNavProvider>);
  expect(q("doc-preview-full")).toBeNull();
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = "";
  await mount(<AppNavProvider role="admin"><DocPreviewModal target={{ docType: "sales_order", docId: "so1" }} onClose={() => {}} /></AppNavProvider>);
  expect(q("doc-preview-full")).not.toBeNull();
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = "";
  await mount(<DocPreviewModal target={{ docType: "sales_order", docId: "so1" }} onClose={() => {}} />);
  expect(q("doc-preview-full")).not.toBeNull();
});

async function mejaAdminSales(role) {
  mockGet.mockImplementation((u) => Promise.resolve({ data: String(u).includes("/sales-admin/desk")
    ? { queues: [{ id: "harga_ditolak", label: "Harga ditolak", count: 1, rows: [{ ...ROW }] }], not_my_desk: [] } : [] }));
  await mount(<AppNavProvider role={role}>
    <SalesAdminDesk currentUser={{ role, permissions: { order: ["view", "confirm"] } }} selectedEntity="ent_ksc" />
  </AppNavProvider>);
  const baris = document.body.querySelector('[data-testid*="-row-so1"]');
  await act(async () => { baris.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
  for (let i = 0; i < 3; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
}

test("Meja Admin Sales: peran yang tidak bisa membuka layar Pesanan tidak mendapat 'Buka layar penuh'", async () => {
  await mejaAdminSales("peran_tanpa_menu");
  expect(q("desk-detail")).not.toBeNull();
  expect(q("desk-detail-open-full")).toBeNull();
});

test("Meja Admin Sales: Admin (boleh membuka Pesanan) mendapat 'Buka layar penuh'", async () => {
  await mejaAdminSales("admin");
  expect(q("desk-detail-open-full")).not.toBeNull();
});
