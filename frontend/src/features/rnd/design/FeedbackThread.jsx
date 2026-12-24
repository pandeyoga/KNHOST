/** FeedbackThread — percakapan desainer dan penilai pada satu desain (tercatat juga di riwayat). */
import { useState } from "react";
import { Send } from "lucide-react";
import Button from "../../../components/Button";
import { Isian } from "../../purchasing/daftarBagian";
import { addDesignFeedback } from "../rndApi";
import { errMsg, roundLabel } from "../rndMeta";
import { formatDateTime } from "../../../utils/formatters";

const fmtAt = (iso) => (iso ? formatDateTime(iso) : "");   // 23 Okt — baku WIB

export default function FeedbackThread({ design, currentUser, canWrite, onDone, onError }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const rows = [...(design.feedback || [])].sort((a, b) => (a.at < b.at ? -1 : 1));

  const send = async () => {
    if (!text.trim()) return;
    setBusy(true);
    try { await addDesignFeedback(design.id, { text, version: design.version }); setText(""); onDone?.(); }
    catch (e) { onError?.(errMsg(e, "Pesan belum terkirim. Coba lagi.")); } finally { setBusy(false); }
  };

  return (
    <div className="grid max-w-3xl gap-4" data-testid="design-feedback-thread">
      {design.reject_reason && ["revision", "draft"].includes(design.status) && (
        <p className="notice-bar warning" data-testid="design-revision-banner"><span>Belum disetujui: {design.reject_reason} ({design.rejected_by}, {fmtAt(design.rejected_at)})</span></p>
      )}
      {rows.length === 0 && <p className="text-fs-14 text-kn-text-2" data-testid="design-feedback-empty">Belum ada pesan.</p>}
      {rows.length > 0 && (
        <ol className="divide-y divide-kn-row text-fs-14">
          {rows.map((f) => (
            <li key={f.id} className="py-2" data-testid={`design-feedback-${f.id}`}>
              <span className="whitespace-pre-wrap">{f.text}</span>
              <span className="block text-fs-12 text-kn-text-2">{f.user_id === currentUser?.id ? "Anda" : f.by} ({f.side === "designer" ? "desainer" : "penilai"}), {fmtAt(f.at)}, {roundLabel(f.version)}</span>
            </li>
          ))}
        </ol>
      )}
      {canWrite ? (
        <div className="grid gap-2">
          <Isian label="Tulis pesan"><textarea className="field" rows={2} value={text} onChange={(e) => setText(e.target.value)} data-testid="design-feedback-input"
            placeholder="Pertanyaan atau arahan untuk desain ini" onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) send(); }} /></Isian>
          <div><Button jenis="utama" icon={Send} sibuk={busy} disabled={!text.trim()} testId="design-feedback-send" onClick={send}>Kirim</Button></div>
        </div>
      ) : <p className="text-fs-12 text-kn-text-2">Hanya desainer dan penilai yang bisa menulis.</p>}
    </div>
  );
}
