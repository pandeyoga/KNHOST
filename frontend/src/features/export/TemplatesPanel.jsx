/** TemplatesPanel — template unduhan pribadi: jalankan sekali klik, jadwalkan berkala, buka untuk diubah, hapus. */
import { useCallback, useEffect, useState } from "react";
import { CalendarClock, FolderOpen, PlayCircle, Trash2 } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import OkNotice from "../../components/OkNotice";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import RowMenu from "../../components/RowMenu";
import useDaftarLokal from "../../hooks/useDaftarLokal";
import { askConfirm } from "../../services/confirmService";
import { formatDateTime } from "../../utils/formatters";
import ScheduleForm, { scheduleLabel } from "./ScheduleForm";
import { errText } from "./exportTeks";

const CSV = [{ key: "name", header: "Nama" }, { key: "dataset_label", header: "Data" }, { key: "format", header: "Berkas" }, { header: "Kolom", get: (t) => t.spec?.columns?.length || 0, type: "num" },
  { key: "run_count", header: "Dipakai (kali)", type: "num" }, { header: "Jadwal", get: (t) => (t.schedule ? scheduleLabel(t.schedule) : "") }];

export default function TemplatesPanel({ onUse, onRan, refreshKey, siap = true }) {
  const [items, setItems] = useState(null);
  const [gagal, setGagal] = useState("");
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");
  const [editing, setEditing] = useState(null);
  const load = useCallback(() => axios.get(`${API}/export-center/templates`).then((r) => { setItems(r.data.items || []); setGagal(""); }).catch((e) => setGagal(errText(e))), []);
  useEffect(() => { load(); }, [load, refreshKey]);
  const d = useDaftarLokal(items || [], null, {});

  const kerjakan = async (kerja, selaluMuat = false) => {
    setError(""); setMsg("");
    try { await kerja(); load(); onRan?.(); } catch (e) { setError(errText(e)); if (selaluMuat) load(); }
  };
  const run = (t) => kerjakan(async () => {
    const r = await axios.post(`${API}/export-center/templates/${t.id}/run`);
    setMsg(`"${t.name}" dijalankan: ${r.data.total_rows.toLocaleString("id-ID")} baris. Unduh di tab Riwayat unduhan.`);
  });
  const runSchedule = (t) => kerjakan(async () => {
    const r = await axios.post(`${API}/export-center/templates/${t.id}/schedule/run-now`);
    setMsg(`Uji jadwal "${t.name}": ${r.data.total_rows.toLocaleString("id-ID")} baris (${r.data.date_text}). Unduh di tab Riwayat unduhan.`);
  }, true);
  const remove = async (t) => {
    if (!(await askConfirm({ title: `Hapus unduhan tersimpan "${t.name}"?`, message: t.schedule ? "Jadwalnya ikut berhenti." : "", confirmLabel: "Hapus", danger: true }))) return;
    kerjakan(() => axios.delete(`${API}/export-center/templates/${t.id}`));
  };

  return (
    <div data-testid="export-templates-panel">
      <ErrorNotice message={error} onDismiss={() => setError("")} testId="export-templates-error" />
      <OkNotice message={msg} onDismiss={() => setMsg("")} testId="export-templates-notice" />
      <ResponsiveTable testId="export-templates" rows={d.pageRows} rowKey="id" what="unduhan tersimpan" loading={!items && !gagal} error={gagal} onRetry={load}
        rowTestId={(t) => `export-template-${t.id}`} empty="Belum ada unduhan tersimpan. Buka tab Unduh data, lalu tekan Simpan pilihan ini di langkah Unduh."
        columns={[
          { key: "name", header: "Nama", mobile: "title", lebar: 210, render: (t) => <span className="font-semibold" title={t.name}>{t.name}</span> },
          { key: "dataset_label", header: "Data", mobile: "subtitle", lebar: 160 },
          { key: "format", header: "Berkas", render: (t) => (t.format === "csv" ? "CSV" : "Excel") },
          { key: "kolom", header: "Kolom", align: "right", render: (t) => t.spec?.columns?.length || "Bawaan" },
          { key: "run_count", header: "Dipakai", align: "right", render: (t) => `${t.run_count || 0} kali` },
          { key: "schedule", header: "Jadwal", lebar: 210, render: (t) => (t.schedule ? <span title={scheduleLabel(t.schedule)} data-testid={`export-template-schedule-${t.id}`}>{scheduleLabel(t.schedule)}</span> : null) },
          { key: "next", header: "Berikutnya", render: (t) => {
            if (t.last_schedule_error) return <span className="text-kn-danger-text" title={t.last_schedule_error} data-testid={`export-template-schedule-error-${t.id}`}>Jadwal terakhir gagal: {t.last_schedule_error}</span>;
            return t.schedule?.active && t.schedule.next_run_at ? formatDateTime(t.schedule.next_run_at) : null;
          } },
        ]}
        stickyActions actions={(t) => <>
          <Button kecil icon={PlayCircle} testId={`export-template-run-${t.id}`} onClick={() => run(t)}>Jalankan</Button>
          <RowMenu label={`Aksi lain ${t.name}`} testId={`export-template-menu-${t.id}`} items={[
            { key: "buka", label: "Buka dan ubah", icon: FolderOpen, disabled: !siap, testId: `export-template-use-${t.id}`, onClick: () => onUse(t) },
            { key: "jadwal", label: t.schedule ? "Ubah jadwal" : "Jadwalkan", icon: CalendarClock, testId: `export-template-schedule-edit-${t.id}`, onClick: () => setEditing(t) },
            t.schedule && { key: "uji", label: "Uji jadwal sekarang", icon: PlayCircle, testId: `export-template-schedule-test-${t.id}`, onClick: () => runSchedule(t) },
            { key: "hapus", label: "Hapus", icon: Trash2, bahaya: true, testId: `export-template-delete-${t.id}`, onClick: () => remove(t) },
          ]} />
        </>}
        footer={(items || []).length > 0 && <PaginationBar {...d.pager} label="unduhan tersimpan" testId="export-templates-pager"
            exportConfig={{ columns: CSV, rows: d.pageRows, fetchAll: async () => d.shown, filename: "template-export" }} />} />
      {editing && <ScheduleForm tpl={editing} onCancel={() => setEditing(null)} onSaved={() => { setMsg(`Jadwal "${editing.name}" tersimpan.`); setEditing(null); load(); }} />}
    </div>
  );
}
