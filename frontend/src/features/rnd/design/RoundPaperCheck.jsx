/** L03 LN-031 — catatan "sudah dicetak di kertas" tiap ronde (kerja desainer, bukan persetujuan). */
import { useState } from "react";
import { setRoundPaper } from "../rndApi";
import { errMsg } from "../rndMeta";
import { formatDateTime } from "../../../utils/formatters";

const fmtAt = (iso) => (iso ? formatDateTime(iso) : "");   // 23 Okt — baku WIB

export default function RoundPaperCheck({ design, version, canPaper, onDone, onError }) {
  const rnd = (design.rounds || []).find((x) => x.version === version.version) || {};
  const paper = rnd.paper || {};
  const history = rnd.paper_history || [];
  const [busy, setBusy] = useState(false);
  const archived = ["archived", "retired"].includes(design.status);
  const toggle = async () => {
    setBusy(true);
    try {
      await setRoundPaper(design.id, version.version, !paper.checked);
      onDone?.(!paper.checked ? "Tercatat sudah dicetak di kertas." : "Centangnya dibatalkan.");
    } catch (e) { onError?.(errMsg(e, "Belum tersimpan. Coba lagi.")); } finally { setBusy(false); }
  };
  return (
    <div className="flex flex-wrap items-center gap-2 text-fs-14" data-testid={`design-round-paper-${version.version}`} title="Catatan kerja desainer, bukan persetujuan desain">
      <label className={`inline-flex min-h-touch items-center gap-2 ${canPaper && !archived ? "cursor-pointer" : "text-kn-text-2"}`}>
        <input type="checkbox" className="h-4 w-4 accent-kn-action" checked={!!paper.checked} disabled={!canPaper || archived || busy} onChange={toggle}
          data-testid={`design-round-paper-toggle-${version.version}`} />
        Sudah dicetak di kertas
      </label>
      {paper.checked ? <span className="text-fs-12 text-kn-text-2" data-testid={`design-round-paper-info-${version.version}`}>{paper.by}, {fmtAt(paper.at)}</span>
        : history.length ? <span className="text-fs-12 text-kn-text-2">Dibatalkan {paper.by || ""} {fmtAt(paper.at)}</span> : null}
    </div>
  );
}
