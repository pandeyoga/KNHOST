/**
 * isianTertutup (G2-D) — satu pembantu formulir untuk isian yang nilainya tidak tampil bagi akun ini ("••••").
 *
 * Kaidah yang sama di semua formulir ubah:
 *  · barisnya tidak dibuang dan nilainya tidak dijadikan 0 (`parseFloat("••••") > 0` selalu salah);
 *  · penandanya tidak dikirim: isian yang tidak dikirim dibiarkan server seperti yang tersimpan;
 *  · hitungan di layar yang memuat nilai tersembunyi ditulis "—", bukan Rp 0.
 */
import { isMasked } from "./formatters";
import { heldMoney } from "./parseMoney";

export const PESAN_TERTUTUP = "Tidak tampil untuk akun Anda. Nilainya tidak berubah saat disimpan.";

/** Angka untuk dikirim. Tersamar → `undefined` (tidak ikut dikirim); kosong atau bukan angka → `kosong`. */
export const angkaKirim = (v, kosong = 0) => {
  if (isMasked(v)) return undefined;
  const n = heldMoney(v);
  return Number.isFinite(n) ? n : kosong;
};

/** Isian ini ada nilainya? Yang tersamar dihitung ada: hanya server yang tahu berapa. */
export const adaNilai = (v) => isMasked(v) || heldMoney(v) > 0;

/** Angka untuk hitungan di layar. Tersamar → `NaN` (formatter menulis "—"). */
export const angkaHitung = (v) => (isMasked(v) ? NaN : heldMoney(v) || 0);

/** Isian formulir UBAH tanpa penanda (satu tingkat). Untuk data BARU jangan dipakai: di sana nilai kosong harus terlihat. */
export const tanpaTersamar = (isi) => Object.fromEntries(Object.entries(isi).filter(([, v]) => !isMasked(v)));
