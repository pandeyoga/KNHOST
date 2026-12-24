// Des 2026 (audit UI: 71 dari 71 form kehilangan isian) — Esc, klik luar, tombol tutup, Batal, dan Kembali di HP pada form yang
// SUDAH DIISI bertanya "Buang isian?"; form yang belum disentuh langsung tertutup.
import React, { act, useState } from "react";
import { createRoot } from "react-dom/client";
import FormModal from "../FormModal";
import ConfirmHost from "../ConfirmHost";
import DetailModal from "../DetailModal";
import { createPortal } from "react-dom";
import { jumlahLangkah } from "@/utils/riwayatKembali";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
Element.prototype.scrollIntoView = Element.prototype.scrollIntoView || (() => {});

let host; let root;
async function mount(el) {
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<>{el}<ConfirmHost /></>); });
}
afterEach(async () => { await act(async () => { root.unmount(); }); host.remove(); delete window.matchMedia; });
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const klik = (el) => act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
const esc = () => act(async () => { document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); });
const klikLuar = (el) => act(async () => {
  el.dispatchEvent(new MouseEvent("pointerdown", { bubbles: true }));
  el.dispatchEvent(new MouseEvent("click", { bubbles: true }));
});
const ketik = (el, v) => act(async () => {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, v);
  el.dispatchEvent(new Event("input", { bubbles: true }));
});
const tunggu = (ms = 30) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
function layar(lebar) {
  window.matchMedia = (query) => {
    const m = /max-width:\s*(\d+)px/.exec(query);
    return { matches: m ? lebar <= Number(m[1]) : false, addEventListener() {}, removeEventListener() {} };
  };
}

/** Tiruan dropdown ber-portal (KNSelect/tanggal): pemicu di dalam form, daftar pilihannya di <body>. */
function PilihPortal({ value, onChange }) {
  const [buka, setBuka] = useState(false);
  return (
    <>
      <button type="button" role="combobox" aria-expanded={buka} data-testid="kota" data-kn-empty={value ? undefined : "true"}
        onClick={() => setBuka(true)}>{value || "Pilih kota"}</button>
      {buka && createPortal(<button type="button" data-testid="kota-option-smg"
        onClick={() => { onChange("Semarang"); setBuka(false); }}>Semarang</button>, document.body)}
    </>
  );
}

const tutup = jest.fn();
beforeEach(() => tutup.mockReset());
function Contoh({ awal = "", telat, cari = false, ...rest }) {
  const [buka, setBuka] = useState(true);
  const [nama, setNama] = useState(awal);
  const [kota, setKota] = useState("");
  const [kata, setKata] = useState("");
  React.useEffect(() => { if (telat) { const t = setTimeout(() => setNama(telat), 10); return () => clearTimeout(t); } return undefined; }, [telat]);
  return (
    <FormModal open={buka} title="Pelanggan" testId="f" onClose={() => { tutup(); setBuka(false); }} onSubmit={() => {}} {...rest}>
      {cari && <div className="search-box"><input data-testid="cari" value={kata} onChange={(e) => setKata(e.target.value)} /></div>}
      <input data-testid="nama" value={nama} onChange={(e) => setNama(e.target.value)} />
      <PilihPortal value={kota} onChange={setKota} />
    </FormModal>
  );
}

test.each([["Esc", () => esc()], ["klik luar", () => klikLuar(q("f-overlay"))], ["tombol tutup", () => klik(q("f-close"))],
  ["Batal", () => klik(q("f-cancel"))]])("form belum disentuh: %s langsung menutup", async (_n, aksi) => {
  await mount(<Contoh awal="Toko A" telat="Toko B" />);
  await tunggu(80);                                  // data datang belakangan bukan perubahan pengguna
  await aksi();
  expect(tutup).toHaveBeenCalledTimes(1);
  expect(q("buang-isian")).toBeNull();
});

test.each([["Esc", () => esc()], ["klik luar", () => klikLuar(q("f-overlay"))], ["tombol tutup", () => klik(q("f-close"))],
  ["Batal", () => klik(q("f-cancel"))]])("form sudah diisi: %s bertanya dulu; 'Lanjut mengisi' mempertahankan isian", async (_n, aksi) => {
  await mount(<Contoh />);
  await ketik(q("nama"), "Toko Kain");
  await aksi();
  expect(tutup).not.toHaveBeenCalled();
  expect(document.body.textContent).toMatch(/Buang isian\?/);
  await klik(q("buang-isian-cancel"));
  await tunggu();
  expect(tutup).not.toHaveBeenCalled();
  expect(q("nama").value).toBe("Toko Kain");
  await aksi();
  await klik(q("buang-isian-confirm"));
  await tunggu();
  expect(tutup).toHaveBeenCalledTimes(1);
});

