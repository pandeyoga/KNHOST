/** ScoreInput — nilai 0–2 kelipatan 0,25 (9 pilihan), tampilan segmen. */
import { SCORE_STEPS, fmtScore } from "../rndMeta";
import Button from "../../../components/Button";

export default function ScoreInput({ value, onChange, disabled = false, testId = "score-input", minAcc }) {
  return (
    <div data-testid={testId} className="space-y-1">
      <div className="flex flex-wrap gap-1">
        {SCORE_STEPS.map((s) => {
          // UAT 24 Okt (audit UI tahap 2) — G5-42: `Number(null) === 0` membuat "0" tampak terpilih saat dialog ACC
          // baru dibuka (lalu galat "Beri nilai akhir…"). Kosong = tidak ada yang terpilih.
          const active = value !== null && value !== undefined && value !== "" && Number(value) === s;
          return (
            <Button key={s} jenis={active ? "utama" : "biasa"} aria-pressed={active} disabled={disabled} onClick={() => onChange(s)}
              testId={`${testId}-${String(s).replace(".", "_")}`} className="!min-w-[44px] !px-2 tabular-nums">{fmtScore(s)}</Button>
          );
        })}
      </div>
      {minAcc !== undefined && (
        <p className="text-fs-12 text-kn-text-2">Paling rendah {fmtScore(minAcc)} untuk disetujui.</p>
      )}
    </div>
  );
}
