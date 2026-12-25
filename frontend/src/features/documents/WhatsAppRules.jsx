// WhatsAppRules — kelola aturan auto-kirim dokumen via WhatsApp (admin/manager).
// Aturan: (jenis dokumen + pemicu) → penerima (pelanggan/pemasok/nomor tetap) + caption.
// Form aturan = `FormModal` baku (galat simpan di dalam jendela); hapus aturan dikonfirmasi dulu (`askConfirm`).
import { useCallback, useEffect, useMemo, useState } from "react";
import axios, { API } from "../../services/apiClient";
import Button, { IconButton } from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import FormModal from "../../components/FormModal";
import OkNotice from "../../components/OkNotice";
import { apiErrorText } from "../../utils/apiError";
import KNSelect from "../../components/KNSelect";
import { askConfirm } from "../../services/confirmService";
import { Switch } from "@/components/ui/switch";
import { Plus, Trash2, Zap } from "lucide-react";

const EVENT_OPTIONS = [
  { value: "created", label: "Dibuat" },
  { value: "approved", label: "Disetujui" },
  { value: "confirmed", label: "Terkonfirmasi" },
  { value: "issued", label: "Diterbitkan" },
  { value: "shipped", label: "Dikirim" },
  { value: "done", label: "Selesai" },
];
const MODE_OPTIONS = [
  { value: "customer", label: "Pelanggan (otomatis)" },
  { value: "supplier", label: "Pemasok (otomatis)" },
  { value: "fixed", label: "Nomor tetap" },
];
const eventLabel = (v) => EVENT_OPTIONS.find((e) => e.value === v)?.label || v;
const modeLabel = (v) => MODE_OPTIONS.find((m) => m.value === v)?.label || v;
const emptyDraft = { doc_type: "", event: "confirmed", recipient_mode: "customer", fixed_number: "", caption_template: "", enabled: true };

