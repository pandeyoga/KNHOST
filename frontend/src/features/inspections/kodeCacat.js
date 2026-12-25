/**
 * Bentuk kode cacat (G3-C): satu aturan untuk Pengaturan, Lembar Inspect, isian satu roll, HP, dan cetakan. Pasangannya di server:
 * `backend/services/kode_cacat.py` (kesamaannya dijaga uji). Di lembar, kode ditulis menempel dengan poinnya: angka terakhir selalu
 * poinnya, sisanya kodenya ("KOTOR4" = KOTOR, 4 poin; "C12" = C1, 2 poin).
 */
export const MAKS_KODE = 10;
export const BENTUK_KODE = /^[A-Z][A-Z0-9]{0,9}$/;
export const TANPA_KODE = "X";                       // cacat yang kodenya belum dipilih
const KODE_BEBAS = /^[A-Z]{1,4}$/;                   // kode di luar daftar Pengaturan yang diketik di lembar kertas sejak semula

/** Kode seperti tertulis di lembar. Kode lama yang memuat spasi atau tanda pemisah tetap menjadi satu tulisan. */
export const tulisKode = (kode) => String(kode || "").trim().toUpperCase().replace(/[\s,;]+/g, "_") || TANPA_KODE;
export const tulisCacat = (d) => `${tulisKode(d.code)}${d.point_value}`;
/** Ketikan kode di isian satu roll → bentuk yang selalu bisa dibaca lembar. */
export const rapikanKode = (v) => String(v || "").toUpperCase().replace(/[^A-Z0-9]/g, "").replace(/^[0-9]+/, "").slice(0, MAKS_KODE);

/** Satu tulisan di kotak → `{ code, point_value }`, atau null bila tidak bisa dibaca. `dikenal` = kode dari Pengaturan dan dari hasil
 *  roll itu sendiri. Kode berangka yang tidak dikenal, dan kode yang ditulis tanpa poinnya, tidak ditebak. */
export function bacaCacat(tulisan, dikenal = []) {
  const t = String(tulisan || "").trim().toUpperCase(); const m = /^(.+)([1-4])$/.exec(t);
  if (!m) return null;
  const ada = new Set(dikenal.map(tulisKode));
  if (!ada.has(m[1]) && (ada.has(t) || !KODE_BEBAS.test(m[1]))) return null;
  return { code: m[1], point_value: Number(m[2]) };
}
