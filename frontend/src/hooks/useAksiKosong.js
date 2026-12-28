/**
 * useAksiKosong — tombol di pesan kosong = tombol buat yang SUDAH ada di bilah atau kepala layar yang sama (INV-UI-19).
 *
 * Daftar kosong harus memberi tahu langkah berikutnya. Tombolnya tidak ditulis ulang oleh tiap layar: yang ditekan tetap tombol di bilah,
 * jadi izin, keadaan mati, dan jendelanya satu pintu. Layar tanpa tombol buat (atau tombolnya mati) tidak mendapat apa-apa.
 * Tidak berlaku di dalam jendela: tombol di sana milik isiannya.
 */
import { useCallback, useLayoutEffect, useRef, useState } from "react";

const BUAT = /^(buat|tambah|catat|ajukan|minta|impor|unggah|daftarkan|terima|undang|tulis|hitung|mulai|rekam|pindah)\b|\bbaru$/i;
const teksnya = (b) => b.textContent.trim();
/** Tombol buat: kata kerjanya ("Buat retur"), "… baru" ("Kampanye baru"), atau berikon tambah ("+ Rekening" → "Tambah rekening"). */
const tombolBuat = (b) => BUAT.test(teksnya(b)) || !!b.querySelector(".lucide-plus");
export const labelBuat = (b) => (BUAT.test(teksnya(b)) ? teksnya(b) : `Tambah ${teksnya(b).charAt(0).toLowerCase()}${teksnya(b).slice(1)}`);
const UTAMA = ".primary-button";

/** Tombol buat terdekat di atas daftar: mundur lewat saudara sebelumnya, naik satu tingkat, sampai isi halaman. */
export function cariTombolBuat(daftar) {
  const layar = daftar?.closest?.("#main-content");
  if (!layar || daftar.closest('[role="dialog"]')) return null;
  for (let x = daftar; x && x !== layar; x = x.parentElement) {
    for (let s = x.previousElementSibling; s; s = s.previousElementSibling) {
      if (s.matches(".rt") || s.querySelector(".rt")) return null;   // bilah di atas sana milik daftar lain
      const calon = [...(s.matches(UTAMA) ? [s] : []), ...s.querySelectorAll(UTAMA)].find(tombolBuat);
      if (calon) return calon.disabled || calon.getAttribute("aria-disabled") === "true" ? null : calon;
    }
  }
  return null;
}

export default function useAksiKosong(daftar, aktif) {
  const [label, setLabel] = useState("");
  const tombol = useRef(null);
  // Sesudah tiap penggambaran: bilahnya bisa baru muncul (izin selesai dimuat) atau tombolnya berganti nama.
  useLayoutEffect(() => {
    tombol.current = aktif ? cariTombolBuat(daftar.current) : null;
    const baru = tombol.current ? labelBuat(tombol.current) : "";
    if (baru !== label) setLabel(baru);
  });
  const tekan = useCallback(() => (tombol.current?.isConnected ? tombol.current : cariTombolBuat(daftar.current))?.click(), [daftar]);
  return aktif && label ? { label, tekan } : null;
}
