/**
 * lapisan — urutan tumpukan jendela: yang TERAKHIR dibuka selalu tampil paling atas.
 *
 * Dulu tiap jendela memakai angka `z-index` tetap (form 60, pertanyaan 90, rincian 120). Akibatnya pertanyaan "Yakin?" atau form yang
 * dibuka dari jendela rincian muncul DI BELAKANG jendela itu, dan layar menambal sendiri dengan angka lepas (150, 180, 200).
 * Sekarang angkanya dihitung saat jendela dibuka: 10 di atas lapisan tertinggi yang sedang terbuka.
 *
 *   const z = useZLapis(open);            // di dalam komponen jendela
 *   <div className="modal-overlay …" style={{ zIndex: z }}>
 */
import { useRef } from "react";

/** Penanda lapisan yang ikut dihitung: jendela bersama & lembar HP. */
const PENANDA = ".modal-overlay, .m-sheet-wrap, [data-lapis]";

export function zTertinggi(dasar = 60) {
  if (typeof document === "undefined") return dasar;
  let tinggi = dasar - 10;
  document.querySelectorAll(PENANDA).forEach((el) => {
    const n = Number.parseInt(window.getComputedStyle(el).zIndex, 10);
    if (Number.isFinite(n) && n > tinggi) tinggi = n;
  });
  return tinggi + 10;
}

/** Angka lapisan untuk satu jendela; dihitung sekali saat dibuka dan tetap selama terbuka. */
export function useZLapis(open, dasar = 60) {
  const z = useRef(null);
  if (!open) z.current = null;
  else if (z.current === null) z.current = zTertinggi(dasar);
  return z.current ?? dasar;
}
