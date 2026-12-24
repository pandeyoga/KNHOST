// G4-E (N5-1) — Buat tugas: untuk diri sendiri (`task.create`) atau orang lain (`task.assign`; pilihan dari `/todo/people`).
import { useEffect, useState } from "react";
import { ListChecks } from "lucide-react";
import FormModal from "../../components/FormModal";
import KNDatePicker from "../../components/KNDatePicker";
import KNSelect from "../../components/KNSelect";
import { apiErrorText } from "../../utils/apiError";
import { buatTugas, daftarOrang, PRIORITAS } from "./todoApi";

export default function TodoFormModal({ bolehMenugaskan, onClose, onDone }) {
  const [form, setForm] = useState({ title: "", note: "", due_date: "", priority: "normal", assignee_id: "", perlu_periksa: false });
  const [orang, setOrang] = useState([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));
  useEffect(() => {
    if (!bolehMenugaskan) return undefined;
    let hidup = true;
    daftarOrang().then((j) => { if (hidup) setOrang(j.items || []); }).catch((e) => { if (hidup) setErr(apiErrorText(e, "Daftar orang gagal dimuat.")); });
    return () => { hidup = false; };
  }, [bolehMenugaskan]);
  const submit = async () => {
    setErr("");
    if (!form.title.trim()) { setErr("Judul tugas wajib diisi."); return; }
    setBusy(true);
    try {
      const body = { ...form, title: form.title.trim() };
      if (!body.assignee_id) delete body.assignee_id;
      onDone?.(await buatTugas(body));
    } catch (e) { setErr(apiErrorText(e, "Tugas belum bisa dibuat.")); } finally { setBusy(false); }
  };
  return (
    <FormModal open onClose={onClose} size="md" icon={ListChecks} testId="todo-form" busy={busy} error={err}
      title="Buat tugas" subtitle={bolehMenugaskan ? "Untuk diri sendiri atau ditugaskan ke orang lain di PT ini." : "Tugas untuk diri sendiri."}
      onSubmit={submit} submitLabel="Simpan tugas" submitTestId="todo-form-save">
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="text-fs-12 font-semibold sm:col-span-2">Judul
          <input className="field mt-1" maxLength={200} data-testid="todo-form-title" value={form.title}
            onChange={(e) => set("title", e.target.value)} placeholder="mis. Telepon Toko Sumber Rejeki" />
        </label>
        <label className="text-fs-12 font-semibold sm:col-span-2">Catatan
          <textarea className="field mt-1" rows={2} maxLength={2000} data-testid="todo-form-note" value={form.note}
            onChange={(e) => set("note", e.target.value)} />
        </label>
        <div className="text-fs-12 font-semibold">Tenggat
          <KNDatePicker data-testid="todo-form-due" className="mt-1" value={form.due_date} onChange={(v) => set("due_date", v || "")} />
        </div>
        <div className="text-fs-12 font-semibold">Prioritas
          <KNSelect data-testid="todo-form-priority" aria-label="Prioritas" className="field mt-1" value={form.priority}
            options={PRIORITAS} onValueChange={(v) => set("priority", v || "normal")} />
        </div>
        {bolehMenugaskan && (
          <>
            <div className="text-fs-12 font-semibold sm:col-span-2">Dikerjakan oleh
              <KNSelect data-testid="todo-form-assignee" aria-label="Dikerjakan oleh" className="field mt-1" value={form.assignee_id}
                options={[{ value: "", label: "Diri sendiri" }, ...orang.map((o) => ({ value: o.id, label: o.name }))]}
                onValueChange={(v) => set("assignee_id", v || "")} />
            </div>
            {form.assignee_id && (
              <label className="flex items-center gap-2 text-fs-12 sm:col-span-2">
                <input type="checkbox" data-testid="todo-form-periksa" checked={form.perlu_periksa}
                  onChange={(e) => set("perlu_periksa", e.target.checked)} />
                Saya periksa hasilnya sebelum tugas dianggap selesai
              </label>
            )}
          </>
        )}
      </div>
    </FormModal>
  );
}
