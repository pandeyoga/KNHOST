// Sisa C dan D (28 Des 2026) — tombol Kembali perangkat saat "Buang isian?" tampil, dan keluar akun yang bertanya dulu.
import React, { act, useState } from "react";
import { createRoot } from "react-dom/client";
import ConfirmHost from "../../../components/ConfirmHost";
import FormModal from "../../../components/FormModal";
import { FormDiPanelContext } from "../../../context/FormDiPanelContext";
import { tinggalkan } from "../../../utils/penjagaIsian";
import { useSubpageBack } from "../../sales/mobile/subpageBack";
import MobileAccountMenu from "../MobileAccountMenu";
import MobileShell from "../MobileShell";

const mockCabut = jest.fn();
jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api", setLocationScope: () => {}, default: { get: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } } } }));
jest.mock("../../sales/mobile/MobilePwa", () => ({ MobilePushCard: () => null, MobileInstallCard: () => null, syncPushSubscription: () => {}, dropPushSubscription: async () => { mockCabut(); } }));
jest.mock("../../tanya/TanyaMarkdown", () => () => null);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let host; let root;
const PANEL = { kaki: null, galat: null };
const Form = () => <FormDiPanelContext.Provider value={PANEL}><FormModal open onClose={() => {}} title="Uji"><input data-testid="isian" defaultValue="" /></FormModal></FormDiPanelContext.Provider>;
function Isi() {
  const [n, setN] = useState(2);
  useSubpageBack(() => tinggalkan(() => setN((x) => x - 1)), n > 0, n === 2 ? "Rincian" : "Daftar");
  return <div data-testid="langkah" data-n={n}>{n === 2 && <Form />}</div>;
}
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const langkah = () => q("langkah").dataset.n;
async function mount(el) {
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(el); });
}
const isian = () => act(async () => {
  const el = q("isian"); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, "catatan"); el.dispatchEvent(new Event("input", { bubbles: true }));
});
const kembaliHp = () => act(async () => {
  const mundur = new Promise((r) => { window.addEventListener("popstate", r, { once: true }); setTimeout(r, 3000); });
  window.history.back(); await mundur; await new Promise((r) => setTimeout(r, 60));
});
beforeEach(() => {
  localStorage.clear(); window.history.replaceState(null, "", "/"); mockCabut.mockReset(); Element.prototype.scrollTo = () => {};
  window.matchMedia = (m) => ({ matches: /max-width/.test(m), addEventListener() {}, removeEventListener() {} });
});
afterEach(async () => { await act(async () => { root.unmount(); }); document.body.innerHTML = ""; });

test("C · Kembali = bertanya, Kembali lagi = pertanyaannya ditutup dan isian tetap; 'Buang isian' hanya mundur satu langkah", async () => {
  await mount(<><MobileShell user={{ role: "x", permissions: {} }} tabs={[{ id: "a", label: "Meja", icon: () => null, render: () => <Isi /> }]} /><ConfirmHost /></>);
  await isian();
  await kembaliHp(); expect(q("buang-isian")).not.toBeNull(); expect(langkah()).toBe("2");
  await kembaliHp(); expect(q("buang-isian")).toBeNull(); expect(langkah()).toBe("2"); expect(q("isian").value).toBe("catatan");
  await kembaliHp(); await kembaliHp(); await kembaliHp();   // tanya, tutup, tanya
  expect(q("buang-isian")).not.toBeNull();
  await act(async () => { q("buang-isian-confirm").click(); }); await act(async () => { await new Promise((r) => setTimeout(r, 60)); });
  expect(langkah()).toBe("1");
  await kembaliHp(); expect(langkah()).toBe("0");            // tanpa isian: satu tekan satu langkah
});

test("C · tekanan lain selama pertanyaannya tampil tidak ikut dijalankan sesudah 'Buang isian'", async () => {
  await mount(<><Form /><ConfirmHost /></>); await isian();
  const satu = jest.fn(); const susulan = jest.fn();
  await act(async () => { tinggalkan(satu); }); await act(async () => { await new Promise((r) => setTimeout(r, 5)); });
  await act(async () => { tinggalkan(susulan); tinggalkan(susulan); });
  await act(async () => { q("buang-isian-confirm").click(); });
  expect(satu).toHaveBeenCalledTimes(1); expect(susulan).not.toHaveBeenCalled();
});

test("D · Keluar dari HP bertanya dulu; batal = tetap masuk dan pemberitahuannya tidak terputus", async () => {
  const keluar = jest.fn();
  await mount(<><Form /><MobileAccountMenu user={{ role: "x", name: "Rina", permissions: {} }} onLogout={keluar} /><ConfirmHost /></>);
  await isian();
  await act(async () => { q("mobile-logout").click(); });
  expect(q("buang-isian")).not.toBeNull(); expect(mockCabut).not.toHaveBeenCalled(); expect(keluar).not.toHaveBeenCalled();
  await act(async () => { q("buang-isian-cancel").click(); });
  expect(mockCabut).not.toHaveBeenCalled(); expect(keluar).not.toHaveBeenCalled();
  await act(async () => { q("mobile-logout").click(); }); await act(async () => { q("buang-isian-confirm").click(); }); await act(async () => {});
  expect(mockCabut).toHaveBeenCalledTimes(1); expect(keluar).toHaveBeenCalledTimes(1);
});
