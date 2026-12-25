// WhatsAppSettings — panel pengaturan integrasi WhatsApp + aturan auto-kirim (admin/manager).
// `FormModal` baku (kaki Simpan di tab Koneksi) + `PageTabs`.
// KP-T8 (KP-16) — setelah koneksi WhatsApp tunggal ada (`connection_managed`), penyedia/nomor/token diatur di
// Pengaturan › Sistem › Integrasi & Audit: isian itu diganti ringkasan hanya-baca + tautan; simpan hanya
// mengirim isian pemakaian (`simulate`, `enabled`) — server menolak field koneksi.
import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import OkNotice from "../../components/OkNotice";
import PageTabs from "../../components/PageTabs";
import { apiErrorText } from "../../utils/apiError";
import { Switch } from "@/components/ui/switch";
import { MessageCircle, Settings2, Zap } from "lucide-react";
import WhatsAppRules from "./WhatsAppRules";
import LinkCard from "../../components/LinkCard";

export default function WhatsAppSettings({ open, onClose }) {
  const [s, setS] = useState(null);
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [tab, setTab] = useState("settings");
  const [docTypes, setDocTypes] = useState([]);

  useEffect(() => {
    if (open) {
      setMsg(""); setErr(""); setToken(""); setTab("settings");
      axios.get(`${API}/deliveries/whatsapp/settings`).then((r) => setS(r.data)).catch(() => setErr("Gagal memuat pengaturan."));
      axios.get(`${API}/pdf/doc-types`).then((r) => setDocTypes(r.data || [])).catch(() => {});
    }
  }, [open]);

  const patch = (k, v) => setS((prev) => ({ ...(prev || {}), [k]: v }));

  const save = async () => {
    setBusy(true); setErr(""); setMsg("");
    try {
      const payload = s.connection_managed ? { simulate: s.simulate, enabled: s.enabled } : {
        provider: s.provider, simulate: s.simulate, enabled: s.enabled,
        phone_number_id: s.phone_number_id, default_country_code: s.default_country_code,
        sender_label: s.sender_label,
      };
      if (!s.connection_managed && token.trim()) payload.access_token = token.trim();
      const r = await axios.put(`${API}/deliveries/whatsapp/settings`, payload);
      setS(r.data); setToken(""); setMsg("Pengaturan tersimpan.");
    } catch (e) { setErr(apiErrorText(e, "Gagal menyimpan.")); }
    finally { setBusy(false); }
  };

  if (!open) return null;

  return (
    <FormModal open onClose={onClose} size="sm" icon={MessageCircle} title="Pengaturan WhatsApp" testId="wa-settings-modal"
      busy={busy}
      footer={tab === "settings" && s ? (
        <div className="kn-modal-actions">
          <Button onClick={onClose} disabled={busy} testId="wa-set-cancel">Batal</Button>
          <Button jenis="utama" onClick={save} sibuk={busy} disabled={busy} testId="wa-set-save">Simpan pengaturan</Button>
        </div>
      ) : null}>
      <PageTabs testId="wa-tabs" ariaLabel="Pengaturan WhatsApp" value={tab} onChange={setTab}
        tabs={[
          { key: "settings", label: "Koneksi", icon: Settings2, testId: "wa-tab-settings" },
          { key: "rules", label: "Kirim otomatis", icon: Zap, testId: "wa-tab-rules" },
        ]} />
      <div>
        {tab === "rules" ? (
          <WhatsAppRules docTypes={docTypes} />
        ) : !s ? (
          (err ? <ErrorNotice message={err} /> : <EmptyState kind="loading" what="pengaturan" compact />)
        ) : (
          <div className="grid gap-3">
            <ErrorNotice message={err} onDismiss={() => setErr("")} />
            <OkNotice message={msg} onDismiss={() => setMsg("")} />
            <label className="flex items-center justify-between gap-3 rounded-lg border border-kn-divider px-3 py-2">
              <span className="text-fs-13 font-medium">Mode simulasi (tidak kirim nyata)</span>
              <Switch checked={!!s.simulate} onCheckedChange={(v) => patch("simulate", v)} data-testid="wa-set-simulate" />
            </label>
            <label className="flex items-center justify-between gap-3 rounded-lg border border-kn-divider px-3 py-2">
              <span className="text-fs-13 font-medium">Integrasi aktif</span>
              <Switch checked={!!s.enabled} onCheckedChange={(v) => patch("enabled", v)} data-testid="wa-set-enabled" />
            </label>
            {s.connection_managed ? (
              <div className="grid gap-2" data-testid="wa-set-connection-managed">
                <p className="text-fs-12 text-kn-text">
                  {s.connection?.provider_label || s.provider}{s.phone_number_id ? `, nomor pengirim ${s.phone_number_id}` : ""}
                  {`${s.sender_label ? `, ${s.sender_label}` : ""}, token ${s.has_token ? "sudah terisi" : "belum terisi"}`}
                </p>
                <LinkCard testId="wa-set-connection-link" what="Koneksi WhatsApp" label="Atur koneksi di Integrasi"
                  where="Pengaturan › Sistem › Integrasi & Audit" view="admin" />
              </div>
            ) : (<>
            <div>
              <label className="field-label">Penyedia</label>
              <KNSelect value={s.provider} onValueChange={(v) => patch("provider", v)}
                options={(s.available_providers || ["simulated"]).map((p) => ({ value: p, label: p === "simulated" ? "Simulasi" : "Meta WhatsApp Cloud" }))}
                className="field" data-testid="wa-set-provider" />
            </div>
            <div className="grid grid-cols-1 gap-2 min-[400px]:grid-cols-2">
              <div>
                <label className="field-label">Kode negara</label>
                <input className="field w-full" value={s.default_country_code || ""} onChange={(e) => patch("default_country_code", e.target.value)} data-testid="wa-set-cc" />
              </div>
              <div>
                <label className="field-label">Nama pengirim</label>
                <input className="field w-full" value={s.sender_label || ""} onChange={(e) => patch("sender_label", e.target.value)} data-testid="wa-set-label" />
              </div>
            </div>
            <div>
              <label className="field-label">Phone Number ID (Meta)</label>
              <input className="field w-full" value={s.phone_number_id || ""} onChange={(e) => patch("phone_number_id", e.target.value)} placeholder="Hanya untuk kirim sungguhan" data-testid="wa-set-pnid" />
            </div>
            <div>
              <label className="field-label">Access Token {s.has_token && <span className="text-kn-success-text">(tersimpan)</span>}</label>
              <input className="field w-full" type="password" value={token} onChange={(e) => setToken(e.target.value)} placeholder={s.has_token ? "•••• (isi untuk mengganti)" : "Hanya untuk kirim sungguhan"} data-testid="wa-set-token" />
            </div>
            </>)}
          </div>
        )}
      </div>
    </FormModal>
  );
}
