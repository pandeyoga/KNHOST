/**
 * SampleRoundList — ronde tiap pemasok untuk satu jenis sample: tanggal, bukti, hasil ukur, dan penilaiannya. Ronde terakhir
 * terbuka dengan tombol langkah berikutnya; yang sudah lewat ringkas.
 */
import MediaLightbox from "../../components/MediaLightbox";   // UAT 24 Okt (P17) — pratinjau di halaman
import { useEffect, useRef, useState } from "react";
import { Upload } from "lucide-react";
import Button from "../../components/Button";
import { revisionLabel } from "../../components/RevisionProgress";
import StatusBadge from "../../components/StatusBadge";
import { formatCurrency, formatDateTime } from "../../utils/formatters";
import ProofImage from "./ProofImage";
import { roundProofUrl } from "./rndApi";
import { ROUND_RESULT_META } from "./rndMeta";
import { measurementMeta, roundTypeOf, sampleTypesOf, typeLabel } from "./sampleTypeMeta";

const fmtAt = formatDateTime;   // 23 Okt — baku WIB ("—" bila kosong)
const fmtD = (iso) => (iso ? new Date(String(iso).length <= 10 ? `${iso}T00:00:00` : iso).toLocaleDateString("id-ID", { dateStyle: "medium" }) : "—");

const PESERTA = {
  acc: { tone: "success", label: "ACC" }, rejected: { tone: "danger", label: "Ditolak" },
  responded: { tone: "info", label: "Sudah kirim hasil" }, invited: { tone: "neutral", label: "Diminta" },
};

