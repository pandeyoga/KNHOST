/**
 * G1-F (tinjauan P1, K2) — jawaban yang diputar ulang tidak boleh ditulis "dicatat" biasa di form yang dibuka baru.
 * Kejadian tinjauan: simpan kwitansi → jaringan putus (server sudah mencatat) → form ditutup → toko membayar lagi jumlah
 * yang sama → layar menulis "dicatat", padahal itu kwitansi yang pertama. Uang kedua hilang tanpa jejak.
 * Server tiruan di bawah meniru `backend/idempotency.py`: satu kunci = satu dokumen, kunci sama = jawaban lama diputar.
 */
import fs from "fs";
import path from "path";
import { act, useState } from "react";
import { createRoot } from "react-dom/client";
import axios from "axios";
import { setActiveEntity } from "../../services/apiClient";
import useIntentKey from "../../hooks/useIntentKey";
import ConfirmHost from "../../components/ConfirmHost";
import { Toaster } from "../../components/ui/toaster";
import { bayarBerurutan, makeBatchKeys } from "../finance/ap/apPartyApi";
import { terimaKarung } from "../inventory/bs/bsApi";
import { apiErrorText } from "../../utils/apiError";
import { moneyPost, moneyPut } from "../../utils/moneyRequest";
import { offlinePost, pending, syncQueue } from "../../utils/offlineQueue";

