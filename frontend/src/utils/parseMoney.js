/**
 * parseMoney (Pelatihan Keuangan 18 Nov · uji variasi isian) — pembaca nominal RUPIAH yang diketik / ditempel pengguna.
 *
 * Masalah yang diperbaiki: `MoneyInput` dulu memakai aturan desimal umum (`decimalInput.isDecimalDraft`): hanya SATU
 * pemisah boleh diketik. Mengetik "3.374.123" huruf demi huruf menjadi "3.374123" (= Rp 3,37 — nominal salah tanpa
 * peringatan); menempel "Rp 3.374.123" / "3,374,123" ditolak diam-diam; dan layar yang membaca nilainya dengan
 * `Number(v)` (form kwitansi, transaksi kas, LPJ kas kecil) membaca "3374122,5" sebagai 0.
 *
 * Artinya satu dengan jumlah dan server (`decimalInput.bacaAngka`); bedanya hanya "1,500" = 1500, karena rupiah tidak punya
 * pecahan tiga angka.
 */
import { bacaAngka, teksBaku } from "./decimalInput";

const SPASI = /[\s\u00a0\u202f]/g;

/** Teks/angka → nominal (Number). Kosong / bukan angka → NaN. */
export function parseMoney(value) {
  if (value === null || value === undefined) return NaN;
  return typeof value === "number" ? value : bacaAngka(value, { uang: true });
}

/** true bila teks masih wajar sebagai nominal yang sedang diketik/ditempel (huruf lain ditolak). */
export function isMoneyDraft(value) {
  if (value === null || value === undefined || value === "") return true;
  const s = String(value).replace(SPASI, " ").replace(/−/g, "-");
  return /^\s*-?\s*(?:(?:rp|idr)\.?|r|i|id)?\s*-?\s*[\d., ]*(?:[.,]-)?\s*$/i.test(s);
}

/** Teks kanonik untuk pemanggil `MoneyInput.onChange`: angka JS polos bertitik desimal ("3374122.5"), "" bila kosong /
 *  belum berupa angka. Aman dibaca `Number()`, `parseDecimal()`, maupun `parse_decimal` di backend. */
export function moneyText(value) {
  return teksBaku(parseMoney(value));
}

/** Nilai yang DIPEGANG pemanggil (angka, teks kanonik, atau teks lama) → Number. Teks angka polos ("1234.5") dibaca
 *  apa adanya (titik = desimal, seperti `Number`), teks lain lewat `parseMoney`. */
export function heldMoney(value) {
  if (value === null || value === undefined || value === "") return NaN;
  if (typeof value === "number") return value;
  const s = String(value).trim();
  return /^-?\d+(\.\d+)?$/.test(s) ? Number(s) : parseMoney(s);
}
