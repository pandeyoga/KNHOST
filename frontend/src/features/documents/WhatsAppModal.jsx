// WhatsAppModal — kirim dokumen via WhatsApp (mode simulasi) + riwayat pengiriman.
// Fase 3 · P4 (L-03) — overlay `fixed inset-0` buatan sendiri → `FormModal` baku (Esc lewat tumpukan lapisan,
// klik latar aman, tombol Batal/Kirim menempel di kaki, layar penuh di HP). Isian & riwayat tidak berubah.
import { useCallback, useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";
import FormModal from "../../components/FormModal";
import { Send, Loader2, MessageCircle, CheckCircle2, Paperclip, Info } from "lucide-react";

const statusTone = {
  simulated: "bg-kn-action-soft text-kn-action",
  sent: "bg-kn-success-soft text-kn-success-text",
  failed: "bg-kn-danger-soft text-kn-danger-text",
};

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

  const loadHistory = useCallback(async () => {
    if (!doc) return;
    try {
      const r = await axios.get(`${API}/deliveries/${doc.doc_type}/${doc.source_id}`);
      setHistory(r.data.deliveries || []);
    } catch (e) { setGalatBaca((x) => ({ ...x, riwayat: apiErrorText(e, "Riwayat kirim belum bisa dimuat.") })); }
  }, [doc]);

  useEffect(() => {
    if (open) {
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
    }
  }, [open, doc, loadHistory]);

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
    } catch (e) { setErr(e.response?.data?.detail || "Gagal mengirim."); }
    finally { setBusy(false); }
  }, [to, caption, message, doc, loadHistory, onSent]);

  if (!open) return null;

  return (
    <FormModal open onClose={onClose} icon={MessageCircle} testId="wa-modal" busy={busy}
      title="Kirim via WhatsApp" subtitle={`${doc?.label || ""} · ${doc?.number || doc?.source_id || ""}`}
      footer={(
        <div className="flex items-center justify-end gap-2">
          <button type="button" className="secondary-button" onClick={onClose} disabled={busy} data-testid="wa-cancel">Batal</button>
          <button type="button" className="primary-button" onClick={send} disabled={busy} data-testid="wa-send">
            {busy ? <Loader2 size={15} className="animate-spin" /> : <Send size={15} />} Kirim{settings?.simulate ? " (Simulasi)" : ""}
          </button>
        </div>
      )}>
      <div>
        {settings?.simulate && (
          <div className="mb-3 flex items-start gap-2 rounded-lg bg-kn-warning-soft px-3 py-2 text-fs-12 text-kn-warning-text">
            <Info size={14} className="mt-0.5 shrink-0" />
            <span>Mode <b>simulasi</b> aktif — pesan tidak benar-benar dikirim, hanya dicatat untuk pengujian.</span>
          </div>
        )}
        {err && <div className="notice-bar danger mb-3 !py-1.5"><span className="text-fs-12">{err}</span></div>}
        {ok && (
          <div className="mb-3 flex items-center gap-2 rounded-lg bg-kn-success-soft px-3 py-2 text-fs-12 text-kn-success-text" data-testid="wa-success">
            <CheckCircle2 size={15} /> Terkirim{ok.simulated ? " (simulasi)" : ""} ke <b>{ok.to}</b> · ID: {ok.message_id}
          </div>
        )}

        <div className="grid gap-3">
          <div className="grid gap-1">
            <label className="text-fs-12 font-semibold text-kn-text-2">Nomor WhatsApp Tujuan</label>
            <input className="form-input" value={to} onChange={(e) => setTo(e.target.value)}
              placeholder="08xxx atau 62xxx" data-testid="wa-to" />
            {galatBaca.nomor && <span className="text-fs-12 text-kn-warning-text" data-testid="wa-recipient-error">{galatBaca.nomor} Isi nomornya sendiri.</span>}
            {recipient?.name && recipient?.phone && (
              <span className="text-fs-12 text-kn-success-text" data-testid="wa-recipient-hint">
                Terisi otomatis dari {recipient.mode === "supplier" ? "pemasok" : "pelanggan"}: <b>{recipient.name}</b>
              </span>
            )}
          </div>
          <div className="grid gap-1">
            <label className="text-fs-12 font-semibold text-kn-text-2">Keterangan (caption lampiran)</label>
            <input className="form-input" value={caption} onChange={(e) => setCaption(e.target.value)} data-testid="wa-caption" />
          </div>
          <div className="grid gap-1">
            <label className="text-fs-12 font-semibold text-kn-text-2">Pesan tambahan (opsional)</label>
            <textarea className="form-input min-h-[56px]" value={message} onChange={(e) => setMessage(e.target.value)}
              placeholder="Halo, berikut kami kirimkan dokumen…" data-testid="wa-message" />
          </div>
          <div className="flex items-center gap-2 text-fs-12 text-kn-text-2">
            <Paperclip size={13} /> Lampiran PDF dokumen akan disertakan otomatis.
          </div>
        </div>

        {/* Riwayat */}
        <div className="mt-5">
          <p className="mb-2 text-fs-12 font-semibold text-kn-text-2">Riwayat Pengiriman{galatBaca.riwayat ? "" : ` (${history.length})`}</p>
          {galatBaca.riwayat ? <p className="text-fs-12 text-kn-warning-text" data-testid="wa-history-error">{galatBaca.riwayat}</p> : history.length === 0 ? (
            <p className="text-fs-12 text-kn-text-2">Belum ada pengiriman untuk dokumen ini.</p>
          ) : (
            <div className="grid gap-1.5" data-testid="wa-history">
              {history.map((h) => (
                <div key={h.id} className="flex items-center justify-between rounded-lg border border-kn-divider px-3 py-1.5">
                  <div className="min-w-0">
                    <p className="text-fs-12 font-semibold">{h.to}</p>
                    <p className="truncate text-fs-12 text-kn-text-2">{String(h.sent_at || "").slice(0, 19).replace("T", " ")} · {h.attachment_name || "tanpa lampiran"}</p>
                    {h.error && <p className="text-fs-12 text-kn-danger" data-testid={`wa-history-error-${h.id}`}>{h.error}</p>}
                  </div>
                  <span className={`rounded-full px-2 py-0.5 text-fs-12 font-semibold capitalize ${statusTone[h.status] || "bg-kn-neutral-soft text-kn-neutral"}`}>{h.status}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </FormModal>
  );
}
