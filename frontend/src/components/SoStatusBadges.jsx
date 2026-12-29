// F4 — Lencana tahap + alasan berhenti berbasis STAGE+SUB-STATUS (SSOT 2-level). Urutan tahap lengkap: tab Perjalanan pesanan.
// Reusable di OrderDetailPanel, OrdersView.
import StatusBadge from "./StatusBadge";
import { getStage, getSubStatus, labelAlasan, stageMeta, subStatusLabel } from "../utils/soStatus";

// Lencana tahap (induk) — bentuk & warna dari `StatusBadge` + kosakata `sales_order`.
export function StagePill({ order, stage, testId }) {
  const s = stage || getStage(order);
  return <StatusBadge domain="sales_order" status={s} label={stageMeta(s).label} testId={testId} />;
}

/** Alasan yang perlu dikerjakan seseorang (menunggu …) ditulis oranye; keterangan biasa abu. */
const PERLU_PERHATIAN = /menunggu/;
// Alasan "kenapa berhenti di sini" (boleh >1) — TEKS di samping lencana tahap, bukan lencana kedua. "Tahan kredit" tetap
// lencana karena menghentikan pesanan (ikon + teks + warna, CR-T3).
// `sebaris` = di sel tabel: satu baris teks, yang tidak muat menjadi "…" (teks utuh saat disorot).
export function SubStatusChips({ order, subs, testIdPrefix = "substatus", className = "", sebaris = false }) {
  const list = subs || getSubStatus(order);
  if (!list || !list.length) return null;
  return (
    <span className={sebaris ? className : `inline-flex flex-wrap items-center gap-x-1.5 ${className}`}>
      {list.map((k) => (k === "tahan_kredit" ? (
        <StatusBadge key={k} tone="danger" icon="shield" label={subStatusLabel(k)} testId={`${testIdPrefix}-${k}`} />
      ) : (
        <span key={k} data-testid={`${testIdPrefix}-${k}`} className={`text-fs-12 ${sebaris ? "ml-1.5 " : ""}${PERLU_PERHATIAN.test(k) ? "text-kn-warning-text" : "text-kn-text-2"}`}>{labelAlasan(order, k)}</span>
      )))}
    </span>
  );
}
