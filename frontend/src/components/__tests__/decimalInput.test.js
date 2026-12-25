// P1-D (X2-A S-4) — isian jumlah menerima koma dan titik, sama hasilnya di peramban berbahasa apa pun.
// Dulu ±110 isian memakai `type="number"`: di peramban berbahasa Inggris koma yang diketik dibuang, jadi "120,5" menjadi 1205.
import React, { act, useState } from "react";
import { createRoot } from "react-dom/client";
import DecimalInput from "../DecimalInput";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let host; let root;
afterEach(async () => { await act(async () => { root.unmount(); }); host.remove(); });
async function pasang(el) {
  host = document.createElement("div"); document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(el); });
}
const q = (id) => host.querySelector(`[data-testid="${id}"]`);
async function tulis(el, nilai) {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
  await act(async () => { setter.call(el, nilai); el.dispatchEvent(new Event("input", { bubbles: true })); });
}
/** Huruf demi huruf; huruf yang ditolak kotak tidak ikut terbawa (seperti papan ketik sungguhan). */
async function ketik(el, teks) {
  for (const huruf of teks) await tulis(el, el.value + huruf);
}
const terkirim = [];
function PegangTeks({ awal = "", ...sisa }) {
  const [v, setV] = useState(awal);
  return (<><DecimalInput data-testid="j" value={v} onChange={(x) => { terkirim.push(x); setV(x); }} {...sisa} />
    <span data-testid="pegang">{String(v)}</span><button data-testid="isi" onClick={() => setV(233.37)} /></>);
}
function PegangAngka() {
  const [v, setV] = useState(0);
  return (<><DecimalInput data-testid="j" value={v} onChange={(x) => setV(Number(x) || 0)} /><span data-testid="pegang">{String(v)}</span></>);
}
beforeEach(() => { terkirim.length = 0; });

describe.each(["en-US", "id-ID"])("peramban berbahasa %s", (bahasa) => {
  beforeEach(() => { Object.defineProperty(window.navigator, "language", { value: bahasa, configurable: true }); });

  test.each([
    ["120,5", 120.5], ["120.5", 120.5], ["1.250,75", 1250.75], ["1,250.75", 1250.75], ["0,5", 0.5], ["75", 75], ["1.250.000", 1250000],
  ])("ketik %s → pemanggil membaca %d lewat Number(), kotak tetap menampilkan yang diketik", async (teks, angka) => {
    await pasang(<PegangTeks />);
    await ketik(q("j"), teks);
    expect(q("j").value).toBe(teks);
    expect(Number(q("pegang").textContent)).toBe(angka);
  });
});

test("isian memakai kotak teks berpapan angka, bukan type=number", async () => {
  await pasang(<PegangTeks />);
  expect(q("j").getAttribute("type")).toBe("text");
  expect(q("j").getAttribute("inputmode")).toBe("decimal");
});

test("nilai dari pemanggil ditulis dengan koma, dan mengubahnya tidak mengacaukan angkanya", async () => {
  await pasang(<PegangTeks awal={233.37} />);
  expect(q("j").value).toBe("233,37");
  await tulis(q("j"), "233,3");
  expect(q("pegang").textContent).toBe("233.3");
  await act(async () => { q("isi").click(); });
  expect(q("j").value).toBe("233,37");
});

test("pemanggil yang memegang angka: koma di ujung tidak hilang saat masih mengetik", async () => {
  await pasang(<PegangAngka />);
  await tulis(q("j"), "");
  await tulis(q("j"), "12");
  await tulis(q("j"), "12,");
  expect(q("j").value).toBe("12,");
  await tulis(q("j"), "12,5");
  expect(q("pegang").textContent).toBe("12.5");
});

test("pemanggil yang menyimpan 0 sebagai kosong tidak menghapus '0,' yang sedang diketik", async () => {
  function NolKosong() {
    const [v, setV] = useState(0);
    return (<><DecimalInput data-testid="j" value={v || ""} onChange={(x) => setV(Number(x) || 0)} /><span data-testid="pegang">{String(v)}</span></>);
  }
  await pasang(<NolKosong />);
  await ketik(q("j"), "0,5");
  expect(q("j").value).toBe("0,5");
  expect(q("pegang").textContent).toBe("0.5");
});

test("dikosongkan lalu diketik lagi: 0 dari pemanggil tidak ikut terbaca", async () => {
  await pasang(<PegangAngka />);
  expect(q("j").value).toBe("0");
  await tulis(q("j"), "");
  expect(q("j").value).toBe("");
  await ketik(q("j"), "7,5");
  expect(q("pegang").textContent).toBe("7.5");
});

test("`rapikan`: pemanggil langsung menerima angka yang dibatasi, kotak menampilkan ketikan sampai ditinggalkan", async () => {
  function Jumlah() {
    const [v, setV] = useState(1);
    return (<><DecimalInput data-testid="j" value={v} rapikan={(t) => Math.max(1, Number(t) || 1)} onChange={setV} /><span data-testid="pegang">{String(v)}</span></>);
  }
  await pasang(<Jumlah />);
  await tulis(q("j"), "");
  expect(q("j").value).toBe("");
  expect(q("pegang").textContent).toBe("1");
  await ketik(q("j"), "120,5");
  expect(q("j").value).toBe("120,5");
  expect(q("pegang").textContent).toBe("120.5");
  await tulis(q("j"), "0,5");
  await act(async () => { q("j").focus(); q("j").blur(); });
  expect(q("j").value).toBe("1");
});

