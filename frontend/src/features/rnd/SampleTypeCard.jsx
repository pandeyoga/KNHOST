/**
 * SampleTypeCard — kartu galeri sample per jenis (cermin `DesignCard`): foto bukti terbaru, nomor & judul, keterangan, status.
 */
import StatusBadge from "../../components/StatusBadge";
import { sampleRevisionCount } from "../../components/RevisionProgress";
import { formatDate, formatQty } from "../../utils/formatters";
import ProofImage from "./ProofImage";
import { roundProofUrl } from "./rndApi";
import { nadaPil, ROUND_RESULT_META, SAMPLE_STATUS_META } from "./rndMeta";
import { roundTypeOf } from "./sampleTypeMeta";

export function typeRoundsOf(sample, code) {
  return (sample.rounds || []).filter((r) => roundTypeOf(r, sample) === code);
}

export default function SampleTypeCard({ s, code, onOpen }) {
  const meta = SAMPLE_STATUS_META[s.status] || SAMPLE_STATUS_META.draft;
  const rounds = typeRoundsOf(s, code);
  const withProof = [...rounds].reverse().find((r) => (r.attachments || []).length > 0);
  const cover = withProof ? withProof.attachments[withProof.attachments.length - 1] : null;
  const proofs = rounds.reduce((a, r) => a + (r.attachments || []).length, 0);
  const best = rounds.reduce((a, r) => (r.score != null ? Math.max(a ?? 0, Number(r.score)) : a), null);
  const last = rounds[rounds.length - 1];
  const lastMeta = last ? (ROUND_RESULT_META[last.result || ""] || ROUND_RESULT_META[""]) : null;
  const suppliers = (s.participants || []).map((p) => p.supplier_name).filter(Boolean);
  const overdue = rounds.some((r) => r.overdue);
  const revisi = sampleRevisionCount(s);
  const sp = s.spec_summary;
  const hex = s.color_target?.hex;
  const baris = [
    sp ? [sp.product_sku, sp.fabric_type, sp.gramasi && `${formatQty(sp.gramasi)} gsm`, sp.lebar && `lebar ${formatQty(sp.lebar)} cm`].filter(Boolean).join(", ") || sp.number : "Belum ada spesifikasi",
    [s.color_target?.name, s.design_code, s.decision?.supplier_name ? `pemenang ${s.decision.supplier_name}` : suppliers.join(", ") || "belum ada pemasok"].filter(Boolean).join(", "),
    [lastMeta ? `Ronde ${rounds.length}, ${lastMeta.label.toLowerCase()}` : "Belum ada ronde", `${proofs} bukti`, revisi > 0 && `${revisi} kali revisi`].filter(Boolean).join(", "),
  ];
  return (
    <button type="button" onClick={onOpen} data-testid={`sample-type-card-${s.id}`}
      className="overflow-hidden rounded-lg border border-kn-divider bg-white text-left hover:border-kn-action">
      <span className="flex h-28 items-center justify-center bg-kn-neutral-soft">
        {cover ? (
          <ProofImage url={roundProofUrl(s.id, withProof.id, cover.id)} attachment={cover} alt={s.title} className="h-full w-full" testId={`sample-type-cover-${s.id}`} />
        ) : hex ? (
          <span className="h-full w-full" style={{ background: hex }} data-testid={`sample-type-swatch-${s.id}`} />
        ) : <span className="text-fs-12 text-kn-text-2">Belum ada foto</span>}
      </span>
      <span className="grid gap-1 p-3">
        <span className="flex items-center justify-between gap-2">
          <b className="min-w-0 truncate text-fs-14" data-testid={`sample-type-number-${s.id}`}>{s.number}</b>
          <span className="shrink-0" data-testid={`sample-type-status-${s.id}`}><StatusBadge tone={nadaPil(meta.cls)} label={meta.label} /></span>
        </span>
        <span className="truncate text-fs-14">{s.title}</span>
        <span className={`truncate text-fs-12 ${sp ? "text-kn-text-2" : "text-kn-warning-text"}`} data-testid={`sample-type-spec-${s.id}`}>{baris[0]}</span>
        <span className="truncate text-fs-12 text-kn-text-2">{baris[1]}</span>
        <span className="flex items-center justify-between gap-2 text-fs-12 text-kn-text-2">
          <span className="truncate">{baris[2]}</span>
          {best != null && <span className="shrink-0" data-testid={`sample-type-score-${s.id}`}>Nilai <b className="text-kn-text">{best}</b></span>}
        </span>
        {s.target_date && <span className={`text-fs-12 ${overdue ? "font-semibold text-kn-danger-text" : "text-kn-text-2"}`}>{overdue ? "Terlambat, target" : "Target"} {formatDate(s.target_date)}</span>}
      </span>
    </button>
  );
}
