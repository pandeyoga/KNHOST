/**
 * CekAcak — periksa acak stok: pindai roll yang ada di tangan dan langsung mulai periksa, atau minta beberapa roll dipilihkan dari satu
 * gudang. Roll yang terambil ditahan sampai diputuskan.
 */
import { useState } from "react";
import axios, { API } from "../../../services/apiClient";
import { rememberDocEntities } from "../../../services/docEntityRegistry";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import useIntentKey from "../../../hooks/useIntentKey";
import { apiErrorText } from "../../../utils/apiError";
import { Judul, Subhalaman } from "../bersama/bagian";
import PilihGudang, { useGudangKerja } from "../gudang/PilihGudang";
import KotakPindai from "../pindai/KotakPindai";
import { tandaPindai } from "../pindai/tanda";
import SpkRinci from "./SpkRinci";
import { Penghitung } from "./bagianMutu";

const MAKS = 30;   // batas server (`RandomCheckCreate.count`)

/** Buat SPK periksa acak, sekali untuk satu niat. */
export function useCekAcak() {
  const niat = useIntentKey("hp-cek-acak");
  return async (isi) => {
    const d = await niat.send(isi, (k) => axios.post(`${API}/inspections/random-check`, isi, { headers: { "Idempotency-Key": k } }).then((r) => r.data));
    rememberDocEntities([d, ...(d.pecahan || [])]);
    return d;
  };
}

export default function CekAcak({ user, onTutup }) {
  const buat = useCekAcak();
  const kerja = useGudangKerja();
  const [banyak, setBanyak] = useState(3);
  const [buka, setBuka] = useState("");
  const [hasil, setHasil] = useState(null);
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState("");
  const pindai = async (kode) => {
    setSibuk("pindai"); setHasil(null); setGalat("");
    try { const d = await buat({ scan_code: kode }); tandaPindai(true); setBuka(d.id); }
    catch (e) { tandaPindai(false); setHasil({ jenis: "gagal", teks: `${kode} belum bisa diperiksa`, rinci: apiErrorText(e, "Coba pindai sekali lagi.") }); } finally { setSibuk(""); }
  };
  const undi = async () => {
    setSibuk("undi"); setGalat(""); setHasil(null);
    try { setBuka((await buat({ warehouse_id: kerja.id, count: banyak })).id); }
    catch (e) { setGalat(apiErrorText(e, "Rollnya belum terpilih. Coba lagi.")); } finally { setSibuk(""); }
  };
  if (buka) return <SpkRinci id={buka} langsung user={user} onTutup={() => setBuka("")} />;
  return (
    <Subhalaman judul="Periksa acak stok" onTutup={onTutup} testId="hp-acak">
      <KotakPindai testId="hp-acak-pindai" onKode={pindai} sibuk={sibuk === "pindai"} hasil={hasil} />
      <p className="kn-hp-support">Pindai roll yang ada di tangan Anda, lalu langsung diperiksa. Rollnya ditahan sampai diputuskan.</p>
      <section className="space-y-2" aria-label="Pilihkan dari gudang">
        <Judul>Atau pilihkan dari gudang</Judul>
        <PilihGudang nilai={kerja.id} onPilih={kerja.pilih} gudang={kerja.gudang} testId="hp-acak-gudang" />
        <Penghitung judul="Jumlah roll" nilai={banyak} min={1} maks={MAKS} onUbah={(d) => setBanyak((x) => Math.min(MAKS, Math.max(1, x + d)))} testId="hp-acak-jumlah" />
        <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-acak-galat" />
        <Button className="btn-touch w-full" sibuk={sibuk === "undi"} disabled={!kerja.id || Boolean(sibuk)} onClick={undi} testId="hp-acak-undi">Pilihkan {banyak} roll</Button>
      </section>
    </Subhalaman>
  );
}
