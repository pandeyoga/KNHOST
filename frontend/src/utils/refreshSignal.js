/**
 * refreshSignal — sinyal "muat ulang" global (meja gelombang 1, spek 2026-11-25 §5.1).
 *
 * Des 2026 — tombol muat ulang di bilah atas dihapus; `hooks/useMuatUlang` memuat ulang data inti DAN mengirim sinyal ini
 * saat halaman dibuka lagi sesudah ditinggal atau menu yang sedang aktif ditekan sekali lagi; layar yang mendengarkannya (mis. kerangka meja `DeskFrame`) memuat ulang datanya sendiri. Dengan begitu meja
 * tidak lagi butuh tombol muat ulang sendiri di kepala halaman.
 */
export const MUAT_ULANG_EVENT = "kn:muat-ulang";

/** Kirim sinyal muat ulang ke semua pendengar `MUAT_ULANG_EVENT` di jendela ini. */
export function kirimMuatUlang() {
  window.dispatchEvent(new Event(MUAT_ULANG_EVENT));
}
