/**
 * SchedulerPolicy (R6.6) — kebijakan pemberitahuan:
 *  - Naik ke atasan: pemberitahuan penting yang belum dibaca melewati batas waktu dinaikkan otomatis (sales/gudang → manajer
 *    → admin). G7-L6 — satu baris ringkas + jendela Ubah (dulu panel besar di atas tabel).
 *  - Pratinjau Ringkasan Harian (isi pesan WhatsApp gabungan) sebelum diaktifkan.
 */
import { useState } from "react";
import Button from "../../../components/Button";
import FormModal from "../../../components/FormModal";
import KNSelect from "../../../components/KNSelect";
import LoadingLine from "../../../components/LoadingLine";
import MetricRow from "../../../components/MetricRow";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { HelpTip } from "../../../components/ListPageParts";
import { formatQty } from "../../../utils/formatters";
import { useKirim } from "../../../hooks/useKirim";

const SEVERITY_OPTS = [
  { value: "warning", label: "Perhatian dan penting (disarankan)" },
  { value: "critical", label: "Hanya penting" },
  { value: "info", label: "Semua tingkat" },
];
const LEVEL_OPTS = [
  { value: "1", label: "1 tingkat, sampai manajer" },
  { value: "2", label: "2 tingkat, sampai admin" },
  { value: "3", label: "3 tingkat, seluruh rantai" },
];
const TINGKAT = { info: ["Info", "info"], warning: ["Perhatian", "warning"], critical: ["Penting", "danger"] };
const BANTUAN = "Pemberitahuan penting yang belum dibaca melewati batas waktu dinaikkan otomatis ke atasan: sales atau gudang, lalu manajer, "
  + "lalu admin. Yang sudah naik selalu dikirim seketika lewat WhatsApp walau cara kirimnya ringkasan harian. Diperiksa tiap 2 jam oleh pengingat Eskalasi.";

export function EscalationPanel({ esc = {}, stats = {}, perms, saving, onSave }) {
  const [form, setForm] = useState(null);
  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));
  const aktif = esc.enabled !== false;
  const buka = () => { setError(""); setForm({ enabled: aktif, after_hours: esc.after_hours ?? 8, min_severity: esc.min_severity || "warning", max_level: String(esc.max_level ?? 2) }); };
  const { busy, error, kirim, setError } = useKirim();
  const submit = () => kirim(() => onSave({ enabled: form.enabled, after_hours: Number(form.after_hours), min_severity: form.min_severity,
    max_level: Number(form.max_level) }), () => setForm(null));
  return (
    <div className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-fs-13" data-testid="esc-panel">
      <span>{aktif ? <>Belum dibaca lebih dari <b>{esc.after_hours ?? 8} jam</b> naik ke atasan.</> : "Pemberitahuan yang belum dibaca tidak naik ke atasan."}</span>
      {aktif ? (
        <span className="text-kn-text-2">
          <span data-testid="esc-stat-open">{formatQty(stats.open ?? 0)} sudah naik dan belum ditindak</span>,{" "}
          <span data-testid="esc-stat-pending">{formatQty(stats.pending_next_scan ?? 0)} akan naik</span>,{" "}
          <span data-testid="esc-stat-today">{formatQty(stats.today ?? 0)} naik hari ini</span>
        </span>
      ) : null}
      <HelpTip text={BANTUAN} testId="esc-help" label="Tentang naik ke atasan" />
      {perms.configure ? <Button jenis="teks" kecil testId="esc-edit" onClick={buka}>Ubah aturan</Button> : null}
      <FormModal open={!!form} onClose={() => setForm(null)} title="Naik ke atasan" size="md" testId="esc-modal" busy={busy || saving} error={error} onSubmit={submit}
        submitLabel="Simpan" submitTestId="esc-save-button">
        {form ? (
          <div className="grid gap-3">
            <label className="flex min-h-[40px] items-center gap-2 text-fs-14">
              <input data-testid="esc-enabled-toggle" type="checkbox" checked={form.enabled} onChange={(e) => set("enabled", e.target.checked)} />
              Naikkan pemberitahuan yang belum dibaca ke atasan
            </label>
            <label className="grid gap-1"><span className="form-label">Naik sesudah belum dibaca (jam)</span>
              <input data-testid="esc-hours-input" type="number" min="1" max="72" className="field" value={form.after_hours} disabled={!form.enabled} onChange={(e) => set("after_hours", e.target.value)} /></label>
            <div className="grid gap-1"><span className="form-label">Pemberitahuan yang dinaikkan</span>
              <KNSelect data-testid="esc-severity-select" value={form.min_severity} onValueChange={(v) => set("min_severity", v)} options={SEVERITY_OPTS} className="field" disabled={!form.enabled} /></div>
            <div className="grid gap-1"><span className="form-label">Naik sampai</span>
              <KNSelect data-testid="esc-level-select" value={form.max_level} onValueChange={(v) => set("max_level", v)} options={LEVEL_OPTS} className="field" disabled={!form.enabled} /></div>
          </div>
        ) : null}
      </FormModal>
    </div>
  );
}

// ── Isi jendela pratinjau Ringkasan Harian ────────────────────────────────────
export function DigestPreview({ data, role, onRole, loading }) {
  return (
    <div className="grid gap-3" data-testid="digest-preview-panel">
      <label className="grid max-w-xs gap-1"><span className="form-label">Contoh untuk peran</span>
        <KNSelect data-testid="digest-preview-role" value={role} onValueChange={onRole} className="field"
          options={[{ value: "admin", label: "Admin" }, { value: "manager", label: "Manajer" }, { value: "sales", label: "Sales" }, { value: "warehouse", label: "Gudang" }]} />
      </label>
      {loading ? <LoadingLine /> : null}
      {!loading && data ? (
        <>
          <MetricRow items={[{ label: "Pemberitahuan sejak ringkasan terakhir", value: data.total ?? 0, testId: "digest-total" }, { label: "Belum dibaca", value: data.unread ?? 0, testId: "digest-unread" }]} />
          <ResponsiveTable testId="digest-groups" rows={data.groups || []} rowKey="type" rowTestId={(g) => `digest-group-${g.type}`} what="kelompok" columns={[
            { key: "label", header: "Jenis", mobile: "title" },
            { key: "severity", header: "Tingkat", mobile: "badge", render: (g) => <StatusBadge tone={(TINGKAT[g.severity] || TINGKAT.info)[1]} label={(TINGKAT[g.severity] || TINGKAT.info)[0]} /> },
            { key: "count", header: "Jumlah", align: "right", mobile: "amount" },
          ]} empty={<span data-testid="digest-preview-empty">Belum ada pemberitahuan baru sejak ringkasan terakhir untuk peran ini, jadi ringkasannya tidak dikirim.</span>} />
          {(data.groups || []).length ? (
            <div>
              <h4 className="cfg-section-title">Isi pesan WhatsApp</h4>
              <pre data-testid="digest-preview-text" style={{ fontFamily: "inherit" }}
                className="max-h-64 overflow-auto whitespace-pre-wrap rounded-lg bg-kn-neutral-soft p-3 text-fs-13 leading-relaxed text-kn-text">{data.text}</pre>
            </div>
          ) : null}
          <p className="text-fs-13 text-kn-text-2">
            Cara kirim sekarang: {data.delivery_mode === "digest" ? "ringkasan harian" : "satu pesan tiap pemberitahuan"}. WhatsApp {data.wa_enabled ? "menyala" : "mati"}, mulai tingkat {(TINGKAT[data.min_severity] || TINGKAT.info)[0].toLowerCase()}.
          </p>
        </>
      ) : null}
    </div>
  );
}
