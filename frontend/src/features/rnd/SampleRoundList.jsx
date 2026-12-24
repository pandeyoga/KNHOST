/**
 * SampleRoundList — riwayat round per **supplier × JENIS** bergaya Design Studio:
 * kotak progres ronde + linimasa vertikal: judul ronde → tanggal (dikirim · tenggat · diterima)
 * → bukti (foto) → catatan hasil supplier → keputusan penilai (ACC / revisi / tolak + skor + catatan + tanggal).
 */
import MediaLightbox from "../../components/MediaLightbox";   // UAT 24 Okt (P17) — pratinjau di halaman
import { useEffect, useState } from "react";
import { CheckCircle2, Clock, FileText, Paperclip, Plus, RotateCcw, Send, Upload, XCircle } from "lucide-react";
import { RoundBoxes, revisionLabel, sampleRoundResult } from "../../components/RevisionProgress";
import { formatCurrency, formatDateTime } from "../../utils/formatters";
import ProofImage from "./ProofImage";
import { roundProofUrl } from "./rndApi";
import { ROUND_RESULT_META } from "./rndMeta";
import { measurementMeta, roundTypeOf, sampleTypesOf, typeLabel } from "./sampleTypeMeta";

const fmtAt = formatDateTime;   // 23 Okt — baku WIB ("—" bila kosong)
const fmtD = (iso) => (iso ? new Date(String(iso).length <= 10 ? `${iso}T00:00:00` : iso).toLocaleDateString("id-ID", { dateStyle: "medium" }) : "—");

// UAT 24 Okt (audit UI tahap 2) — G5-46: vonis QC berlabel (dulu "QC acc" mentah).
const QC_VERDICT_LABEL = { acc: "ACC", revisi: "revisi", tolak: "ditolak", pass: "lulus", fail: "gagal" };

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

  if (loading) {
    return (
      <div className="space-y-2.5" data-testid="sample-rounds-loading">
        {[0, 1].map((i) => <div key={i} className="h-16 animate-pulse rounded-lg bg-kn-neutral-soft" />)}
        <p className="text-center text-fs-12 text-kn-text-2">Memuat riwayat round…</p>
      </div>
    );
  }

  return (
    <div className="space-y-2.5" data-testid="sample-rounds">
      {(sample.participants || []).map((p) => (
        <div key={p.supplier_id} className="rounded-lg border border-kn-divider" data-testid={`sample-participant-${p.supplier_id}`}>
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-kn-divider bg-kn-neutral-soft px-3 py-2">
            <div>
              <p className="text-fs-13 font-bold text-kn-text">{p.supplier_name}</p>
              <p className="text-fs-12 text-kn-text-2">
                {p.rounds || 0} ronde pada {Object.keys(p.types || {}).length || kinds.length} jenis{p.overdue ? " · pernah terlambat" : ""}
              </p>
            </div>
            <span className={`status-pill ${p.status === "acc" ? "pill-success" : p.status === "rejected" ? "pill-danger" : "pill-muted"}`}
              data-testid={`participant-status-${p.supplier_id}`}>
              {p.status === "acc" ? "ACC" : p.status === "rejected" ? "Ditolak" : p.status === "responded" ? "Sudah kirim hasil" : "Diundang"}
            </span>
          </div>

          {kinds.map((tc) => {
            const rounds = (sample.rounds || [])
              .filter((r) => r.supplier_id === p.supplier_id && roundTypeOf(r, sample) === tc)
              .slice().sort((a, b) => (a.round_no || 0) - (b.round_no || 0));
            const last = rounds[rounds.length - 1];
            const canOpenNext = !decided && last && last.result === "revisi";
            const prog = (p.types || {})[tc] || {};
            return (
              <div key={tc} data-testid={`sample-type-block-${p.supplier_id}-${tc}`} className="p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-fs-12 font-bold text-kn-action">
                    {typeLabel(tc, types)}
                    <span className="ml-2 font-normal text-kn-text-2">
                      {rounds.length} ronde{rounds.length > 1 ? ` · ${revisionLabel(rounds.length).toLowerCase()}` : ""}{prog.best_score != null ? ` · skor terbaik ${prog.best_score}` : ""}
                    </span>
                  </p>
                  {canOpenNext && canSubmit && (
                    <button className="secondary-button !px-2 !py-1 text-fs-12" disabled={busy} data-testid={`open-round-${p.supplier_id}-${tc}`} onClick={() => onOpenRound(p, tc)}>
                      <Plus size={12} /> Buka ronde berikutnya
                    </button>
                  )}
                </div>
                {rounds.length > 0 && (
                  <div className="mt-2">
                    <RoundBoxes testId={`sample-rounds-progress-${p.supplier_id}-${tc}`} testPrefix={`sample-round-box-${p.supplier_id}-${tc}`}
                      items={rounds.map((r) => ({
                        key: r.round_no, title: `ronde ${r.round_no} · ${revisionLabel(r.round_no)}`,
                        sub: `${(r.attachments || []).length} bukti${r.score != null ? ` · skor ${r.score}` : ""}`,
                        result: sampleRoundResult(r),
                      }))} />
                  </div>
                )}
                {rounds.length === 0 && (
                  <p className="mt-2 rounded-lg border border-dashed border-kn-divider px-3 py-2.5 text-fs-12 text-kn-text-2" data-testid={`participant-no-rounds-${p.supplier_id}-${tc}`}>
                    Belum ada ronde {typeLabel(tc, types)} untuk mitra ini — kirim permintaannya (tombol <b>Kirim ke supplier</b>) untuk membuka ronde 1.
                  </p>
                )}

                {rounds.length > 0 && (
                  <ol className="relative mt-3 space-y-4 border-l-2 border-kn-divider pl-5" data-testid={`sample-round-timeline-${p.supplier_id}-${tc}`}>
                    {rounds.map((r) => (
                      <RoundBlock key={r.id} r={r} sample={sample} measurements={measurements} decided={decided}
                        highlight={r.id === highlightRoundId} canSubmit={canSubmit} canAssess={canAssess} busy={busy}
                        onUpload={onUpload} onSubmit={onSubmit} onAssess={onAssess} />
                    ))}
                  </ol>
                )}
              </div>
            );
          })}
        </div>
      ))}
      {(sample.participants || []).length === 0 && (
        <p className="rounded-lg border border-dashed border-kn-divider px-3 py-6 text-center text-fs-12 text-kn-text-2" data-testid="sample-no-participants">
          Belum dikirim ke supplier. Pilih supplier lalu kirim permintaan — boleh lebih dari satu supaya hasilnya bisa dibandingkan, dan boleh beberapa jenis sekaligus.
        </p>
      )}
    </div>
  );
}

