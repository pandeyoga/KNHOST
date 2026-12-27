// Yang kecil-kecil dari laporan pola 28 Des: judul tidak diulang jejaknya, baris yang bisa ditekan bertanda, stok 0 tidak merah,
// dan persen di kalimat lama memakai koma.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { jejakTanpaJudul } from "../CoreWidgets";
import ResponsiveTable from "../ResponsiveTable";
import StockFigures from "../StockFigures";
import { formatDesimalInText } from "../../utils/formatters";

let root, host;
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const gambar = async (ui) => { await act(async () => { root.render(ui); }); };
beforeEach(() => { global.IS_REACT_ACT_ENVIRONMENT = true; host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); });
afterEach(async () => { await act(async () => { root.unmount(); }); host.remove(); });

test("jejak menu tidak mengulang judulnya, juga bila hanya satu tingkat atau judulnya berketerangan", () => {
  expect(jejakTanpaJudul(["Kotak Kerja"], "Kotak Kerja")).toEqual([]);
  expect(jejakTanpaJudul(["Penjualan", "Pesanan Sample"], "Pesanan Sample (SOS)")).toEqual(["Penjualan"]);
  expect(jejakTanpaJudul(["SDM", "Penggajian", "Komponen Gaji"], "Penggajian")).toEqual(["SDM"]);
  expect(jejakTanpaJudul(["Penjualan", "Pesanan Khusus"], "Pesanan khusus")).toEqual(["Penjualan"]);
  expect(jejakTanpaJudul(["R&D"], "Laporan R&D")).toEqual(["R&D"]);
  expect(jejakTanpaJudul(["Stok"], "Stok & ATP")).toEqual(["Stok"]);
  expect(jejakTanpaJudul([], "Beranda")).toEqual([]);
});

test("baris yang bisa ditekan: nomor atau namanya bertanda; tabel baca saja tidak", async () => {
  const kolom = [{ key: "pilih", header: "" }, { key: "tgl", header: "Tanggal", mobile: "field" }, { key: "nomor", header: "Nomor", mobile: "subtitle" }, { key: "nama", header: "Nama", mobile: "title" }];
  const rows = [{ id: "1", tgl: "1 Des", nomor: "RT-1", nama: "Toko A" }];
  await gambar(<ResponsiveTable testId="t" mode="table" columns={kolom} rows={rows} onRowClick={() => {}} />);
  expect([...host.querySelectorAll("td.rt-buka")].map((x) => x.textContent)).toEqual(["RT-1"]);
  await gambar(<ResponsiveTable testId="t" mode="table" columns={kolom} rows={rows} />);
  expect(host.querySelectorAll("td.rt-buka")).toHaveLength(0);
});

test("stok 0 di PT ini tidak merah; kata Habis merah hanya bila seluruh grup kosong", async () => {
  await gambar(<StockFigures testId="s" showState unit="yard" local={{ qty: 0, rolls: 0 }} global={{ qty: 62, rolls: 2 }} />);
  expect(q("s").innerHTML).not.toMatch(/danger/);
  await gambar(<StockFigures testId="s" showState unit="yard" local={{ qty: 0, rolls: 0 }} global={{ qty: 0, rolls: 0 }} />);
  expect(q("s-local").innerHTML).not.toMatch(/danger/);
  expect(q("s-state").className).toMatch(/danger/);
});

test("pecahan bertitik di kalimat lama", () => {
  expect(formatDesimalInText("Hasil kurang 55.00% dari estimasi, batas 7.25%")).toBe("Hasil kurang 55% dari estimasi, batas 7,25%");
  expect(formatDesimalInText("Rp 1.500.000 (12%) v1.2.30%")).toBe("Rp 1.500.000 (12%) v1.2.30%");
  expect(formatDesimalInText("(34.92 vs 77.6 kg), 1.500 yard, 23 Des 17.16 m2")).toBe("(34,92 vs 77,6 kg), 1.500 yard, 23 Des 17.16 m2");
  expect(formatDesimalInText(null)).toBeNull();
});
