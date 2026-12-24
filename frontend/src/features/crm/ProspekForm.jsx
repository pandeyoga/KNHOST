/**
 * ProspekForm (buat/ubah) dan ProspekGagal (alasan saat tahapnya Kalah) — satu untuk komputer dan HP (G6-D).
 * `leadId` tahap Kalah selalu menanyakan alasannya; server menyimpan alasan itu di riwayat tahap.
 */
import { useState } from "react";
import { Target } from "lucide-react";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import MoneyInput from "../../components/MoneyInput";
import useDomainEnums from "../../hooks/useDomainEnums";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";
import { offlinePost } from "../../utils/offlineQueue";

const Isian = ({ label, children, lebar }) => (
  <label className={`grid gap-1${lebar ? " sm:col-span-2" : ""}`}><span className="field-label">{label}</span>{children}</label>
);

/** `lead` null = baru. `sales` = pilihan pemilik ({id,name}); kosong = pemiliknya akun ini. */
export function ProspekForm({ lead = null, sales = [], entityId = "", onClose, onSaved }) {
  const { options } = useDomainEnums();
  const [f, setF] = useState({ name: lead?.name || "", company: lead?.company || "", phone: lead?.phone || "", email: lead?.email || "", source: lead?.source || "walk_in",
    est_value: lead?.est_value || 0, owner_id: lead?.owner_id || "", notes: lead?.notes || "" });
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const [disentuh, setDisentuh] = useState(false);
  const set = (k, v) => { setDisentuh(true); setF((s) => ({ ...s, [k]: v })); };
  const simpan = async () => {
    setSibuk(true); setGalat("");
    const isi = { ...f, name: f.name.trim(), est_value: Number(f.est_value) || 0 };
    if (!isi.owner_id) delete isi.owner_id;
    try {
      const r = lead ? await axios.patch(`${API}/crm/leads/${lead.id}`, isi)
        : await offlinePost(`${API}/crm/leads`, { ...isi, stage: "new", ...(entityId ? { entity_id: entityId } : {}) }, { label: `Prospek ${isi.name}` });
      onSaved(r?.queued ? `Sinyal terputus. ${isi.name} tersimpan di HP dan terkirim sendiri saat sinyal kembali.` : `${isi.name} tersimpan.`);
    } catch (e) { setGalat(apiErrorText(e, "Prospek belum tersimpan.")); setSibuk(false); }
  };
  const teks = (k, p = {}) => <input className="field" value={f[k]} onChange={(e) => set(k, e.target.value)} data-testid={`lead-form-${k}`} {...p} />;
  return (
    <FormModal open icon={Target} title={lead ? "Ubah prospek" : "Catat prospek baru"} testId="lead-modal" onClose={onClose} onSubmit={simpan} busy={sibuk} error={galat} dirty={disentuh}
      submitDisabled={!f.name.trim()} submitLabel="Simpan" submitTestId="lead-form-save">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Isian label="Nama orang yang dihubungi *">{teks("name", { maxLength: 120 })}</Isian>
        <Isian label="Toko atau perusahaan">{teks("company", { maxLength: 160 })}</Isian>
        <Isian label="Nomor HP / WhatsApp">{teks("phone", { type: "tel", inputMode: "tel" })}</Isian>
        <Isian label="Email">{teks("email", { type: "email", inputMode: "email" })}</Isian>
        <Isian label="Asal prospek"><KNSelect className="field" value={f.source} onValueChange={(v) => set("source", v)} options={options("lead_source")} aria-label="Asal prospek" data-testid="lead-form-source" /></Isian>
        <Isian label="Nilai perkiraan"><MoneyInput testId="lead-form-value" className="field tabular-nums" value={f.est_value} onChange={(v) => set("est_value", v)} /></Isian>
        {sales.length > 0 && (
          <Isian label="Sales pemilik"><KNSelect className="field" searchable value={f.owner_id} onValueChange={(v) => set("owner_id", v)} aria-label="Sales pemilik" data-testid="lead-form-owner"
            options={[...(lead ? [] : [{ value: "", label: "Saya" }]), ...sales.map((u) => ({ value: u.id, label: u.name }))]} /></Isian>
        )}
        <Isian label="Catatan" lebar><textarea className="textarea" rows={3} value={f.notes} onChange={(e) => set("notes", e.target.value)} data-testid="lead-form-notes" /></Isian>
      </div>
    </FormModal>
  );
}

export function ProspekGagal({ lead, onClose, onSaved }) {
  const { options } = useDomainEnums();
  const [alasan, setAlasan] = useState("");
  const [catatan, setCatatan] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const simpan = async () => {
    setSibuk(true); setGalat("");
    try {
      await axios.patch(`${API}/crm/leads/${lead.id}`, { stage: "lost", lost_reason: alasan, lost_note: catatan.trim() });
      onSaved(`${lead.name} ditutup sebagai gagal.`);
    } catch (e) { setGalat(apiErrorText(e, "Tahap belum berubah.")); setSibuk(false); }
  };
  return (
    <FormModal open size="sm" title={`Kenapa ${lead.name} gagal?`} testId="lead-gagal" onClose={onClose} onSubmit={simpan} busy={sibuk} error={galat} dirty={Boolean(alasan || catatan)}
      submitDisabled={!alasan} submitLabel="Tutup prospek" submitTestId="lead-gagal-simpan">
      <div className="grid gap-3">
        <Isian label="Alasan *"><KNSelect className="field" value={alasan} onValueChange={setAlasan} placeholder="Pilih alasan" options={options("lead_lost_reason")} aria-label="Alasan gagal" data-testid="lead-gagal-alasan" /></Isian>
        <Isian label="Keterangan"><textarea className="textarea" rows={2} maxLength={500} value={catatan} onChange={(e) => setCatatan(e.target.value)} data-testid="lead-gagal-catatan" placeholder="cth: sudah ambil dari pabrik langganan" /></Isian>
      </div>
    </FormModal>
  );
}

/** Pindah tahap: Kalah → minta alasan dulu (`onGagal`), selain itu langsung. Kembali: true bila tersimpan. */
export async function pindahTahap(lead, stage, onGagal) {
  if (stage === lead.stage) return false;
  if (stage === "lost") { onGagal(lead); return false; }
  await axios.patch(`${API}/crm/leads/${lead.id}`, { stage });
  return true;
}
