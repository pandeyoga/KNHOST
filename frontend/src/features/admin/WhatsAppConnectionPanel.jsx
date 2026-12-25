/**
 * WhatsAppConnectionPanel — KP-T8 (KP-16): SATU sambungan WhatsApp untuk Pengingat dan Kirim Dokumen
 * (Pengaturan › Sistem › Integrasi & Audit).
 *
 * Sumber: GET/PUT `/admin/integrations/whatsapp`, POST `…/whatsapp/adopt` (dua koneksi lama berbeda → pilih satu,
 * alasan wajib) dan `…/whatsapp/test` (kirim uji lewat Outbox). Token hanya-tulis: server tidak pernah
 * mengirimnya, layar hanya tahu "Sudah terisi". Wewenang: izin `integration.manage` (`can`), bukan nama peran.
 */
import { useEffect, useState } from "react";
import { Send } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import apiErrorText from "../../utils/apiError";
import Button from "../../components/Button";
import ConfirmModal from "../../components/ConfirmModal";
import KNSelect from "../../components/KNSelect";
import LinkCard from "../../components/LinkCard";
import LayananBagian, { Isian } from "./LayananBagian";

const PROVIDER_OPTS = [
  { value: "simulated", label: "Simulasi, tidak dikirim" },
  { value: "fonnte", label: "Fonnte" },
  { value: "meta_cloud", label: "Meta WhatsApp (resmi, wajib template)" },
];
const PEMAKAI = { alerts: "Pengingat", documents: "Kirim Dokumen" };
const kosong = { provider: "simulated", token: "", phone_number_id: "", sender_label: "", default_country_code: "62", template_name: "" };

function Ringkas({ r, testId }) {
  const token = r.provider === "fonnte" ? r.has_fonnte_token : r.has_access_token;
  return (
    <p className="text-fs-13" data-testid={testId}>
      {[r.provider_label, r.phone_number_id && `nomor pengirim ${r.phone_number_id}`, r.sender_label, `kunci ${token ? "ada" : "tidak ada"}`].filter(Boolean).join(", ")}
    </p>
  );
}

