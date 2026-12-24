/** RoundsTimeline — Ringkasan vertikal per ronde: judul ronde → berkas yang dikirim → komentar revisi / ACC + nilai di akhir. */
import { useState } from "react";
import MediaLightbox from "../../../components/MediaLightbox";   // UAT 24 Okt (P17) — pratinjau di halaman
import DesignImage from "./DesignImage";
import { CheckCircle2, Clock, Download, MessageSquareText, RotateCcw, Upload } from "lucide-react";
import { designFileUrl, uploadDesignKindFile, deleteDesignFile } from "../rndApi";
import { errMsg, fmtScore, roundLabel } from "../rndMeta";
import { ScoreBadge } from "./ScoreInput";
import { Trash2 } from "lucide-react";
import RoundPaperCheck from "./RoundPaperCheck";
import { formatDateTime } from "../../../utils/formatters";

const fmtAt = formatDateTime;   // 23 Okt — baku WIB ("—" bila kosong)

export default function RoundsTimeline({ design, canEdit, canPaper, onDone, onError }) {
  const versions = [...(design.versions || [])].sort((a, b) => a.version - b.version);
  const filesOf = (v) => (design.files || []).filter((f) => (f.kind || "artwork") === "artwork" && (f.version || 1) === v);
  const cur = design.version;
  const [view, setView] = useState(null);   // { items, index }
  const inReview = ["pending_approval", "in_review"].includes(design.status);

  const uploadAll = async (list) => {
    let ok = 0;
    for (const file of list) {
      try { await uploadDesignKindFile(design.id, "artwork", file); ok += 1; }
      catch (e) { onError?.(errMsg(e, `Unggah "${file.name}" gagal.`)); }
    }
    if (ok) onDone?.(`${ok} berkas desain terunggah pada ${roundLabel(cur)}.`);
  };

  return (
    <ol className="relative space-y-4 border-l-2 border-kn-divider pl-5" data-testid="design-rounds-timeline">
      {view && <MediaLightbox items={view.items} index={view.index} onClose={() => setView(null)} testId="design-rounds-lightbox" />}
      {versions.map((v) => {
        const files = filesOf(v.version);
        const isCur = v.version === cur;
        const revNote = versions.find((x) => x.version === v.version + 1)?.revision_note || "";
        const state = v.acc ? "acc" : revNote ? "revision" : isCur && inReview ? "review" : "open";
        const dot = { acc: "bg-kn-success-solid", revision: "bg-kn-danger", review: "bg-kn-action", open: "bg-kn-text-2" }[state];
        return (
          <li key={v.version} className="relative" data-testid={`design-round-block-${v.version}`}>
            <span className={`absolute -left-[27px] top-1 h-3.5 w-3.5 rounded-full ring-4 ring-white ${dot}`} />
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-fs-13 font-bold text-kn-text">
                {roundLabel(v.version)}
                <span className="ml-2 font-mono text-fs-12 font-normal text-kn-text-2">v{v.version}</span>
                {isCur && !v.acc && <span className="ml-2 rounded bg-kn-action px-1.5 py-0.5 text-fs-12 font-semibold text-white">ronde berjalan</span>}
              </h3>
              <span className="text-fs-12 text-kn-text-2">{v.by ? `${v.by} · ` : ""}{fmtAt(v.at)}</span>
            </div>
            {v.note && v.version > 1 && <p className="mt-0.5 text-fs-12 text-kn-text-2">Catatan ronde: {v.note}</p>}

            <div className="mt-2 rounded-lg border border-kn-divider bg-kn-neutral-soft p-2.5">
              <div className="mb-1.5 flex items-center justify-between">
                <p className="text-fs-12 font-bold text-kn-text-2">Berkas dikirim · {files.length}</p>
                {isCur && canEdit && (
                  <label className="secondary-button cursor-pointer !py-1 text-fs-12" data-testid="design-upload-artwork-label">
                    <Upload size={12} /> Unggah berkas desain
                    <input type="file" className="hidden" accept="image/*,.pdf" multiple data-testid="design-upload-artwork"
                      onChange={(e) => { uploadAll(Array.from(e.target.files || [])); e.target.value = ""; }} />
                  </label>
                )}
              </div>
              {files.length === 0 ? (
                <p className="py-3 text-center text-fs-12 text-kn-text-2">belum ada berkas untuk ronde ini</p>
              ) : (
                <div className="grid grid-cols-3 gap-2 sm:grid-cols-4 lg:grid-cols-6">
                  {files.map((f) => (
                    <div key={f.id} className="group relative overflow-hidden rounded-lg border border-kn-divider bg-white" data-testid={`design-file-${f.id}`}>
                      <button type="button" className="block aspect-square w-full bg-kn-neutral-soft" data-testid={`design-round-file-open-${f.id}`}
                        onClick={() => setView({ index: files.indexOf(f), items: files.map((x) => ({ url: designFileUrl(design.id, x.id), filename: x.filename, content_type: x.content_type })) })}>
                        {f.content_type?.startsWith("image/")
                          ? <DesignImage src={designFileUrl(design.id, f.id)} alt={f.filename} className="h-full w-full object-cover" loading="lazy" />
                          : <span className="flex h-full items-center justify-center text-fs-12 font-bold text-kn-text-2">PDF</span>}
                      </button>
                      <div className="px-1.5 py-1 text-fs-12 leading-tight">
                        <p className="truncate font-semibold" title={f.filename}>{f.filename}</p>
                        <p className="text-kn-text-2">{f.uploaded_by || ""}</p>
                      </div>
                      {isCur && canEdit && (
                        <button className="absolute right-1 top-1 hidden rounded bg-white/90 p-1 text-kn-danger-text shadow group-hover:block" title="Hapus berkas"
                          data-testid={`design-file-delete-${f.id}`}
                          onClick={() => deleteDesignFile(design.id, f.id).then(() => onDone?.("Berkas dihapus.")).catch((e) => onError?.(errMsg(e)))}>
                          <Trash2 size={11} />
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
            <RoundPaperCheck design={design} version={v} canPaper={canPaper} onDone={onDone} onError={onError} />

            {revNote && (
              <div className="mt-2 flex gap-2 rounded-lg border border-kn-danger-text bg-kn-danger-soft px-3 py-2" data-testid={`design-round-comment-${v.version}`}>
                <RotateCcw size={14} className="mt-0.5 shrink-0 text-kn-danger-text" />
                <div className="text-fs-12 text-kn-danger-text">
                  <p className="font-bold">Komentar revisi penilai</p>
                  <p className="whitespace-pre-wrap">{revNote}</p>
                  <p className="mt-0.5 text-fs-12 opacity-70">{design.rejected_by || "penilai"} · {fmtAt(versions.find((x) => x.version === v.version + 1)?.at)} → dibuka {roundLabel(v.version + 1)}</p>
                </div>
              </div>
            )}
            {v.acc && (
              <div className="mt-2 flex flex-wrap items-start justify-between gap-2 rounded-lg border border-kn-success-text bg-kn-success-soft px-3 py-2" data-testid={`design-round-acc-${v.version}`}>
                <div className="flex gap-2 text-fs-12 text-kn-success-text">
                  <CheckCircle2 size={14} className="mt-0.5 shrink-0 text-kn-success-text" />
                  <div>
                    <p className="font-bold">ACC — nilai akhir {fmtScore(v.score)}/2</p>
                    {v.score_note && <p className="whitespace-pre-wrap">{v.score_note}</p>}
                    <p className="mt-0.5 text-fs-12 opacity-70">{v.score_by || "penilai"} · {fmtAt(v.score_at)}</p>
                  </div>
                </div>
                <ScoreBadge value={v.score} acc size="lg" testId={`design-version-score-${v.version}`} />
              </div>
            )}
            {!v.acc && !revNote && isCur && (
              <p className="mt-2 flex items-center gap-1.5 text-fs-12 text-kn-text-2" data-testid="design-round-waiting">
                {inReview ? <><Clock size={12} /> Menunggu keputusan penilai (ACC / revisi).</>
                  : <><MessageSquareText size={12} /> Unggah berkas ronde ini lalu <b>Ajukan untuk review</b>.</>}
              </p>
            )}
          </li>
        );
      })}
      {["approved", "final_submitted", "active"].includes(design.status) && (
        <li className="relative" data-testid="design-round-block-final">
          <span className={`absolute -left-[27px] top-1 h-3.5 w-3.5 rounded-full ring-4 ring-white ${design.final?.complete ? "bg-kn-action" : "bg-kn-warning-text"}`} />
          <h3 className="text-fs-13 font-bold text-kn-text">Berkas final</h3>
          <p className="text-fs-12 text-kn-text-2">
            <Download size={11} className="mr-1 inline" />
            Mockup {design.final?.mockup_files ?? 0}/1 · File desain asli {design.final?.source_files ?? 0}/1
            {design.status === "active" ? " · Aktif untuk produksi" : design.status === "final_submitted" ? " · diserahkan, menunggu aktivasi" : design.final?.complete ? " · lengkap, siap diserahkan" : " · lengkapi di tab Final"}
          </p>
        </li>
      )}
    </ol>
  );
}
