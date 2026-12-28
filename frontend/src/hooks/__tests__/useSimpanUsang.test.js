// P1-C — simpanan orang lain tidak tertimpa diam-diam: formulir mengirim hanya isian yang berubah beserta nilai yang dilihat, dan
// ketikan tidak hilang saat ditolak.
import React, { act, useState } from "react";
import { createRoot } from "react-dom/client";
import FormModal from "@/components/FormModal";
import useSimpanUsang from "@/hooks/useSimpanUsang";
import { bentrokDari, isianBerubah, TAK_TAMPIL } from "@/utils/simpanUsang";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
Element.prototype.scrollIntoView = Element.prototype.scrollIntoView || (() => {});
let host; let root;
afterEach(async () => { if (root) await act(async () => { root.unmount(); }); host?.remove(); root = null; });
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const klik = (el) => act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
const ketik = (el, v) => act(async () => {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, v);
  el.dispatchEvent(new Event("input", { bubbles: true }));
});

const DOK = { id: "s1", termin: "NET30", harga: 1000, catatan: null };
const isiDari = (d) => ({ termin: d.termin || "", harga: String(d.harga ?? ""), catatan: d.catatan || "" });
const badan = (f) => ({ ...f, harga: Number(f.harga) || 0 });
const USANG = { response: { status: 409, data: { detail: { code: "ISIAN_USANG", message: "Harga sudah diubah Budi (10.15 WIB, 25/12) sejak layar ini dibuka.",
  isian: [{ field: "harga", label: "Harga", oleh: "Budi", pada: "10.15 WIB, 25/12" }], terkini: { harga: 1200 } } } } };

function Form({ kirim }) {
  const [f, setF] = useState(() => isiDari(DOK));
  const [error, setError] = useState("");
  const usang = useSimpanUsang(DOK, { isiDari, badan, terapkan: (p) => setF((x) => ({ ...x, ...p })) });
  const simpan = async () => { try { await kirim(usang.susun(f)); } catch (e) { if (!usang.tangkap(e)) setError("galat lain"); } };
  return (
    <FormModal open onClose={() => {}} title="Uji" testId="uji" onSubmit={simpan} error={error} usang={usang}>
      <input data-testid="harga" value={f.harga} onChange={(e) => setF({ ...f, harga: e.target.value })} />
      <input data-testid="catatan" value={f.catatan} onChange={(e) => setF({ ...f, catatan: e.target.value })} />
    </FormModal>
  );
}
async function pasang(kirim) {
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<Form kirim={kirim} />); });
}

test("hanya isian yang berubah yang dikirim, dengan nilai yang dilihat", () => {
  const { isi, dilihat, ada } = isianBerubah(badan({ ...isiDari(DOK), catatan: "x" }), badan(isiDari(DOK)), DOK);
  expect([isi, dilihat, ada]).toEqual([{ catatan: "x" }, { catatan: null }, true]);
  expect(isianBerubah(badan(isiDari(DOK)), badan(isiDari(DOK)), DOK).ada).toBe(false);
});

test("nilai yang tidak tampil tidak dikirim balik sebagai penanda", () => {
  const dok = { harga: "••••", biaya: [{ label: "Celup", jumlah: "••••" }] };
  const { isi, dilihat } = isianBerubah({ harga: "••••", biaya: [{ label: "Celup A" }] }, { harga: "••••", biaya: [{ label: "Celup" }] }, dok);
  expect(isi).toEqual({ biaya: [{ label: "Celup A" }] });
  expect(dilihat).toEqual({ biaya: [{ label: "Celup", jumlah: TAK_TAMPIL }] });
});

test("daftar pilihan tanpa urutan; daftar berurut yang dipindah ikut terkirim", () => {
  const dok = { tahap: ["tenun", "celup"], jenis: ["a", "b"] };
  const kini = { tahap: ["celup", "tenun"], jenis: ["b", "a"] };
  expect(isianBerubah(kini, dok, dok).ada).toBe(false);
  expect(isianBerubah(kini, dok, dok, ["tahap"])).toEqual({ isi: { tahap: ["celup", "tenun"] }, dilihat: { tahap: ["tenun", "celup"] }, ada: true });
});

test("galat lain bukan bentrok", () => {
  expect(bentrokDari({ response: { data: { detail: { code: "PENANDA_KURANG", message: "x" } } } })).toBeNull();
  expect(bentrokDari(new Error("jaringan"))).toBeNull();
});

test("ditolak: ketikan tetap ada; tetap isian saya → simpan berikutnya memakai nilai terbaru sebagai yang dilihat", async () => {
  const kiriman = [];
  await pasang(async (x) => { kiriman.push(x); if (kiriman.length === 1) throw USANG; });
  await ketik(q("harga"), "900"); await ketik(q("catatan"), "titip");
  await klik(q("uji-submit"));
  expect(q("uji-isian").textContent).toContain("diubah Budi");
  expect(q("uji-terkini-harga").textContent).toContain("1.200");
  expect([q("harga").value, q("catatan").value]).toEqual(["900", "titip"]);
  await klik(q("uji-tetap"));
  expect(q("uji-isian")).toBeNull();
  await klik(q("uji-submit"));
  expect(kiriman[1].isi).toEqual({ harga: 900, catatan: "titip" });
  expect(kiriman[1].dilihat).toEqual({ harga: 1200, catatan: null });
});

test("pakai nilai terbaru: hanya isian yang bentrok yang diganti", async () => {
  const kiriman = [];
  await pasang(async (x) => { kiriman.push(x); if (kiriman.length === 1) throw USANG; });
  await ketik(q("harga"), "900"); await ketik(q("catatan"), "titip");
  await klik(q("uji-submit")); await klik(q("uji-terbaru"));
  expect([q("harga").value, q("catatan").value]).toEqual(["1200", "titip"]);
  await klik(q("uji-submit"));
  expect(kiriman[1].isi).toEqual({ catatan: "titip" });
});

test("layar di belakangnya segar selagi formulir terbuka: isian yang tidak disentuh tidak ikut terkirim (dan mengembalikan simpanan orang lain)", async () => {
  const kirim = jest.fn();
  function Layar({ dok, kunci }) {
    const [f, setF] = useState(() => isiDari(dok));   // seperti `useSaatBuka`: diisi sekali saat dibuka
    const usang = useSimpanUsang(dok, { isiDari, badan, kunci });
    return (<>
      <input data-testid="harga" value={f.harga} onChange={(e) => setF({ ...f, harga: e.target.value })} />
      <button data-testid="simpan" onClick={() => kirim(usang.susun(f))}>Simpan</button></>);
  }
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  const gambar = (dok, kunci) => act(async () => { root.render(<Layar dok={dok} kunci={kunci} />); });
  await gambar(DOK);
  await ketik(q("harga"), "1500");
  await gambar({ ...DOK, harga: 1200, termin: "NET60" });   // orang lain menyimpan, daftarnya segar sendiri
  await klik(q("simpan"));
  expect(kirim).toHaveBeenLastCalledWith({ isi: { harga: 1500 }, dilihat: { harga: 1000 }, ada: true });
  // Laci yang tetap terpasang: dibuka lagi = acuannya dokumen yang terbaru.
  await gambar({ ...DOK, harga: 1200 }, false);
  await gambar({ ...DOK, harga: 1200 }, "s1");
  await klik(q("simpan"));
  expect(kirim).toHaveBeenLastCalledWith({ isi: { harga: 1500 }, dilihat: { harga: 1200 }, ada: true });
});
