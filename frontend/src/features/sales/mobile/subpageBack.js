import { createContext, useContext, useEffect, useLayoutEffect, useRef } from "react";

/**
 * Tombol "Kembali" tunggal aplikasi HP — milik kepala layar (`MobileShell`).
 *
 * 23 Okt — rincian di dalam subhalaman (OD, retur, pelanggan, prospek) dulu menampilkan DUA tombol kembali bertumpuk.
 * Des 2026 — subhalaman dan rincian mendaftarkan judul & aksi kembalinya ke kepala layar: panah di kepala dan tombol
 * Kembali HP menjalankan aksi yang sama, lapisan demi lapisan.
 */
export const SubpageBackContext = createContext(null);

function useDaftar(jalan, active, judul, useEfek) {
  const ctx = useContext(SubpageBackContext);
  const ref = useRef(jalan);
  ref.current = jalan;
  useEfek(() => {
    if (!ctx || !active) return undefined;
    const lapis = { jalan: () => ref.current?.(), judul };
    ctx.push(lapis);
    return () => ctx.pop(lapis);
  }, [ctx, active, judul]);
  return !!ctx;
}

/** Daftarkan `onBack` (dan judul, bila ada) ke kepala layar. Mengembalikan `true` bila kepala mengambil alih (tombol
 *  kembali milik rincian tidak perlu digambar). Di luar kerangka HP → `false`.
 *  `active=false` → tidak mendaftar (mis. daftar yang rinciannya belum dibuka). */
export const useSubpageBack = (onBack, active = true, judul = "") => useDaftar(onBack, active, judul, useEffect);

/** Untuk subhalaman (induk rincian): terdaftar LEBIH DULU daripada rincian di dalamnya walau dipasang bersamaan. */
export const useSubhalaman = (judul, onBack, active = true) => useDaftar(onBack, active, judul, useLayoutEffect);
