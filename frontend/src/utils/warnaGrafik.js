/**
 * Warna grafik (token `--kn-seri-*`, `--kn-umur-*` di styles/tokens.css). Enam warna seri diperiksa terbedakan (termasuk buta
 * warna) dan cukup kontras di atas putih; urutannya tetap, tidak diputar menurut peringkat.
 * Seri selalu juga bernama di sumbu atau keterangannya; warna bukan satu-satunya penanda.
 */
export const WARNA_SERI = [1, 2, 3, 4, 5, 6].map((n) => `var(--kn-seri-${n})`);
export const warnaSeri = (i) => WARNA_SERI[i % WARNA_SERI.length];
export const GARIS_BANTU = "var(--kn-divider)";

/** Arti warna yang sama di semua grafik uang: yang masuk biru, yang keluar jingga, hasilnya hijau, pembanding abu. */
export const WARNA_UANG = {
  masuk: WARNA_SERI[0], keluar: WARNA_SERI[1], hasil: WARNA_SERI[2], hpp: WARNA_SERI[3],
  pembanding: "var(--kn-seri-pembanding)", rugi: "var(--kn-seri-rugi)",
};
/** Untung biru, rugi merah: satu deret yang bisa negatif. */
export const warnaTanda = (v) => (Number(v) < 0 ? WARNA_UANG.rugi : WARNA_UANG.masuk);
/** Umur tagihan: belum jatuh tempo biru, lalu makin tua makin pekat. */
export const WARNA_UMUR = [1, 2, 3, 4, 5].map((n) => `var(--kn-umur-${n})`);