export default function WhatsAppConnectionPanel({ canManage = false }) {
  const [cfg, setCfg] = useState(null);
  const [form, setForm] = useState(kosong);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [testPhone, setTestPhone] = useState("");
  const [adoptFrom, setAdoptFrom] = useState("");

  useEffect(() => { load(); }, []); // eslint-disable-line
  function isi(d) {
    setCfg(d);
    setForm({ provider: d.provider || "simulated", token: "", phone_number_id: d.phone_number_id || "",
      sender_label: d.sender_label || "", default_country_code: d.default_country_code || "62", template_name: d.template_name || "" });
  }
  async function load() {
    setLoading(true);
    try { isi((await axios.get(`${API}/admin/integrations/whatsapp`)).data); setErr(""); }
    catch (e) { setErr(apiErrorText(e, "Gagal memuat sambungan WhatsApp.")); }
    finally { setLoading(false); }
  }
  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));

  async function save() {
    setBusy(true); setErr(""); setMsg("");
    const payload = { provider: form.provider, phone_number_id: form.phone_number_id, sender_label: form.sender_label,
      default_country_code: form.default_country_code, template_name: form.template_name };
    if (form.token.trim()) payload[form.provider === "fonnte" ? "fonnte_token" : "access_token"] = form.token.trim();
    try { isi((await axios.put(`${API}/admin/integrations/whatsapp`, payload)).data); setMsg("Sambungan WhatsApp tersimpan."); }
    catch (e) { setErr(apiErrorText(e, "Gagal menyimpan sambungan WhatsApp.")); }
    finally { setBusy(false); }
  }
  async function kirimUji() {
    setBusy(true); setErr(""); setMsg("");
    try {
      const { data } = await axios.post(`${API}/admin/integrations/whatsapp/test`, { phone: testPhone });
      if (data.status === "failed") setErr(`Pengiriman gagal: ${data.error || "periksa kunci penyedia"}`);
      else setMsg(data.status === "sent" ? `Pesan uji terkirim ke ${data.to}.` : `Mode simulasi: pesan uji untuk ${data.to} dicatat di riwayat pesan, tidak dikirim.`);
    } catch (e) { setErr(apiErrorText(e, "Gagal mengirim pesan uji.")); }
    finally { setBusy(false); }
  }
  async function adopt(reason) {
    try {
      isi((await axios.post(`${API}/admin/integrations/whatsapp/adopt`, { from: adoptFrom, reason })).data);
      setMsg(`Sambungan ${PEMAKAI[adoptFrom]} sekarang dipakai Pengingat dan Kirim Dokumen.`); setAdoptFrom("");
      return { ok: true };
    } catch (e) { return { ok: false, error: apiErrorText(e, "Gagal memakai sambungan itu.") }; }
  }

  const hasToken = form.provider === "fonnte" ? cfg?.has_fonnte_token : cfg?.has_access_token;
  const dipakai = cfg?.used_by?.alerts && cfg?.used_by?.documents;

  const simulasi = cfg?.provider === "simulated";
  return (
    <>
      <LayananBagian testId="wa-connection-panel" judul="Sambungan WhatsApp"
        guna="Satu sambungan untuk pengingat dan kirim dokumen. Siapa yang menerima pengingat diatur di Dokumen & Notifikasi."
        keadaan={!dipakai ? "Belum dipakai" : simulasi ? "Simulasi, tidak dikirim" : hasToken ? "Dipakai" : "Kunci belum diisi"}
        tone={dipakai && !simulasi && hasToken ? "success" : dipakai ? "warning" : "neutral"}
        loading={!cfg} err={err} onRetry={!cfg && !loading ? load : undefined} onTutupErr={() => setErr("")} errTestId="wa-connection-error"
        msg={msg} onTutupMsg={() => setMsg("")} msgTestId="wa-connection-msg">
        <p className="text-fs-13" data-testid="wa-connection-used-by">
          {dipakai ? "Dipakai oleh pengingat dan kirim dokumen."
            : "Belum dipakai. Pengingat dan kirim dokumen memakai pengaturannya masing-masing sampai sambungan ini disimpan."}
        </p>
        {!canManage ? <p className="text-fs-13 text-kn-text-2" data-testid="wa-connection-readonly">Anda dapat melihat, tetapi tidak dapat mengubah sambungan ini.</p> : null}
        {cfg?.conflict ? (
          <div className="grid gap-2 rounded-lg bg-kn-warning-soft p-3" data-testid="wa-connection-conflict">
            <p className="text-fs-14 font-bold text-kn-warning-text">Ada dua sambungan WhatsApp berbeda</p>
            <p className="text-fs-13 font-semibold">Pengingat</p>
            <Ringkas r={cfg.conflict.alerts} testId="wa-conflict-alerts" />
            <p className="text-fs-13 font-semibold">Kirim Dokumen</p>
            <Ringkas r={cfg.conflict.documents} testId="wa-conflict-documents" />
            {canManage ? (
              <div className="flex flex-wrap gap-2">
                <Button testId="wa-adopt-alerts" onClick={() => setAdoptFrom("alerts")}>Pakai milik Pengingat untuk keduanya</Button>
                <Button testId="wa-adopt-documents" onClick={() => setAdoptFrom("documents")}>Pakai milik Kirim Dokumen untuk keduanya</Button>
              </div>
            ) : null}
          </div>
        ) : null}
        {cfg?.secret_error ? <p className="cfg-pita warn" data-testid="wa-connection-secret-error">{cfg.secret_error}</p> : null}
        <Isian label="Penyedia">
          <KNSelect data-testid="wa-connection-provider" value={form.provider} onValueChange={(v) => set("provider", v)} options={PROVIDER_OPTS} className="field max-w-sm" disabled={!canManage} />
        </Isian>
        {form.provider !== "simulated" ? (
          <Isian label="Kunci penyedia" hintTestId="wa-connection-token-state" hint={`${hasToken ? "Sudah terisi" : "Belum terisi"}. Tidak pernah ditampilkan kembali.`}>
            <input data-testid="wa-connection-token" type="password" autoComplete="new-password" className="field" value={form.token} disabled={!canManage}
              onChange={(e) => set("token", e.target.value)} placeholder={hasToken ? "Isi untuk mengganti" : "Tempel kunci (token) dari penyedia"} />
          </Isian>
        ) : null}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {form.provider === "meta_cloud" ? (
            <>
              <Isian label="Nomor pengirim (Phone Number ID)">
                <input data-testid="wa-connection-pnid" className="field" value={form.phone_number_id} disabled={!canManage} onChange={(e) => set("phone_number_id", e.target.value)} placeholder="mis. 104561239581234" />
              </Isian>
              <Isian label="Nama template pesan">
                <input data-testid="wa-connection-template" className="field" value={form.template_name} disabled={!canManage} onChange={(e) => set("template_name", e.target.value)} placeholder="mis. erp_alert_internal" />
              </Isian>
            </>
          ) : null}
          <Isian label="Nama pengirim">
            <input data-testid="wa-connection-label" className="field" value={form.sender_label} disabled={!canManage} onChange={(e) => set("sender_label", e.target.value)} placeholder="mis. Kain Nusantara" />
          </Isian>
          <Isian label="Kode negara bawaan">
            <input data-testid="wa-connection-cc" className="field !w-28" inputMode="numeric" value={form.default_country_code} disabled={!canManage} onChange={(e) => set("default_country_code", e.target.value)} placeholder="62" />
          </Isian>
        </div>
        {canManage ? (
          <>
            <div><Button jenis="utama" testId="wa-connection-save" sibuk={busy} onClick={save}>Simpan</Button></div>
            <Isian label="Coba kirim ke nomor">
              <div className="flex flex-wrap gap-2">
                <input data-testid="wa-connection-test-phone" className="field max-w-xs flex-1" inputMode="tel" value={testPhone} onChange={(e) => setTestPhone(e.target.value)} placeholder="mis. 0812xxxxxxx" />
                <Button icon={Send} testId="wa-connection-test" disabled={busy || !testPhone.trim()} onClick={kirimUji}>Kirim pesan uji</Button>
              </div>
            </Isian>
          </>
        ) : null}
        <LinkCard testId="wa-alerts-link" what="Siapa yang menerima pengingat dan kapan dikirim" where="Pengaturan › Dokumen & Notifikasi › WhatsApp" view="settings-whatsapp" />
      </LayananBagian>
      <ConfirmModal open={!!adoptFrom} title={`Pakai sambungan ${PEMAKAI[adoptFrom] || ""} untuk keduanya`}
        message="Pengingat dan Kirim Dokumen memakai satu sambungan yang sama. Sambungan yang satunya tidak dipakai lagi."
        confirmLabel="Pakai sambungan ini" withReason reasonRequired reasonLabel="Alasan"
        onConfirm={(reason) => adopt(reason)} onCancel={() => setAdoptFrom("")} testId="wa-adopt-modal" />
    </>
  );
}
