/**
 * DomainRegistryView (Fase A · PS-01/02/03/09 · R7) — Pengaturan › Sistem › Kamus Aturan Kain. HANYA DIBACA.
 *
 * Layar rujukan aturan kain yang dijaga server: jalur bahan + perpindahan tahap yang boleh, pemeriksa satu perpindahan, isian
 * wajib per tahap (woven dan knit, D-22), daftar pilihan baku, dan aturan yang mengikat.
 *
 * Sumber: `GET /api/enums` (satu pintu) & `POST /api/enums/stage-transitions/validate`.
 */
import { useMemo, useState } from "react";
import { RefreshCw } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button, { IconButton } from "../../../components/Button";
import EmptyState from "../../../components/EmptyState";
import KNSelect from "../../../components/KNSelect";
import StatusBadge from "../../../components/StatusBadge";
import useDomainEnums from "../../../hooks/useDomainEnums";
import { apiErrorText } from "../../../utils/apiError";
import { EnumList, FieldRuleTable, StageChain, TransitionList, cleanDevText } from "./DomainRegistryParts";

const Bagian = ({ judul, children, testId }) => <section className="mt-6" data-testid={testId}><h3 className="cfg-section-title">{judul}</h3>{children}</section>;

export default function DomainRegistryView() {
  const { loading, error, reload, enums, items, options, fieldRules, fieldLabels, labelOf, transitions, decisions } = useDomainEnums();
  const [sim, setSim] = useState({ from_stage: "grey", process_type: "pre_treatment", target_use: "dye", fabric_type: "" });
  const [simResult, setSimResult] = useState(null);
  const [simBusy, setSimBusy] = useState(false);
  const stages = items("stage");
  const ada = useMemo(() => Object.keys(enums || {}).length > 0, [enums]);
  const ubah = (k) => (v) => { setSim((s) => ({ ...s, [k]: v })); setSimResult(null); };

  async function runSim() {
    setSimBusy(true); setSimResult(null);
    try {
      const res = await axios.post(`${API}/enums/stage-transitions/validate`, { ...sim, target_use: sim.target_use || null, fabric_type: sim.fabric_type || null });
      setSimResult({ ok: true, ...res.data });
    } catch (e) { setSimResult({ ok: false, message: apiErrorText(e, "Perpindahan ini tidak diperbolehkan.") }); }
    finally { setSimBusy(false); }
  }

  if (loading) return <EmptyState kind="loading" what="aturan kain" testId="domain-registry-loading" />;
  if (error) return <EmptyState kind="error" what="aturan kain" error={error} onRetry={reload} testId="domain-registry-error" />;
  if (!ada) return <EmptyState title="Belum ada aturan kain." text="Muat ulang, atau hubungi admin bila tetap kosong." actionLabel="Muat ulang" onAction={reload} testId="domain-registry-empty" />;

  const pilih = (label, k, testId, opts) => (
    <div className="grid min-w-[180px] flex-1 gap-1"><span className="form-label">{label}</span>
      <KNSelect data-testid={testId} className="field" value={sim[k]} onValueChange={ubah(k)} options={opts} /></div>
  );
  const kosong = [{ value: "", label: "Tidak diisi" }];
  return (
    <div data-testid="domain-registry-view">
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge label="Hanya untuk dibaca" testId="domain-hanya-baca" />
        <p className="text-fs-13 text-kn-text-2">Aturan ini dijaga sistem saat produk, pesanan makloon, dan penerimaan disimpan. Tidak diubah dari layar.</p>
        <span className="ml-auto"><IconButton icon={RefreshCw} label="Muat ulang" testId="domain-registry-reload" onClick={reload} /></span>
      </div>

      <Bagian judul="Jalur bahan"><StageChain stages={stages} /></Bagian>
      <Bagian judul="Perpindahan tahap yang diperbolehkan"><TransitionList transitions={transitions} labelOf={labelOf} /></Bagian>

      <Bagian judul="Periksa satu perpindahan">
        <div className="flex flex-wrap items-end gap-3">
          {pilih("Tahap asal", "from_stage", "sim-from-stage", options("stage"))}
          {pilih("Proses", "process_type", "sim-process", options("process_type"))}
          {pilih("Tujuan pra-proses", "target_use", "sim-target-use", options("target_use", kosong))}
          {pilih("Jenis kain", "fabric_type", "sim-fabric", options("fabric_type", kosong))}
          <Button testId="sim-run-button" sibuk={simBusy} onClick={runSim}>Periksa</Button>
        </div>
        {simResult ? (
          <p className="mt-3 flex flex-wrap items-center gap-2 text-fs-14" role="status" data-testid={simResult.ok ? "sim-result-ok" : "sim-result-error"}>
            <StatusBadge tone={simResult.ok ? "success" : "danger"} label={simResult.ok ? "Boleh" : "Tidak boleh"} />
            {simResult.ok ? <span>Menjadi <b>{labelOf("stage", simResult.to_stage)}</b>.</span> : <span>{cleanDevText(simResult.message)}</span>}
          </p>
        ) : null}
      </Bagian>

      <Bagian judul="Isian wajib per tahap">
        <p className="mb-2 text-fs-13 text-kn-text-2">Kain woven dihitung dari panjang, jadi gramasi dan lebar wajib sejak grey supaya kilogram dan meter bisa dihitung bolak-balik. Kain knit dihitung dari berat, jadi keduanya hanya disarankan.</p>
        <FieldRuleTable stages={stages} fieldRules={fieldRules} fieldLabels={fieldLabels} />
      </Bagian>
      <Bagian judul="Daftar pilihan baku"><EnumList enums={enums} /></Bagian>
      <Bagian judul="Aturan yang mengikat">
        <ol className="grid list-decimal gap-1.5 pl-5 text-fs-14">
          {Object.entries(decisions).map(([id, text]) => <li key={id} data-testid={`decision-${id}`}>{cleanDevText(text)}</li>)}
        </ol>
      </Bagian>
    </div>
  );
}
