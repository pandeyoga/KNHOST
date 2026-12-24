/** RoundsTimeline — ronde desain, yang terbaru dulu: berkas yang dikirim, lalu komentar revisi atau ACC dengan nilainya. */
import StatusBadge from "../../../components/StatusBadge";
import { formatDateTime } from "../../../utils/formatters";
import { fmtScore, roundLabel } from "../rndMeta";
import BerkasGaleri, { TombolUnggah } from "./BerkasGaleri";
import RoundPaperCheck from "./RoundPaperCheck";

const KEADAAN = {
  acc: { tone: "success", label: "ACC" }, revision: { tone: "warning", label: "Diminta revisi" },
  review: { tone: "info", label: "Menunggu dinilai" }, open: { tone: "neutral", label: "Sedang dikerjakan" },
};

export default function RoundsTimeline({ design, canEdit, canPaper, onDone, onError }) {
  const versions = [...(design.versions || [])].sort((a, b) => b.version - a.version);
  const cur = design.version;
  const inReview = ["pending_approval", "in_review"].includes(design.status);
  const fin = design.final || {};
  return (
    <ol className="divide-y divide-kn-row border-y border-kn-divider" data-testid="design-rounds-timeline">
      {["approved", "final_submitted", "active"].includes(design.status) && (
        <li className="flex flex-wrap items-center justify-between gap-2 py-3 text-fs-14" data-testid="design-round-block-final">
          <span><b>Berkas final</b><span className="ml-2 text-kn-text-2">{fin.mockup_files ?? 0} mockup, {fin.source_files ?? 0} file asli</span></span>
          <StatusBadge tone={design.status === "active" ? "success" : fin.complete ? "info" : "warning"}
            label={design.status === "active" ? "Dipakai produksi" : design.status === "final_submitted" ? "Diserahkan" : fin.complete ? "Siap diserahkan" : "Belum lengkap"} />
        </li>
      )}
      {versions.map((v) => {
        const files = (design.files || []).filter((f) => (f.kind || "artwork") === "artwork" && (f.version || 1) === v.version);
        const isCur = v.version === cur;
        const berikut = versions.find((x) => x.version === v.version + 1);
        const revNote = berikut?.revision_note || "";
        const k = KEADAAN[v.acc ? "acc" : revNote ? "revision" : isCur && inReview ? "review" : "open"];
        return (
          <li key={v.version} className="grid gap-2 py-3" data-testid={`design-round-block-${v.version}`}>
            <div className="flex flex-wrap items-center justify-between gap-2 text-fs-14">
              <span><b>{roundLabel(v.version)}</b><span className="ml-2 text-fs-12 text-kn-text-2">{[v.by, formatDateTime(v.at)].filter(Boolean).join(", ")}</span></span>
              <span className="flex items-center gap-2">{v.acc && <span className="text-kn-text-2" data-testid={`design-version-score-${v.version}`}>nilai {fmtScore(v.score)} dari 2</span>}<StatusBadge tone={k.tone} label={k.label} /></span>
            </div>
            {v.note && v.version > 1 && <p className="text-fs-14 text-kn-text-2">{v.note}</p>}
            {files.length > 0
              ? <BerkasGaleri design={design} files={files} bisaHapus={isCur && canEdit} onDone={onDone} onError={onError} testId="design-rounds-lightbox" bukaTestId={(f) => `design-round-file-open-${f.id}`} />
              : <p className="text-fs-14 text-kn-text-2">Belum ada berkas di ronde ini.</p>}
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
              {isCur && canEdit && <TombolUnggah design={design} kind="artwork" accept="image/*,.pdf" label="Unggah berkas desain" utama={files.length === 0}
                pesan={(n) => `${n} berkas terunggah di ${roundLabel(cur)}.`} onDone={onDone} onError={onError} />}
              <RoundPaperCheck design={design} version={v} canPaper={canPaper} onDone={onDone} onError={onError} />
            </div>
            {revNote && (
              <p className="text-fs-14" data-testid={`design-round-comment-${v.version}`}><span className="whitespace-pre-wrap">{revNote}</span>
                <span className="block text-fs-12 text-kn-text-2">{design.rejected_by || "Penilai"}, {formatDateTime(berikut?.at)}</span></p>
            )}
            {v.acc && (
              <p className="text-fs-14" data-testid={`design-round-acc-${v.version}`}>{v.score_note && <span className="whitespace-pre-wrap">{v.score_note}</span>}
                <span className="block text-fs-12 text-kn-text-2">{v.score_by || "Penilai"}, {formatDateTime(v.score_at)}</span></p>
            )}
            {!v.acc && !revNote && isCur && !inReview && files.length > 0 && <p className="text-fs-12 text-kn-text-2" data-testid="design-round-waiting">Kalau berkasnya sudah lengkap, tekan Ajukan di atas.</p>}
          </li>
        );
      })}
    </ol>
  );
}
