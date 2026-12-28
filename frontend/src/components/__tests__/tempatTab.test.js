// U09 / T-42 (INV-UI-14) — satu aturan tab: pindah isi halaman = bilah putih paling atas; tab kedua = kepala kartu isinya.
import { act } from "react";
import { createRoot } from "react-dom/client";
import HubTabs from "../HubTabs";
import PageTabs from "../PageTabs";
import { StatusTabs } from "../ListControls";
import MobileShell from "../../features/mobile/MobileShell";

global.IS_REACT_ACT_ENVIRONMENT = true;
let akar, host;
beforeEach(() => { host = document.createElement("div"); document.body.appendChild(host); akar = createRoot(host); });
afterEach(async () => { await act(async () => akar.unmount()); host.remove(); });
const gambar = (x) => act(async () => { akar.render(x); });
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const DUA = [{ key: "a", label: "Satu" }, { key: "b", label: "Dua" }];
const HUB = [{ view: "x", label: "Layar X" }, { view: "y", label: "Layar Y" }];
const Halaman = ({ hub, children }) => <main id="main-content"><HubTabs hubId="h" tabs={hub} activeView="x" onSelect={() => {}} />{children}</main>;
const Isi = () => <div style={{ display: "grid", rowGap: "12px" }}><div data-testid="angka" /><PageTabs testId="t" tabs={DUA} value="a" onChange={() => {}} aksi={<button data-testid="buat">Buat</button>} /><div data-testid="isi" /></div>;
const sebelum = (a, b) => Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);

test("layar tanpa tab menu: tabnya mengisi bilah atas, di atas kartu angka, bentuknya sama dengan tab menu", async () => {
  await gambar(<Halaman><Isi /></Halaman>);
  const bilah = q("t");
  expect([bilah.closest(".hub-tabs-wrap") !== null, bilah.classList.contains("hub-tabs"), sebelum(bilah, q("angka"))]).toEqual([true, true, true]);
  expect(q("buat").closest(".hub-tabs-wrap")).not.toBeNull();   // tombolnya di bilah yang sama
});

test("layar dengan tab menu: tab kedua di tempatnya sebagai kepala kartu, dengan jarak pembungkusnya", async () => {
  await gambar(<Halaman hub={HUB}><Isi /></Halaman>);
  const kartu = q("t").parentElement;
  expect([kartu.classList.contains("kn-tab-kartu"), kartu.style.getPropertyValue("--jarak"), sebelum(q("angka"), kartu)]).toEqual([true, "12px", true]);
  expect(document.querySelectorAll(".hub-tabs-wrap [role=tablist]")).toHaveLength(0);
});

test("tab menu datang belakangan (izin dari server): tab layar pindah sendiri, tidak hilang", async () => {
  await gambar(<Halaman><Isi /></Halaman>);
  await gambar(<Halaman hub={HUB}><Isi /></Halaman>);
  expect(q("t").closest(".kn-tab-kartu")).not.toBeNull();
  await gambar(<Halaman><Isi /></Halaman>);
  expect(q("t").closest(".hub-tabs-wrap")).not.toBeNull();
});

test("dua tab di satu layar: yang pertama di atas, yang kedua kepala kartu; layar ditutup melepas tempatnya", async () => {
  const Dua = () => <><PageTabs testId="t1" tabs={DUA} value="a" /><PageTabs testId="t2" tabs={DUA} value="a" /></>;
  await gambar(<Halaman><Dua key="1" /></Halaman>);
  expect([q("t1").closest(".hub-tabs-wrap") !== null, q("t2").closest(".kn-tab-kartu") !== null]).toEqual([true, true]);
  await gambar(<Halaman><Isi key="2" /></Halaman>);
  expect(q("t").closest(".hub-tabs-wrap")).not.toBeNull();
});

test("di jendela dan di dalam kartu: tetap di tempatnya, walau bilah atas kosong", async () => {
  await gambar(<Halaman><div role="dialog"><PageTabs testId="j" tabs={DUA} value="a" /></div><section className="section-card"><PageTabs testId="k" tabs={DUA} value="a" /></section></Halaman>);
  expect(["j", "k"].map((x) => q(x).closest(".hub-tabs-wrap, .kn-tab-kartu"))).toEqual([null, null]);
});

test("satu tab saja = tidak ada bilah; StatusTabs memakai bilah yang sama", async () => {
  await gambar(<Halaman><PageTabs testId="t" tabs={[DUA[0]]} value="a" /></Halaman>);
  expect([q("t"), document.querySelector(".hub-tabs-wrap").innerHTML]).toEqual([null, ""]);
  await gambar(<Halaman><StatusTabs testIdPrefix="s" tabs={DUA} value="b" onChange={() => {}} /></Halaman>);
  expect([q("s-bar").closest(".hub-tabs-wrap") !== null, q("s-b").getAttribute("aria-selected")]).toEqual([true, "true"]);
});

test("aplikasi HP: tab layar duduk di bilah putih di bawah kepala MobileShell", async () => {
  await gambar(<MobileShell user={{ role: "sales", permissions: {} }} tabs={[{ id: "a", label: "A", icon: () => null, render: () => <Isi /> }]} />);
  expect(q("t").closest(".m-main > .hub-tabs-wrap")).not.toBeNull();
  expect(sebelum(q("t"), q("angka"))).toBe(true);
});
