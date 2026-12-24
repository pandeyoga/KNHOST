/** VersionsPanel — setiap ronde: berkas, catatan revisi penilai, dan nilai akhir HANYA pada ronde yang di-ACC. */
import { designFileUrl } from "../rndApi";
import { roundLabel } from "../rndMeta";
import { ScoreBadge } from "./ScoreInput";
import { formatDateTime } from "../../../utils/formatters";

const fmtAt = (iso) => (iso ? formatDateTime(iso) : "");   // 23 Okt — baku WIB

export default function VersionsPanel({ design }) {
  const versions = [...(design.versions || [])].sort((a, b) => b.version - a.version);
  const filesOf = (v) => (design.files || []).filter((f) => (f.kind || "artwork") === "artwork" && (f.version || 1) === v);
  return (
    <div className="space-y-2" data-testid="design-versions-panel">
      <p className="rounded-lg bg-kn-action-soft px-3 py-2 text-fs-12 text-kn-action" data-testid="design-versions-score-note">
        Nilai desain diberikan <b>sekali, di akhir saat ACC</b> — ronde revisi tidak dinilai.
      </p>
      {versions.map((v) => {
        const files = filesOf(v.version);
        const isCur = v.version === design.version;
        return (
          <div key={v.version} data-testid={`design-version-${v.version}`}
            className={`rounded-lg border p-3 ${isCur ? "border-kn-action bg-kn-action-soft" : "border-kn-divider bg-white"}`}>
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <p className="text-fs-13 font-bold">{roundLabel(v.version)} <span className="font-mono text-fs-12 text-kn-text-2">v{v.version}</span>
                  {isCur && <span className="ml-1 rounded bg-kn-action px-1.5 py-0.5 text-fs-12 text-white">ronde berjalan</span>}
                  {v.acc && <span className="ml-1 rounded bg-kn-success-solid px-1.5 py-0.5 text-fs-12 text-white">ACC FINAL</span>}</p>
                <p className="text-fs-12 text-kn-text-2">{v.revision_note ? <><b>Catatan revisi:</b> {v.revision_note}</> : (v.note || "—")} · {v.by} · {fmtAt(v.at)}</p>
              </div>
              {v.acc ? (
                <div className="text-right">
                  <ScoreBadge value={v.score} acc size="lg" testId={`design-version-score-${v.version}`} />
                  {v.score_by && <p className="mt-0.5 text-fs-12 text-kn-text-2">oleh {v.score_by} · {fmtAt(v.score_at)}</p>}
                </div>
              ) : <span className="text-fs-12 text-kn-text-2" data-testid={`design-version-score-${v.version}`}>tanpa nilai (bukan ronde ACC)</span>}
            </div>
            {v.acc && v.score_note && (
              <p className="mt-2 rounded bg-white/80 px-2 py-1 text-fs-12 text-kn-neutral" data-testid={`design-version-scorenote-${v.version}`}>
                <b>Catatan penilai:</b> {v.score_note}
              </p>
            )}
            <div className="mt-2 flex flex-wrap gap-1.5">
              {files.map((f) => (
                <a key={f.id} href={designFileUrl(design.id, f.id)} target="_blank" rel="noreferrer" title={f.filename}
                  className="block h-14 w-14 overflow-hidden rounded border border-kn-divider bg-kn-neutral-soft">
                  {f.content_type?.startsWith("image/")
                    ? <img src={designFileUrl(design.id, f.id)} alt={f.filename} className="h-full w-full object-cover" />
                    : <span className="flex h-full items-center justify-center text-fs-12">PDF</span>}
                </a>
              ))}
              {files.length === 0 && <span className="text-fs-12 text-kn-text-2">belum ada berkas untuk ronde ini</span>}
            </div>
          </div>
        );
      })}
    </div>
  );
}
