import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import KNSelect from "../../components/KNSelect";
import StatusBadge from "../../components/StatusBadge";
import { apiErrorText } from "../../utils/apiError";
import { Angka, Bagian, Isian } from "../purchasing/daftarBagian";
import { teksBaku } from "../../utils/decimalInput";

const CARA = [{ value: "all", label: "Semua roll" }, { value: "sampling", label: "Sebagian roll" }, { value: "none", label: "Tidak wajib diperiksa" }];

// PG01 — cara periksa: semua roll (bawaan) atau sebagian, dengan jumlah roll yang sudah diperiksa.
export default function QcPlanPanel({ taskId, onCoverage, onOpenRolls }) {
  const [cov, setCov] = useState(null);
  const [mode, setMode] = useState("all");
  const [pct, setPct] = useState("10");
  const [min, setMin] = useState("1");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [tanpaHak, setTanpaHak] = useState(false);

  const apply = (c) => { setCov(c); onCoverage?.(c); };
  useEffect(() => {
    axios.get(`${API}/inbound/qc/tasks/${taskId}/plan`).then((r) => {
      apply(r.data); setMode(r.data.mode || "all");
      if (r.data.sample_pct) setPct(teksBaku(r.data.sample_pct));
      if (r.data.sample_min) setMin(String(r.data.sample_min));
    }).catch((e) => {
      // Yang memutus QC belum tentu boleh membaca cara periksanya. Keputusannya tidak ditahan di layar: server memeriksa sendiri cukup atau belum.
      if (e?.response?.status === 403) { setTanpaHak(true); onCoverage?.({ met: true }); return; }
      setErr(apiErrorText(e, "Cara periksa belum bisa dimuat."));
    });
  }, [taskId]); // eslint-disable-line

  const save = async () => {
    setBusy(true); setErr("");
    try {
      const r = await axios.put(`${API}/inbound/qc/tasks/${taskId}/plan`,
        { mode, sample_pct: Number(pct) || 0, sample_min: Number(min) || 0 });
      apply(r.data);
    } catch (e) { setErr(apiErrorText(e, "Cara periksa belum tersimpan.")); } finally { setBusy(false); }
  };

  const dirty = cov && (mode !== cov.mode || (mode === "sampling"
    && (Number(pct) !== Number(cov.sample_pct) || Number(min) !== Number(cov.sample_min))));
  if (tanpaHak) return <p className="text-fs-13 text-kn-text-2" data-testid="qc-plan-tanpa-hak">Cara periksa diatur Admin Gudang. Bila masih ada roll yang wajib diperiksa, keputusan belum tersimpan dan jumlahnya disebutkan.</p>;
  return (
    <Bagian judul="Yang diperiksa" testId="qc-plan-panel" kanan={cov && (
      <span data-testid="qc-plan-met"><StatusBadge tone={cov.met ? "success" : "warning"} label={cov.met ? "Sudah cukup" : "Belum cukup"} /></span>)}>
      <div className="grid grid-cols-2 items-end gap-3 sm:grid-cols-[minmax(0,1fr)_110px_110px_auto]">
        <Isian label="Cara periksa" className={mode === "sampling" ? "max-sm:col-span-2" : "col-span-2"}><KNSelect data-testid="qc-plan-mode" className="field" value={mode} onValueChange={setMode} options={CARA} /></Isian>
        {mode === "sampling" && <Isian label="Persen roll per lot"><Angka penuh min="1" max="100" label="Persen roll per lot" testId="qc-plan-pct" value={pct} onChange={setPct} /></Isian>}
        {mode === "sampling" && <Isian label="Paling sedikit, roll"><Angka penuh min="1" label="Paling sedikit roll" testId="qc-plan-min" value={min} onChange={setMin} /></Isian>}
        {dirty && <Button testId="qc-plan-save" onClick={save} sibuk={busy}>Simpan cara</Button>}
      </div>
      {cov && (
        <div className="mt-2 flex flex-wrap items-center justify-between gap-3">
          <p className="text-fs-14 text-kn-text-2" data-testid="qc-plan-coverage">
            <span data-testid="qc-plan-inspected">{cov.inspected_rolls}</span> dari {cov.total_rolls} roll sudah diperiksa, wajib <span data-testid="qc-plan-required">{cov.required_rolls}</span>
            {cov.mode === "sampling" && cov.met && cov.inspected_rolls < cov.total_rolls ? ". Hasilnya berlaku untuk sisa lot" : ""}
          </p>
          <Button testId="qc-plan-open-rolls" onClick={onOpenRolls}>{cov.met ? "Lihat per roll" : "Periksa per roll"}</Button>
        </div>
      )}
      <ErrorNotice message={err} onDismiss={() => setErr("")} testId="qc-plan-error" />
    </Bagian>
  );
}
