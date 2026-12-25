import { useCallback, useEffect, useRef, useState } from "react";
import { bentrokDari, isianBerubah } from "../utils/simpanUsang";

/**
 * useSimpanUsang (P1-C) — pembantu formulir ubah supaya simpanan orang lain tidak tertimpa diam-diam.
 *
 *   const usang = useSimpanUsang(target, { isiDari, badan, terapkan: (p) => setForm((f) => ({ ...f, ...p })) });
 *   const { isi, dilihat, ada } = usang.susun(form);            // hanya isian yang berubah
 *   try { await axios.patch(url, { data: isi, dilihat }); }
 *   catch (e) { if (!usang.tangkap(e)) setError(apiErrorText(e)); }
 *   <FormModal usang={usang} …>                                 // pemberitahuan + dua pilihannya (`BentrokIsian`)
 *
 * · `terapkan(isian, terkini)`: isian formulir yang diganti dan nilai terbaru dari server.
 * · `dok` = dokumen mentah dari server saat layar dibuka · `isiDari(dok)` = isian formulir · `badan(form)` = badan kiriman.
 * · Ditolak: ketikan tetap ada. "Pakai nilai terbaru" mengganti isian yang bentrok saja; "Tetap isian saya" membiarkannya, lalu
 *   Simpan berikutnya berlaku karena nilai terbarunya sudah dilihat.
 */
const SAMA = (x) => x;

export default function useSimpanUsang(dok, { isiDari = SAMA, badan = SAMA, terapkan } = {}) {
  const [bentrok, setBentrok] = useState(null);
  const acuan = useRef(dok);
  const alat = useRef({});
  alat.current = { isiDari, badan, terapkan };
  useEffect(() => { acuan.current = dok; setBentrok(null); }, [dok]);

  const susun = useCallback((form) => {
    const { isiDari: dari, badan: b } = alat.current;
    return isianBerubah(b(form), b(dari(acuan.current || {})), acuan.current);
  }, []);
  const tangkap = useCallback((e) => {
    const d = bentrokDari(e);
    setBentrok(d);
    return Boolean(d);
  }, []);
  const putuskan = useCallback((ambil) => {
    const terkini = bentrok?.terkini || {};
    acuan.current = { ...acuan.current, ...terkini };
    setBentrok(null);
    if (!ambil) return;
    const baru = alat.current.isiDari(acuan.current);
    alat.current.terapkan?.(Object.fromEntries(Object.keys(terkini).filter((k) => k in baru).map((k) => [k, baru[k]])), terkini);
  }, [bentrok]);
  const lupakan = useCallback(() => setBentrok(null), []);

  const acuanKini = useCallback(() => acuan.current || {}, []);   // nilai yang terakhir dilihat (untuk kiriman yang disusun sendiri)

  return { bentrok, acuan: acuanKini, susun, tangkap, lupakan, pakaiTerbaru: () => putuskan(true), tetapSaya: () => putuskan(false) };
}