export default function WhatsAppRules({ docTypes = [] }) {
  const [rules, setRules] = useState([]);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [draft, setDraft] = useState(emptyDraft);
  const [busy, setBusy] = useState(false);

  const docTypeOptions = useMemo(() => docTypes.map((d) => ({ value: d.doc_type, label: d.label })), [docTypes]);
  // G3-D — label dari daftar jenis pengguna, lalu dari server (`doc_label` aturan: jenis di luar modul pengguna tetap berlabel);
  // jenis yang sudah dicabut dari registri tidak menampilkan kode mentah.
  const docLabel = useCallback((dt, serverLabel = "") => (
    docTypes.find((d) => d.doc_type === dt)?.label || serverLabel || "Jenis dokumen tidak dikenal"
  ), [docTypes]);

  const load = useCallback(async () => {
    setLoading(true); setErr("");
    try {
      const r = await axios.get(`${API}/deliveries/whatsapp/rules`);
      setRules(r.data.rules || []);
    } catch (e) { setErr("Gagal memuat aturan."); }
    finally { setLoading(false); }
  }, []);

  useEffect(() => { load(); }, [load]);

  // Esc lewat tumpukan lapisan (INV-UI-10) kini ditangani FormModal: Esc di dalam KNSelect menutup dropdown saja.
  const [formErr, setFormErr] = useState("");

  const openNew = () => {
    setDraft({ ...emptyDraft, doc_type: docTypes[0]?.doc_type || "" });
    setMsg(""); setErr(""); setFormErr(""); setShowForm(true);
  };

  const save = async () => {
    setBusy(true); setFormErr(""); setMsg("");
    try {
      await axios.post(`${API}/deliveries/whatsapp/rules`, draft);
      setShowForm(false); setMsg("Aturan ditambahkan.");
      load();
    } catch (e) { setFormErr(apiErrorText(e, "Gagal menyimpan aturan.")); }
    finally { setBusy(false); }
  };

  const toggle = async (rule) => {
    try {
      await axios.put(`${API}/deliveries/whatsapp/rules/${rule.id}`, { enabled: !rule.enabled });
      setRules((prev) => prev.map((r) => (r.id === rule.id ? { ...r, enabled: !r.enabled } : r)));
    } catch (e) { setErr("Gagal memperbarui aturan."); }
  };

  const remove = async (rule) => {
    if (!(await askConfirm({
      title: "Hapus aturan kirim otomatis?",
      message: `${docLabel(rule.doc_type, rule.doc_label)} saat ${eventLabel(rule.event).toLowerCase()} tidak lagi dikirim otomatis lewat WhatsApp.`,
      confirmLabel: "Hapus",
      danger: true,
    }))) return;
    try {
      await axios.delete(`${API}/deliveries/whatsapp/rules/${rule.id}`);
      setRules((prev) => prev.filter((r) => r.id !== rule.id));
    } catch (e) { setErr("Gagal menghapus aturan."); }
  };

  return (
    <div className="grid gap-3" data-testid="wa-rules">
      <p className="text-fs-12 text-kn-text-2">Yang sudah berjalan: pesanan penjualan (disetujui dan dikonfirmasi) serta kwitansi pelanggan (dibuat).
        Aturan lain disimpan dan berlaku sesudah modulnya terhubung.</p>
      <ErrorNotice message={err} onRetry={load} onDismiss={() => setErr("")} />
      <OkNotice message={msg} onDismiss={() => setMsg("")} />

      <div className="flex items-center justify-between">
        <p className="text-fs-12 font-semibold text-kn-text-2">Aturan ({rules.length})</p>
        <Button kecil icon={Plus} onClick={openNew} testId="wa-rule-add">Tambah aturan</Button>
      </div>

      {loading ? (
        <EmptyState kind="loading" what="aturan" compact />
      ) : rules.length === 0 ? (
        <EmptyState kind="empty" compact title="Belum ada aturan kirim otomatis" text="Buat aturan agar dokumen terkirim sendiri saat statusnya berubah." />
      ) : (
        <div className="divide-y divide-kn-divider" data-testid="wa-rule-list">
          {rules.map((r) => (
            <div key={r.id} className="flex items-center justify-between gap-2 py-2" data-testid={`wa-rule-${r.id}`}>
              <div className="min-w-0">
                <p className="text-fs-13 font-semibold">{docLabel(r.doc_type, r.doc_label)}, saat {eventLabel(r.event).toLowerCase()}</p>
                <p className="truncate text-fs-12 text-kn-text-2">
                  Ke {modeLabel(r.recipient_mode)}{r.recipient_mode === "fixed" && r.fixed_number ? ` (${r.fixed_number})` : ""}
                  {r.caption_template ? `, keterangan “${r.caption_template}”` : ""}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <Switch aria-label={`Aktifkan aturan ${docLabel(r.doc_type, r.doc_label)}`} checked={!!r.enabled} onCheckedChange={() => toggle(r)} data-testid={`wa-rule-toggle-${r.id}`} />
                <IconButton kecil icon={Trash2} label="Hapus aturan" onClick={() => remove(r)} testId={`wa-rule-del-${r.id}`} />
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Form tambah aturan */}
      {showForm && (
        <FormModal open onClose={() => setShowForm(false)} size="sm" icon={Zap} title="Aturan kirim otomatis baru"
          testId="wa-rule-form" busy={busy} error={formErr} onSubmit={save} submitLabel="Simpan aturan" submitTestId="wa-rule-save" submitDisabled={!draft.doc_type}>
          <div className="grid gap-3">
            <div>
              <label className="field-label">Jenis dokumen</label>
              <KNSelect value={draft.doc_type} onValueChange={(v) => setDraft((d) => ({ ...d, doc_type: v }))}
                options={docTypeOptions} className="field" searchable placeholder="Pilih dokumen…" data-testid="wa-rule-doctype" />
            </div>
            <div>
              <label className="field-label">Dikirim saat dokumen</label>
              <KNSelect value={draft.event} onValueChange={(v) => setDraft((d) => ({ ...d, event: v }))}
                options={EVENT_OPTIONS} className="field" data-testid="wa-rule-event" />
            </div>
            <div>
              <label className="field-label">Penerima</label>
              <KNSelect value={draft.recipient_mode} onValueChange={(v) => setDraft((d) => ({ ...d, recipient_mode: v }))}
                options={MODE_OPTIONS} className="field" data-testid="wa-rule-mode" />
            </div>
            {draft.recipient_mode === "fixed" && (
              <div>
                <label className="field-label">Nomor tetap</label>
                <input className="field w-full" value={draft.fixed_number} placeholder="08xxx atau 62xxx"
                  onChange={(e) => setDraft((d) => ({ ...d, fixed_number: e.target.value }))} data-testid="wa-rule-fixed" />
              </div>
            )}
            <div>
              <label className="field-label">Keterangan (opsional)</label>
              <input className="field w-full" value={draft.caption_template} placeholder="Contoh: {label} {number}, mohon dicek"
                onChange={(e) => setDraft((d) => ({ ...d, caption_template: e.target.value }))} data-testid="wa-rule-caption" />
              <span className="text-fs-12 text-kn-text-2">{"{number}"} diganti nomor dokumen dan {"{label}"} diganti jenisnya.</span>
            </div>
            <label className="flex items-center justify-between gap-3 rounded-lg border border-kn-divider px-3 py-2">
              <span className="text-fs-13 font-medium">Aktifkan aturan</span>
              <Switch checked={!!draft.enabled} onCheckedChange={(v) => setDraft((d) => ({ ...d, enabled: v }))} data-testid="wa-rule-enabled" />
            </label>
          </div>
        </FormModal>
      )}
    </div>
  );
}
