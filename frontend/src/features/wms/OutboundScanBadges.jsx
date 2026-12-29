// Lencana status dan tanda ditahan untuk tugas barang keluar.
import StatusBadge from "../../components/StatusBadge";

// FIX-8 (KN_37 §8) — label status tugas keluar dipindah ke kosakata tunggal `utils/statusVocab.js` (ranah
// "task_out", istilah sama persis); lencana = StatusBadge baku (ikon + teks + warna token). Dulu kode tak dikenal
// tampil MENTAH ({label: status}); kini lewat peta umum (tidak pernah kode mentah).
export function Badge({ status }) {
  return <StatusBadge status={status} domain="task_out" testId={`outbound-status-badge-${status}`} />;
}

/** BTP-7 — tanda tugas ditahan selama pesanannya diajukan batal/tutup sisa, atau barangnya sedang diminta toko diubah (`held_reason` dari server). */
/** PP-27 — barang yang diminta toko dikurangi: sebabnya, dan apa yang boleh dikerjakan sementara itu. */
export function TahanUbahNote({ task, testId }) {
  return task?.tahan_ubah ? <p className="notice-bar warning" data-testid={testId || `tahan-ubah-${task.id}`}><span>{task.tahan_ubah}</span></p> : null;
}

export function HeldMark({ task }) {
  if (!task?.held_reason) return null;
  return (
    <StatusBadge tone="warning" icon="lock" testId={`held-mark-${task.id}`}>{task.held_reason}</StatusBadge>
  );
}
