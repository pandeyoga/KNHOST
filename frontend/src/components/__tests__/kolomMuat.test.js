/**
 * P1-E (T-1, T-2, T-5) — tabel yang lebih lebar dari tempatnya: kolom kurang penting dilipat (namanya disebut dan bisa dibuka),
 * kolom uang, status, dan Aksi tidak pernah dilipat diam-diam, dan tabel yang masih harus digeser diberi tanda.
 * Lebar ditiru: jsdom tidak menghitung tata letak.
 */
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ResponsiveTable from "../ResponsiveTable";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let host; let root;
const q = (id) => host.querySelector(`[data-testid="${id}"]`);
const tekan = (re) => act(async () => { [...host.querySelectorAll("button")].find((b) => re.test(b.textContent)).click(); });

const LEBAR = { Nomor: 150, Pihak: 240, Pengaju: 180, Menunggu: 120, Catatan: 200, Nilai: 160, Status: 120, Aksi: 150, Jumlah: 90 };
let tempat = 1000;
const asli = {};
const pasang = (nama, get) => { asli[nama] = Object.getOwnPropertyDescriptor(HTMLElement.prototype, nama); Object.defineProperty(HTMLElement.prototype, nama, { configurable: true, get }); };
let susun = {};   // lebar kolom teks sesudah boleh turun baris (kelas `rt-susun`)
const lebarTh = (el) => { const n = (el.textContent || "").trim(); return (el.closest("table")?.classList.contains("rt-susun") && susun[n]) || LEBAR[n] || 0; };

beforeAll(() => {
  pasang("clientWidth", function () { return this.classList.contains("table-container") ? tempat : 0; });
  pasang("scrollWidth", function () { return this.tagName === "TABLE" || this.classList.contains("table-container") ? Math.max(tempat, [...this.querySelectorAll("thead th")].reduce((a, t) => a + lebarTh(t), 0)) : 0; });
  pasang("offsetWidth", function () { return this.tagName === "TH" ? lebarTh(this) : 0; });
});
afterAll(() => Object.entries(asli).forEach(([k, d]) => (d ? Object.defineProperty(HTMLElement.prototype, k, d) : delete HTMLElement.prototype[k])));

const KOLOM = [
  { key: "nomor", header: "Nomor" }, { key: "pihak", header: "Pihak" }, { key: "nilai", header: "Nilai", align: "right", mobile: "amount" },
  { key: "pengaju", header: "Pengaju" }, { key: "menunggu", header: "Menunggu", priority: 1 }, { key: "catatan", header: "Catatan", mobile: "hidden" },
  { key: "status", header: "Status", mobile: "badge" }];
const BARIS = [{ id: "a", nomor: "KSC/1", pihak: "Guangzhou Fashion Textile", nilai: "Rp 2.180.000.000", pengaju: "Ani", menunggu: "2 hari", catatan: "x", status: "Draf" }];
async function pasangTabel(p = {}) {
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<ResponsiveTable testId="t" columns={KOLOM} rows={BARIS} actions={() => <button type="button">Putuskan</button>} {...p} />); });
}
afterEach(async () => { await act(async () => { root.unmount(); }); host.remove(); });
const kepala = () => [...host.querySelectorAll("thead th")].map((h) => h.textContent);

test("muat: semua kolom tampil dan tidak ada keterangan lipat", async () => {
  tempat = 1400; await pasangTabel();
  expect(kepala()).toEqual(["Nomor", "Pihak", "Nilai", "Pengaju", "Menunggu", "Catatan", "Status", "Aksi"]);
  expect(q("t-lipat")).toBeNull();
});

test("tidak muat: kolom kurang penting dilipat, yang dilipat disebut namanya, uang dan status dan Aksi tetap ada", async () => {
  tempat = 900; await pasangTabel();   // 1.320 → harus turun 420: Catatan (200), Pengaju (180), Pihak (240)
  expect(kepala()).toEqual(["Nomor", "Nilai", "Menunggu", "Status", "Aksi"]);
  expect(q("t-lipat").textContent).toContain("Pihak, Pengaju, Catatan");
  expect(host.textContent).toContain("Rp 2.180.000.000");
  expect(host.textContent).toContain("Putuskan");
});

test("kolom yang dilipat bisa dibuka; tabel lalu digeser, kolom Aksi menempel, dan ada tanda geser", async () => {
  tempat = 900; await pasangTabel();
  await tekan(/tampilkan semua/i);
  expect(kepala()).toHaveLength(8);
  expect(q("t-lipat").textContent).toMatch(/geser/i);
  expect(q("t").querySelector("[data-geser]")).not.toBeNull();
  expect(host.querySelector("thead th.rt-actions").className).toContain("rt-sticky");
  await tekan(/ringkas/i);
  expect(kepala()).toHaveLength(5);
});

test("tempat melebar (layar diputar): kolomnya kembali", async () => {
  const amati = []; global.ResizeObserver = class { constructor(f) { amati.push(f); } observe() {} disconnect() {} };
  tempat = 900; await pasangTabel(); expect(kepala()).toHaveLength(5);
  tempat = 1400; await act(async () => { amati.forEach((f) => f()); });
  expect(kepala()).toHaveLength(8);
  delete global.ResizeObserver;
});

test("kolom berisi isian tidak pernah dilipat", async () => {
  tempat = 500;
  await pasangTabel({ columns: [{ key: "nomor", header: "Nomor" }, { key: "pihak", header: "Pihak" }, { key: "jml", header: "Jumlah", render: () => <input aria-label="jml" /> }, { key: "nilai", header: "Nilai", mobile: "amount" }] });
  expect(kepala()).toEqual(["Nomor", "Jumlah", "Nilai", "Aksi"]);
  expect(host.querySelector("[data-geser]")).not.toBeNull();   // masih 550 > 500: digeser, bukan dihilangkan
});

test("masih lebih sesudah dilipat: teks turun baris dulu supaya kolom uang tidak tertutup Aksi; geser hanya jalan terakhir", async () => {
  tempat = 520; susun = { Nomor: 90 };   // tersisa Nomor 150 + Nilai 160 + Status 120 + Aksi 150 = 580 → 520 sesudah nomornya turun baris
  await pasangTabel();
  expect(kepala()).toEqual(["Nomor", "Nilai", "Status", "Aksi"]);
  expect(host.querySelector("table").className).toContain("rt-susun");
  expect(host.querySelector("[data-geser]")).toBeNull();
  susun = {};
});
