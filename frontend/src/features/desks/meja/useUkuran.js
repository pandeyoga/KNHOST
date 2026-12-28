/** Ukuran nyata di layar: tinggi yang tersisa di bawah sebuah elemen, dan tinggi sebuah wadah. Tanpa ResizeObserver → 0. */
import { useCallback, useEffect, useState } from "react";

/** Tinggi dari atas elemen sampai tepi bawah layar, dikurangi `sisa` px. */
export function useTinggiSisa(aktif, sisa = 20) {
  const [el, setEl] = useState(null);
  const [tinggi, setTinggi] = useState(0);
  const ukur = useCallback(() => {
    if (!el || !aktif) return;
    const atas = el.getBoundingClientRect().top + window.scrollY;
    setTinggi(Math.max(0, Math.round(window.innerHeight - atas - sisa)));
  }, [el, aktif, sisa]);
  useEffect(() => {
    if (!el || !aktif) return undefined;
    ukur();
    window.addEventListener("resize", ukur);
    // Pita keterangan atau bilah galat di atasnya muncul dan hilang: letak atasnya ikut bergeser.
    const amati = typeof ResizeObserver === "function" ? new ResizeObserver(ukur) : null;
    amati?.observe(document.body);
    if (el.parentElement) amati?.observe(el.parentElement);
    return () => { window.removeEventListener("resize", ukur); amati?.disconnect(); };
  }, [el, aktif, ukur]);
  return [setEl, tinggi];
}

export function useTinggiWadah(aktif) {
  const [el, setEl] = useState(null);
  const [tinggi, setTinggi] = useState(0);
  useEffect(() => {
    if (!el || !aktif || typeof ResizeObserver !== "function") return undefined;
    const amati = new ResizeObserver(() => setTinggi(el.clientHeight));
    amati.observe(el);
    setTinggi(el.clientHeight);
    return () => amati.disconnect();
  }, [el, aktif]);
  return [setEl, aktif ? tinggi : 0];
}
