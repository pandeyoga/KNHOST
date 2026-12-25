/**
 * P1-D (X2-A S-1) — satu aturan untuk semua jendela: TERTUTUP HANYA BILA BERHASIL.
 *
 * Dulu checkout dan belasan dialog menutup dulu (atau menutup tanpa melihat hasilnya); saat server menolak, isian hilang dan
 * galatnya muncul di belakang atau tidak sama sekali. Pemeriksanya: `scripts/guardrails/verify_jendela_aman.py`.
 *
 * Sebuah aksi dianggap GAGAL bila melempar galat, mengembalikan `false`, atau `{ ok: false, error }`. Selain itu berhasil.
 *   · FormModal  → `const { busy, error, kirim } = useKirim();`  (hooks/useKirim)
 *   · ConfirmModal → `onConfirm={(alasan) => tutupBilaBerhasil(() => act(alasan), () => setBuka(false))}`; ConfirmModal
 *     menampilkan galatnya sendiri dan mematikan tombolnya selama menunggu.
 */
import { apiErrorText } from "./apiError";

export const GAGAL_UMUM = "Belum tersimpan. Coba lagi.";

/** Hasil aksi → kalimat galat; "" = berhasil. */
export function galatHasil(hasil, cadangan = GAGAL_UMUM) {
  if (hasil === false) return cadangan;
  if (hasil && hasil.ok === false) return (typeof hasil.error === "string" && hasil.error) || cadangan;
  return "";
}

/** Jalankan aksi dan ubah lemparannya menjadi hasil: `{ ok: true, hasil }` / `{ ok: false, error }`. */
export async function hasilAksi(aksi, cadangan = GAGAL_UMUM) {
  try {
    const hasil = await aksi();
    const error = galatHasil(hasil, cadangan);
    return error ? { ok: false, error } : { ok: true, hasil };
  } catch (e) {
    return { ok: false, error: apiErrorText(e, cadangan) || cadangan };
  }
}

/** Jalankan aksi, lalu tutup jendelanya hanya bila berhasil. */
export async function tutupBilaBerhasil(aksi, tutup, cadangan) {
  const r = await hasilAksi(aksi, cadangan);
  if (r.ok) tutup?.();
  return r;
}
