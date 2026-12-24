/**
 * Warna seri grafik dari token aplikasi (`styles/tokens`), urut pemakaian: biru dulu, lalu warna yang masih bisa dibedakan.
 * Seri selalu juga bernama di sumbu atau keterangannya; warna bukan satu-satunya penanda.
 */
export const WARNA_SERI = ["var(--kn-action)", "var(--kn-special-text)", "var(--kn-success-text)", "var(--kn-warning-text)", "var(--kn-danger-text)", "var(--kn-text-2)"];
export const warnaSeri = (i) => WARNA_SERI[i % WARNA_SERI.length];
export const GARIS_BANTU = "var(--kn-divider)";
