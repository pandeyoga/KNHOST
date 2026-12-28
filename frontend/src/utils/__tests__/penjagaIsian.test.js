// Temuan 3 (tinjauan MEJA-PERAN) — satu pertanyaan "Buang isian?" untuk semua jalan keluar halaman: menu, dokumen, kembali, PT, lokasi, keluar akun, tab HP.
import React, { act, useState } from "react";
import { createRoot } from "react-dom/client";
import FormModal from "../../components/FormModal";
import { FormDiPanelContext } from "../../context/FormDiPanelContext";
import useAppNavigation from "../../hooks/useAppNavigation";
import usePilihanPt from "../../hooks/usePilihanPt";
import { useLocationChoice } from "../../components/LocationScopeBar";
import { adaIsian, tinggalkan } from "../penjagaIsian";

const mockTanya = jest.fn(); const mockToast = jest.fn();
jest.mock("../../services/confirmService", () => ({ __esModule: true, askConfirm: (...a) => mockTanya(...a), default: {} }));
jest.mock("../../hooks/use-toast", () => ({ __esModule: true, toast: (...a) => mockToast(...a) }));
jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api", setActiveEntity: () => {}, setLocationScope: () => {}, setAuthToken: () => {}, default: { get: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } } } }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const PANEL = { kaki: null, galat: null };
let app; let root;
function Aplikasi() {
  const nav = useAppNavigation({ role: "admin", setSidebarOpen: () => {} });
  const pt = usePilihanPt(); const loc = useLocationChoice();
  const [busy, setBusy] = useState(false);
  app = { nav, pt, loc, setBusy };
  return <FormDiPanelContext.Provider value={PANEL}><FormModal open onClose={() => {}} title="Uji" busy={busy}><input data-testid="isian" defaultValue="" /></FormModal></FormDiPanelContext.Provider>;
}
beforeEach(async () => {
  localStorage.clear(); const host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => root.render(<Aplikasi />));
});
afterEach(async () => { await act(async () => root.unmount()); document.body.innerHTML = ""; mockTanya.mockReset(); mockToast.mockReset(); });
const isian = async (v) => act(async () => {
  const el = document.querySelector('[data-testid="isian"]');
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, v); el.dispatchEvent(new Event("input", { bubbles: true }));
});

const JALAN = [
  ["menu", () => app.nav.handleNavSelect("sales-orders", "orders"), () => app.nav.activeView === "orders"],
  ["tautan layar", () => app.nav.navigateTo("orders"), () => app.nav.activeView === "orders"],
  ["dokumen", () => app.nav.openDocument({ view: "orders", focus_id: "so1", focus_type: "sales_order" }), () => app.nav.focusDoc?.focus_id === "so1"],
  ["ganti PT", () => app.pt.onSelectEntity("ent_kanda"), () => app.pt.selectedEntity === "ent_kanda"],
  ["ganti lokasi", () => app.loc.setChoice("wh:1"), () => app.loc.choice === "wh:1"],
];
test.each(JALAN)("%s: tanpa isian langsung; ada isian bertanya; batal = tetap, isian utuh", async (_n, pergi, sampai) => {
  await isian("catatan"); expect(adaIsian()).toBe(true);
  mockTanya.mockResolvedValueOnce(false);
  await act(async () => { pergi(); });
  expect(mockTanya).toHaveBeenCalledWith(expect.objectContaining({ title: "Buang isian?", testId: "buang-isian" }));
  expect(sampai()).toBe(false); expect(document.querySelector('[data-testid="isian"]').value).toBe("catatan");
  mockTanya.mockResolvedValueOnce(true);
  await act(async () => { pergi(); });
  expect(sampai()).toBe(true); expect(mockTanya).toHaveBeenCalledTimes(2);
});
test.each(JALAN)("%s: form yang belum disentuh tidak bertanya", async (_n, pergi, sampai) => {
  await act(async () => { pergi(); });
  expect(mockTanya).not.toHaveBeenCalled(); expect(sampai()).toBe(true);
});
test("dua jalan keluar dari satu ketukan = satu pertanyaan, keduanya dijalankan", async () => {
  await isian("x"); mockTanya.mockResolvedValueOnce(true);
  const a = jest.fn(); const b = jest.fn();
  await act(async () => { expect(tinggalkan(a)).toBe(false); expect(tinggalkan(b)).toBe(false); });
  expect(mockTanya).toHaveBeenCalledTimes(1); expect(a).toHaveBeenCalledTimes(1); expect(b).toHaveBeenCalledTimes(1);
});
test("simpanan sedang dikirim: tidak pindah, diberi tahu, tidak bertanya", async () => {
  await isian("x"); await act(async () => app.setBusy(true));
  const a = jest.fn(); expect(tinggalkan(a)).toBe(false);
  expect(a).not.toHaveBeenCalled(); expect(mockTanya).not.toHaveBeenCalled(); expect(mockToast).toHaveBeenCalled();
});
