import { useEffect, useState } from "react";
import { ListChecks, Percent } from "lucide-react";
import axios, { API } from "../../services/apiClient";

// PG01 — pilihan rencana inspeksi: "Cek semua" (default) atau "Sampling" + cakupan tercatat.
export default function QcPlanPanel({ taskId, onCoverage, onOpenRolls }) {
  const [cov, setCov] = useState(null);
  const [mode, setMode] = useState("all");
  const [pct, setPct] = useState("10");
  const [min, setMin] = useState("1");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const apply = (c) => { setCov(c); onCoverage?.(c); };
  useEffect(() => {
    axios.get(`${API}/inbound/qc/tasks/${taskId}/plan`).then((r) => {
      apply(r.data); setMode(r.data.mode || "all");
      if (r.data.sample_pct) setPct(String(r.data.sample_pct));
      if (r.data.sample_min) setMin(String(r.data.sample_min));
    }).catch((e) => setErr(e.response?.data?.detail || "Gagal memuat rencana QC"));
  }, [taskId]); // eslint-disable-line

  const save = async () => {
    setBusy(true); setErr("");
    try {
      const r = await axios.put(`${API}/inbound/qc/tasks/${taskId}/plan`,
        { mode, sample_pct: Number(pct) || 0, sample_min: Number(min) || 0 });
      apply(r.data);
    } catch (e) { setErr(e.response?.data?.detail || "Gagal menyimpan rencana QC"); } finally { setBusy(false); }
  };

  const dirty = cov && (mode !== cov.mode || (mode === "sampling"
    && (Number(pct) !== Number(cov.sample_pct) || Number(min) !== Number(cov.sample_min))));
  const opt = (v, label, Icon) => (
    <button type="button" data-testid={`qc-plan-mode-${v}`} onClick={() => setMode(v)}
      className={`flex flex-1 items-center justify-center gap-1.5 rounded-lg border px-3 py-2 text-fs-12 font-semibold transition-colors ${mode === v ? "border-kn-action bg-kn-action-soft text-kn-action" : "border-kn-divider text-kn-neutral hover:bg-kn-neutral-soft"}`}>
      <Icon size={13} /> {label}
    </button>
  );

  return (
    <div className="grid gap-2 rounded-lg border border-kn-divider bg-kn-neutral-soft p-3" data-testid="qc-plan-panel">
      <span className="text-fs-12 font-bold text-kn-text-2">Rencana inspeksi</span>
      <div className="flex gap-2">{opt("all", "Cek semua", ListChecks)}{opt("sampling", "Sampling", Percent)}{opt("none", "Tidak wajib (QC kapan saja)", ListChecks)}</div>
      {mode === "sampling" && (
        <div className="grid grid-cols-2 gap-2">
          <label className="grid gap-1 text-fs-12 text-kn-text-2">% roll per lot
            <input data-testid="qc-plan-pct" type="number" min="1" max="100" className="form-input" value={pct} onChange={(e) => setPct(e.target.value)} />
          </label>
          <label className="grid gap-1 text-fs-12 text-kn-text-2">Minimal roll
            <input data-testid="qc-plan-min" type="number" min="1" className="form-input" value={min} onChange={(e) => setMin(e.target.value)} />
          </label>
        </div>
      )}
      {dirty && (
        <button data-testid="qc-plan-save" className="btn-secondary btn-sm" onClick={save} disabled={busy}>
          {busy ? "Menyimpan…" : "Simpan rencana"}
        </button>
      )}
      {cov && (
        <div className="flex items-center justify-between gap-2 text-fs-12" data-testid="qc-plan-coverage">
          <span>
            Terinspeksi <b data-testid="qc-plan-inspected">{cov.inspected_rolls}</b>/{cov.total_rolls} roll · wajib{" "}
            <b data-testid="qc-plan-required">{cov.required_rolls}</b>
            {cov.mode === "sampling" && cov.met && cov.inspected_rolls < cov.total_rolls
              ? " · keputusan sample berlaku untuk sisa lot" : ""}
          </span>
          <span data-testid="qc-plan-met" className={`rounded-full px-2 py-0.5 text-fs-12 font-bold ${cov.met ? "bg-kn-success-soft text-kn-success-text" : "bg-kn-warning-soft text-kn-warning-text"}`}>
            {cov.met ? "Cakupan terpenuhi" : "Belum terpenuhi"}
          </span>
        </div>
      )}
      {cov && (
        <button data-testid="qc-plan-open-rolls" className="btn-secondary btn-sm" onClick={onOpenRolls}>
          {cov.met ? "Lihat roll (inspeksi · tahan / lepas tahan)" : "Inspeksi roll (4-Point / grade manual)"}
        </button>
      )}
      {err && <p className="text-fs-12 text-kn-danger-text" data-testid="qc-plan-error">{err}</p>}
    </div>
  );
}
