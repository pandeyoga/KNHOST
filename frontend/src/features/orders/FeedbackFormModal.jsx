/**
 * FeedbackFormModal — catat feedback baru (mode create) atau tindak lanjut (mode update:
 * penanggung jawab, tenggat, status, penyelesaian, catatan). Penanggung jawab dipilih dari
 * GET /api/users (bila diizinkan) atau diketik bebas.
 */
import KNDatePicker from "@/components/KNDatePicker";
import { useEffect, useState } from "react";
import { MessageSquareWarning } from "lucide-react";
import FormModal from "../../components/FormModal";
import axios, { API } from "../../services/apiClient";
import KNSelect from "../../components/KNSelect";
import { roleLabel } from "../../config/roles";
import { apiErrorText } from "../../utils/apiError";
import { formatDateTime } from "../../utils/formatters";

export default function FeedbackFormModal({ order, meta, row, onClose, onDone }) {
  const isEdit = !!row;
  const [f, setF] = useState({
    title: row?.title || "", category: row?.category || "kualitas", severity: row?.severity || "sedang",
    description: row?.description || "", assignee_id: row?.assignee_id || "", assignee_name: row?.assignee_name || "",
    due_date: row?.due_date || "", status: row?.status || "open", resolution: row?.resolution || "", note: "",
  });
  const [users, setUsers] = useState([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const set = (k, v) => setF((p) => ({ ...p, [k]: v }));

  useEffect(() => {
    axios.get(`${API}/users`, { params: order.entity_id ? { entity_id: order.entity_id } : {} })
      .then((r) => setUsers((Array.isArray(r.data) ? r.data : r.data.items || []).filter((u) => u.active !== false)))
      .catch(() => setUsers([]));
  }, [order.entity_id]);

  const pickUser = (id) => {
    const u = users.find((x) => x.id === id);
    setF((p) => ({ ...p, assignee_id: id, assignee_name: u ? u.name : p.assignee_name }));
  };

  const submit = async () => {
    setBusy(true); setErr("");
    try {
      if (isEdit) {
        const body = { assignee_id: f.assignee_id, assignee_name: f.assignee_name, due_date: f.due_date,
          severity: f.severity, note: f.note, dari: row.status };
        if (f.status !== row.status) body.status = f.status;
        if (["resolved", "closed"].includes(f.status)) body.resolution = f.resolution;
        await axios.patch(`${API}/customer-feedback/${row.id}`, body);
      } else {
        await axios.post(`${API}/customer-feedback`, { order_id: order.id, title: f.title, category: f.category,
          severity: f.severity, description: f.description, assignee_id: f.assignee_id,
          assignee_name: f.assignee_name, due_date: f.due_date });
      }
      onDone?.();
    } catch (e) { setErr(apiErrorText(e, "Masukan pelanggan gagal disimpan.")); }
    finally { setBusy(false); }
  };

  const opts = (k) => (meta?.[k] || []).map((x) => ({ value: x.value, label: x.label }));
  const needResolution = isEdit && ["resolved", "closed"].includes(f.status) && f.resolution.trim().length < 5;
  const canSave = !busy && (isEdit ? !needResolution : f.title.trim().length >= 5);

  return (
    <FormModal open onClose={onClose} icon={MessageSquareWarning} testId="feedback-form-modal"
      title={isEdit ? `Tindak lanjut ${row.number}` : "Catat masukan pelanggan"}
      subtitle={`${order.number} · ${order.customer_name}${isEdit ? ` · ${row.title}` : ""}`}
      onSubmit={submit} submitLabel={isEdit ? "Simpan tindak lanjut" : "Simpan masukan"} busy={busy} error={err} submitDisabled={!canSave}
      submitTestId="feedback-form-submit" cancelTestId="feedback-form-cancel">
        <div className="grid gap-3">
          {!isEdit && (
            <>
              <div className="grid gap-1.5">
                <label className="field-label !mb-0">Judul singkat</label>
                <input className="field" value={f.title} onChange={(e) => set("title", e.target.value)}
                  data-testid="feedback-title-input" placeholder="Contoh: warna roll kedua lebih gelap dari sample" />
              </div>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div className="grid gap-1.5">
                  <label className="field-label !mb-0">Kategori</label>
                  <KNSelect data-testid="feedback-category" className="field" value={f.category} options={opts("categories")} onValueChange={(v) => set("category", v)} />
                </div>
                <div className="grid gap-1.5">
                  <label className="field-label !mb-0">Tingkat</label>
                  <KNSelect data-testid="feedback-severity" className="field" value={f.severity} options={opts("severities")} onValueChange={(v) => set("severity", v)} />
                </div>
              </div>
              <div className="grid gap-1.5">
                <label className="field-label !mb-0">Uraian dari pelanggan</label>
                <textarea className="textarea" rows="2" value={f.description} onChange={(e) => set("description", e.target.value)} data-testid="feedback-description" />
              </div>
            </>
          )}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="grid gap-1.5">
              <label className="field-label !mb-0">Penanggung jawab</label>
              {users.length > 0 ? (
                <KNSelect data-testid="feedback-assignee" className="field" value={f.assignee_id} placeholder="— pilih orang —"
                  options={[{ value: "", label: "— belum ditentukan —" }, ...users.map((u) => ({ value: u.id, label: `${u.name}, ${roleLabel(u.role)}` }))]}
                  onValueChange={pickUser} />
              ) : (
                <input className="field" value={f.assignee_name} onChange={(e) => set("assignee_name", e.target.value)} data-testid="feedback-assignee-name" placeholder="Nama penanggung jawab" />
              )}
            </div>
            <div className="grid gap-1.5">
              <label className="field-label !mb-0">Tenggat tindak lanjut</label>
              <KNDatePicker value={f.due_date} onChange={(v) => set("due_date", v)} data-testid="feedback-due-date" />
            </div>
          </div>
          {isEdit && (
            <>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div className="grid gap-1.5">
                  <label className="field-label !mb-0">Status</label>
                  <KNSelect data-testid="feedback-status" className="field" value={f.status} options={opts("statuses")} onValueChange={(v) => set("status", v)} />
                </div>
                <div className="grid gap-1.5">
                  <label className="field-label !mb-0">Tingkat</label>
                  <KNSelect data-testid="feedback-severity" className="field" value={f.severity} options={opts("severities")} onValueChange={(v) => set("severity", v)} />
                </div>
              </div>
              {["resolved", "closed"].includes(f.status) && (
                <div className="grid gap-1.5">
                  <label className="field-label !mb-0">Penyelesaian (paling sedikit 5 huruf)</label>
                  <textarea className="textarea" rows="2" value={f.resolution} onChange={(e) => set("resolution", e.target.value)} data-testid="feedback-resolution" />
                </div>
              )}
              <div className="grid gap-1.5">
                <label className="field-label !mb-0">Catatan tindak lanjut</label>
                <textarea className="textarea" rows="2" value={f.note} onChange={(e) => set("note", e.target.value)} data-testid="feedback-note" />
              </div>
              {(row.timeline || []).length > 0 && (
                <div className="max-h-40 overflow-y-auto rounded-md bg-kn-neutral-soft p-2.5 text-fs-13" data-testid="feedback-timeline">
                  {[...row.timeline].reverse().map((t, i) => (
                    <p key={i} className="text-kn-neutral"><span className="text-kn-text-2">{formatDateTime(t.at)}</span> · <b>{t.actor}</b> — {t.label}{t.note ? ` (${t.note})` : ""}</p>
                  ))}
                </div>
              )}
            </>
          )}
        </div>
    </FormModal>
  );
}
