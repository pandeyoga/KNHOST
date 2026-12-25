import { useEffect } from "react";
import { toast } from "../hooks/use-toast";

/**
 * P1-D (X2-A S-7) — tombol mati di HP menyebut alasannya saat ditekan.
 *
 * Di komputer alasan tombol mati terbaca saat disorot (`title`). HP tidak punya sorotan, jadi ±100 tombol pudar tanpa sebab.
 * Satu pendengar di akar aplikasi (index.js): sentuhan pada tombol/isian mati yang ber-`title` (atau pembungkusnya)
 * memunculkan teks itu. Layar cukup terus menulis `disabled` + `title`; tidak perlu membuat keterangan sendiri.
 * Tidak dianggap alasan: tombol yang sedang memproses dan nama tombol ikon (`aria-label` sama dengan `title`).
 */
export default function AlasanTombolMati() {
  useEffect(() => {
    const dengar = (e) => {
      if (e.pointerType !== "touch" && e.pointerType !== "pen") return;
      const mati = e.target?.closest?.(":disabled, [aria-disabled='true']");
      if (!mati || mati.getAttribute("aria-busy") === "true") return;
      const alasan = (mati.getAttribute("title") || mati.closest("[title]")?.getAttribute("title") || "").trim();
      if (!alasan || alasan === mati.getAttribute("aria-label")) return;
      toast({ title: "Belum bisa ditekan", description: alasan });
    };
    window.addEventListener("pointerup", dengar, true);
    return () => window.removeEventListener("pointerup", dengar, true);
  }, []);
  return null;
}
