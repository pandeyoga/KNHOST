/**
 * usePindai — satu pindai = satu kiriman, dengan atau tanpa sinyal.
 *
 *   const { hasil, sibuk, terima, antre, belumTerkirim } = usePindai({
 *     sudah: (kode) => "RL-0007 sudah diambil",                                 // kalimat bila kode ini sudah tercatat, "" bila belum
 *     kirim: (kode) => ({ url, params, data, label }),                          // yang dikirim (lewat antrean HP yang sudah ada)
 *     berhasil: (data, kode) => ({ teks, rinci }), });
 *
 *  · Kode yang masih menunggu di antrean HP dianggap sudah tercatat: dipindai lagi = "sudah dipindai", tidak dikirim dua kali.
 *    Kecuali yang ditolak karena hitungannya sudah kedaluwarsa (`usang`): pindaian baru menggantikannya.
 *  · `antre` = daftar kode milik layar ini yang belum terkirim (`cocokAntre(butir)` → kode); `belumTerkirim(kode)`.
 *  · `gagal(e, kode, tambahan)` (boleh kosong) → `{ jenis, teks, rinci }` untuk penolakan yang perlu kalimat sendiri.
 *  · `nama(kode, tambahan)` (boleh kosong) → sebutan di layar bila `kode` yang dikirim bukan nomor yang dikenal petugas.
 *  · `langsung` = tanpa antrean HP (layar komputer): yang gagal terkirim langsung dikabarkan.
 *  · Pindai yang datang beruntun dikerjakan berurutan, tidak ada yang hilang.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import axios from "../../../services/apiClient";
import { offlinePost, pending, removePending, usang } from "../../../utils/offlineQueue";
import { apiErrorText } from "../../../utils/apiError";
import { useAntrean } from "../antrean/DaftarAntrean";
import { tandaPindai } from "./tanda";

export const samaKode = (a, b) => String(a || "").trim().toUpperCase() === String(b || "").trim().toUpperCase();

export default function usePindai({ kirim, berhasil, sudah, cocokAntre, gagal, nama, langsung = false }) {
  const [hasil, setHasil] = useState(null);
  const [sibuk, setSibuk] = useState(0);
  const q = useAntrean();
  const cocokRef = useRef(cocokAntre); cocokRef.current = cocokAntre;
  const acuan = useRef({}); acuan.current = { kirim, berhasil, sudah, gagal, nama, langsung };
  const giliran = useRef(Promise.resolve());
  const kode_ = (daftar) => daftar.map((it) => cocokRef.current?.(it)).filter(Boolean);
  const antre = useMemo(() => kode_(q), [q]);   // eslint-disable-line react-hooks/exhaustive-deps

  // Begitu antrean layar ini kosong, kalimat "tersimpan di HP" tidak berlaku lagi; hasil kirimnya diceritakan kartu antrean.
  const jumlahAntre = useRef(0);
  useEffect(() => {
    if (jumlahAntre.current > 0 && antre.length === 0) setHasil((h) => (h?.jenis === "antre" ? null : h));
    jumlahAntre.current = antre.length;
  }, [antre]);

  const kabar = useCallback((jenis, teks, rinci = "") => { tandaPindai(jenis === "cocok" || jenis === "antre"); setHasil({ jenis, teks, rinci }); }, []);
  const satu = useCallback(async (kode, tambahan) => {
    const a = acuan.current;
    const sebutan = a.nama?.(kode, tambahan) || kode;
    const lama = await a.sudah?.(kode, tambahan);
    if (lama) { kabar("ganda", lama); return null; }
    const sama = pending().filter((it) => samaKode(cocokRef.current?.(it), kode));
    if (sama.some((it) => !usang(it))) { kabar("ganda", `${sebutan} sudah dipindai`, "Masih menunggu dikirim dari HP ini."); return null; }
    try {
      const { url, params, data, label, pt } = a.kirim(kode, tambahan);
      const r = a.langsung ? await axios.post(url, data ?? null, { params }) : await offlinePost(url, data ?? null, { params, label, ...(pt ? { pt } : {}) });
      sama.forEach((it) => removePending(it.key));
      if (r.queued) { kabar("antre", `${sebutan} tersimpan di HP`, "Dikirim sendiri begitu sinyal kembali."); return { queued: true }; }
      const s = await a.berhasil(r.data, kode, tambahan);
      if (s) kabar(s.jenis || "cocok", s.teks, s.rinci);
      return r.data;
    } catch (e) {
      const g = a.gagal?.(e, kode, tambahan) || { jenis: "gagal", teks: apiErrorText(e, "Belum berhasil. Coba lagi."), rinci: sebutan };
      kabar(g.jenis, g.teks, g.rinci); return null;
    }
  }, [kabar]);
  const terima = useCallback((kode, tambahan) => {
    setSibuk((n) => n + 1);
    const jalan = giliran.current.then(() => satu(kode, tambahan)).finally(() => setSibuk((n) => n - 1));
    giliran.current = jalan.catch(() => null);
    return jalan;
  }, [satu]);
  return { hasil, setHasil, kabar, sibuk: sibuk > 0, terima, antre, belumTerkirim: (kode) => antre.some((k) => samaKode(k, kode)) };
}
