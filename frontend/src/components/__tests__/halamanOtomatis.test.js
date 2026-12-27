// Daftar di atas 25 baris yang sudah dimuat semua dibagi halaman sendiri, tanpa mengganggu yang lain (T-11, T-18).
import React, { act, useState } from "react";
import { createRoot } from "react-dom/client";
import KNPager from "../KNPager";
import Papan from "../Papan";
import ResponsiveTable from "../ResponsiveTable";
import { adaPager, halamanSesudah } from "../../hooks/useHalamanOtomatis";

let root, host;
const q = (id) => host.querySelector(`[data-testid="${id}"]`);
const gambar = async (ui) => { await act(async () => { root.render(ui); }); };
const klik = async (el) => { await act(async () => { el.click(); }); };
beforeEach(() => { global.IS_REACT_ACT_ENVIRONMENT = true; host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); });
afterEach(async () => { await act(async () => { root.unmount(); }); host.remove(); });

const baris = (n, awalan = "") => Array.from({ length: n }, (_, i) => ({ id: `${awalan}${i + 1}`, nama: `Barang ${awalan}${i + 1}` }));
const KOLOM = [{ key: "no", header: "No", render: (_, i) => i + 1 }, { key: "nama", header: "Nama", mobile: "title" }];
const Tabel = (p) => <ResponsiveTable testId="t" what="barang" mode="table" columns={KOLOM} {...p} />;
const tampil = () => [...host.querySelectorAll("tbody tr")].map((r) => r.getAttribute("data-testid").replace("t-row-", ""));
const info = () => q("t-halaman-info")?.textContent.replace("Menampilkan ", "");
const maju = () => klik(q("t-halaman-next"));

test("26 baris dibagi, 25 baris tidak; nomor baris tetap nomor di seluruh daftar", async () => {
  await gambar(<Tabel rows={baris(25)} />);
  expect(tampil()).toHaveLength(25); expect(q("t-halaman")).toBeNull();
  await gambar(<Tabel rows={baris(60)} />);
  expect(tampil()).toHaveLength(25); expect(info()).toBe("1–25 dari 60 barang");
  await maju(); await maju();
  expect(tampil()).toEqual(baris(60).slice(50).map((r) => r.id));
  expect(host.querySelector("tbody td").textContent).toBe("51");
});

test("yang sudah berhalaman tidak dibagi dua kali", async () => {
  await gambar(<Tabel rows={baris(50)} footer={<div><KNPager page={1} pageSize={50} total={120} onChange={() => {}} testId="srv" /></div>} />);
  expect(tampil()).toHaveLength(50); expect(q("t-halaman")).toBeNull();
  await gambar(<Tabel rows={baris(50)} halaman={false} />);
  expect(tampil()).toHaveLength(50);
  await gambar(<Tabel rows={baris(50)} footer={<p data-testid="jumlah">Total 50</p>} />);   // kaki jumlah bukan pager: tetap ada, tetap semua baris
  expect(tampil()).toHaveLength(25); expect(q("jumlah").textContent).toBe("Total 50");
  expect([adaPager(null), adaPager([<p key="a" />, <KNPager key="b" total={60} pageSize={50} />])]).toEqual([false, true]);
  await gambar(<Tabel rows={baris(36)} footer={<KNPager page={1} pageSize={50} total={36} onChange={() => {}} testId="srv" />} />);   // pager satu halaman tidak tampak
  expect(info()).toBe("1–25 dari 36 barang");
});

