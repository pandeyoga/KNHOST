import { useRef } from "react";

/**
 * Galat untuk jendela rincian (PP-12, GALAT-JENDELA): penolakan yang datang SELAGI jendelanya terbuka. Yang sudah ada di halaman sebelum jendela
 * dibuka (mis. aksi dari baris lain) bukan urusan jendela ini, jadi tidak ikut tampil. Aksi yang diulang mengosongkan galatnya dulu.
 */
export default function useGalatJendela(terbuka, galat) {
  const sebelum = useRef(galat || "");
  if (!terbuka || !galat) sebelum.current = galat || "";
  return terbuka && galat && galat !== sebelum.current ? galat : "";
}
