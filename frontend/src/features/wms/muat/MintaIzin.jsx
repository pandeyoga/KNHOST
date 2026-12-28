/**
 * MintaIzin — roll belum bertag atau belum dicek muat dan pemakainya tidak berwenang mengizinkannya (PP-03): satu tombol yang mengabari
 * pemegang izin di gudang itu beserta daftar rollnya. Izinnya diberikan dari notifikasi mereka (`izinkanDariNotif`) atau dari layar Kirim.
 *
 *   <MintaIzin st={st} orderId={id} lingkup={lingkup} rolls={[{ id, roll_no }]} onBerubah={muatUlang} hp testId="lc-minta-izin" />
 */
import { useState } from "react";
import { BellRing } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import { askReason } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { formatDateTime } from "../../../utils/formatters";
import { lihatMuat, lingkupMuat } from "./muatTruk";

const sebut = (rolls, n = 8) => `${rolls.slice(0, n).map((r) => r.roll_no).join(", ")}${rolls.length > n ? `, dan ${rolls.length - n} lagi` : ""}`;

export default function MintaIzin({ st, orderId, lingkup, rolls, onBerubah, hp = false, testId = "minta-izin" }) {
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const m = st?.minta_izin;
  const sudah = new Set((m?.rolls || []).map((r) => r.id));
  const cukup = rolls.length > 0 && rolls.every((r) => sudah.has(r.id));
  const minta = async () => {
    setSibuk(true); setGalat("");
    try {
      await axios.post(`${API}/outbound/so/${orderId}/loading-check/minta-izin`, { warehouse_id: lingkup.warehouse_id || "", rencana_id: st?.rencana_id || lingkup.rencana_id || "",
        perjalanan_id: st?.perjalanan_id || lingkup.perjalanan_id || "", roll_ids: rolls.map((r) => r.id) });
      await onBerubah?.();
    } catch (e) { setGalat(apiErrorText(e, "Izinnya belum terkirim. Coba lagi.")); }
    setSibuk(false);
  };
  if (!rolls.length) return null;
  return (
    <div className="grid w-full gap-2" data-testid={testId}>
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId={`${testId}-galat`} />
      {cukup && <p className={`notice-bar ${m.penerima ? "success" : "warning"}`} role="status" data-testid={`${testId}-terkirim`}><span>{m.penerima
        ? <><b>Izin sudah diminta</b> {formatDateTime(m.pada)} untuk {m.rolls.length} roll: {sebut(m.rolls)}. Tombol Kirim menyala begitu diizinkan.</>
        : "Belum ada akun yang berwenang memberi izin di gudang ini. Minta Admin memberi izin menyetujui di Gudang."}</span></p>}
      <div className="flex flex-wrap items-center gap-2">
        <Button jenis={cukup ? "teks" : "biasa"} icon={BellRing} sibuk={sibuk} className={hp ? "btn-touch w-full" : ""} onClick={minta} testId={`${testId}-tombol`}>{cukup ? "Ingatkan lagi" : "Minta izin kirim"}</Button>
        {!cukup && !hp && <span className="text-fs-13 text-kn-text-2">Kepala Gudang atau Manajer mendapat daftar {rolls.length} rollnya dan bisa langsung mengizinkannya.</span>}
      </div>
    </div>
  );
}

/** Tombol "Beri izin" di lonceng: rollnya dibaca lagi dari muatannya, alasannya ditanyakan, lalu izinnya dicatat. → kalimat hasilnya, "" bila
 *  tidak jadi. `n.action_id` = pesanan:gudang:kiriman:perjalanan (`services/izin_muat.rujukan`). */
export async function izinkanDariNotif(n) {
  const [orderId, gudang, kiriman, perjalanan] = String(n.action_id || "").split(":");
  const lingkup = lingkupMuat(gudang, kiriman, perjalanan);
  const st = await lihatMuat(orderId, lingkup);
  const rolls = st.minta_izin?.rolls || [];
  if (!rolls.length) return "Izin ini sudah diputus, atau rollnya sudah berubah.";
  const tanpaTag = (st.untagged_rolls || []).filter((no) => rolls.some((r) => r.roll_no === no)).length;
  const reason = await askReason({ title: `Izinkan ${rolls.length} roll dikirim tanpa cek muat?`, message: `${sebut(rolls, 20)}.${tanpaTag ? ` ${tanpaTag} di antaranya belum bertag.` : ""} Diminta ${st.minta_izin.oleh || "petugas gudang"}. Izin ini hanya untuk roll itu.`,
    reasonLabel: "Kenapa boleh dikirim?", confirmLabel: "Izinkan" });
  if (!reason) return "";
  await axios.post(`${API}/outbound/so/${orderId}/loading-check/override`, { reason, ...lingkup, roll_ids: rolls.map((r) => r.id) });
  return `${rolls.length} roll diizinkan kirim. Petugasnya sudah dikabari.`;
}
