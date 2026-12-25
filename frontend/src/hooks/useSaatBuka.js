import { useEffect, useRef } from "react";

/**
 * P1-D (X2-A W-1) — isi awal sebuah jendela dipasang SEKALI saat dibuka, bukan setiap layar induknya digambar ulang.
 *
 * Dulu efek pengisi awal bergantung pada objek dari induk (`[open, doc]`). Induk yang membuat objek baru tiap digambar ulang
 * (kabar masuk, daftar segar sendiri) membuat efek itu jalan lagi: nomor, pesan, dan alasan yang sedang diketik kosong.
 *
 *   useSaatBuka(open && (doc?.source_id || "baru"), () => { setTo(""); … });
 *
 * `kunci` = teks/angka/boolean: kosong berarti tertutup; berganti (barang lain dibuka) berarti diisi ulang. Objek ditolak
 * supaya kekeliruan yang sama tidak terulang. `isi` boleh mengembalikan pembersih seperti `useEffect`.
 * Pemeriksanya: `scripts/guardrails/verify_jendela_aman.py`.
 */
export function useSaatBuka(kunci, isi) {
  if (kunci !== null && ["object", "function"].includes(typeof kunci)) {
    throw new Error("useSaatBuka: kunci harus teks, angka, atau boolean (pakai id-nya), bukan objek.");
  }
  const terbaru = useRef(isi);
  terbaru.current = isi;
  useEffect(() => {
    if (kunci === null || kunci === undefined || kunci === false || kunci === "") return undefined;
    const bersih = terbaru.current();
    return typeof bersih === "function" ? bersih : undefined;
  }, [kunci]);
}
export default useSaatBuka;

/** Fungsi dari induk (mis. `onError`) yang dipakai di dalam pemuatan: selalu yang terbaru, tanpa memicu muat ulang. */
export function useTerbaru(nilai) {
  const ref = useRef(nilai);
  ref.current = nilai;
  return ref;
}
