/** Bantu bersama layar Pesanan Pembelian: lencana status, keadaan tagihan, dan keterlambatan kiriman. */
import StatusBadge from "../../../components/StatusBadge";
import { todayWib } from "../../../utils/formatters";

export const getStatusBadge = (status) => <StatusBadge domain="purchase_order" status={status} testId={`po-status-badge-${status}`} />;

export const PO_PAYMENT_LABEL = { unpaid: "Belum dibayar", partial: "Dibayar sebagian", paid: "Lunas", settled_by_return: "Lunas lewat retur" };

const ALASAN_SETUJU = { amount_threshold: "nilainya di atas batas persetujuan", price_deviation: "harganya menyimpang dari daftar harga pemasok",
  qty_to_received: "jumlahnya diturunkan menjadi yang sudah diterima", blanket_overcall: "melewati sisa kontraknya",
  jumlah_hari: "jumlah PO ke pemasok ini hari ini di atas batas persetujuan" };

/** Kenapa PO ini butuh persetujuan, sebagai kalimat (`approval_reason` di server berupa kode yang digabung "+"). */
export function alasanSetuju(po) {
  const teks = String(po?.approval_reason || "").split("+").map((k) => ALASAN_SETUJU[k]).filter(Boolean).join(", ");
  return teks && teks[0].toUpperCase() + teks.slice(1);
}
/** Barang atau nilai yang melewati sisa kontrak, dari catatan PO penarikan. */
export const lebihKontrak = (po) => (String(po?.approval_reason || "").includes("blanket_overcall") && String(po.call_off_note || "").split("over-call:")[1]?.trim()) || "";

/** Sudah ditagih pemasok atau belum (dari tagihan yang mengacu ke PO ini); PO yang barangnya belum datang = null. */
export function billingState(po) {
  if (!["receiving", "partial", "completed", "closed_short"].includes(po?.status)) return null;
  if (po.payment_status === "settled_by_return") return { label: PO_PAYMENT_LABEL.settled_by_return, perlu: false };
  const grand = Number(po.grand_total ?? po.total_amount ?? 0);
  const billed = Number(po.billed_total ?? 0);
  const unbilled = Number(po.unbilled_total ?? Math.max(grand - billed, 0));
  if (billed <= 0.01) return { label: "Belum ditagih", perlu: true };
  if (unbilled <= 0.01) return { label: "Tertagih penuh", perlu: false };
  return { label: "Tertagih sebagian", perlu: true };
}

/** Telat = barangnya belum lengkap diterima dan tanggal janji pemasok sudah lewat; sama dengan saringan "Telat datang" di server. */
export function lateState(po) {
  if (!["pending", "receiving", "partial"].includes(po?.status)) return null;
  const eta = String(po.expected_delivery_date || "").slice(0, 10);
  const today = todayWib();
  if (!eta || eta >= today) return null;
  const days = Math.max(1, Math.round((Date.parse(today) - Date.parse(eta)) / 86400000));
  return { eta, days, label: `Telat ${days} hari` };
}