export default function SampleRoundList({ sample, types, measurements, canSubmit,
  canAssess, onUpload, onSubmit, onAssess, onOpenRound, busy, loading = false,
  highlightRoundId = "", onlyType = "" }) {
  const kinds = onlyType ? [onlyType] : sampleTypesOf(sample);
  const decided = sample.status === "decided" || sample.status === "cancelled";
  useEffect(() => {
    if (!highlightRoundId || loading) return;
    const el = document.querySelector(`[data-testid="round-row-${highlightRoundId}"]`);
    if (el) el.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [highlightRoundId, loading, sample?.id]);

  if (loading) return <div className="grid gap-2" data-testid="sample-rounds-loading">{[0, 1].map((n) => <div key={n} className="h-16 animate-pulse rounded-md bg-kn-neutral-soft" />)}</div>;

  return (
    <div className="grid gap-5" data-testid="sample-rounds">
      {(sample.participants || []).map((p) => (
        <div key={p.supplier_id} data-testid={`sample-participant-${p.supplier_id}`}>
          <p className="flex flex-wrap items-center gap-2 text-fs-14 font-semibold">{p.supplier_name}
            <span data-testid={`participant-status-${p.supplier_id}`}><StatusBadge {...(PESERTA[p.status] || PESERTA.invited)} /></span>
            {p.overdue && <span className="font-normal text-fs-12 text-kn-warning-text">pernah terlambat</span>}
          </p>
          {kinds.map((tc) => {
            const rounds = (sample.rounds || [])
              .filter((r) => r.supplier_id === p.supplier_id && roundTypeOf(r, sample) === tc)
              .slice().sort((a, b) => (a.round_no || 0) - (b.round_no || 0));
            const last = rounds[rounds.length - 1];
            const canOpenNext = !decided && last && last.result === "revisi";
            return (
              <div key={tc} data-testid={`sample-type-block-${p.supplier_id}-${tc}`} className="mt-1">
                {kinds.length > 1 && <p className="text-fs-12 text-kn-text-2">{typeLabel(tc, types)}</p>}
                {rounds.length === 0 ? (
                  <p className="text-fs-14 text-kn-text-2" data-testid={`participant-no-rounds-${p.supplier_id}-${tc}`}>Belum diminta ke pemasok ini. Tekan Kirim ke pemasok untuk membuka ronde pertama.</p>
                ) : (
                  <ol className="divide-y divide-kn-row border-y border-kn-divider" data-testid={`sample-round-timeline-${p.supplier_id}-${tc}`}>
                    {rounds.slice().reverse().map((r) => (
                      <RoundBlock key={r.id} r={r} sample={sample} measurements={measurements} decided={decided}
                        highlight={r.id === highlightRoundId} canSubmit={canSubmit} canAssess={canAssess} busy={busy}
                        onUpload={onUpload} onSubmit={onSubmit} onAssess={onAssess} />
                    ))}
                  </ol>
                )}
                {canOpenNext && canSubmit && <div className="mt-2"><Button disabled={busy} testId={`open-round-${p.supplier_id}-${tc}`} onClick={() => onOpenRound(p, tc)}>Buka ronde {rounds.length + 1}</Button></div>}
              </div>
            );
          })}
        </div>
      ))}
      {(sample.participants || []).length === 0 && (
        <p className="text-fs-14 text-kn-text-2" data-testid="sample-no-participants">Belum dikirim ke pemasok. Boleh dikirim ke lebih dari satu supaya hasilnya bisa dibandingkan.</p>
      )}
    </div>
  );
}

function RoundBlock({ r, sample, measurements, decided, highlight, canSubmit, canAssess, busy, onUpload, onSubmit, onAssess }) {
  const rm = ROUND_RESULT_META[r.result || ""] || ROUND_RESULT_META[""];
  const hasil = r.result ? rm : r.status === "submitted" ? { label: "Menunggu dinilai", nada: "warning" } : rm;
  const meas = Object.entries(r.measurements || {}).filter(([, v]) => v !== null && v !== undefined && v !== "");
  const atts = r.attachments || [];
  const [view, setView] = useState(-1);
  const berkasRef = useRef(null);
  const ukur = meas.map(([k, v]) => { const m = measurementMeta(k, measurements); return `${m.label} ${v}${m.unit ? ` ${m.unit}` : ""}`; }).join(", ");
  return (
    <li className={`grid gap-2 py-3 ${highlight ? "-mx-2 rounded-md bg-kn-warning-soft px-2" : ""}`} data-testid={`round-row-${r.id}`} data-highlight={highlight ? "true" : undefined}>
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 text-fs-14">
        <span><b>Ronde {r.round_no}</b>{Number(r.round_no) > 1 && <span className="ml-1.5 text-kn-text-2" data-testid={`round-revision-${r.id}`}>{revisionLabel(r.round_no)}</span>}</span>
        <span className="flex items-center gap-2" data-testid={`round-result-${r.id}`}>{r.score != null && <span className="text-kn-text-2">nilai {r.score}</span>}<StatusBadge tone={hasil.nada} label={hasil.label} /></span>
      </div>
      <p className="text-fs-12 text-kn-text-2">
        Dikirim {fmtD(r.sent_at)}{r.opened_by ? ` oleh ${r.opened_by}` : ""}, tenggat <span className={r.overdue ? "font-semibold text-kn-danger-text" : ""}>{fmtD(r.due_date)}{r.overdue ? " (terlambat)" : ""}</span>, {r.received_at ? `diterima ${fmtAt(r.received_at)}` : "belum diterima"}
      </p>
      {atts.length > 0 && (
        <div className="grid grid-cols-[repeat(auto-fill,minmax(88px,1fr))] gap-2">
          {atts.map((a, i) => (
            <button type="button" key={a.id} onClick={() => setView(i)} title={a.filename} aria-label={`Buka ${a.filename}`} data-testid={`round-file-${a.id}`}
              className="overflow-hidden rounded-md border border-kn-divider bg-white hover:border-kn-action">
              <ProofImage url={roundProofUrl(sample.id, r.id, a.id)} attachment={a} alt={a.filename} className="aspect-square w-full" />
            </button>
          ))}
        </div>
      )}
      {view >= 0 && <MediaLightbox items={atts.map((a) => ({ url: roundProofUrl(sample.id, r.id, a.id), filename: a.filename, content_type: a.content_type }))}
        index={view} onClose={() => setView(-1)} testId={`round-lightbox-${r.id}`} />}
      {(r.note || meas.length > 0 || Number(r.cost) > 0) && (
        <div className="text-fs-14" data-testid={`round-meas-${r.id}`}>
          {r.note && <p>{r.note}{r.performed_by ? <span className="text-kn-text-2"> ({r.performed_by}{r.recorded_by && r.recorded_by !== r.performed_by ? `, dicatat ${r.recorded_by}` : ""})</span> : null}</p>}
          {meas.length > 0 && <p className="text-kn-text-2">Hasil ukur: {ukur}</p>}
          {Number(r.cost) > 0 && <p className="text-kn-text-2">Biaya {formatCurrency(r.cost)}</p>}
        </div>
      )}
      {r.status === "assessed" && (
        <p className="text-fs-14" data-testid={`round-qc-${r.id}`}>
          {r.assess_note && <span className="whitespace-pre-wrap">{r.assess_note} </span>}
          <span className="text-fs-12 text-kn-text-2">Dinilai {r.assessed_by || r.qc?.by || "penilai"}, {fmtAt(r.assessed_at || r.qc?.at)}</span>
        </p>
      )}

      {!decided && r.status === "open" && canSubmit && (
        <div className="flex flex-wrap items-center gap-2">
          <input ref={berkasRef} type="file" className="hidden" accept="image/*,.pdf" data-testid={`round-upload-${r.id}`}
            onChange={(e) => { const file = e.target.files?.[0]; if (file) onUpload(r, file); e.target.value = ""; }} />
          <Button jenis={atts.length ? undefined : "utama"} icon={Upload} disabled={busy} testId={`round-upload-label-${r.id}`} onClick={() => berkasRef.current?.click()}>Unggah bukti</Button>
          <Button jenis={atts.length ? "utama" : undefined} disabled={busy} testId={`round-submit-${r.id}`} onClick={() => onSubmit(r)}>Setor hasil</Button>
          {atts.length === 0 && <span className="text-fs-12 text-kn-text-2">Bukti wajib ada sebelum hasilnya disetor.</span>}
        </div>
      )}
      {!decided && r.status === "submitted" && canAssess && <div><Button jenis="utama" disabled={busy} testId={`round-assess-${r.id}`} onClick={() => onAssess(r)}>Nilai hasil</Button></div>}
    </li>
  );
}