jest.mock("../../components/KNSelect", () => ({ __esModule: true, default: () => null, KNSelect: () => null }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let dok; let rekam; let putus; let masuk; const asli = axios.defaults.adapter;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = () => document.body.textContent;
const tunggu = async (n = 12) => { for (let i = 0; i < n; i += 1) await act(async () => { await new Promise((r) => { setTimeout(r, 0); }); }); };   // eslint-disable-line no-await-in-loop
const klik = async (el) => { await act(async () => { el.click(); }); await tunggu(); };
let akar = [];
async function pasang(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); akar.push(root);
  await act(async () => root.render(el));
  return () => act(async () => { root.unmount(); });
}
beforeEach(async () => {
  sessionStorage.clear(); localStorage.clear(); setActiveEntity("ent_ksc");
  dok = []; rekam = new Map(); putus = 0; masuk = [];
  axios.defaults.adapter = async (config) => {
    const kunci = config.headers["Idempotency-Key"];
    masuk.push({ kunci, url: config.url, metode: config.method, data: config.data, otomatis: config.headers["X-Idempotency-Auto"] });
    if (putus === "mati") throw Object.assign(new Error("Network Error"), { code: "ERR_NETWORK", config });
    const lama = rekam.get(kunci);
    const d = lama || { id: `arc_${dok.length + 1}`, number: `KSC/KW-${dok.length + 1}`, isi: config.data };
    if (!lama) { rekam.set(kunci, d); dok.push(d); }
    if (putus > 0) { putus -= 1; throw Object.assign(new Error("Network Error"), { code: "ERR_NETWORK", config }); }
    const ket = { number: d.number, label: "Kwitansi Pelanggan", at: "2026-12-24T03:32:00+00:00", batal: false,
      link: { view: "collection-worklist", focus_type: "ar_receipt", focus_id: d.id, number: d.number } };
    return { data: d, status: 200, statusText: "OK", config, headers: lama
      ? { "x-idempotent-replay": "true", "x-idempotent-doc": encodeURIComponent(JSON.stringify(ket)) } : {} };
  };
  await pasang(<><ConfirmHost /><Toaster /></>);
});
afterEach(async () => {
  if (q("putar-ulang-cancel")) await klik(q("putar-ulang-cancel"));   // antrean dialog milik modul: yang terbuka menahan uji berikutnya
  for (const r of akar) await act(async () => r.unmount());   // eslint-disable-line no-await-in-loop
  akar = []; document.body.innerHTML = "";
});
afterAll(() => { axios.defaults.adapter = asli; });

const ISI = { customer_id: "c1", amount: 1000000 };
/** Form bayar: `url`/`kirim` bisa diganti; hasil dan galatnya tampil seperti di layar asli. */
function Form({ url = "/api/ar-receipts", kirim, isi = ISI, niat }) {
  const sendiri = useIntentKey("kwitansi"); const intent = niat || sendiri;
  const [pesan, setPesan] = useState(""); const [sibuk, setSibuk] = useState(false);
  const simpan = async () => {
    setSibuk(true);
    try { const r = await intent.send(isi, (k) => (kirim || ((key) => moneyPost(url, isi, key)))(k)); setPesan(`Kwitansi ${r.data.number} dicatat`); }
    catch (e) { setPesan(`GALAT ${apiErrorText(e)}`); } finally { setSibuk(false); }
  };
  return <div role="dialog"><button type="button" data-testid="simpan" disabled={sibuk} onClick={simpan}>Simpan</button><p data-testid="pesan">{pesan}</p></div>;
}
/** Bayar pertama: server mencatat, jawabannya hilang, form ditutup. */
async function bayarHilang(props = {}) {
  const tutup = await pasang(<Form {...props} />);
  putus = 1; await klik(q("simpan"));
  expect(q("pesan").textContent).toMatch(/GALAT/);
  await tutup();
}

test("form dibuka baru + jawaban diputar ulang: bertanya menyebut nomor dan jam, belum menulis 'dicatat'", async () => {
  await bayarHilang();
  await pasang(<Form />); await klik(q("simpan"));
  expect(teks()).toContain("Pembayaran ini sudah tercatat sebagai KSC/KW-1 pukul 10.32 WIB");
  expect(teks()).toContain("Buka yang sudah ada"); expect(teks()).toContain("Ini pembayaran lain");
  expect(q("pesan").textContent).toBe("");   // form belum mengaku apa pun
  await klik(q("putar-ulang-choice-lain"));
  expect(dok.map((d) => d.number)).toEqual(["KSC/KW-1", "KSC/KW-2"]);
  expect(q("pesan").textContent).toBe("Kwitansi KSC/KW-2 dicatat");
  expect(dok[1].isi).toBe(dok[0].isi);
});

test("tekan ulang di form yang sama: tanpa pertanyaan, tetap satu kwitansi", async () => {
  await pasang(<Form />);
  putus = 2; await klik(q("simpan")); await klik(q("simpan")); await klik(q("simpan"));
  expect(q("putar-ulang")).toBeNull(); expect(dok).toHaveLength(1);
  expect(q("pesan").textContent).toBe("Kwitansi KSC/KW-1 dicatat");
});

test("form yang kuncinya dipegang layar induk (modal dibuka lagi): tetap bertanya", async () => {
  function Induk() {
    const niat = useIntentKey("induk"); const [buka, setBuka] = useState(true);
    return <><button type="button" data-testid="buka" onClick={() => setBuka((v) => !v)}>buka</button>{buka && <Form niat={niat} />}</>;
  }
  await pasang(<Induk />);
  putus = 1; await klik(q("simpan")); await klik(q("buka")); await klik(q("buka")); await klik(q("simpan"));
  expect(teks()).toContain("sudah tercatat sebagai KSC/KW-1");
});

test("'Ini pembayaran lain' yang terputus lagi: ditekan ulang tetap satu, dibuka baru bertanya tentang yang kedua", async () => {
  await bayarHilang();
  const tutup = await pasang(<Form />); await klik(q("simpan"));
  putus = 1; await klik(q("putar-ulang-choice-lain"));
  expect(dok).toHaveLength(2); expect(q("pesan").textContent).toMatch(/GALAT/);
  putus = 1; await klik(q("simpan"));   // ditekan lagi di form yang sama, terputus lagi
  expect(q("putar-ulang")).toBeNull(); expect(dok).toHaveLength(2);
  await tutup();
  await pasang(<Form />); await klik(q("simpan"));
  expect(teks()).toContain("sudah tercatat sebagai KSC/KW-2"); expect(dok).toHaveLength(2);
});

test("'Buka yang sudah ada': tidak menulis 'dicatat', dokumennya dibuka, tidak ada yang tercatat lagi", async () => {
  const dibuka = []; const dengar = (e) => dibuka.push(e.detail); window.addEventListener("kn-buka-dokumen", dengar);
  await bayarHilang();
  await pasang(<Form />); await klik(q("simpan")); await klik(q("putar-ulang-choice-buka"));
  window.removeEventListener("kn-buka-dokumen", dengar);
  expect(dok).toHaveLength(1); expect(dibuka).toEqual([{ link: expect.objectContaining({ view: "collection-worklist", focus_id: "arc_1" }) }]);
  expect(q("pesan").textContent).not.toMatch(/dicatat$/); expect(teks()).toContain("KSC/KW-1 sudah tercatat pukul 10.32 WIB");
  await klik(q("simpan")); expect(q("putar-ulang")).not.toBeNull();   // belum diputuskan sebagai pembayaran lain → bertanya lagi
});

test("ditutup tanpa memilih: kembali ke form dengan keterangan, bukan antre dan bukan 'dicatat'", async () => {
  await bayarHilang();
  await pasang(<Form />); await klik(q("simpan")); await klik(q("putar-ulang-cancel"));
  expect(q("pesan").textContent).toMatch(/^GALAT .*sudah tercatat sebagai KSC\/KW-1/); expect(dok).toHaveLength(1);
  // Jalur HP menerima galat yang sama; ia bukan "sinyal putus", jadi tidak boleh masuk antrean diam-diam.
  let galat; await act(async () => { offlinePost("/api/ar-receipts", ISI, { idempotencyKey: masuk[1].kunci, label: "x" }).catch((e) => { galat = e; }); });
  await tunggu(); await klik(q("putar-ulang-cancel"));
  expect(galat.code).toBe("SUDAH_TERCATAT"); expect(pending()).toEqual([]); expect(dok).toHaveLength(1);
});

test("aksi sekali-jadi (setujui) dari panel yang dibuka lagi: tanpa pertanyaan, tetapi diberi tahu", async () => {
  await bayarHilang({ url: "/api/vendor-bills/vb1/approve" });
  await pasang(<Form url="/api/vendor-bills/vb1/approve" />); await klik(q("simpan"));
  expect(q("putar-ulang")).toBeNull(); expect(dok).toHaveLength(1);
  expect(teks()).toContain("sudah tersimpan pukul 10.32 WIB");
});

test("ubah data (PUT) dari form yang dibuka baru: benar-benar disimpan, bukan memutar jawaban lama", async () => {
  const kirim = (k) => moneyPut("/api/bank-accounts/ba1", ISI, k);
  await bayarHilang({ kirim });
  await pasang(<Form kirim={kirim} />); await klik(q("simpan"));
  expect(q("putar-ulang")).toBeNull(); expect(dok).toHaveLength(2);
});

test("bayar banyak dari layar yang dibuka baru: bertanya per tagihan; bukan pembayaran → kalimatnya 'data'", async () => {
  const items = [{ bill: { bill_id: "b1", bill_number: "VB-1", outstanding: 9 }, amount: 9 }];
  const jalankan = () => bayarBerurutan({ items, base: { method: "transfer" }, keys: makeBatchKeys("vb"), post: moneyPost, api: "/api" });
  putus = 1; expect((await jalankan())[0].ok).toBe(false);
  let hasil; await act(async () => { jalankan().then((r) => { hasil = r; }); }); await tunggu();
  expect(teks()).toContain("Pembayaran ini sudah tercatat"); expect(hasil).toBeUndefined();
  await klik(q("putar-ulang-choice-lain")); expect(hasil[0].ok).toBe(true); expect(dok).toHaveLength(2);

  await bayarHilang({ url: "/api/sales-returns" });
  await pasang(<Form url="/api/sales-returns" />); await klik(q("simpan"));
  expect(teks()).toContain("Data ini sudah tercatat"); expect(teks()).toContain("Ini data lain");
});

test("kunci yang ikut di dalam isi (karung BS) ikut diganti dan bisa dikenali server", async () => {
  const body = { sumber: "gudang", karung: [{ berat_kg: 10 }] };
  const kirim = (k) => terimaKarung({ ...body, kunci: k }).then((data) => ({ data }));
  await bayarHilang({ kirim, isi: body });
  await pasang(<Form kirim={kirim} isi={body} />); await klik(q("simpan")); await klik(q("putar-ulang-choice-lain"));
  expect(dok).toHaveLength(2); const [a, b] = dok.map((d) => JSON.parse(d.isi).kunci);
  expect(a).toBeTruthy(); expect(b).not.toBe(a); expect(masuk[masuk.length - 1].kunci).toBe(b);
});

test("antrean HP: kiriman otomatis bertanda; niat dari form lama yang ternyata sudah tercatat tidak ditulis berhasil", async () => {
  localStorage.setItem("kn_user", JSON.stringify({ id: "u-a" }));
  await bayarHilang();
  let niat; const Uji = () => { niat = useIntentKey("kwitansi"); return null; }; await pasang(<Uji />);
  const kunci = niat.keyFor(ISI);
  putus = "mati"; await offlinePost("/api/ar-receipts", ISI, { idempotencyKey: kunci, label: "Kwitansi" });
  putus = 0; await syncQueue();
  expect(masuk[masuk.length - 1].otomatis).toBe("true");
  expect(pending()).toHaveLength(1); expect(pending()[0].galat).toMatchObject({ pasti: true });
  expect(pending()[0].galat.detail).toContain("sudah tercatat sebagai KSC/KW-1");
});

test("setiap pemakai keyFor() langsung memutuskan kuncinya saat gagal (settle(e))", () => {
  const akarSrc = path.resolve(__dirname, "../.."); const lupa = [];
  const telusuri = (dir) => fs.readdirSync(dir, { withFileTypes: true }).forEach((f) => {
    const p = path.join(dir, f.name);
    if (f.isDirectory()) { if (f.name !== "__tests__") telusuri(p); return; }
    if (!/\.jsx?$/.test(f.name)) return;
    const isi = fs.readFileSync(p, "utf8");
    new Set([...isi.matchAll(/(\w+)\.keyFor\(/g)].map((m) => m[1])).forEach((nama) => {
      if (!new RegExp(`\\b${nama}\\.settle\\((?:[^()]*, *)?e\\)`).test(isi)) lupa.push(`${path.relative(akarSrc, p)}: ${nama}`);
    });
  });
  telusuri(akarSrc);
  expect(lupa).toEqual([]);
});
