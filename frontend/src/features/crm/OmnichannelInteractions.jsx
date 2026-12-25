/**
 * OmnichannelInteractions (tab Pelanggan › Interaksi) — catatan telepon, pesan, pertemuan, dan kunjungan dengan pelanggan.
 * Sumber: GET/POST/DELETE /api/crm/interactions (300 terbaru); saringan pelanggan dan cara dikerjakan server.
 */
import { useCallback, useEffect, useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import FormModal from "../../components/FormModal";
import KNDateTimePicker from "../../components/KNDateTimePicker";
import KNSelect from "../../components/KNSelect";
import ListToolbar from "../../components/ListToolbar";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import useDaftarLokal from "../../hooks/useDaftarLokal";
import { askConfirm } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import { formatDateTime } from "../../utils/formatters";
import { notifySuccess } from "../../utils/feedback";
import { Field, PilihSatu } from "../rnd/RndField";
import PelangganSelect from "./picker/PelangganSelect";

const CARA = [
  { value: "phone", label: "Telepon" }, { value: "email", label: "Email" }, { value: "whatsapp", label: "WhatsApp" },
  { value: "meeting", label: "Pertemuan" }, { value: "visit", label: "Kunjungan" }, { value: "chat", label: "Chat" },
  { value: "sms", label: "SMS" }, { value: "other", label: "Lainnya" },
];
const namaCara = (v) => CARA.find((c) => c.value === v)?.label || "Lainnya";
const ARAH = [{ key: "outbound", label: "Kita yang menghubungi" }, { key: "inbound", label: "Pelanggan yang menghubungi" }];
const namaArah = (v) => (v === "inbound" ? "Dari pelanggan" : "Dari kita");

const KOLOM_UNDUH = [
  { key: "occurred_at", header: "Waktu", get: (it) => formatDateTime(it.occurred_at) }, { key: "customer_name", header: "Pelanggan" },
  { key: "channel", header: "Cara", get: (it) => namaCara(it.channel) }, { key: "direction", header: "Arah", get: (it) => namaArah(it.direction) },
  { key: "subject", header: "Yang dibicarakan" }, { key: "notes", header: "Catatan" },
  { key: "follow_up_date", header: "Tindak lanjut", get: (it) => (it.follow_up_date ? formatDateTime(it.follow_up_date) : "") }, { key: "created_by", header: "Dicatat oleh" },
];
const entityParam = (e) => (e && e !== "all" ? { entity_id: e } : {});

// 15 Nov — waktu interaksi bawaan = jam dinding WIB sekarang ("YYYY-MM-DDTHH:MM", sama dengan label "WIB" di
// KNDateTimePicker); isian waktu dan tindak lanjut dikirim sebagai WIB (+07:00), bukan zona perangkat.
function wibNow() {
  return new Date().toLocaleString("sv-SE", { timeZone: "Asia/Jakarta" }).replace(" ", "T").slice(0, 16);
}
const wibWallToIso = (v) => new Date(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(v) ? `${v}:00+07:00` : v).toISOString();

export default function OmnichannelInteractions({ selectedEntity }) {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [gagalHapus, setGagalHapus] = useState("");
  const [pelanggan, setPelanggan] = useState("");
  const [cara, setCara] = useState("");
  const [form, setForm] = useState(false);
  const [buka, setBuka] = useState(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const params = { ...entityParam(selectedEntity) };
      if (pelanggan) params.customer_id = pelanggan;
      if (cara) params.channel = cara;
      const r = await axios.get(`${API}/crm/interactions`, { params });
      setItems(Array.isArray(r.data) ? r.data : []);
    } catch (e) { setError(apiErrorText(e, "Gagal memuat interaksi.")); }
    finally { setLoading(false); }
  }, [selectedEntity, pelanggan, cara]);
  useEffect(() => { load(); }, [load]);
  const d = useDaftarLokal(items, ["customer_name", "subject", "notes", "created_by"], { reset: `${pelanggan}|${cara}` });

  const remove = async (it) => {
    const ok = await askConfirm({
      title: "Hapus catatan interaksi ini?",
      message: "Riwayat percakapan dengan pelanggan ini hilang dari daftar interaksi.",
      confirmLabel: "Hapus interaksi", danger: true, testId: "interaction-delete-confirm",
    });
    if (!ok) return;
    setBusy(true); setGagalHapus("");
    try { await axios.delete(`${API}/crm/interactions/${it.id}`); setBuka(null); notifySuccess("Interaksi dihapus."); load(); }
    catch (e) { setGagalHapus(apiErrorText(e, "Gagal menghapus interaksi.")); }
    finally { setBusy(false); }
  };

  return (
    <>
      <div className="space-y-3" data-testid="omnichannel-interactions">
        <ListToolbar testId="intx-bilah" count={`${d.shown.length} interaksi`}
          actions={<Button jenis="utama" icon={Plus} testId="intx-add-btn" onClick={() => setForm(true)}>Catat interaksi</Button>}>
          <SearchInput value={d.q} onChange={d.setQ} placeholder="Cari judul, catatan, atau pencatat" testId="intx-cari" />
          <div className="w-full sm:w-[200px]"><PelangganSelect testId="intx-filter-customer" value={pelanggan} label="Semua pelanggan" compact daftar={entityParam(selectedEntity)} onSelect={(c) => setPelanggan(c?.id || "")} /></div>
          <FilterSelect value={cara} onChange={setCara} ariaLabel="Cara menghubungi" testId="intx-filter-channel"
            options={[{ key: "", label: "Semua cara" }, ...CARA.map((c) => ({ key: c.value, label: c.label }))]} />
        </ListToolbar>
        <ResponsiveTable testId="intx" rows={d.pageRows} rowTestId={(it) => `intx-item-${it.id}`} what="interaksi" loading={loading} error={error} onRetry={load}
          filtered={Boolean(d.q || pelanggan || cara)} onReset={() => { d.setQ(""); setPelanggan(""); setCara(""); }} activeKey={buka?.id}
          empty="Belum ada interaksi. Catat telepon, pesan, atau pertemuan dengan pelanggan." onRowClick={setBuka}
          columns={[
            { key: "occurred_at", header: "Waktu", mobile: "subtitle", render: (it) => formatDateTime(it.occurred_at) },
            { key: "customer_name", header: "Pelanggan", mobile: "title", render: (it) => <b>{it.customer_name || "Tanpa pelanggan"}</b> },
            { key: "channel", header: "Cara", mobile: "badge", render: (it) => namaCara(it.channel) },
            { key: "direction", header: "Arah", priority: 3, render: (it) => namaArah(it.direction) },
            { key: "subject", header: "Yang dibicarakan", wrap: true, mobileWrap: true, render: (it) => it.subject || <span className="line-clamp-2">{it.notes || "—"}</span> },
            { key: "follow_up_date", header: "Tindak lanjut", priority: 1, render: (it) => (it.follow_up_date ? formatDateTime(it.follow_up_date) : "—") },
            { key: "created_by", header: "Dicatat oleh", priority: 2 },
          ]}
          footer={<PaginationBar {...d.pager} label="interaksi" testId="intx-halaman"
            exportConfig={{ columns: KOLOM_UNDUH, rows: d.pageRows, fetchAll: async () => d.shown, filename: "interaksi-pelanggan" }} />} />
      </div>

      {buka && (
        <DetailPopup open onClose={() => setBuka(null)} testId="intx-rincian" maxWidth="max-w-xl"
          title={buka.customer_name || "Interaksi tanpa pelanggan"} subtitle={`${namaCara(buka.channel)} · ${formatDateTime(buka.occurred_at)}`}
          footer={<Button jenis="bahaya" icon={Trash2} sibuk={busy} testId={`intx-del-${buka.id}`} onClick={() => remove(buka)}>Hapus</Button>}>
          <ErrorNotice message={gagalHapus} onDismiss={() => setGagalHapus("")} testId="intx-error" />
          <dl className="grid grid-cols-1 gap-x-4 gap-y-2 text-fs-14 sm:grid-cols-[160px_1fr]">
            <dt className="text-kn-text-2">Arah</dt><dd>{namaArah(buka.direction)}</dd>
            <dt className="text-kn-text-2">Yang dibicarakan</dt><dd>{buka.subject || "—"}</dd>
            <dt className="text-kn-text-2">Catatan</dt><dd className="whitespace-pre-wrap">{buka.notes || "—"}</dd>
            <dt className="text-kn-text-2">Tindak lanjut</dt><dd>{buka.follow_up_date ? formatDateTime(buka.follow_up_date) : "—"}</dd>
            <dt className="text-kn-text-2">Dicatat oleh</dt><dd>{buka.created_by || "—"}</dd>
          </dl>
        </DetailPopup>
      )}
      {form && <InteractionForm selectedEntity={selectedEntity} onClose={() => setForm(false)}
        onSaved={() => { setForm(false); notifySuccess("Interaksi dicatat."); load(); }} />}
    </>
  );
}

