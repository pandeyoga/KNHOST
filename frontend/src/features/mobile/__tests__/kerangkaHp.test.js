// Des 2026 — kerangka HP: tab bawah dari izin lewat konfigurasi, kepala = nama layar, Kembali = layar sebelumnya, dan semua
// menu komputer punya pintu di "Lainnya".
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import MobileShell from "../MobileShell";
import MobileAppSwitch from "../MobileAppSwitch";
import { menuLengkap } from "../MenuHp";
import { KATALOG_TAB_HP, TAB_PER_HALAMAN_AWAL, susunTab, tabHp } from "../mobileTabs";
import { useSubpageBack, useSubhalaman } from "../../sales/mobile/subpageBack";
import { setAccessContext } from "../../../config/roles";
import { ROLE_HOME_REGISTRY, buildPaletteEntries } from "../../../config/navigationConfig";

jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api", setLocationScope: () => {},
  default: { get: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } } } }));
jest.mock("../../sales/mobile/MobilePwa", () => ({ MobilePushCard: () => null, MobileInstallCard: () => null,
  syncPushSubscription: () => {}, dropPushSubscription: async () => {} }));

jest.mock("../../tanya/TanyaMarkdown", () => () => null);   // react-markdown = ESM, tidak bisa dimuat jest

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let host; let root;
async function mount(el) {
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(el); });
}
beforeEach(() => {
  localStorage.clear(); window.history.replaceState(null, "", "/");
  window.matchMedia = (m) => ({ matches: /max-width/.test(m), addEventListener() {}, removeEventListener() {} });
  Element.prototype.scrollTo = () => {};
});
afterEach(async () => { if (root) await act(async () => { root.unmount(); }); host?.remove(); root = null; setAccessContext(null); });
const q = (id) => host.querySelector(`[data-testid="${id}"]`);
const klik = (id) => act(async () => { q(id).click(); });
const judul = () => q("mobile-appbar-title").textContent;
// menunggu kejadian mundurnya sendiri, bukan jeda tetap (mesin sibuk bisa lebih lambat dari jeda itu)
const kembaliHp = () => act(async () => {
  const mundur = new Promise((r) => { window.addEventListener("popstate", r, { once: true }); setTimeout(r, 3000); });
  window.history.back(); await mundur; await new Promise((r) => setTimeout(r, 60));
});
const label = (u) => tabHp(u).map((t) => t.label);

test("tab bawah tiap peran = rancangan yang disetujui", () => {
  const semua = Object.fromEntries(["product", "order", "wms", "logistics", "ai", "approval", "price_approval"].map((m) => [m, ["*"]]));
  const uji = {
    warehouse: ["Masuk", "Keluar", "Pindai", "Stok"], warehouse_admin: ["Meja", "Masuk", "Keluar", "Pindai"],
    driver: ["Hari ini", "Semua"], sales: ["Beranda", "Katalog", "Keranjang", "Pesanan"], sales_admin: ["Meja", "Katalog", "Keranjang", "Pesanan"],
    md: ["Meja", "Sample", "Desain", "Produk"], finance: ["Hari ini", "Uang masuk", "Persetujuan", "Tanya"],
    manager: ["Persetujuan", "Ringkas", "Pesanan", "Tanya"], admin: ["Persetujuan", "Ringkas", "Pesanan", "Tanya"],
  };
  Object.entries(uji).forEach(([role, tab]) => expect([role, label({ role, permissions: semua })]).toEqual([role, tab]));
  expect(label({ role: "designer", permissions: {} })).toEqual(["Permintaan saya", "Galeri"]);
  expect(label({ role: "sample_admin", permissions: {} })).toEqual(["Meja sample", "Pelanggan", "Pengiriman"]);
});

test("tab disusun dari IZIN: izin dicabut → tabnya hilang; pemeriksa mutu tanpa hak kedatangan tidak melihat tab itu", () => {
  expect(label({ role: "sales", permissions: { product: ["view"], order: ["view"] } })).toEqual(["Beranda", "Katalog", "Pesanan"]);
  expect(label({ role: "manager", permissions: {} })).not.toContain("Persetujuan");
  const layar = { returns: ["qc"], inspections: ["qc", "rnd"], "quality-hub": ["qc", "rnd"], "returns-hub": ["qc", "rnd"], "qc-inspection": ["qc"] };
  const qc = { role: "qc", permissions: { qc: ["view"] }, view_resources: layar, hidden_views: [] };
  setAccessContext(qc); expect(label(qc)).toEqual(["Kedatangan", "SPK", "Pindai", "Retur"]);
  const mutu = { role: "md_quality", permissions: { rnd: ["view"] }, view_resources: { ...layar, returns: ["qc", "rnd"] }, hidden_views: ["qc-inspection"] };
  setAccessContext(mutu); expect(label(mutu)).toEqual(["SPK", "Retur"]);
  setAccessContext(null);
  // Akun pemutus di aplikasi umum yang tab bawaannya tanpa Persetujuan tetap punya pintunya.
  expect(label({ role: "sample_admin", permissions: { approval: ["view"] } })).toContain("Persetujuan");
});

