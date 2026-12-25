import { useCallback, useEffect, useRef } from "react";
import { kirimMuatUlang, MUAT_ULANG_EVENT } from "../utils/refreshSignal";

/** Lama halaman ditinggal (tab lain / HP terkunci) sebelum datanya dimuat ulang sendiri saat dibuka lagi. */
export const BATAS_DITINGGAL_MS = 2 * 60 * 1000;

/** Layar yang memuat datanya sendiri (di luar `usePagedList` / `DeskFrame`) memuat ulang saat sinyal muat ulang datang. */
export function useSinyalMuatUlang(muat) {
  const ref = useRef(muat);
  ref.current = muat;
  useEffect(() => {
    const f = () => ref.current?.();
    window.addEventListener(MUAT_ULANG_EVENT, f);
    return () => window.removeEventListener(MUAT_ULANG_EVENT, f);
  }, []);
}

/**
 * useMuatUlang — pengganti tombol muat ulang di bilah atas (rancangan Des 2026). Data disegarkan sendiri saat halaman dibuka
 * lagi sesudah ditinggal, dan saat menu yang SEDANG aktif ditekan sekali lagi. Isi layar dimuat ulang diam-diam lewat
 * `MUAT_ULANG_EVENT` (daftar berhalaman & kerangka meja mendengarkannya); isian yang sedang diketik tidak tersentuh.
 */
export default function useMuatUlang(loadAll, aktif = true) {
  const muatRef = useRef(loadAll);
  muatRef.current = loadAll;
  const muatUlang = useCallback(() => { muatRef.current?.(); kirimMuatUlang(); }, []);
  useEffect(() => {
    if (!aktif) return undefined;
    let sejak = 0;
    const lihat = () => {
      if (document.visibilityState === "hidden") { sejak = Date.now(); return; }
      if (sejak && Date.now() - sejak > BATAS_DITINGGAL_MS) muatUlang();
      sejak = 0;
    };
    document.addEventListener("visibilitychange", lihat);
    return () => document.removeEventListener("visibilitychange", lihat);
  }, [aktif, muatUlang]);
  return muatUlang;
}
