/** ScheduleForm — jendela jadwal satu template: mingguan atau bulanan, jam, dan periode data yang ikut. */
import { useState } from "react";
import axios, { API } from "../../services/apiClient";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import { errText } from "./exportTeks";

const DAYS = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"];

export function scheduleLabel(s) {
  if (!s) return "";
  const when = s.frequency === "weekly" ? `Tiap ${DAYS[s.weekday || 0]}` : `Tiap tanggal ${s.day_of_month}`;
  const isi = s.period === "previous" ? (s.frequency === "weekly" ? "data minggu lalu" : "data bulan lalu") : "periode tersimpan";
  return `${when} ${s.time}, ${isi}${s.active ? "" : " (nonaktif)"}`;
}

export default function ScheduleForm({ tpl, onSaved, onCancel }) {
  const s = tpl.schedule || {};
  const [f, setF] = useState({ active: s.active ?? true, frequency: s.frequency || "monthly", weekday: s.weekday ?? 0,
    day_of_month: s.day_of_month || 1, time: s.time || "07:00", period: s.period || "previous" });
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const isi = (k) => (v) => setF((x) => ({ ...x, [k]: v }));
  const save = async () => {
    setErr(""); setBusy(true);
    try { await axios.put(`${API}/export-center/templates/${tpl.id}/schedule`, { ...f, day_of_month: Number(f.day_of_month) || 1 }); onSaved(); }
    catch (e) { setErr(errText(e)); setBusy(false); }
  };
  const minggu = f.frequency === "weekly";
  return (
    <FormModal open onClose={onCancel} size="sm" title={`Jadwal ${tpl.name}`} testId={`export-schedule-form-${tpl.id}`} busy={busy} error={err}
      onSubmit={save} submitLabel="Simpan jadwal" submitTestId="export-schedule-save" cancelTestId="export-schedule-cancel">
      <div className="grid gap-3 text-fs-12 font-semibold sm:grid-cols-2">
        <div>Berapa sering
          <KNSelect data-testid="export-schedule-frequency" aria-label="Berapa sering" className="field mt-1" value={f.frequency} searchable={false}
            options={[{ value: "weekly", label: "Tiap minggu" }, { value: "monthly", label: "Tiap bulan" }]} onValueChange={isi("frequency")} /></div>
        {minggu ? (
          <div>Hari
            <KNSelect data-testid="export-schedule-weekday" aria-label="Hari" className="field mt-1" value={String(f.weekday)} searchable={false}
              options={DAYS.map((d, i) => ({ value: String(i), label: d }))} onValueChange={(v) => isi("weekday")(Number(v))} /></div>
        ) : (
          <label>Tanggal (1 sampai 28)
            <input data-testid="export-schedule-day" type="number" min={1} max={28} value={f.day_of_month} onChange={(e) => isi("day_of_month")(e.target.value)} className="field mt-1" /></label>
        )}
        <label>Jam (WIB)
          <input data-testid="export-schedule-time" value={f.time} placeholder="07:00" onChange={(e) => isi("time")(e.target.value)} className="field mt-1" /></label>
        <div>Data yang ikut
          <KNSelect data-testid="export-schedule-period" aria-label="Data yang ikut" className="field mt-1" value={f.period} searchable={false}
            options={[{ value: "previous", label: minggu ? "Minggu lalu (Senin sampai Minggu)" : "Bulan lalu penuh" }, { value: "as_saved", label: "Sesuai periode tersimpan" }]} onValueChange={isi("period")} /></div>
        <label className="flex min-h-9 items-center gap-2 sm:col-span-2"><input data-testid="export-schedule-active" type="checkbox" checked={f.active} onChange={(e) => isi("active")(e.target.checked)} /> Jadwal aktif</label>
      </div>
      <p className="mt-3 text-fs-13 text-kn-text-2">Berjalan dengan hak akses Anda saat jadwalnya tiba; bila izinnya dicabut, tidak berjalan. Berkas siap di tab Riwayat unduhan dan Anda diberi tahu.</p>
    </FormModal>
  );
}
