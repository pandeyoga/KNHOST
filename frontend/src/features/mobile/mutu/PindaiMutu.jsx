/**
 * PindaiMutu — pindai roll di tangan: SPK yang sedang menunggunya paling atas, lalu mulai periksa atau periksa acak. Kartunya sama dengan
 * aplikasi gudang; tindakan yang tidak punya layar di aplikasi ini tidak ditampilkan.
 */
import { useState } from "react";
import axios, { API } from "../../../services/apiClient";
import { rememberDocEntities } from "../../../services/docEntityRegistry";
import { askConfirm } from "../../../services/confirmService";
import ErrorNotice from "../../../components/ErrorNotice";
import useIntentKey from "../../../hooks/useIntentKey";
import { apiErrorText } from "../../../utils/apiError";
import KartuRoll, { useKartuRoll } from "../pindai/KartuRoll";
import KotakPindai from "../pindai/KotakPindai";
import useTindakanRoll from "../pindai/useTindakanRoll";
import { useCekAcak } from "./CekAcak";
import SpkRinci from "./SpkRinci";

const UTAMA = ["spk", "periksa", "cek_acak"];
const DI_SINI = [...UTAMA, "tahan", "lepas", "cetak", "riwayat", "koreksi"];

export default function PindaiMutu({ user }) {
  const k = useKartuRoll({ untuk: "mutu" });
  const [buka, setBuka] = useState(null);
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const niat = useIntentKey("hp-qc4");
  const buatAcak = useCekAcak();
  const mulai = async (fn) => {
    setSibuk(true); setGalat("");
    try { const d = await fn(); rememberDocEntities([d]); setBuka({ id: d.id, langsung: true }); }
    catch (e) { setGalat(apiErrorText(e, "Pemeriksaan belum bisa dimulai. Coba lagi.")); } finally { setSibuk(false); }
  };
  const t = useTindakanRoll({ selesai: k.segarkan, khusus: {
    spk: (x) => setBuka({ id: x.ref.id, lineId: x.ref.line_id }),
    periksa: (_x, kartu) => { const isi = { roll_ids: [kartu.roll.id] }; mulai(() => niat.send(isi, (key) => axios.post(`${API}/inspections/qc-4point`, isi, { headers: { "Idempotency-Key": key } }).then((r) => r.data))); },
    cek_acak: async (_x, kartu) => {
      if (await askConfirm({ title: `Periksa acak ${kartu.roll.roll_no}?`, message: "Rollnya ditahan sampai pemeriksaannya diputuskan.", confirmLabel: "Tahan dan periksa" })) mulai(() => buatAcak({ scan_code: kartu.roll.id }));
    },
  } });
  if (buka) return <SpkRinci {...buka} user={user} onTutup={() => { setBuka(null); k.segarkan(); }} />;
  const kartu = k.kartu && { ...k.kartu, tindakan: (k.kartu.tindakan || []).filter((x) => DI_SINI.includes(x.key)) };
  return (
    <div className="space-y-3" data-testid="hp-pindai-mutu">
      <KotakPindai testId="hp-mutu-pindai" onKode={k.cari} hasil={k.hasil} sibuk={k.sibuk || sibuk} />
      <ErrorNotice message={galat || t.galat} onDismiss={() => { setGalat(""); t.setGalat(""); }} testId="hp-mutu-pindai-galat" />
      {kartu ? <KartuRoll kartu={kartu} onTindakan={t.jalankan} utama={UTAMA} />
        : <p className="kn-hp-support" data-testid="hp-mutu-pindai-petunjuk">Arahkan kamera ke label roll, tembak dengan pembaca label, atau ketik nomornya. Yang menunggu diperiksa langsung bisa dibuka.</p>}
      {t.dialog}
    </div>
  );
}
