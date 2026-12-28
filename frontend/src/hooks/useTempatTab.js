/**
 * useTempatTab — di mana sebuah `PageTabs` tampil. Satu aturan untuk semua layar (pemilik, U09, T-42):
 *
 *   "atas"     pindah isi halaman = bilah putih paling atas. Layar tanpa tab menu memakai tempat yang sama persis dengan tab menu;
 *              `HubTabs` (di aplikasi HP: `MobileShell`) menyediakan tempatnya (`daftarTempatTab`) dan `PageTabs` pertama di layar itu mengisinya.
 *   "kartu"    bilah atas sudah berisi tab menu, atau sudah dipakai tab pertama layar itu: tab kedua menempel di kepala kartu isinya.
 *   "setempat" di dalam jendela atau di dalam kartu: tampil di tempatnya.
 *
 * Tempatnya dibaca dari halaman, bukan dipilih layarnya, supaya layar baru tidak bisa membuat bentuk lain (INV-UI-14).
 */
import { useId, useLayoutEffect, useState, useSyncExternalStore } from "react";

const DI_DALAM = '[role="dialog"], .modal-overlay, .m-sheet, .section-card, .kn-bagian, .kn-modal-card, .kn-detail-frame, .kn-jendela-panel, .form-section';

let tempat = null;          // elemen di bilah atas yang boleh diisi, atau null bila bilahnya berisi tab menu
let pengisi = null;         // id PageTabs yang sedang mengisinya
const pendengar = new Set();
const kabari = () => pendengar.forEach((f) => f());
const dengar = (f) => { pendengar.add(f); return () => pendengar.delete(f); };

/** Dipanggil `HubTabs` saat tempatnya tampil (`el`) atau hilang (`null`). */
export function daftarTempatTab(el) {
  if (tempat === el) return;
  tempat = el;
  pengisi = null;
  kabari();
}

let ujung = null;           // ujung kanan bilah tab menu
/** Dipanggil `HubTabs`: tempat isian atau tombol yang berlaku untuk semua tab menu itu (mis. "Cari di semua pengaturan"). */
export function daftarUjungBilah(el) { if (ujung !== el) { ujung = el; kabari(); } }
/** Elemen di ujung kanan bilah tab menu, atau null bila bilahnya tidak ada (pemanggil menggambar di tempatnya). */
export const useUjungBilah = () => useSyncExternalStore(dengar, () => ujung, () => null);

/** → { jenis, el, jarak }. `jangkar` = ref elemen di tempat asalnya; `ada` = ada tab yang ditampilkan. */
export default function useTempatTab(jangkar, ada) {
  const id = useId();
  const el = useSyncExternalStore(dengar, () => tempat, () => null);
  const [hasil, setHasil] = useState({ jenis: "setempat", el: null, jarak: 0 });
  useLayoutEffect(() => {
    const asal = jangkar.current;
    if (!ada || !asal?.closest("#main-content, .m-main") || asal.closest(DI_DALAM)) {
      setHasil((h) => (h.jenis === "setempat" ? h : { jenis: "setempat", el: null, jarak: 0 }));
      return undefined;
    }
    if (tempat && !pengisi) {
      pengisi = id;
      setHasil({ jenis: "atas", el: tempat, jarak: 0 });
      return () => { if (pengisi === id) pengisi = null; };
    }
    // Jarak antar bagian milik pembungkusnya: tab harus menempel di kartu bawahnya, berapa pun jaraknya.
    const jarak = parseInt(window.getComputedStyle(asal.parentElement).rowGap, 10) || 0;
    setHasil({ jenis: "kartu", el: null, jarak });
    return undefined;
  }, [ada, el, id, jangkar]);
  return hasil;
}
