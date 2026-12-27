// T-27, T-28, T-33, T-38 — satu bentuk kosong untuk semua daftar: kepala tabel tetap ada, ikon, satu kalimat, dan tombol tindakannya.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { Plus } from "lucide-react";
import EmptyState, { pisahKalimat } from "../EmptyState";
import ListToolbar from "../ListToolbar";
import ResponsiveTable from "../ResponsiveTable";

let root, host;
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const gambar = async (ui) => { await act(async () => { root.render(ui); }); };
beforeEach(() => { global.IS_REACT_ACT_ENVIRONMENT = true; host = document.createElement("main"); host.id = "main-content"; document.body.appendChild(host); root = createRoot(host); });
afterEach(async () => { await act(async () => { root.unmount(); }); host.remove(); });

const KOLOM = [{ key: "nomor", header: "Nomor" }];
const Tabel = (p) => <ResponsiveTable testId="t" columns={KOLOM} rows={[]} what="retur" mode="table" {...p} />;
const bentuk = () => { const e = host.querySelector(".kn-empty"); return { ikon: !!e.querySelector(".kn-empty-icon svg"), judul: e.querySelector(".kn-empty-title").textContent.trim(), ket: e.querySelector(".kn-empty-text")?.textContent, tombol: [...e.querySelectorAll("button")].map((b) => b.textContent) }; };

test("kalimat pertama ditebalkan, sisanya menjadi penjelasan; teksnya tetap utuh saat dibaca", async () => {
  expect(pisahKalimat("Belum ada retur.")).toEqual(["Belum ada retur.", undefined]);
  expect(pisahKalimat("Nilai Rp 1.500.000 belum ada.")).toEqual(["Nilai Rp 1.500.000 belum ada.", undefined]);
  await gambar(<Tabel empty="Belum ada biaya masuk. Buat dari PO yang barangnya sudah diterima." />);
  expect(bentuk()).toEqual({ ikon: true, judul: "Belum ada biaya masuk.", ket: "Buat dari PO yang barangnya sudah diterima.", tombol: [] });
  expect(q("t-empty").textContent).toBe("Belum ada biaya masuk. Buat dari PO yang barangnya sudah diterima.");
  expect(host.querySelectorAll("thead th")).toHaveLength(1);   // kepala tabel tetap ada
});

test("teks, bungkus buatan layar, objek, dan EmptyState berakhir di bentuk yang sama", async () => {
  const sama = { ikon: true, judul: "Belum ada retur.", ket: undefined, tombol: [] };
  for (const empty of ["Belum ada retur.", <span data-testid="x">Belum ada retur.</span>, <p className="py-4" data-testid="x">Belum ada {"retur"}.</p>, { testId: "x", title: "Belum ada retur." }, <EmptyState compact testId="x" title="Belum ada retur." />, undefined]) {
    await gambar(<Tabel empty={empty} />);
    expect(bentuk()).toEqual(sama);
    expect(host.querySelector(".kn-empty-compact")).toBeNull();
    if (empty && typeof empty === "object") expect(q("x")).not.toBeNull();   // nama uji milik layar tidak hilang
  }
});

test("saringan tidak menemukan apa pun: bukan 'belum ada', dan ada tombol reset", async () => {
  const reset = jest.fn();
  await gambar(<Tabel filtered onReset={reset} empty={<EmptyState title="Belum ada retur." text="Dibuat dari pesanan." />} />);
  expect(bentuk().judul).toBe("Tidak ada retur yang cocok dengan saringan.");
  await act(async () => { host.querySelector(".kn-empty button").click(); });
  expect(reset).toHaveBeenCalledTimes(1);
});

describe("tombol di pesan kosong = tombol buat di bilah layar yang sama", () => {
  const Layar = ({ mati, tulisan = "Buat retur", ...p }) => (
    <div><ListToolbar actions={<button className="primary-button" disabled={mati} onClick={p.buat}>{tulisan}</button>} /><Tabel empty="Belum ada retur." {...p} /></div>);

  test("ditekan = tombol bilahnya yang ditekan", async () => {
    const buat = jest.fn();
    await gambar(<Layar buat={buat} />);
    expect(bentuk().tombol).toEqual(["Buat retur"]);
    await act(async () => { host.querySelector(".kn-empty button").click(); });
    expect(buat).toHaveBeenCalledTimes(1);
  });

  test("tombol berikon tambah tanpa kata kerja ditulis lengkap", async () => {
    await gambar(<Layar tulisan="Kampanye baru" />); expect(bentuk().tombol).toEqual(["Kampanye baru"]);
    await gambar(<Layar tulisan={<><Plus size={16} />Rekening</>} />); expect(bentuk().tombol).toEqual(["Tambah rekening"]);
  });

  test("tidak ada bila tombolnya mati, bukan tombol buat, sedang disaring, atau diminta tidak", async () => {
    await gambar(<Layar mati />); expect(bentuk().tombol).toEqual([]);
    await gambar(<Layar tulisan="Tampilkan" />); expect(bentuk().tombol).toEqual([]);
    await gambar(<Layar filtered />); expect(bentuk().tombol).toEqual([]);
    await gambar(<Layar aksiKosong={false} />); expect(bentuk().tombol).toEqual([]);
  });

  test("tombol milik daftar lain dan tombol di jendela tidak dipinjam", async () => {
    await gambar(<div><Layar /><ResponsiveTable testId="dua" columns={KOLOM} rows={[]} mode="table" empty="Belum ada kiriman." /></div>);
    expect(q("dua").querySelectorAll("button")).toHaveLength(0);
    await gambar(<div role="dialog"><Layar /></div>); expect(bentuk().tombol).toEqual([]);
  });
});