// P1-D — di jendela tambah barang keterangan ini dulu hilang begitu kotaknya ditinggalkan, jadi tombolnya tidak pernah sempat ditekan.
test("`rapikan`: hasil baca tetap ada sesudah kotak ditinggalkan, dan arti yang lain bisa dipilih", async () => {
  function Jumlah() {
    const [v, setV] = useState(1);
    return (<><DecimalInput data-testid="j" value={v} rapikan={(t) => Math.max(1, Number(t) || 1)} onChange={setV} /><span data-testid="pegang">{String(v)}</span></>);
  }
  await pasang(<Jumlah />);
  await act(async () => { q("j").focus(); });
  await tulis(q("j"), "1.400");
  const tekan = new MouseEvent("mousedown", { bubbles: true, cancelable: true });
  await act(async () => { q("j-pecahan").dispatchEvent(tekan); });
  expect(tekan.defaultPrevented).toBe(true);   // kotaknya tidak ditinggalkan oleh tekanan ini
  await act(async () => { q("j").blur(); });
  expect(q("j-terbaca").textContent).toContain("= 1.400");
  expect(q("j-terbaca").className).toContain("kn-terbaca");   // turun ke baris sendiri (styles/components.css)
  await act(async () => { q("j-pecahan").click(); });
  expect(q("j").value).toBe("1,4");
  expect(q("pegang").textContent).toBe("1.4");
});

test("huruf dan simbol lain diabaikan; dikosongkan = teks kosong", async () => {
  await pasang(<PegangTeks />);
  await ketik(q("j"), "12a5x");
  expect(q("j").value).toBe("125");
  await tulis(q("j"), "");
  expect(terkirim.at(-1)).toBe("");
});

// X2-A S-4c — dulu "1.400,5" yang diketik menjadi 1,4005 dan "1.400" menjadi 1,4 (tersimpan sebagai permintaan restock 1,4 kg).
test("titik = ribuan; yang bisa dua arti ditulis terbaca berapa, dan arti yang lain satu ketukan", async () => {
  await pasang(<PegangTeks suffix="kg" />);
  await ketik(q("j"), "1.400");
  expect(q("pegang").textContent).toBe("1400");
  expect(q("j-terbaca").textContent).toContain("= 1.400 kg");
  await act(async () => { q("j-pecahan").click(); });
  expect(q("j").value).toBe("1,4");
  expect(q("pegang").textContent).toBe("1.4");
  expect(q("j-terbaca")).toBeNull();
  await tulis(q("j"), "1.400,5");
  expect(q("pegang").textContent).toBe("1400.5");
  expect(q("j-terbaca")).toBeNull();
});

test("papan angka HP yang hanya punya titik: 60.5 dan 1.400.5 dibaca pecahan, hasil bacanya ditulis", async () => {
  await pasang(<PegangTeks />);
  await ketik(q("j"), "60.5");
  expect(q("pegang").textContent).toBe("60.5");
  expect(q("j-terbaca").textContent).toBe("= 60,5");
  await tulis(q("j"), "");
  await ketik(q("j"), "1.400.5");
  expect(q("pegang").textContent).toBe("1400.5");
  expect(q("j-terbaca").textContent).toBe("= 1.400,5");
});

test.each([["1.400,5 kg", "1400.5"], ["1,400.50", "1400.5"], ["1 400,5", "1400.5"], ["1.400,5\t", "1400.5"], ["1.250.000", "1250000"]])(
  "tempel dari Excel %p", async (teks, baku) => {
    await pasang(<PegangTeks />);
    await tulis(q("j"), teks);
    expect(q("pegang").textContent).toBe(baku);
  });

test("tulisan yang tidak masuk akal tidak dikirim sebagai angka, dan alasannya tampil", async () => {
  await pasang(<PegangTeks awal={5} />);
  await tulis(q("j"), "1.40,5");
  expect(terkirim.at(-1)).toBe("");
  expect(q("j").getAttribute("aria-invalid")).toBe("true");
  expect(q("j-belum-terbaca").textContent).toContain("1.400,5");
});

test("pecahan tiga angka dikirim sebagai teks yang tidak bisa terbaca ribuan", async () => {
  await pasang(<PegangTeks />);
  await ketik(q("j"), "45,125");
  expect(terkirim.at(-1)).toBe("45.1250");
  expect(q("j").value).toBe("45,125");
});

test("nilai dari server tampil berkelompok; selama diisi titiknya dilepas supaya menghapus satu angka tetap ribuan", async () => {
  await pasang(<PegangTeks awal={1400.5} />);
  expect(q("j").value).toBe("1.400,5");
  await act(async () => { q("j").focus(); });
  expect(q("j").value).toBe("1400,5");
  expect([q("j").selectionStart, q("j").selectionEnd]).toEqual([0, 6]);   // pindah dengan Tab lalu mengetik = mengganti
  await tulis(q("j"), "1400");
  await act(async () => { q("j").blur(); });
  expect(q("j").value).toBe("1.400");
  await act(async () => { q("j").focus(); });
  await tulis(q("j"), q("j").value.slice(0, -1));
  expect(q("pegang").textContent).toBe("140");
});

test("di bawah paling sedikit atau di atas paling banyak = bingkai merah", async () => {
  await pasang(<PegangTeks min={1} max={10} />);
  await tulis(q("j"), "0,5");
  expect(q("j").getAttribute("aria-invalid")).toBe("true");
  await tulis(q("j"), "5,5");
  expect(q("j").getAttribute("aria-invalid")).toBeNull();
  await tulis(q("j"), "10,5");
  expect(q("j").getAttribute("aria-invalid")).toBe("true");
});
