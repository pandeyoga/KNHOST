/**
 * useTabTerlihat — tab yang aktif selalu tampak di bilah tab yang bisa digeser (HP). Dipakai `PageTabs` dan `HubTabs`.
 *
 * Sengaja tidak memakai `scrollIntoView` supaya halaman tidak ikut melompat ke atas/bawah. `kunci` = nilai yang membuat
 * letaknya perlu dihitung lagi: tab aktif, atau jumlah tab yang datang belakangan (izin, angka dari server).
 */
import { useEffect } from "react";

export default function useTabTerlihat(barRef, pemilih, ...kunci) {
  useEffect(() => {
    const bar = barRef.current;
    if (!bar) return undefined;
    const geser = () => {
      if (bar.scrollWidth <= bar.clientWidth) return;
      const el = bar.querySelector(pemilih);
      if (!el) return;
      const kiri = el.offsetLeft;
      const kanan = kiri + el.offsetWidth;
      if (kiri < bar.scrollLeft) bar.scrollLeft = Math.max(0, kiri - 24);
      else if (kanan > bar.scrollLeft + bar.clientWidth) bar.scrollLeft = kanan - bar.clientWidth + 24;
    };
    geser();
    // Lebar tab baru pasti sesudah huruf selesai dimuat dan bilahnya selesai ditata.
    const id = window.requestAnimationFrame ? window.requestAnimationFrame(geser) : 0;
    return () => { if (id) window.cancelAnimationFrame?.(id); };
  }, kunci); // eslint-disable-line react-hooks/exhaustive-deps
}
