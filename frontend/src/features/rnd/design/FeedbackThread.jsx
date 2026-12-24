/** FeedbackThread — percakapan dua arah desainer ↔ penilai per desain (tercatat di timeline). */
import { useState } from "react";
import { MessageSquare, Send } from "lucide-react";
import { addDesignFeedback } from "../rndApi";
import { errMsg } from "../rndMeta";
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
    catch (e) { onError?.(errMsg(e, "Umpan balik gagal dikirim.")); } finally { setBusy(false); }
  };

  return (
    <div className="space-y-2" data-testid="design-feedback-thread">
      {design.reject_reason && ["revision", "draft"].includes(design.status) && (
        <div className="rounded-lg border border-kn-danger-text bg-kn-danger-soft px-3 py-2 text-fs-12 text-kn-danger-text" data-testid="design-revision-banner">
          <b>Kenapa belum ACC:</b> {design.reject_reason} <span className="text-fs-12 opacity-70">— {design.rejected_by}, {fmtAt(design.rejected_at)}</span>
        </div>
      )}
      <div className="max-h-[360px] space-y-2 overflow-y-auto pr-1">
        {rows.length === 0 && <p className="text-fs-12 text-kn-text-2" data-testid="design-feedback-empty">Belum ada umpan balik. Mulai percakapan di bawah.</p>}
        {rows.map((f) => {
          const mine = f.user_id === currentUser?.id;
          const designerSide = f.side === "designer";
          return (
            <div key={f.id} className={`flex ${mine ? "justify-end" : "justify-start"}`} data-testid={`design-feedback-${f.id}`}>
              <div className={`max-w-[80%] rounded-xl px-3 py-2 text-fs-12 ${designerSide ? "bg-kn-special-soft text-kn-special-text" : "bg-kn-action-soft text-kn-action"}`}>
                <p className="mb-0.5 text-fs-12 font-semibold opacity-70">
                  {f.by} · {designerSide ? "desainer" : "penilai"} · v{f.version} · {fmtAt(f.at)}
                </p>
                <p className="whitespace-pre-wrap">{f.text}</p>
              </div>
            </div>
          );
        })}
      </div>
      {canWrite && (
        <div className="flex gap-2">
          <textarea className="field flex-1" rows={2} value={text} onChange={(e) => setText(e.target.value)} data-testid="design-feedback-input"
            placeholder={currentUser?.role === "designer" ? "Tanya / jelaskan revisi ke penilai…" : "Arahan / catatan untuk desainer…"}   // tata-letak: teks petunjuk isian, bukan wewenang
            onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) send(); }} />
          <button className="primary-button self-end" disabled={busy || !text.trim()} onClick={send} data-testid="design-feedback-send">
            <Send size={13} /> Kirim
          </button>
        </div>
      )}
      {!canWrite && <p className="flex items-center gap-1 text-fs-12 text-kn-text-2"><MessageSquare size={11} /> Hanya desainer & penilai yang bisa menulis.</p>}
    </div>
  );
}
