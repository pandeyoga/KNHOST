/**
 * AksiRollAmbil — "aksi lain" satu roll di daftar ambil (PP-03), sama di komputer dan HP: batalkan pindaian yang salah (PG-373), dan roll
 * yang ternyata rusak ditahan lalu digantikan (PG-983). Roll yang sudah masuk surat jalan: surat jalannya dibatalkan dulu, kata server.
 */
import { RotateCcw, TriangleAlert } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import RowMenu from "../../../components/RowMenu";
import { canCurrent } from "../../../config/roles";
import { askReason } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { formatQty } from "../../../utils/formatters";
import { kalimatGanti } from "../RollDitolak";

export default function AksiRollAmbil({ r, task, satuan = "", onBerubah, onGalat, hp = false, testId = "roll-aksi" }) {
  if (!canCurrent("wms", "update") || !task.order_id || ["dispatched", "cancelled", "escalated", "scheduled"].includes(task.status) || task.task_subtype === "sample_cut") return null;
  const jalan = async (fn, gagal) => {
    onGalat?.("");
    try { await fn(); await onBerubah?.(); } catch (e) { onGalat?.(apiErrorText(e, gagal)); }
  };
  const batal = async () => {
    const alasan = await askReason({ title: `Batalkan pindaian ${r.roll_no}?`, message: `Roll ini kembali menjadi belum diambil, ${formatQty(r.length_remaining)} ${r.unit || satuan}. Kembalikan ke raknya, atau pindai lagi nanti.`,
      reasonLabel: "Kenapa dibatalkan?", confirmLabel: "Batalkan pindaian" });
    if (alasan) await jalan(async () => { await axios.post(`${API}/outbound/tasks/${task.id}/scan-pick/batal`, { roll_id: r.id, alasan }); notifySuccess(`${r.roll_no} belum diambil`); }, "Pindaiannya belum dibatalkan.");
  };
  const rusak = async () => {
    const alasan = await askReason({ title: `Roll ${r.roll_no} rusak?`, message: "Rollnya ditahan sebagai rusak dan keluar dari pesanan ini, lalu gantinya dicarikan. Bila tidak ada roll lain, bagiannya menjadi Pending.",
      reasonLabel: "Kerusakannya apa?", confirmLabel: "Tahan dan ganti" });
    if (alasan) await jalan(async () => { const { data } = await axios.post(`${API}/outbound/so/${task.order_id}/roll/${r.id}/ganti`, { rusak: alasan }); notifySuccess(`Roll ${r.roll_no} diganti`, kalimatGanti(data)); }, "Rollnya belum diganti.");
  };
  return (
    <RowMenu label={`Aksi lain ${r.roll_no}`} testId={`${testId}-${r.roll_no}`} className={hp ? "btn-touch" : ""} items={[
      r.picked && { key: "batal", label: "Batalkan pindaian", icon: RotateCcw, onClick: batal, testId: `${testId}-batal-${r.roll_no}` },
      !r.ditolak && { key: "rusak", label: "Roll rusak, minta ganti", icon: TriangleAlert, onClick: rusak, testId: `${testId}-rusak-${r.roll_no}` },
    ]} />
  );
}
