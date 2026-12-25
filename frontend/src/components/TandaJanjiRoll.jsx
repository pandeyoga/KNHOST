/**
 * TandaJanjiRoll — G5-B. Roll yang sudah tiba untuk pesanan yang menunggu (`dijanjikan_ke` dari server) di daftar pilihan roll:
 * petugas melihatnya sebelum mencentang, bukan sesudah ditolak.
 */
import StatusBadge from "./StatusBadge";

export default function TandaJanjiRoll({ nomor, testId }) {
  if (!nomor?.length) return null;
  return <StatusBadge tone="warning" icon="tag" testId={testId} title={`Sudah dijanjikan ke ${nomor.join(", ")}`}
    label={`Untuk ${nomor[0]}${nomor.length > 1 ? ` +${nomor.length - 1}` : ""}`} />;
}
