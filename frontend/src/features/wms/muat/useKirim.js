/**
 * useKirim — isi satu tombol Kirim (PP-03), sama di komputer dan HP: truknya, roll yang tercentang, dan permintaannya.
 *
 *   const k = useKirim({ st, orderId, lingkup, user, onBerubah });
 *   k.isian / k.setIsian   truk dan sopir untuk kiriman yang belum masuk perjalanan (awalnya yang terakhir dipakai gudang ini)
 *   k.naik                 roll yang tercentang = isi surat jalannya
 *   k.ubah(ids, ya)        centang atau lepas. Kiriman yang sudah punya truk: tersimpan di daftar truknya, terlihat alat lain. Yang belum
 *                          punya: tetap di layar ini sampai Kirim ditekan
 *   k.pindai(id)           roll dipindai saat memuat: pindaian pertama memulai dari kosong
 *   k.permintaan()         { url, data, params } untuk satu tekanan
 *
 * `st` = jawaban `GET …/loading-check`. Yang sudah diambil tercentang; di gudang yang wajib cek muat hanya yang sudah dicek (`st.centang`).
 */
import { useEffect, useMemo, useState } from "react";
import { apiErrorText } from "../../../utils/apiError";
import { alamatKirim, bolehPilihRoll, bolehSusunTruk, caraRencana, perjalananTruk, ubahMuat } from "./muatTruk";

const KOSONG = { mode: "own_fleet", vehicle_id: "", vehicle_plate: "", driver_user_id: "", driver_name: "", ekspedisi_id: "", service_level: "", tracking_no: "" };
/** Yang sudah terpilih saat layarnya dibuka, atau sesudah `mode` lain dipilih: ekspedisi yang direncanakan sales, atau truk dan sopir terakhir
 *  gudang ini. */
export function isianAwal(susun, mode = caraRencana(susun)) {
  if (mode === "diambil") return { ...KOSONG, mode };
  if (mode === "expedition") return { ...KOSONG, mode, ekspedisi_id: susun?.kurir?.ekspedisi_id || "", service_level: susun?.kurir?.layanan || "" };
  const t = susun?.terakhir;
  return t && !t.halangan ? { ...KOSONG, vehicle_id: t.vehicle_id || "", vehicle_plate: t.vehicle_plate || "", driver_user_id: t.driver_user_id || "", driver_name: t.driver_name || "" } : KOSONG;
}

export default function useKirim({ st, orderId, lingkup, user, onBerubah }) {
  const [ubahan, setUbahan] = useState({});
  const [mulaiPindai, setMulaiPindai] = useState(false);
  const [pilihan, setIsian] = useState(null);
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const pj = st?.perjalanan_id || "";
  const lokal = Boolean(st) && !pj && !st.pilih_truk;
  useEffect(() => { setUbahan({}); setMulaiPindai(false); setGalat(""); }, [pj, orderId]);
  const semua = useMemo(() => (st?.terhenti ? st.terhenti.rolls : [...(st?.rolls || []), ...(st?.calon || [])]), [st]);
  const awal = useMemo(() => new Set(st?.centang || (st?.sumber === "belum_dipilih" ? [] : (st?.rolls || []).map((r) => r.id))), [st]);
  const naik = st?.terhenti ? semua : semua.filter((r) => (lokal ? ubahan[r.id] ?? (!mulaiPindai && awal.has(r.id)) : awal.has(r.id)));
  const isian = pilihan || isianAwal(st?.susun);
  /** Belum dicek muat di gudang yang mewajibkannya: tidak bisa dicentang dengan tangan. */
  const belumDicek = (r) => lokal && Boolean(st?.wajib_cek) && !awal.has(r.id);
  const terkunci = !bolehPilihRoll(user) || Boolean(st?.open_session) || Boolean(st?.sj_terbit?.length) || Boolean(st?.terhenti);
  const ubah = async (ids, ya) => {
    if (lokal) { setUbahan((x) => ({ ...x, ...Object.fromEntries(ids.map((i) => [i, ya])) })); return; }
    setSibuk(true); setGalat("");
    try {
      const r = await ubahMuat(orderId, { ...lingkup, perjalanan_id: pj }, ya ? { tambah: ids } : { lepas: ids });
      if (r.ditolak?.length) setGalat(r.ditolak.map((x) => x.sebab).slice(0, 3).join(" "));
      await onBerubah?.();
    } catch (e) { setGalat(apiErrorText(e, "Daftar roll belum tersimpan. Coba lagi.")); }
    setSibuk(false);
  };
  const pindai = (id) => { setMulaiPindai(true); setUbahan((x) => ({ ...(mulaiPindai ? x : {}), [id]: true })); };
  // Yang memang direncanakan diambil pelanggan tidak menyusun apa pun, jadi tidak meminta wewenang logistik.
  const susun = Boolean(st?.susun) && !st.terhenti && (st.perlu_truk || (isian.mode !== "diambil" && bolehSusunTruk(user)));
  const pengangkut = () => ({ ...isian, baru: Boolean(isian.baru), ikut: isian.baru ? "" : perjalananTruk(st, isian).sama?.id || "" });
  const permintaan = () => ({ url: alamatKirim(orderId), data: { roll_ids: naik.map((r) => r.id), ...(susun ? { truk: pengangkut() } : {}) },
    params: { ...lingkup, ...(st?.terhenti?.perjalanan_id || pj ? { perjalanan_id: st?.terhenti?.perjalanan_id || pj } : {}) } });
  return { isian, setIsian, semua, naik, lokal, belumDicek, terkunci, ubah, pindai, sibuk, galat, setGalat, permintaan, lanjut: Boolean(st?.terhenti) };
}
