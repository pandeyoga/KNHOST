// P1-E butir 4 — K-1: ketukan pertama dari halaman awal yang berupa layar bersama membuka layar yang ditekan (bukan tab aplikasi
// HP); dijaga di satu pintu navigasi. Q-2: kelompok menu (hub) selalu dialihkan ke layar pertama yang boleh dibuka.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import fs from "fs";
import path from "path";
import useAppNavigation from "../useAppNavigation";
import useTampilanHp from "../useTampilanHp";
import { setAccessContext } from "../../config/roles";
import { HUB_TABS, resolveDeepLinkTarget } from "../../config/navigationConfig";
import { LAYAR_HP } from "../../features/mobile/layarHp";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const SEMUA = Object.fromEntries(["cash", "ar_receipt", "approval", "ai", "design_request", "rnd", "qc", "md_quality", "inspection", "sales_return", "vendor_bill", "journal"].map((m) => [m, ["*"]]));
let nav; let hp; let host; let root;
function Aplikasi({ user }) {
  nav = useAppNavigation({ role: user.role, setSidebarOpen: () => {}, onPindah: () => hp.pindah() });
  hp = useTampilanHp({ user, rolesVersion: 1, activeView: nav.activeView, activeNavId: nav.activeNavId, handleNavSelect: nav.handleNavSelect });
  return <p>{hp.tampilApp ? "aplikasi" : nav.activeView}</p>;
}
async function masuk(role) {
  const user = { id: "u1", role, permissions: SEMUA };
  localStorage.setItem("kn_user", JSON.stringify(user)); setAccessContext(user);
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<Aplikasi user={user} />); });
}
const tampil = () => host.textContent;
beforeEach(() => { localStorage.clear(); window.matchMedia = (m) => ({ matches: /max-width/.test(m), addEventListener() {}, removeEventListener() {} }); });
afterEach(async () => { await act(async () => { root?.unmount(); }); host?.remove(); setAccessContext(null); });

test.each([["finance", "cash-holdings"], ["designer", "rnd-designs"]])("%s: ketukan pertama membuka layar yang ditekan", async (role, view) => {
  await masuk(role);
  const awal = tampil(); expect(awal).not.toBe("aplikasi");
  await act(async () => { nav.navigateTo(view); }); expect(tampil()).toBe(view);
  await act(async () => { nav.openDocument({ view, focus_type: "x", focus_id: "1" }); }); expect(tampil()).toBe(view);
});

test("tab aplikasi HP tetap membuka aplikasinya, dan Tanya dari alamat tetap di tabnya", async () => {
  await masuk("finance");
  await act(async () => { hp.pilihTab({ id: "queue" }); }); expect(tampil()).toBe("aplikasi");
  await act(async () => { hp.bukaLayar("cash-bank", "cash-holdings"); }); expect(tampil()).toBe("cash-holdings");
  await act(async () => { root.unmount(); }); host.remove();
  await masuk("finance");
  await act(async () => { hp.bukaDariAlamat("tanya-kn", "tanya-kn"); }); expect(tampil()).toBe("aplikasi");
});

test("App memasang penanda pindah di pintu navigasi", () => {
  const app = fs.readFileSync(path.join(__dirname, "../../App.js"), "utf8");
  expect(app).toMatch(/useAppNavigation\(\{[^}]*onPindah: \(\) => hp\.pindah\(\)/);
});

test("kelompok menu dialihkan ke layar pertama yang boleh dibuka, bukan halaman kosong", async () => {
  await masuk("qc");
  await act(async () => { nav.handleNavSelect("quality-hub", "quality-hub", undefined, { lengkap: true }); });
  expect(["qc-inspection", "inspections"]).toContain(nav.activeView);
});

test("setiap layar HP menunjuk layar yang benar-benar ada, atau kelompok yang punya isi", () => {
  const router = fs.readFileSync(path.join(__dirname, "../../AppViewRouter.jsx"), "utf8");
  const ada = new Set([...router.matchAll(/activeView\s*===\s*"([\w-]+)"/g)].map((m) => m[1]));
  [...router.matchAll(/\[([^\]]*)\]\.includes\(activeView\)/g)].forEach((m) => [...m[1].matchAll(/"([\w-]+)"/g)].forEach((x) => ada.add(x[1])));
  LAYAR_HP.forEach((l) => expect([l.id, l.view, ada.has(l.view) || (HUB_TABS[l.view] || []).some((t) => !t.hidden && ada.has(t.view))]).toEqual([l.id, l.view, true]));
  Object.keys(HUB_TABS).forEach((h) => { const t = resolveDeepLinkTarget(h, "admin"); if (t) expect([h, ada.has(t.view)]).toEqual([h, true]); });
});