test("konfigurasi tab sah: tiap nama ada di katalog, layar bersama terdaftar, ≤ 4 tab kerja", () => {
  const layar = new Set(buildPaletteEntries("admin").map((e) => e.view));
  Object.entries(TAB_PER_HALAMAN_AWAL).forEach(([awal, urut]) => {
    expect(urut.length).toBeLessThanOrEqual(4);
    urut.forEach((t) => expect([awal, !!KATALOG_TAB_HP[t.id || t]]).toEqual([awal, true]));
  });
  Object.values(KATALOG_TAB_HP).filter((t) => t.buka).forEach((t) => expect([t.buka.view, layar.has(t.buka.view)]).toEqual([t.buka.view, true]));
});

test("semua menu yang boleh dibuka di komputer punya pintu di Lainnya, tanpa nama kelompok kembar", () => {
  Object.keys(ROLE_HOME_REGISTRY).forEach((role) => {
    const g = menuLengkap(role);
    const pintu = new Set(g.flatMap((x) => x.items.map((m) => m.view)));
    expect([role, buildPaletteEntries(role).filter((e) => !e.aliasOf && !e.tersembunyi && !pintu.has(e.view)).map((e) => e.view)]).toEqual([role, []]);
    expect(new Set(g.map((x) => x.id)).size).toBe(g.length);
  });
});

function Rincian({ onBack }) { useSubpageBack(onBack, true, "SO-0007"); return <p data-testid="rincian" />; }
function Isi() {
  const [sub, setSub] = React.useState(false); const [rinci, setRinci] = React.useState(false);
  useSubhalaman("Dasbor Pesanan", () => setSub(false), sub);
  if (!sub) return <button type="button" data-testid="buka-sub" onClick={() => setSub(true)}>x</button>;
  return rinci ? <Rincian onBack={() => setRinci(false)} /> : <button type="button" data-testid="buka-rinci" onClick={() => setRinci(true)}>y</button>;
}
const SALES = { role: "sales", name: "Sari", permissions: { product: ["view"], order: ["view", "create"] } };
const app = (props) => (
  <MobileShell user={SALES} tabs={susunTab(SALES, { home: { render: () => <p data-testid="beranda" /> }, orders: { render: () => <Isi /> } })} {...props} />);

test("kepala = nama layar; panah & tombol Kembali HP menutup rincian, lalu subhalaman, lalu tab sebelumnya", async () => {
  await mount(app());
  expect(judul()).toBe("Beranda"); expect(q("mobile-sub-back")).toBeNull();
  await klik("mobile-tab-btn-orders"); await klik("buka-sub"); await klik("buka-rinci");
  expect(judul()).toBe("SO-0007");
  await kembaliHp(); expect(judul()).toBe("Dasbor Pesanan"); expect(q("buka-rinci")).not.toBeNull();
  await klik("mobile-sub-back"); expect(judul()).toBe("Pesanan");
  await klik("buka-sub"); await kembaliHp(); expect(judul()).toBe("Pesanan");
  await kembaliHp(); expect(judul()).toBe("Beranda");
});

test("tab yang sedang aktif ditekan lagi → kembali ke halaman utamanya; tab layar bersama membuka layarnya", async () => {
  const buka = jest.fn();
  await mount(app({ onOpenFull: buka }));
  await klik("mobile-tab-btn-orders"); await klik("buka-sub"); await klik("mobile-tab-btn-orders");
  expect(q("buka-sub")).not.toBeNull();
  await act(async () => { root.unmount(); }); host.remove();
  const g = { role: "warehouse", permissions: { wms: ["view"] } };
  await mount(<MobileShell user={g} onOpenFull={buka} tabs={susunTab(g, { inbound: { render: () => <p data-testid="masuk" /> } })} />);
  await klik("mobile-tab-btn-stok");
  expect(buka).toHaveBeenCalledWith("stock-atp", "inventory-board", undefined);   // STOK-1 — layar Stok
  expect(q("masuk")).not.toBeNull();
});

test("Lainnya: kotak cari menemukan menu komputer dan layar HP; kosong punya satu jalan keluar", async () => {
  const buka = jest.fn();
  await mount(app({ onOpenFull: buka }));
  await klik("mobile-tab-btn-more");
  const cari = q("menu-hp-cari");
  const ketik = (v) => act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(cari, v); cari.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await ketik("jejak dok");
  const baris = q("menu-hp-hasil").querySelectorAll("button");
  expect(baris.length).toBe(1);
  await act(async () => { baris[0].click(); });
  expect(buka).toHaveBeenCalledWith("document-center", "doc-trace", undefined);
  await ketik("zzz"); await klik("menu-hp-kosong-action");
  expect(cari.value).toBe("");
});

test("pemilih aplikasi meneruskan tab yang diminta: Lainnya dari layar bersama membuka Lainnya, dan tab yang tampil dicatat", async () => {
  const catat = jest.fn();
  await mount(<MobileAppSwitch user={{ role: "driver", name: "Sopir", permissions: { logistics: ["view"] } }} initialTab="more" onTabHp={catat} onOpenFull={() => {}} />);
  expect(judul()).toBe("Lainnya");
  expect(q("menu-hp-cari")).not.toBeNull();
  expect(catat).toHaveBeenCalledWith("more");
});
