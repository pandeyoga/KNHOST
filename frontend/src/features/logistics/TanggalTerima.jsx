/**
 * TanggalTerima — kapan barangnya diterima, menurut surat jalan yang ditandatangani. Dipakai bukti terima di komputer, HP sopir, HP gudang, dan
 * Tandai sampai ekspedisi. Terisi hari ini; bukti yang baru dicatat belakangan dimundurkan, paling jauh ke hari berangkatnya. Tidak bisa ke depan.
 * Batas retur toko dihitung dari tanggal ini (C43). Servernya memeriksa hal yang sama (`logistics_service.waktu_terima`).
 */
import KNDatePicker from "../../components/KNDatePicker";
import { formatDate, formatDateTime, todayWib, wibDate } from "../../utils/formatters";

export default function TanggalTerima({ value, onChange, berangkat = "", label = "Tanggal diterima", testId = "tanggal-terima", className = "" }) {
  return (
    <label className="block"><span className="field-label">{label} *</span>
      <KNDatePicker value={value} min={wibDate(berangkat) || undefined} max={todayWib()} clearable={false} onChange={(v) => onChange(v || todayWib())} className={className} data-testid={testId} /></label>
  );
}

/** "28 Des 2026, 14.05"; dicatat di hari lain → "27 Des 2026, dicatat 28 Des 2026" (jamnya tidak diketahui). */
export function sebutTerima(pod) {
  if (!pod?.received_at) return "";
  const susulan = pod.at && wibDate(pod.at) !== wibDate(pod.received_at);
  return susulan ? `${formatDate(pod.received_at)}, dicatat ${formatDate(pod.at)}` : formatDateTime(pod.received_at);
}
