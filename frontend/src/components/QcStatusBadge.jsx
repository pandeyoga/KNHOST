import StatusBadge from "./StatusBadge";

// FIX-8 (B4 §3.13 · KN_37 §8) — lencana QC pesanan = StatusBadge baku (ikon perisai + teks + warna token AA).
const META = {
  required: { label: "Menunggu QC", tone: "warning", icon: "shield" },
  passed: { label: "Lulus QC", tone: "success", icon: "check" },
  failed: { label: "Tidak lolos QC", tone: "danger", icon: "x" },
};
/** GQ-1 — hasil per roll dari server (`qc_pesanan.keadaan`): "lulus" | "ditolak" | "belum" | "" (tidak ikut diperiksa). */
const ROLL = { lulus: "passed", belum: "required", ditolak: "failed" };

// L05 — status QC pesanan yang diminta sales. Kosong bila pesanan tidak minta QC.
export function QcStatusBadge({ status, label, testId = "qc-status-badge" }) {
  const m = META[status];
  if (!m) return null;
  return <StatusBadge status={status} tone={m.tone} icon={m.icon} label={label || m.label} testId={testId} />;
}

export const TandaQcRoll = ({ qc, testId }) => <QcStatusBadge status={ROLL[qc]} testId={testId} />;

/** Tugas gudang yang pesanannya masih menunggu hasil QC (`task.qc` dari server). Yang sudah lulus tidak perlu ditandai; yang baru
 *  sebagian menyebut kemajuannya, karena roll yang sudah lulus boleh dimuat lebih dulu. */
export function QcTugas({ task }) {
  const s = task?.qc?.status; const r = task?.qc?.ringkas;
  return s && s !== "passed" ? <QcStatusBadge status={s} label={s === "required" && r?.lulus > 0 ? `QC ${kemajuanQc(r)}` : ""} testId={`qc-tugas-${task.id}`} /> : null;
}

export const soQcStatus = (order) => {
  const qr = order?.qc_request || {};
  return ["full", "sampling"].includes(qr.mode) ? qr.status : "";
};

/** "2 dari 4 roll lulus" — "" selama belum ada roll yang harus diperiksa. */
export const kemajuanQc = (ringkas) => (Number(ringkas?.wajib) > 0 ? `${ringkas.lulus || 0} dari ${ringkas.wajib} roll lulus` : "");

const DIKERJAKAN = ["confirmed", "partially_picked", "picked", "partially_shipped"];
/** Keterangan QC di baris daftar pesanan; null = tidak ada yang perlu disebut (tidak diminta, sudah lulus, atau pesanannya belum/tidak dikerjakan gudang). */
export function kabarQcPesanan(order) {
  const s = soQcStatus(order);
  if (!s || s === "passed" || !DIKERJAKAN.includes(order?.status)) return null;
  const r = order.qc_request.ringkas;
  return s === "failed" ? { teks: "Ada roll tidak lolos QC, sedang diganti", singkat: "Tidak lolos QC", kelas: "text-kn-danger-text" }
    : { teks: ["Menunggu QC", kemajuanQc(r)].filter(Boolean).join(", "), singkat: `Menunggu QC${r?.wajib > 0 ? ` ${r.lulus || 0}/${r.wajib}` : ""}`, kelas: "text-kn-warning-text" };
}
