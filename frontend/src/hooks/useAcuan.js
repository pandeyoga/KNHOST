/**
 * useAcuan — daftar acuan satu layar atau form (pemasok, termin bayar, rekening). Daftar yang gagal dimuat bukan daftar kosong: dulu galatnya ditelan
 * menjadi `[]`, jadi "Belum terdaftar" dan "Belum ada" tertulis padahal jaringannya yang putus.
 *
 *   const acuan = useAcuan({ pemasok: ["/suppliers", "Daftar pemasok"], termin: ["/payment-terms", "Daftar termin bayar", (d) => …] });
 *   acuan.isi.pemasok            → larik (kosong selama dimuat atau gagal)
 *   <ErrorNotice message={acuan.galat} onRetry={acuan.muat} />      kalimatnya menyebut daftar yang gagal; Coba lagi memuat yang gagal saja
 *
 * Alamat kosong ("" atau null) = tidak dimuat (belum perlu, atau izinnya tidak dipegang).
 */
import { useCallback, useEffect, useRef, useState } from "react";
import axios, { API } from "../services/apiClient";

const larik = (d) => (Array.isArray(d) ? d : Array.isArray(d?.items) ? d.items : []);

export default function useAcuan(daftar) {
  const ref = useRef(daftar); ref.current = daftar;
  const kunci = JSON.stringify(Object.entries(daftar).map(([k, [alamat]]) => [k, alamat || ""]));
  const [isi, setIsi] = useState({});
  const [gagal, setGagal] = useState([]);
  const giliran = useRef(0);
  const ambil = useCallback(async (hanya) => {
    const ini = (giliran.current += 1);
    const nama = JSON.parse(kunci).filter(([k, alamat]) => alamat && (!hanya || hanya.includes(k)));
    const hasil = await Promise.all(nama.map(async ([k, alamat]) => {
      try { return [k, (ref.current[k]?.[2] || larik)((await axios.get(`${API}${alamat}`)).data)]; } catch { return [k, null]; }
    }));
    if (ini !== giliran.current) return;
    setIsi((x) => ({ ...x, ...Object.fromEntries(hasil.filter(([, v]) => v !== null)) }));
    setGagal(hasil.filter(([, v]) => v === null).map(([k]) => k));
  }, [kunci]);
  useEffect(() => { setIsi({}); setGagal([]); ambil(); return () => { giliran.current += 1; }; }, [ambil]);
  const sebut = gagal.map((k) => ref.current[k]?.[1]).filter(Boolean);
  return {
    isi: Object.fromEntries(Object.keys(daftar).map((k) => [k, isi[k] ?? []])), gagal,
    galat: sebut.length ? `${sebut.map((s, i) => (i ? s.charAt(0).toLowerCase() + s.slice(1) : s)).join(" dan ")} belum bisa dimuat.` : "",
    muat: () => ambil(gagal.length ? gagal : null),
  };
}
