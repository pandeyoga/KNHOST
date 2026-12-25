/**
 * ADAPTASI P1c — isian "panjang per roll" Barang Masuk Manual (spec `2026-12-20-mode-adaptasi-inventory-design.md`
 * §6.2: daftar panjang per roll dalam satuan input + input cepat "N roll × L yd").
 *
 *   parseLengths("55, 52,5\n48") → { lengths: [55, 52.5, 48], error: null }
 *   parseLengths("3 x 55")       → { lengths: [55, 55, 55], error: null }      (juga "3×55", "3 X 55", "3*55")
 *   parseLengths("0")            → { lengths: [], error: "Panjang roll harus lebih dari 0 …" }
 *   parseLengths("")             → { lengths: [], error: null }                 (belum diisi — formulir yang menuntut)
 *   parseLengths("3 roll x 55 yd", { unit: "yard" }) → { lengths: [55, 55, 55], error: null }
 *
 * Kata "roll"/"rol" sesudah jumlah dan kata satuan sesudah angka ("yd", "yard", "m", "meter") boleh ditulis (tinjauan
 * P1c 9). Bila `unit` baris diberikan, satuan yang ditulis harus sama dengan satuan baris itu — "55 yd" di baris
 * bersatuan meter ditolak (bukan diam-diam dianggap meter).
 *
 * Pemisah antar roll: baris baru, titik koma, koma yang DIIKUTI spasi ("55, 48"), atau spasi di antara dua angka
 * ("55 48"). Koma TANPA spasi = koma desimal ("52,5"); titik juga diterima ("52.5"). Layar menampilkan hasil
 * ("3 roll · 157,5 yard") supaya "55,48" yang dimaksud dua roll langsung terlihat sebagai satu roll 55,48.
 * "45.125" ditolak: di layar ini titik berarti ribuan (`utils/decimalInput`), tetapi roll 45 ribu yard hampir pasti salah ketik.
 */
import { parseDecimal } from "../../../utils/decimalInput";

//: Batas roll satu dokumen = batas server (`manual_receipt_service.MAKS_ROLL`, batas cetak label per dokumen).
export const MAKS_ROLL = 500;

const ANGKA = /^\d+(?:[.,]\d+)?$/;
const KALI = /^(\d+)\s*[x×*]\s*(\S+)$/i;
const CONTOH = "tulis angka, mis. 55, 52,5 atau 3 x 55";

//: Kata satuan panjang yang boleh menempel di angka → satuan kanonik (sama dengan kode satuan master).
const SATUAN = { yd: "yard", yds: "yard", yard: "yard", yards: "yard", m: "meter", mtr: "meter", meter: "meter",
  meters: "meter" };
const KATA_SATUAN = /(\d)\s*(yards?|yds?|meters?|mtr|m)(?![a-z])/gi;
//: "roll" hanya dibuang di antara JUMLAH dan "x" ("3 roll x 55") — "2 roll" tanpa panjang tetap ditolak, bukan roll 2 yd.
const KATA_ROLL = /(\d)\s*(rolls?|rol)\s*(?=[x*])/gi;
const kanonik = (u) => SATUAN[String(u || "").trim().toLowerCase()] || String(u || "").trim().toLowerCase();

const nilai = (t) => parseDecimal(t);
const gagal = (error) => ({ lengths: [], error });
const terlaluBanyak = () => gagal(`Satu dokumen paling banyak ${MAKS_ROLL} roll — pecah jadi dua dokumen.`);

/** "" bila `t` panjang yang sah (> 0), selain itu kalimat galatnya. */
function periksa(t) {
  if (/^-/.test(t)) return `Panjang roll tidak boleh negatif (tertulis "${t}").`;
  if (!ANGKA.test(t)) return `"${t}" bukan panjang yang sah — ${CONTOH}.`;
  if (/^[1-9]\d{0,2}\.\d{3}$/.test(t)) return `"${t}" bisa dibaca dua arti. Tulis ${t.replace(".", ",")} atau ${t.replace(".", "")}.`;
  if (!(nilai(t) > 0)) return `Panjang roll harus lebih dari 0 (tertulis "${t}").`;
  return "";
}

/** Teks isian → `{lengths: number[], error: string|null}` (satu angka = satu roll, urutan sesuai ketikan).
 *  `opts.unit` = satuan baris (opsional) untuk memeriksa kata satuan yang ditulis. */
export function parseLengths(text, { unit = "" } = {}) {
  const src = String(text ?? "").trim();
  if (!src) return { lengths: [], error: null };
  const lengths = [];
  const tertulis = new Set();
  const bersih = src.replace(/×/g, "x").replace(KATA_ROLL, "$1")
    .replace(KATA_SATUAN, (_m, angka, kata) => { tertulis.add(SATUAN[kata.toLowerCase()]); return angka; });
  const baris = kanonik(unit);
  const lain = [...tertulis].find((u) => baris && u !== baris);
  if (lain) return gagal(`Panjang ditulis dalam ${lain}, tetapi satuan barang ini ${unit} — samakan satuannya.`);
  const bagian = bersih.split(/[\n;]+|,\s+/).map((s) => s.trim()).filter(Boolean);
  for (const b of bagian) {
    const kali = b.match(KALI);
    if (kali) {
      const jumlah = Number(kali[1]);
      const salah = periksa(kali[2]);
      if (salah) return gagal(salah);
      if (jumlah < 1) return gagal(`Jumlah roll pada "${b}" minimal 1.`);
      if (lengths.length + jumlah > MAKS_ROLL) return terlaluBanyak();
      for (let i = 0; i < jumlah; i += 1) lengths.push(nilai(kali[2]));
      continue;
    }
    for (const t of b.split(/\s+/)) {
      const salah = periksa(t);
      if (salah) return gagal(salah);
      lengths.push(nilai(t));
    }
    if (lengths.length > MAKS_ROLL) return terlaluBanyak();
  }
  return { lengths, error: null };
}

/** Panjang tersimpan → teks isian (satu roll per baris, koma desimal) — untuk membuka ulang draf. */
export function lengthsText(lengths = []) {
  return (lengths || []).map((n) => String(Number(n)).replace(".", ",")).join("\n");
}

export default parseLengths;
