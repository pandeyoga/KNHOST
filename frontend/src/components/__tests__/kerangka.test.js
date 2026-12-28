// Des 2026 — kerangka komputer: menu aktif selalu terlihat di bilah sisi (dulu 144 dari 182 layar tidak), judul utuh, bilah atas
// sederhana (satu tombol PT + gudang), menu aktif yang ditekan lagi = muat ulang.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { Sidebar, TopBar } from "../CoreWidgets";
import EntitySwitcher from "../EntitySwitcher";
import { PageHeader } from "../ListPageParts";
import { PageHelpButton, PageHelpProvider, judulPendek } from "../../context/PageHelpContext";
import useMuatUlang, { BATAS_DITINGGAL_MS } from "../../hooks/useMuatUlang";
import { MUAT_ULANG_EVENT } from "../../utils/refreshSignal";
import { ROLE_HOME_REGISTRY, buildNavGroups, buildPaletteEntries, resolveActiveNavId } from "../../config/navigationConfig";

jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api", setLocationScope: () => {},
  default: { get: (u) => Promise.resolve({ data: u.includes("location-scope") ? {
    view: { mode: "all", label: "Semua lokasi", choice: "all" }, home_set: true, home_label: "Woven",
    options: [{ value: "", label: "Lokasi kerja saya", kind: "home" }, { value: "all", label: "Semua lokasi", kind: "all" },
      { value: "wh:w1", label: "Woven", kind: "wh" }] } : { total: 0 } }) } }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let host; let root;
async function mount(el) {
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(el); });
}
beforeEach(() => localStorage.clear());
afterEach(async () => { if (root) await act(async () => { root.unmount(); }); host?.remove(); root = null; jest.restoreAllMocks(); });
const q = (id) => host.querySelector(`[data-testid="${id}"]`);
const klik = (el) => act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); });

test("setiap layar yang boleh dibuka sebuah peran menyorot menu yang ADA di bilah sisi peran itu", () => {
  const hilang = [];
  Object.keys(ROLE_HOME_REGISTRY).forEach((peran) => {
    const ada = new Set(buildNavGroups(peran, { withHeadings: true }).flatMap((g) => (g.type === "group" ? g.items.map((i) => i.id) : [g.id])));
    buildPaletteEntries(peran).filter((e) => !e.tersembunyi).forEach((e) => {   // U04 — menu yang disembunyikan pengaturan memang tidak ada di bilah
      const id = resolveActiveNavId(e.view, "home", peran);
      if (!ada.has(id)) hilang.push(`${peran}: ${e.view} → ${id}`);
    });
  });
  expect(hilang).toEqual([]);
});

test("menu aktif: kelompoknya terbuka dan bilah sisi bergulir sampai terlihat; kaki berisi nama, peran, Keluar", async () => {
  jest.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(300);
  jest.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockReturnValue(30);
  jest.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function kotak() {
    return { top: this.getAttribute("aria-current") === "page" ? 900 : 0 };
  });
  const kelompok = (view, id) => <Sidebar groups={buildNavGroups("admin", { withHeadings: true })} activeView={view} activeNavId={id}
    onSelect={() => {}} onLogout={() => {}} user={{ name: "Budi", role: "admin", email: "b@x" }} />;
  localStorage.setItem("kn_nav_expanded", "[]");                 // semua kelompok tertutup dari kunjungan lalu
  await mount(kelompok("vendor-bills", resolveActiveNavId("vendor-bills", "", "admin")));
  const aktif = host.querySelector('[aria-current="page"]');
  expect(aktif).not.toBeNull();
  expect(q("main-navigation").scrollTop).toBe(900 - (300 - 30) / 2);
  expect(q("user-menu-button").textContent).toContain("Budi");
  expect(q("logout-button").getAttribute("aria-label")).toBe("Keluar");
});

