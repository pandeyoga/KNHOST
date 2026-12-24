import { catatanRiwayat } from "../../../components/PerkiraanSelesai";
import { Bagian, RiwayatDaftar } from "../../purchasing/daftarBagian";
import { formatDateTime } from "../../../utils/formatters";

/**
 * POTimeline — riwayat pesanan pembelian, kejadian terbaru dulu.
 * Menampilkan `po.timeline` (created → submitted_for_approval → approved/rejected →
 * received/completed → paid → closed/cancelled). Bila `timeline` kosong (PO lama),
 * disintesis dari field timestamp (created_at/approved_at/rejected_at/...) agar
 * riwayat tetap informatif.
 */

function synthesize(po) {
  const out = [];
  if (po.created_at) {
    out.push({ event: "created", label: "PO dibuat", actor: po.created_by || "Sistem", at: po.created_at, note: "" });
  }
  if (po.approval_required && po.required_approval_role && !po.approved_at && !po.rejected_at) {
    out.push({ event: "submitted_for_approval", label: `Menunggu persetujuan ${po.required_approval_role}`, actor: po.created_by || "Sistem", at: po.created_at, note: "" });
  }
  if (po.approved_at) {
    out.push({ event: "approved", label: "Disetujui", actor: po.approved_by || "", at: po.approved_at, note: "" });
  }
  if (po.rejected_at) {
    out.push({ event: "rejected", label: "Ditolak", actor: po.rejected_by || "", at: po.rejected_at, note: po.rejection_reason || "" });
  }
  (po.payments || []).forEach((p) => {
    out.push({ event: "paid", label: "Pembayaran dicatat", actor: p.paid_by || "", at: p.paid_at || "", note: p.method ? p.method : "" });
  });
  if (po.completed_at) {
    out.push({ event: "completed", label: "Penerimaan barang selesai", actor: "Sistem", at: po.completed_at, note: "" });
  }
  if (po.closed_at) {
    out.push({ event: "closed_short", label: "Ditutup sebelum lengkap", actor: po.closed_by || "", at: po.closed_at, note: po.close_reason || "" });
  }
  return out.sort((a, b) => new Date(a.at || 0) - new Date(b.at || 0));
}

export default function POTimeline({ po }) {
  if (!po) return null;
  const raw = Array.isArray(po.timeline) ? po.timeline : [];
  const entries = raw.length > 0 ? raw : synthesize(po);

  return (
    <Bagian judul="Riwayat" testId="po-timeline">
      <RiwayatDaftar isi={[...entries].reverse().map((t) => ({ judul: t.label || t.event, catatan: catatanRiwayat(t), oleh: t.actor || "Sistem", kapan: t.at ? formatDateTime(t.at) : "" }))} />
    </Bagian>
  );
}
