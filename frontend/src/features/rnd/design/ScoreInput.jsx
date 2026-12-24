/** ScoreInput — nilai 0–2 kelipatan 0,25 (9 pilihan), tampilan segmen. */
import { SCORE_STEPS, fmtScore } from "../rndMeta";

export default function ScoreInput({ value, onChange, disabled = false, testId = "score-input", minAcc }) {
  return (
    <div data-testid={testId} className="space-y-1">
      <div className="flex flex-wrap gap-1">
        {SCORE_STEPS.map((s) => {
          // UAT 24 Okt (audit UI tahap 2) — G5-42: `Number(null) === 0` membuat "0" tampak terpilih saat dialog ACC
          // baru dibuka (lalu galat "Beri nilai akhir…"). Kosong = tidak ada yang terpilih.
          const active = value !== null && value !== undefined && value !== "" && Number(value) === s;
          const pass = minAcc !== undefined && s >= Number(minAcc);
          return (
            <button key={s} type="button" disabled={disabled} onClick={() => onChange(s)}
              data-testid={`${testId}-${String(s).replace(".", "_")}`}
              className={`min-w-[40px] rounded-md border px-2 py-1 text-fs-12 font-semibold tabular-nums transition-colors ${active
                ? (pass ? "border-kn-success-text bg-kn-success-solid text-white" : "border-kn-warning-text bg-kn-warning-text text-white")
                : `border-kn-divider bg-white text-kn-neutral hover:border-kn-action ${pass ? "" : "opacity-80"}`}`}>
              {fmtScore(s)}
            </button>
          );
        })}
      </div>
      {minAcc !== undefined && (
        <p className="text-fs-12 text-kn-text-2">Ambang ACC: <b>{fmtScore(minAcc)}</b> · skala 0 – 2, kelipatan 0,25</p>
      )}
    </div>
  );
}

export function ScoreBadge({ value, acc = false, size = "sm", testId }) {
  if (value === null || value === undefined) {
    return <span data-testid={testId} className="rounded bg-kn-neutral-soft px-1.5 py-0.5 text-fs-12 text-kn-text-2">belum dinilai</span>;
  }
  const v = Number(value);
  const tone = acc ? "#1A7A3A" : v >= 1.5 ? "#1A7A3A" : v >= 1 ? "#B26A00" : "#C62828";
  return (
    <span data-testid={testId} style={{ color: tone, borderColor: tone }}
      className={`inline-flex items-center gap-1 rounded border bg-white px-1.5 py-0.5 font-bold tabular-nums ${size === "lg" ? "text-fs-14" : "text-fs-12"}`}>
      {fmtScore(v)}<span className="font-normal opacity-70">/2</span>{acc && <span className="text-fs-12">ACC</span>}
    </span>
  );
}