function InteractionForm({ selectedEntity, onClose, onSaved }) {
  const [form, setForm] = useState(() => ({
    channel: "whatsapp", direction: "outbound", customer_id: "", subject: "", notes: "", occurred_at: wibNow(), follow_up_date: "",
  }));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));

  const save = async () => {
    if (!form.subject.trim() && !form.notes.trim()) { setError("Isi yang dibicarakan atau catatannya."); return; }
    setSaving(true); setError("");
    try {
      const body = { ...form, occurred_at: form.occurred_at ? wibWallToIso(form.occurred_at) : form.occurred_at,
        follow_up_date: form.follow_up_date ? wibWallToIso(form.follow_up_date) : null };
      await axios.post(`${API}/crm/interactions`, { ...body, ...entityParam(selectedEntity) });
      onSaved();
    } catch (e) { setError(apiErrorText(e, "Gagal menyimpan interaksi.")); setSaving(false); }
  };

  return (
    <FormModal open onClose={onClose} title="Catat interaksi" testId="intx-modal" size="md" onSubmit={save} submitTestId="intx-form-save"
      submitLabel="Simpan" busy={saving} error={error}>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div className="sm:col-span-2"><span className="field-label">Pelanggan (boleh kosong)</span>
          <PelangganSelect testId="intx-form-customer" value={form.customer_id} label="Pilih pelanggan" daftar={entityParam(selectedEntity)} onSelect={(c) => set("customer_id", c?.id || "")} /></div>
        <Field label="Cara menghubungi"><KNSelect data-testid="intx-form-channel" className="field" value={form.channel} onValueChange={(v) => set("channel", v)} options={CARA} /></Field>
        <PilihSatu label="Arah" options={ARAH} value={form.direction} onChange={(v) => set("direction", v)} testId="intx-form-direction" />
        <Field label="Yang dibicarakan" wide><input data-testid="intx-form-subject" className="field" value={form.subject} onChange={(e) => set("subject", e.target.value)} placeholder="Contoh: menanyakan penawaran" /></Field>
        <Field label="Catatan" wide><textarea data-testid="intx-form-notes" className="field min-h-[72px]" value={form.notes} onChange={(e) => set("notes", e.target.value)} /></Field>
        <div><span className="field-label">Waktu interaksi</span><KNDateTimePicker data-testid="intx-form-occurred" clearable={false} value={form.occurred_at} onChange={(v) => set("occurred_at", v)} /></div>
        <div><span className="field-label">Tindak lanjut (boleh kosong)</span><KNDateTimePicker data-testid="intx-form-followup" value={form.follow_up_date} onChange={(v) => set("follow_up_date", v)} /></div>
      </div>
    </FormModal>
  );
}
