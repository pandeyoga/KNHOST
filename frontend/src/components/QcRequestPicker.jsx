/** L05 LN-050-T01 — Request QC di checkout: tidak / seluruh roll / sampling. Kirim menunggu QC bila diminta. */
import DecimalInput from "./DecimalInput";

const OPTS = [["none", "Tanpa QC"], ["full", "QC seluruh roll"], ["sampling", "QC sampling"]];

export default function QcRequestPicker({ value, onChange }) {
  const v = value || { mode: "none", pct: 10 };
  return (
    <div className="grid gap-1.5 rounded-xl border border-kn-divider p-2.5" data-testid="checkout-qc-request">
      <p className="text-fs-12 font-semibold text-kn-text-2">Request QC sebelum kirim</p>
      <div className="flex flex-wrap gap-1.5">
        {OPTS.map(([k, label]) => (
          <button key={k} type="button" data-testid={`checkout-qc-${k}`} onClick={() => onChange({ ...v, mode: k })}
            className={`rounded-full px-2.5 py-1 text-fs-12 font-semibold ${v.mode === k ? "bg-kn-action text-white" : "bg-kn-neutral-soft text-kn-neutral"}`}>{label}</button>
        ))}
        {v.mode === "sampling" && (
          <label className="flex items-center gap-1 text-fs-12">
            <DecimalInput min="1" max="100" className="field !w-16 !py-0.5" value={v.pct}
              onChange={(pct) => onChange({ ...v, pct })} data-testid="checkout-qc-pct" />% roll
          </label>
        )}
      </div>
      {v.mode !== "none" && <p className="text-fs-12 text-kn-warning-text" data-testid="checkout-qc-note">Pengiriman ditahan sampai SPK QC pesanan selesai & diterima.</p>}
    </div>
  );
}

export const qcPayload = (v) => ({ qc_request: v?.mode || "none", qc_sample_pct: Math.min(100, Math.max(1, Number(v?.pct) || 10)) });