test("pilihan dari daftar (di luar kartu form) ikut dihitung sebagai isian", async () => {
  await mount(<Contoh />);
  await klik(q("kota"));
  await klik(q("kota-option-smg"));
  await tunggu();
  await klik(q("f-close"));
  expect(tutup).not.toHaveBeenCalled();
  expect(q("buang-isian-confirm")).not.toBeNull();
  await klik(q("buang-isian-cancel"));
  await tunggu();
});

test("isian yang dikembalikan ke nilai semula, dan kotak cari di dalam form, tidak dianggap isian", async () => {
  await mount(<Contoh awal="Toko A" cari />);
  await tunggu(80);
  await ketik(q("nama"), "Toko AB");
  await ketik(q("nama"), "Toko A");
  await ketik(q("cari"), "benang");
  await klik(q("f-close"));
  expect(tutup).toHaveBeenCalledTimes(1);
});

test("`dirty` dari layar menang; sedang menyimpan tidak bisa ditutup; footer fungsi menerima `tutup` yang bertanya", async () => {
  await mount(<Contoh dirty footer={({ tutup: t }) => <button type="button" data-testid="batalku" onClick={t}>Batal</button>} />);
  await klik(q("batalku"));
  expect(q("buang-isian-confirm")).not.toBeNull();
  await klik(q("buang-isian-cancel"));
  await act(async () => { root.render(<><Contoh key="b" busy /><ConfirmHost /></>); });
  await esc(); await klik(q("f-close"));
  expect(tutup).not.toHaveBeenCalled();
});

test("HP: Kembali menutup lapisan teratas saja; form berisi bertanya; di komputer riwayat tidak diubah", async () => {
  layar(1366);
  const awal = window.history.length;
  await mount(<Contoh />);
  expect(window.history.length).toBe(awal);
  await act(async () => { root.unmount(); }); host.remove();

  layar(390);
  const tutupRinci = jest.fn();
  await mount(<><DetailModal onClose={tutupRinci} testId="rinci"><p>Rincian</p></DetailModal><Contoh /></>);
  expect(jumlahLangkah()).toBe(2);
  await ketik(q("nama"), "Toko Kain");
  await act(async () => { window.history.back(); });
  await tunggu(60);
  expect(q("buang-isian-confirm")).not.toBeNull();       // bertanya, belum tertutup
  expect(tutup).not.toHaveBeenCalled();
  await act(async () => { window.history.back(); });       // Kembali saat ditanya = lanjut mengisi
  await tunggu(60);
  expect(q("buang-isian-confirm")).toBeNull();
  expect(q("f")).not.toBeNull();
  await klik(q("f-close")); await klik(q("buang-isian-confirm")); await tunggu();
  expect(tutup).toHaveBeenCalledTimes(1);
  expect(tutupRinci).not.toHaveBeenCalled();
  await act(async () => { window.history.back(); });
  await tunggu(60);
  expect(tutupRinci).toHaveBeenCalledTimes(1);
});

test("pilihan bawaan yang diisi sistem sesudah data dimuat bukan isian pengguna: menutup tidak bertanya", async () => {
  function Bawaan() {
    const [v, setV] = useState("");
    React.useEffect(() => { const t = setTimeout(() => setV("campur"), 10); return () => clearTimeout(t); }, []);
    // Pustaka pilihan mengabari pilihan aslinya (tersembunyi) lewat `change` setiap kali nilainya berganti, juga oleh sistem.
    React.useEffect(() => { if (v) q("asli").dispatchEvent(new Event("change", { bubbles: true })); }, [v]);
    return <FormModal open title="Karung" testId="f" onClose={tutup} onSubmit={() => {}}><button type="button" role="combobox" aria-expanded="false" aria-controls="x">{v}</button><select aria-hidden="true" data-testid="asli" value={v} onChange={() => {}}><option value="" /><option value="campur">Campur</option></select></FormModal>;
  }
  await mount(<Bawaan />); await tunggu(60);
  await klik(q("f-cancel")); expect(q("buang-isian-confirm")).toBeNull(); expect(tutup).toHaveBeenCalledTimes(1);
});
