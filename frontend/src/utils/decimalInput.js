/**
 * decimalInput — satu arti teks angka di layar, sama dengan server (`core_utils.baca_angka`). Tabel contoh yang dipakai uji
 * keduanya: `__tests__/contohAngka.json`.
 *
 * Aturannya (P1-D, X2-A S-4c) mengikuti tulisan angka di layar ini:
 *  · titik = ribuan bila pengelompokan tiga angkanya sah ("1.400" = 1400, "1.250.000"); selain itu titik terakhir dibaca
 *    sebagai koma ("60.5", "1400.5", "1.400.5"), untuk papan angka HP yang hanya punya titik;
 *  · koma = desimal ("1.400,5"); berulang dan berkelompok sah = ribuan ("1,250,000"); sebelum titik = ribuan ("1,400.5").
 *  · uang: "1,400" = 1400 (rupiah tidak punya pecahan tiga angka).
 * Dulu "1.400,5" yang diketik menjadi 1,4005 dan "1.400" menjadi 1,4.
 *
 * Angka yang menjadi teks (nilai awal isian, teks yang dikirim) ditulis `teksBaku` atau `toDecimalText`, bukan `String(n)`:
 * String(1.234) = "1.234", yang berarti seribu dua ratus tiga puluh empat.
 */

const RIBUAN = { ".": /^[1-9]\d{0,2}(?:\.\d{3})+$/, ",": /^[1-9]\d{0,2}(?:,\d{3})+$/ };

/** Teks → angka; NaN bila bukan angka atau pengelompokannya tidak masuk akal ("1.40,5", "12 5"). */
export function bacaAngka(teks, { uang = false } = {}) {
  let t = String(teks ?? "").replace(/[\u00a0\u202f]/g, " ").replace(/\u2212/g, "-").trim();
  let neg = false;
  for (let i = 0; i < 2; i += 1) {   // tanda boleh sebelum atau sesudah "Rp"
    if (/^[+-]/.test(t)) { neg = neg || t[0] === "-"; t = t.slice(1).trim(); }
    t = t.replace(/^(?:rp|idr)\.?\s*/i, "");
  }
  t = t.replace(/[.,]-$/, "");
  if (/^\d{1,3}(?: \d{3})+(?:[.,]\d*)?$/.test(t)) t = t.replace(/ /g, "");
  t = t.replace(/[.,]$/, "");   // masih mengetik: "1.400,"
  if (!/^[\d.,]*\d[\d.,]*$/.test(t)) return NaN;
  let bulat = t; let pecahan = "";
  const titik = t.split(".").length - 1; const koma = t.split(",").length - 1;
  if (titik || koma) {
    const tanda = t.lastIndexOf(",") > t.lastIndexOf(".") ? "," : ".";
    const ribuan = !(titik && koma) && RIBUAN[tanda].test(t) && (tanda === "." || uang || koma > 1);
    if (!ribuan) {
      const i = t.lastIndexOf(tanda);
      bulat = t.slice(0, i); pecahan = t.slice(i + 1);
      if (tanda === "," && bulat.includes(",")) return NaN;
    }
  }
  if (!/^\d*$/.test(bulat) && !RIBUAN["."].test(bulat) && !RIBUAN[","].test(bulat)) return NaN;
  const n = Number(`${bulat.replace(/[.,]/g, "") || 0}.${pecahan || 0}`);
  return neg && n ? -n : n;
}

/** "1.234,56" | "10,5" | "60.5" | 12 → number. Kosong → 0; bukan angka → NaN. Angka tidak ditafsirkan ulang. */
export function parseDecimal(value) {
  if (value === null || value === undefined || value === "") return 0;
  return typeof value === "number" ? value : bacaAngka(value);
}

/** Teks yang masih bisa menjadi angka, termasuk yang belum selesai ("10,") dan titik ribuan ("1.250,5"). */
export function isDecimalDraft(value) {
  if (value === "" || value === null || value === undefined) return true;
  return /^\s*-?[\d., \u00a0\u202f]*$/.test(String(value));
}

/** Angka → teks bertitik desimal yang dibaca sama oleh `Number`, `parseDecimal`, `parseMoney`, dan server: pecahan tepat tiga
 *  angka diberi satu nol di belakang ("1.2340"). Kosong atau bukan angka → "". */
export function teksBaku(value) {
  if (value === null || value === undefined || value === "") return "";
  if (typeof value === "string" && value.includes("•")) return value;   // tertutup bagi akun ini: tandanya dibawa apa adanya
  const n = typeof value === "number" ? value : parseDecimal(value);
  if (!Number.isFinite(n)) return "";
  const s = /e-/.test(String(n)) ? n.toFixed(12).replace(/0+$/, "") : String(n);
  return /\.\d{3}$/.test(s) ? `${s}0` : s;
}

/** Angka → tulisan layar: "1.400,5". Kosong atau bukan angka → "". */
export function tampilAngka(value, places = 8) {
  const n = typeof value === "number" ? value : value === "" || value === null || value === undefined ? NaN : parseDecimal(value);
  return Number.isFinite(n) ? n.toLocaleString("id-ID", { maximumFractionDigits: places }) : "";
}

/** Angka → teks siap-isi dengan koma, tanpa titik ribuan ("1400,5"). Nol berupa teks kosong kecuali memang 0. */
export function toDecimalText(value, places = 3) {
  const n = parseDecimal(value);
  if (Number.isNaN(n)) return "";
  if (n === 0) return value === 0 || value === "0" ? "0" : "";
  return Number(n.toFixed(places)).toString().replace(".", ",");
}
