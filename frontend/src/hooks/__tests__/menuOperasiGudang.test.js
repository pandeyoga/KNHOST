// STOK-1 — menu Operasi Gudang ditekan tanpa menyebut tab. Tab "stok" dan "roll" sudah pindah ke Stok Barang: tautan lamanya diteruskan sekali,
// tidak pernah diingat sebagai tab terakhir, jadi menunya selalu membuka Operasi Gudang.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import useAppNavigation from "../useAppNavigation";
import OperationsView from "../../features/wms/OperationsView";
import { AppNavProvider } from "../../context/AppNavContext";
import { setAccessContext } from "../../config/roles";

jest.mock("../../services/apiClient", () => ({ __esModule: true, default: { get: jest.fn(), defaults: { headers: { common: {} } } }, API: "/api", setLocationScope: () => {} }));
jest.mock("../../features/wms/TransferManagement", () => () => <p>isi-pindah-gudang</p>);
jest.mock("../../features/wms/StockOpnameTab", () => () => <p>isi-opname</p>);
jest.mock("../../features/wms/MutasiStok", () => () => <p>isi-mutasi</p>);
jest.mock("../../features/wms/WmsHealthDashboard", () => () => <p>isi-kesehatan</p>);
jest.mock("../../features/wms/MenungguKeputusan", () => () => null);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const IZIN = { wms: ["view", "scan"], inventory: ["view", "cycle_count"], product: ["view"], transfer: ["view"] };
let nav; let host; let root;
function Aplikasi({ user }) {
  nav = useAppNavigation({ role: user.role, setSidebarOpen: () => {} });
  return (
    <AppNavProvider role={user.role} onNavigateTo={nav.navigateTo}>
      <b>{nav.activeView}</b>
      {nav.activeView === "operations" && <OperationsView data={{}} user={user} defaultTab={nav.wmsInitialTab} focusDoc={nav.focusDoc} onClearFocus={() => nav.setFocusDoc(null)} />}
    </AppNavProvider>
  );
}
async function masuk(role) {
  require("../../services/apiClient").default.get.mockImplementation(() => Promise.resolve({ data: {} }));
  const user = { id: "u1", role, permissions: IZIN };
  localStorage.setItem("kn_user", JSON.stringify(user)); setAccessContext(user);
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<Aplikasi user={user} />); });
}
const buka = (f) => act(async () => { f(); });
const layar = () => host.querySelector("b").textContent;
const isi = () => host.querySelector("p")?.textContent;
beforeEach(() => localStorage.clear());
afterEach(async () => { await act(async () => { root?.unmount(); }); host?.remove(); setAccessContext(null); });

test.each(["warehouse", "admin", "manager", "warehouse_admin"])("%s: menu Operasi Gudang tetap di Operasi Gudang, dan semua tabnya bisa dibuka", async (role) => {
  await masuk(role);
  await buka(() => nav.handleNavSelect("wms-operations", "operations"));      // yang dikirim Sidebar
  expect([layar(), isi()]).toEqual(["operations", "isi-pindah-gudang"]);
  for (const [tab, harus] of [["cycle", "isi-opname"], ["mutasi", "isi-mutasi"], ["health", "isi-kesehatan"]]) {
    await buka(() => host.querySelector(`[data-testid="wms-tab-${tab}"]`).click());
    expect([layar(), isi()]).toEqual(["operations", harus]);
  }
});

test("halaman awal staf gudang: Operasi Gudang, bukan Stok", async () => {
  await masuk("warehouse");
  expect([layar(), isi()]).toEqual(["operations", "isi-pindah-gudang"]);
  await buka(() => nav.navigateTo("home"));
  expect(layar()).toBe("operations");
});

test("tautan lama ke tab Stok dan Roll diteruskan sekali; sesudahnya menunya tetap membuka Operasi Gudang", async () => {
  await masuk("warehouse");
  for (const [bukaan, tujuan] of [[() => nav.navigateTo("operations", { tab: "stok" }), "inventory-board"], [() => nav.navigateTo("operations", { tab: "roll" }), "stock-rolls"],
    [() => nav.navigateTo("operations", { preset: { tab: "stok" } }), "inventory-board"],
    [() => nav.openDocument({ view: "operations", tab: "roll", focus_type: "inventory_roll", focus_id: "r1" }), "stock-rolls"]]) {
    await buka(bukaan);
    expect(layar()).toBe(tujuan);
    expect(nav.activeNavId).toBe("stock-atp");
    await buka(() => nav.handleNavSelect("wms-operations", "operations"));
    expect([layar(), isi()]).toEqual(["operations", "isi-pindah-gudang"]);
  }
  await buka(() => nav.navigateTo("operations", { tab: "cycle" }));
  expect([layar(), isi()]).toEqual(["operations", "isi-opname"]);
});
