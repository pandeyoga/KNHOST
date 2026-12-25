// Badge + MiniBar untuk OutboundScanInterface (dipisah agar file utama di bawah
// batas guardrail). Pure presentational.
import StatusBadge from "../../components/StatusBadge";

// FIX-8 (KN_37 §8) — label status tugas keluar dipindah ke kosakata tunggal `utils/statusVocab.js` (ranah
// "task_out", istilah sama persis); lencana = StatusBadge baku (ikon + teks + warna token). Dulu kode tak dikenal
// tampil MENTAH ({label: status}); kini lewat peta umum (tidak pernah kode mentah).
export function Badge({ status }) {
  return <StatusBadge status={status} domain="task_out" testId={`outbound-status-badge-${status}`} />;
}

export function MiniBar({ pct, status }) {
  const color = status === 'dispatched' ? 'bg-kn-success-solid' : status === 'escalated' ? 'bg-kn-danger' : 'bg-kn-warning-text';
  return (
    <div className="h-1 w-full rounded-full bg-kn-neutral-soft overflow-hidden">
      <div className={`h-full rounded-full transition-all ${color}`} style={{ width: `${Math.min(pct, 100)}%` }} />
    </div>
  );
}

/** BTP-7 — tanda tugas ditahan selama pesanannya diajukan batal/tutup sisa (`held_reason` dari server). */
export function HeldMark({ task }) {
  if (!task?.held_reason) return null;
  return (
    <StatusBadge tone="warning" icon="lock" testId={`held-mark-${task.id}`}>{task.held_reason}</StatusBadge>
  );
}
