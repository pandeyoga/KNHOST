/**
 * AksiRollAmbil — "aksi lain" satu roll di picking list, sama di komputer dan HP: tidak ketemu di raknya (diputuskan Admin Gudang), batalkan
 * pindaian yang salah (PG-373), dan roll yang ternyata rusak ditahan lalu digantikan (PG-983). Roll yang sudah dibawa atau tiba: tidak ada aksinya.
 *
 *   <AksiRollAmbil r={roll} orderId={id} mati={terhenti} onBerubah={muatUlang} onGalat={setGalat} hp />      `r` = `rolls[]` picking list
 */
import { RotateCcw, SearchX, TriangleAlert } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import RowMenu from "../../../components/RowMenu";
import { canCurrent } from "../../../config/roles";
import { askReason } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { formatQty } from "../../../utils/formatters";
import { batalPindai, laporKendala } from "../alur/alurKirim";
import { kalimatGanti } from "../RollDitolak";

/** Roll tidak ada di raknya: pengambilan barang itu berhenti sampai Admin Gudang memutuskan gantinya. → true bila terkirim. */
export async function laporTidakKetemu(r) {
  const alasan = await askReason({ title: `${r.roll_no} tidak ketemu?`, message: `Pengambilan ${r.product_name || "barang ini"} berhenti dulu sampai Admin Gudang memutuskan gantinya. Barang lain di picking list ini tetap bisa diambil.`,
    reasonLabel: "Sudah dicari di mana?", confirmLabel: "Laporkan" });
  if (!alasan) return false;
  await laporKendala(r.task_id, `${r.roll_no} tidak ketemu${r.bin ? ` di rak ${r.bin}` : ""}: ${alasan}`);
  notifySuccess("Diteruskan ke Admin Gudang");
  return true;
}

export default function AksiRollAmbil({ r, orderId, mati = false, onBerubah, onGalat, hp = false, testId = "roll-aksi" }) {
  if (!canCurrent("wms", "update") || mati || !["belum_diambil", "diambil"].includes(r.keadaan)) return null;
  const jalan = async (fn, gagal) => {
    onGalat?.("");
    try { if ((await fn()) !== false) await onBerubah?.(); } catch (e) { onGalat?.(apiErrorText(e, gagal)); }
  };
  const batal = async () => {
    const alasan = await askReason({ title: `Batalkan pindaian ${r.roll_no}?`, message: `Roll ini kembali menjadi belum diambil, ${formatQty(r.panjang)} ${r.satuan || ""}. Kembalikan ke raknya, atau pindai lagi nanti.`,
      reasonLabel: "Kenapa dibatalkan?", confirmLabel: "Batalkan pindaian" });
    if (alasan) await jalan(async () => { await batalPindai(r.task_id, r.roll_id, alasan); notifySuccess(`${r.roll_no} belum diambil`); }, "Pindaiannya belum dibatalkan.");
  };
  const rusak = async () => {
    const alasan = await askReason({ title: `Roll ${r.roll_no} rusak?`, message: "Rollnya ditahan sebagai rusak dan keluar dari pesanan ini, lalu gantinya dicarikan. Bila tidak ada roll lain, bagiannya menjadi Pending.",
      reasonLabel: "Kerusakannya apa?", confirmLabel: "Tahan dan ganti" });
    if (alasan) await jalan(async () => { const { data } = await axios.post(`${API}/outbound/so/${orderId}/roll/${r.roll_id}/ganti`, { rusak: alasan }); notifySuccess(`Roll ${r.roll_no} diganti`, kalimatGanti(data)); }, "Rollnya belum diganti.");
  };
  const diambil = r.keadaan === "diambil";
  return (
    <RowMenu label={`Aksi lain ${r.roll_no}`} testId={`${testId}-${r.roll_no}`} className={hp ? "btn-touch" : ""} items={[
      !diambil && { key: "hilang", label: "Tidak ketemu, laporkan", icon: SearchX, onClick: () => jalan(() => laporTidakKetemu(r), "Laporan belum terkirim."), testId: `${testId}-hilang-${r.roll_no}` },
      diambil && { key: "batal", label: "Batalkan pindaian", icon: RotateCcw, onClick: batal, testId: `${testId}-batal-${r.roll_no}` },
      !r.ditolak && { key: "rusak", label: "Roll rusak, minta ganti", icon: TriangleAlert, onClick: rusak, testId: `${testId}-rusak-${r.roll_no}` },
    ]} />
  );
}
