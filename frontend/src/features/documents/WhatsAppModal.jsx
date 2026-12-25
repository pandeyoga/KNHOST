// WhatsAppModal — kirim dokumen via WhatsApp (mode simulasi) + riwayat pengiriman.
// Memakai `FormModal` baku (tombol Batal/Kirim di kaki, layar penuh di HP).
import { useCallback, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";
import FormModal from "../../components/FormModal";
import OkNotice from "../../components/OkNotice";
import StatusBadge from "../../components/StatusBadge";
import { formatDateTime } from "../../utils/formatters";
import { useSaatBuka } from "../../hooks/useSaatBuka";
import { MessageCircle } from "lucide-react";

const STATUS = { simulated: ["neutral", "Simulasi"], sent: ["success", "Terkirim"], failed: ["danger", "Gagal"] };

export default function WhatsAppModal({ open, onClose, doc, onSent }) {
  const [to, setTo] = useState("");
  const [caption, setCaption] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [ok, setOk] = useState(null);
  const [history, setHistory] = useState([]);
  const [settings, setSettings] = useState(null);
  const [recipient, setRecipient] = useState(null);
  const [galatBaca, setGalatBaca] = useState({});   // G2-D — saran nomor & riwayat yang gagal dibaca disebut, tidak ditelan

  const jenisDok = doc?.doc_type || "";
  const idDok = doc?.source_id || "";
  const loadHistory = useCallback(async () => {
    if (!jenisDok) return;
    try {
      const r = await axios.get(`${API}/deliveries/${jenisDok}/${idDok}`);
      setHistory(r.data.deliveries || []);
    } catch (e) { setGalatBaca((x) => ({ ...x, riwayat: apiErrorText(e, "Riwayat kirim belum bisa dimuat.") })); }
  }, [jenisDok, idDok]);

  // P1-D (X2-A W-1) — diisi sekali saat dibuka; `doc` dari induk objek baru setiap digambar ulang.
  useSaatBuka(open && `${jenisDok}:${idDok}`, () => {
    setTo(""); setCaption(doc ? `${doc.label} ${doc.number || ""}`.trim() : "");
    setMessage(""); setErr(""); setOk(null); setRecipient(null); setGalatBaca({});
    loadHistory();
    axios.get(`${API}/deliveries/whatsapp/settings`).then((r) => setSettings(r.data)).catch(() => {});
    // Auto-isi nomor tujuan dari data pelanggan/pemasok dokumen.
    if (doc) {
      axios.get(`${API}/deliveries/whatsapp/recipient/${doc.doc_type}/${doc.source_id}`,
        { params: { entity_id: doc.entity_id || undefined } })
        .then((r) => {
          setRecipient(r.data);
          if (r.data?.phone) setTo(r.data.phone);
        }).catch((e) => setGalatBaca((x) => ({ ...x, nomor: apiErrorText(e, "Nomor tujuan belum bisa disarankan.") })));
    }
  });

  const send = useCallback(async () => {
    setErr(""); setOk(null);
    if (!to.trim()) { setErr("Nomor WhatsApp tujuan wajib diisi."); return; }
    setBusy(true);
    try {
      const r = await axios.post(`${API}/deliveries/whatsapp/send`, {
        doc_type: doc.doc_type, source_id: doc.source_id, entity_id: doc.entity_id,
        to: to.trim(), caption: caption.trim(), message: message.trim(),
      });
      setOk(r.data);
      loadHistory();
      onSent && onSent();
    } catch (e) { setErr(apiErrorText(e, "Gagal mengirim.")); }
    finally { setBusy(false); }
  }, [to, caption, message, doc, loadHistory, onSent]);

  if (!open) return null;

  return (
    <FormModal open onClose={onClose} icon={MessageCircle} testId="wa-modal" busy={busy} error={err}
      title="Kirim lewat WhatsApp" subtitle={[doc?.label, doc?.number].filter(Boolean).join(" ")}
      onSubmit={send} submitLabel={settings?.simulate ? "Kirim (simulasi)" : "Kirim"} submitTestId="wa-send" cancelTestId="wa-cancel">
      <div>
        {settings?.simulate && (
          <div className="notice-bar warning mb-3">Mode simulasi aktif. Pesan tidak benar-benar dikirim, hanya dicatat untuk pengujian.</div>
        )}
        <OkNotice testId="wa-success" message={ok ? `Terkirim${ok.simulated ? " (simulasi)" : ""} ke ${ok.to}.` : ""} onDismiss={() => setOk(null)} />

        <div className="grid gap-3">
          <div>
            <label className="field-label">Nomor WhatsApp tujuan</label>
            <input className="field w-full" value={to} onChange={(e) => setTo(e.target.value)}
              placeholder="08xxx atau 62xxx" data-testid="wa-to" />
            {galatBaca.nomor && <span className="text-fs-12 text-kn-warning-text" data-testid="wa-recipient-error">{galatBaca.nomor} Isi nomornya sendiri.</span>}
            {recipient?.name && recipient?.phone && (
              <span className="text-fs-12 text-kn-success-text" data-testid="wa-recipient-hint">
                Terisi otomatis dari {recipient.mode === "supplier" ? "pemasok" : "pelanggan"}: <b>{recipient.name}</b>
              </span>
            )}
          </div>
          <div>
            <label className="field-label">Keterangan lampiran</label>
            <input className="field w-full" value={caption} onChange={(e) => setCaption(e.target.value)} data-testid="wa-caption" />
          </div>
          <div>
            <label className="field-label">Pesan tambahan (opsional)</label>
            <textarea className="textarea w-full" rows="2" value={message} onChange={(e) => setMessage(e.target.value)}
              placeholder="Halo, berikut kami kirimkan dokumen…" data-testid="wa-message" />
          </div>
          <p className="text-fs-12 text-kn-text-2">PDF dokumen disertakan otomatis sebagai lampiran.</p>
        </div>

        {/* Riwayat */}
        <div className="mt-5">
          <p className="mb-2 text-fs-12 font-semibold text-kn-text-2">Riwayat pengiriman{galatBaca.riwayat ? "" : ` (${history.length})`}</p>
          {galatBaca.riwayat ? <p className="text-fs-12 text-kn-warning-text" data-testid="wa-history-error">{galatBaca.riwayat}</p> : history.length === 0 ? (
            <p className="text-fs-12 text-kn-text-2">Belum ada pengiriman untuk dokumen ini.</p>
          ) : (
            <div className="divide-y divide-kn-divider" data-testid="wa-history">
              {history.map((h) => {
                const [tone, label] = STATUS[h.status] || ["neutral", h.status];
                return (
                  <div key={h.id} className="flex items-center justify-between gap-2 py-2">
                    <div className="min-w-0">
                      <p className="text-fs-13 font-semibold">{h.to}</p>
                      <p className="truncate text-fs-12 text-kn-text-2">{h.sent_at ? formatDateTime(h.sent_at) : ""}, {h.attachment_name || "tanpa lampiran"}</p>
                      {h.error && <p className="text-fs-12 text-kn-danger-text" data-testid={`wa-history-error-${h.id}`}>{h.error}</p>}
                    </div>
                    <StatusBadge tone={tone} label={label} />
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </FormModal>
  );
}
