/**
 * lapisan — SATU pengatur tumpukan untuk semua jendela: yang TERAKHIR dibuka selalu tampil paling atas, di komputer dan HP.
 *
 * Dulu ada dua pengatur (berkas ini mulai dari 60, `overlayStack.js` mulai dari 1000 lewat pengamat DOM) ditambah angka tetap di
 * beberapa jendela. Jendela yang tidak dikenal salah satunya kalah diam-diam: pemilih kain dasar (245) muncul di belakang form (1002)
 * sambil mengunci form itu (T-29). Sekarang tiap jendela meminta angkanya di sini, dan tidak ada yang menulis angka sendiri.
 *
 *   const z = useZLapis(open);            // di dalam komponen jendela
 *   <div className="modal-overlay …" style={{ zIndex: z }}>
 *
 * Jendela bawaan pustaka (`components/ui/dialog.jsx`: BaseFabricPicker, CommandPalette, TanyaDialogs) memakai pintu yang sama.
 *
 * Urutan seluruh layar, dari bawah: isi halaman, bilah, dan tombol mengambang (< 1000) · jendela (1000 ke atas, menurut waktu dibuka)
 * · pemberitahuan (9000, `ui/toast.jsx`) · panduan (9998 ke atas, `GuidedTour.jsx`) · daftar pilihan, kalender, dan menu
 * (100000, `styles/components.css`). Dijaga `scripts/guardrails/verify_satu_lapisan.py` (INV-UI-19) dan `scripts/ui/uji_lapisan.js`.
 */
import { useLayoutEffect, useRef } from "react";

const DASAR = 1000;
const JARAK = 2;
const terbuka = new Map();   // jendela yang sedang terpasang → angkanya
let puncak = DASAR;

/**
 * Angka lapisan untuk satu jendela: di atas semua jendela yang terbuka saat itu, dan tetap selama ia terbuka.
 * Angkanya turun lagi begitu jendela di atasnya ditutup, jadi buka-tutup seharian tidak pernah menyentuh pemberitahuan dan panduan.
 */
export function useZLapis(open = true) {
  const ref = useRef(null);
  if (!open) ref.current = null;
  else if (ref.current === null) { puncak += JARAK; ref.current = puncak; }
  const z = ref.current;
  useLayoutEffect(() => {
    if (z === null) return undefined;
    const jendela = {};
    terbuka.set(jendela, z);
    puncak = Math.max(puncak, z);
    return () => { terbuka.delete(jendela); puncak = Math.max(DASAR, ...terbuka.values()); };
  }, [z]);
  return z ?? undefined;
}