function RoundBlock({ r, sample, measurements, decided, highlight, canSubmit, canAssess, busy, onUpload, onSubmit, onAssess }) {
  const rm = ROUND_RESULT_META[r.result || ""] || ROUND_RESULT_META[""];
  const state = sampleRoundResult(r);
  const dot = { acc: "bg-kn-success-solid", revision: "bg-kn-danger", rejected: "bg-kn-danger-text", review: "bg-kn-action", draft: "bg-kn-text-2" }[state];
  const meas = Object.entries(r.measurements || {}).filter(([, v]) => v !== null && v !== undefined && v !== "");
  const atts = r.attachments || [];
  const [view, setView] = useState(-1);
  return (
    <li className={`relative ${highlight ? "rounded-lg bg-kn-warning-soft p-2 ring-1 ring-inset ring-kn-warning-text" : ""}`} data-testid={`round-row-${r.id}`} data-highlight={highlight ? "true" : undefined}>
      <span className={`absolute -left-[27px] top-1 h-3.5 w-3.5 rounded-full ring-4 ring-white ${dot}`} style={highlight ? { left: "-35px" } : undefined} />
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="text-fs-13 font-bold text-kn-text">
          ronde {r.round_no}
          <span className="ml-1.5 rounded bg-kn-neutral-soft px-1.5 py-px text-fs-12 font-bold text-kn-text-2" data-testid={`round-revision-${r.id}`}>{revisionLabel(r.round_no)}</span>
          {r.overdue && <span className="ml-1.5 rounded bg-kn-danger-soft px-1.5 py-px text-fs-12 font-bold text-kn-danger-text">TERLAMBAT</span>}
        </h4>
        <span className="text-fs-12 font-bold" style={{ color: rm.tone }} data-testid={`round-result-${r.id}`}>
          {rm.label}{r.score != null ? ` · skor ${r.score}` : ""}
        </span>
      </div>
      <p className="mt-0.5 text-fs-12 text-kn-text-2">
        Dikirim {fmtD(r.sent_at)}{r.opened_by ? ` oleh ${r.opened_by}` : ""} · Tenggat <b className={r.overdue ? "text-kn-danger-text" : ""}>{fmtD(r.due_date)}</b> · Diterima {r.received_at ? <b className="text-kn-text">{fmtAt(r.received_at)}</b> : "belum"}
      </p>

      <div className="mt-2 rounded-lg border border-kn-divider bg-kn-neutral-soft p-2.5">
        <p className="mb-1.5 text-fs-12 font-bold text-kn-text-2">Bukti dikirim · {atts.length}</p>
        {atts.length === 0 ? (
          <p className="flex items-center justify-center gap-1 py-2 text-fs-12 text-kn-warning-text">
            <Paperclip size={11} /> belum ada bukti{r.status === "open" ? " — wajib diunggah sebelum disetor" : ""}
          </p>
        ) : (
          <div className="grid grid-cols-4 gap-2 sm:grid-cols-6">
            {atts.map((a, i) => (
              <button type="button" key={a.id} onClick={() => setView(i)} title={a.filename} data-testid={`round-file-${a.id}`}
                className="block overflow-hidden rounded-lg border border-kn-divider bg-white text-left hover:border-kn-action">
                <ProofImage url={roundProofUrl(sample.id, r.id, a.id)} attachment={a} alt={a.filename} className="aspect-square w-full" />
                <p className="truncate px-1.5 py-1 text-fs-12 font-semibold">{a.filename}</p>
              </button>
            ))}
          </div>
        )}
        {view >= 0 && <MediaLightbox items={atts.map((a) => ({ url: roundProofUrl(sample.id, r.id, a.id), filename: a.filename, content_type: a.content_type }))}
          index={view} onClose={() => setView(-1)} testId={`round-lightbox-${r.id}`} />}
        {(r.note || meas.length > 0 || Number(r.cost) > 0) && (
          <div className="mt-2 border-t border-kn-divider pt-2 text-fs-12 text-kn-neutral" data-testid={`round-meas-${r.id}`}>
            {r.note && <p className="flex gap-1.5"><FileText size={12} className="mt-0.5 shrink-0 text-kn-text-2" /><span><b>Catatan hasil:</b> “{r.note}”{r.performed_by ? ` — dikerjakan ${r.performed_by}` : ""}{r.recorded_by && r.recorded_by !== r.performed_by ? ` · dicatat ${r.recorded_by}` : ""}</span></p>}
            {meas.length > 0 && (
              <p className="mt-1 text-fs-12 text-kn-text-2">
                Hasil ukur: {meas.map(([k, v]) => { const m = measurementMeta(k, measurements); return `${m.label} ${v}${m.unit ? ` ${m.unit}` : ""}`; }).join(" · ")}
              </p>
            )}
            {Number(r.cost) > 0 && <p className="mt-1 text-fs-12 text-kn-text-2">Biaya sample: {formatCurrency(r.cost)}</p>}
          </div>
        )}
      </div>

      {r.status === "assessed" && (
        <div className={`mt-2 flex gap-2 rounded-lg border px-3 py-2 ${r.result === "acc" ? "border-kn-success-text bg-kn-success-soft" : r.result === "revisi" ? "border-kn-danger-text bg-kn-danger-soft" : "border-kn-danger-text bg-kn-danger-soft"}`}
          data-testid={`round-qc-${r.id}`}>
          {r.result === "acc" ? <CheckCircle2 size={14} className="mt-0.5 shrink-0 text-kn-success-text" /> : r.result === "revisi" ? <RotateCcw size={14} className="mt-0.5 shrink-0 text-kn-danger-text" /> : <XCircle size={14} className="mt-0.5 shrink-0 text-kn-danger-text" />}
          <div className="text-fs-12" style={{ color: rm.tone }}>
            <p className="font-bold">{r.result === "acc" ? `ACC — skor ${r.score ?? "—"}` : r.result === "revisi" ? "Komentar revisi penilai" : "Ditolak — supplier tidak dilanjutkan"}</p>
            {r.assess_note && <p className="whitespace-pre-wrap text-kn-neutral">{r.assess_note}</p>}
            <p className="mt-0.5 text-fs-12 opacity-70">{r.assessed_by || r.qc?.by || "penilai"} · {fmtAt(r.assessed_at || r.qc?.at)}{r.qc?.verdict ? ` · QC: ${QC_VERDICT_LABEL[r.qc.verdict] || r.qc.verdict}` : ""}{r.result === "revisi" ? ` → ${revisionLabel(r.round_no + 1)} dibuka` : ""}</p>
          </div>
        </div>
      )}
      {r.status === "submitted" && (
        <p className="mt-2 flex items-center gap-1.5 text-fs-12 text-kn-action"><Clock size={12} /> Hasil sudah disetor — menunggu penilaian (ACC / revisi / tolak).</p>
      )}

      {!decided && (
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          {r.status === "open" && canSubmit && (
            <>
              <label className="secondary-button !px-2 !py-1 text-fs-12 cursor-pointer" data-testid={`round-upload-label-${r.id}`}>
                <Upload size={12} /> Unggah bukti
                <input type="file" className="hidden" accept="image/*,.pdf" data-testid={`round-upload-${r.id}`}
                  onChange={(e) => { const file = e.target.files?.[0]; if (file) onUpload(r, file); e.target.value = ""; }} />
              </label>
              <button className="primary-button !px-2 !py-1 text-fs-12" disabled={busy} data-testid={`round-submit-${r.id}`} onClick={() => onSubmit(r)}>
                <Send size={12} /> Setor hasil
              </button>
            </>
          )}
          {r.status === "submitted" && canAssess && (
            <button className="primary-button !px-2 !py-1 text-fs-12" disabled={busy} data-testid={`round-assess-${r.id}`} onClick={() => onAssess(r)}>
              <CheckCircle2 size={12} /> Nilai hasil
            </button>
          )}
        </div>
      )}
    </li>
  );
}