test("pilihan di halaman lain tetap terpilih dan jumlahnya tertulis", async () => {
  const Layar = () => {
    const [pilih, setPilih] = useState(new Set());
    const ubah = (id) => setPilih((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
    return <Tabel rows={baris(60)} terpilih={(r) => pilih.has(r.id)} columns={[{ key: "p", header: "", render: (r) => <input type="checkbox" data-testid={`c-${r.id}`} checked={pilih.has(r.id)} onChange={() => ubah(r.id)} /> }, ...KOLOM]} />;
  };
  await gambar(<Layar />);
  expect(q("t-halaman-catatan")).toBeNull();
  await klik(q("c-1")); await klik(q("c-2")); await maju(); await klik(q("c-30"));
  expect(q("t-halaman-catatan").textContent).toBe("3 dipilih, 2 di halaman lain");
  await klik(q("t-halaman-prev"));
  expect([q("c-1").checked, q("c-2").checked, q("c-3").checked]).toEqual([true, true, false]);
});

test("halaman tetap saat disegarkan, bertambah, atau berkurang satu; kembali ke awal saat disaring atau diurutkan", async () => {
  const a = baris(100);
  await gambar(<Tabel rows={a} />); await maju(); await maju();
  await gambar(<Tabel rows={a.map((r) => ({ ...r }))} />); expect(info()).toMatch(/^51–75/);
  await gambar(<Tabel rows={[]} loading />); await gambar(<Tabel rows={a} />); expect(info()).toMatch(/^51–75/);     // dimuat ulang
  await gambar(<Tabel rows={[{ id: "baru", nama: "Baru" }, ...a]} />); expect(info()).toMatch(/^51–75 dari 101/);
  await gambar(<Tabel rows={a.filter((r) => r.id !== "60")} />); expect(info()).toMatch(/^51–75 dari 99/);
  await gambar(<Tabel rows={[...a].reverse()} />); expect(info()).toMatch(/^1–25/);
  await maju(); await gambar(<Tabel rows={a.filter((_, i) => i % 2)} />); expect(info()).toMatch(/^1–25 dari 50/);
  await maju(); await gambar(<Tabel rows={a.slice(0, 5)} />); expect(tampil()).toHaveLength(5);
  await gambar(<Tabel rows={a} />); expect(info()).toMatch(/^1–25/);
  // "Muat berikutnya" di halaman terakhir: lanjut ke baris yang baru datang; di halaman lain tetap.
  const k = (n) => baris(n).map((r) => r.id);
  expect([halamanSesudah(k(200), k(230), 8), halamanSesudah(k(210), k(230), 9), halamanSesudah(k(200), k(230), 3)]).toEqual([9, 9, 3]);
  // Baris terakhir di halaman terakhir dihapus: mundur satu halaman, bukan ke awal.
  expect(halamanSesudah(baris(51).map((r) => r.id), baris(50).map((r) => r.id), 3)).toBe(2);
});

test("baris yang dibuka lewat tautan atau yang rinciannya terbuka membawa halamannya", async () => {
  await gambar(<Tabel rows={baris(80)} rowClassName={(r) => (r.id === "70" ? "row-focus" : "")} />);
  expect(tampil()).toContain("70"); expect(info()).toMatch(/^51–75/);
  await klik(q("t-halaman-prev")); expect(info()).toMatch(/^26–50/);                 // orangnya tetap bisa pindah sesudahnya
  await gambar(<Tabel rows={baris(80)} activeKey="3" />); expect(info()).toMatch(/^1–25/);
  await gambar(<Tabel rows={baris(80)} activeKey="79" />); expect(tampil()).toContain("79");
  await gambar(<Tabel rows={baris(80)} />); expect(tampil()).toContain("79");        // rincian ditutup: tetap di halaman itu
});

test("dicetak = semua baris", async () => {
  await gambar(<Tabel rows={baris(60)} />);
  await act(async () => { window.dispatchEvent(new Event("beforeprint")); }); expect(tampil()).toHaveLength(60);
  await act(async () => { window.dispatchEvent(new Event("afterprint")); }); expect(tampil()).toHaveLength(25);
});

test("tabel isian tidak dibagi; satu baris yang sedang diubah tidak mengubah apa-apa", async () => {
  const isian = (hanya) => [...KOLOM, { key: "qty", header: "Jumlah", render: (r) => (!hanya || r.id === hanya ? <input defaultValue="1" /> : "1") }];
  await gambar(<Tabel rows={baris(60)} columns={isian()} />); expect(tampil()).toHaveLength(60);
  await gambar(<Tabel key="b" rows={baris(60)} columns={isian("4")} />); expect(tampil()).toHaveLength(25);
});

test("papan: sepuluh kartu teratas, sisanya lewat Lihat semua; jumlah di kepala tetap seluruhnya", async () => {
  const isi = (n) => Array.from({ length: n }, (_, i) => <article key={i}>Kartu {i + 1}</article>);
  await gambar(<Papan testId="p" kolom={[{ key: "a", label: "Draf", isi: isi(34) }, { key: "b", label: "Jalan", isi: isi(10) }]} />);
  const [a, b] = [q("p-col-a"), q("p-col-b")];
  expect([a.querySelectorAll("article").length, q("p-col-count-a").textContent, q("p-col-a-semua").textContent]).toEqual([10, "34", "Lihat semua (34)"]);
  expect([b.querySelectorAll("article").length, q("p-col-b-semua")]).toEqual([10, null]);
  await klik(q("p-col-a-semua")); expect(a.querySelectorAll("article")).toHaveLength(34);
  await klik(q("p-col-a-semua")); expect(a.querySelectorAll("article")).toHaveLength(10);
});