test("bilah atas: judul utuh, jejak tanpa mengulang judul, tanpa tombol muat ulang; pesan sistem di barisnya sendiri", async () => {
  const tutup = jest.fn();
  await mount(<TopBar title="Barang Masuk · Surat Jalan, OCR & Hitung Fisik" crumbs={["Gudang", "Barang Masuk · Surat Jalan, OCR & Hitung Fisik"]}
    notice="Tersimpan" onCloseNotice={tutup} entitySwitcher={<i data-testid="pt" />} notificationCenter={<i data-testid="lonceng" />} />);
  expect(q("page-title").textContent).toBe("Barang Masuk · Surat Jalan, OCR & Hitung Fisik");
  expect(q("breadcrumb").textContent).toBe("Gudang");
  expect(q("refresh-data-button")).toBeNull();
  expect(host.querySelector("header").contains(q("system-notice"))).toBe(false);
  await klik(q("system-notice-cta"));
  expect(tutup).toHaveBeenCalled();
});

test("pemilih PT: satu tombol berisi PT + gudang, satu daftar berisi keduanya; akun satu PT hanya memilih gudang", async () => {
  const pt = jest.fn(); const gudang = jest.fn();
  const data = [{ id: "a", legal_name: "PT Sukacita", short_name: "Sukacita" }, { id: "b", legal_name: "PT Kanda", short_name: "Kanda" }];
  const lokasi = { value: "all", onChange: gudang, entityKey: "a" };
  await mount(<EntitySwitcher entities={data} value="a" onChange={pt} lokasi={lokasi} />);
  expect(q("entity-switcher").textContent).toBe("Sukacita· Semua gudang");
  await klik(q("entity-switcher"));
  await klik(q("location-scope-bar-opt-wh:w1"));
  expect(gudang).toHaveBeenCalledWith("wh:w1");
  await klik(q("entity-switcher")); await klik(q("entity-option-b"));
  expect(pt).toHaveBeenCalledWith("b");
  await act(async () => { root.render(<EntitySwitcher key="k" entities={data} value="a" canSwitch={false} lokasi={lokasi} />); });
  await klik(q("location-scope-bar-trigger"));
  expect(q("entity-option-b")).toBeNull();
  expect(q("location-scope-bar-opt-home").textContent).toContain("Woven");
});

test("muat ulang sendiri: halaman dibuka lagi sesudah ditinggal > 2 menit; sebentar saja tidak", async () => {
  const muat = jest.fn(); const sinyal = jest.fn();
  window.addEventListener(MUAT_ULANG_EVENT, sinyal);
  const Uji = () => { useMuatUlang(muat); return null; };
  await mount(<Uji />);
  let kini = 1000; jest.spyOn(Date, "now").mockImplementation(() => kini);
  const status = jest.spyOn(document, "visibilityState", "get");
  const ganti = (s) => { status.mockReturnValue(s); document.dispatchEvent(new Event("visibilitychange")); };
  ganti("hidden"); kini += 5000; ganti("visible");
  expect(muat).not.toHaveBeenCalled();
  ganti("hidden"); kini += BATAS_DITINGGAL_MS + 1; ganti("visible");
  expect(muat).toHaveBeenCalledTimes(1); expect(sinyal).toHaveBeenCalledTimes(1);
  window.removeEventListener(MUAT_ULANG_EVENT, sinyal);
});

test("judul tidak ditulis dua kali: PageHeader yang judulnya sudah di bilah atas menyisakan aksi, ?-nya pindah ke bilah atas", async () => {
  expect(judulPendek("Barang Masuk · Surat Jalan, OCR & Hitung Fisik")).toBe("Barang Masuk");
  const layar = (judul) => (
    <PageHelpProvider judul={judul}><PageHelpButton />
      <PageHeader title="Kontrabon" subtitle="Satu siklus tukar faktur." testId="kb" actions={<button type="button">Buat</button>} />
    </PageHelpProvider>);
  await mount(layar("Kontrabon · Tukar Faktur Supplier"));
  expect(host.querySelector("h1")).toBeNull();
  expect(q("kb").textContent).toContain("Buat");
  await klik(q("page-help"));
  expect(q("page-help-text").textContent).toBe("Satu siklus tukar faktur.");
  await act(async () => { root.render(layar("Hutang")); });
  expect(host.querySelector("h1").textContent).toContain("Kontrabon");
});
