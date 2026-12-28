/**
 * useSimpanLama — simpanan yang belum dijawab server sampai batas waktunya (`utils/batasTunggu`). `true` = jangan menahan orangnya lagi: tulis
 * `TEKS_BELUM_DIJAWAB` dan lepaskan jalan keluarnya. Permintaannya sendiri tidak dibatalkan; jawaban yang telat tetap diterima.
 */
import { useEffect, useState } from "react";
import { BATAS_JAWABAN_MS } from "../utils/batasTunggu";

export const TEKS_BELUM_DIJAWAB = "Jawaban server belum datang. Perubahan ini mungkin sudah tersimpan. Periksa koneksi, lalu buka lagi pekerjaan ini dan periksa keadaannya sebelum menyimpan ulang.";

export default function useSimpanLama(sibuk) {
  const [lama, setLama] = useState(false);
  useEffect(() => {
    if (!sibuk) { setLama(false); return undefined; }
    const t = setTimeout(() => setLama(true), BATAS_JAWABAN_MS);
    return () => clearTimeout(t);
  }, [sibuk]);
  return !!sibuk && lama;
}
