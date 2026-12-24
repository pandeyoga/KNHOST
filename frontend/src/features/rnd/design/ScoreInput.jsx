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
          return (
            <button key={s} type="button" disabled={disabled} onClick={() => onChange(s)}
              data-testid={`${testId}-${String(s).replace(".", "_")}`}
              className={`h-9 min-w-[44px] rounded-md max-sm:h-11 border px-2 text-fs-14 font-semibold tabular-nums ${active
                ? "border-kn-action bg-kn-action text-white"
                : "border-kn-divider bg-white text-kn-text hover:border-kn-action"}`}>
              {fmtScore(s)}
            </button>
          );
        })}
      </div>
      {minAcc !== undefined && (
        <p className="text-fs-12 text-kn-text-2">Paling rendah {fmtScore(minAcc)} untuk disetujui.</p>
      )}
    </div>
  );
}
