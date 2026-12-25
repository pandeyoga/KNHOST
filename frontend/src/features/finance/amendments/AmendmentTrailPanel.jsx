/**
 * AmendmentTrailPanel — riwayat perubahan satu pesanan (FASE G-1, G6-B): apa yang diubah, oleh siapa, siapa yang memutus,
 * dan nota apa yang terbit. Satu baris dibuka sebagai jendela rincian (sebelum → sesudah, dampak, bukti, putusan).
 * Tombol mengubah pesanan ada satu, di kepala tombol rincian pesanan ("Ubah pesanan"), bukan di sini.
 */
import { useCallback, useEffect, useState } from "react";
import { ChevronRight, Loader2, ReceiptText, ScrollText } from "lucide-react";
import { formatCurrency } from "../../../utils/formatters";
import DetailPopup from "../../../components/DetailPopup";
import StatusBadge from "../../../components/StatusBadge";
import AmendmentDetailPanel from "./AmendmentDetailPanel";
import OdCancelNoteActions, { OdCancelNoteInfo } from "./OdCancelNoteActions";
import { NoteNumber, NoteRecognitionHints, NoteStatusPill } from "./CreditNoteBadges";   // PK-32 — status nota seragam
import { adalahPerubahan, LABEL_AKSI } from "../../orders/perubahan/perubahanApi";
import { amendmentsForDoc, errText, methodMeta, statusMeta } from "./amendmentApi";


/** "Barang diganti, alamat": isi perubahan dalam satu baris; koreksi lama memakai label alasannya. */
function ringkasPerubahan(a) {
  if (!adalahPerubahan(a)) return "";
  const label = (a.lines || []).map((b) => `${LABEL_AKSI[b.action] || "Ubah"} ${b.product_name}${b.to_product_name ? ` → ${b.to_product_name}` : ""}`);
  return [...label, ...(a.changes || []).filter((c) => !c.product_id).map((c) => c.label)].join(", ");
}

function shortDate(iso) {
  if (!iso) return "—";
  try { return new Date(iso).toLocaleString("id-ID", { dateStyle: "short", timeStyle: "short" }); }
  catch { return iso; }
}

export default function AmendmentTrailPanel({ order, currentUser, onRefresh }) {
  const [rows, setRows] = useState([]);
  const [notes, setNotes] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [dibuka, setDibuka] = useState("");

  const load = useCallback(async () => {
    if (!order?.id) return;
    setLoading(true);
    try {
      const { amendments, notes: ns } = await amendmentsForDoc("sales_order", order.id);
      setRows(amendments);
      setNotes(ns);
      setError("");
    } catch (e) {
      setError(errText(e, "Riwayat perubahan belum termuat."));
    } finally {
      setLoading(false);
    }
  }, [order?.id]);

  useEffect(() => { load(); }, [load]);

  const handleDone = () => { load(); onRefresh?.(); };

  return (
    <div data-testid="amendment-trail-panel" className="rounded-md border border-kn-divider overflow-hidden">
      <div className="flex items-center justify-between gap-2 px-2.5 py-1.5 bg-kn-neutral-soft border-b border-kn-divider">
        <p className="flex items-center gap-1.5 text-fs-12 font-bold text-kn-text-2">
          <ScrollText size={12} className="text-kn-action" />
          Riwayat perubahan
          <span data-testid="amd-trail-count" className="rounded bg-kn-action-soft px-1.5 py-0.5 text-fs-12 font-bold text-kn-action">
            {rows.length}
          </span>
        </p>
      </div>

      <div className="p-2.5 space-y-2">
        {error && (
          <p data-testid="amd-trail-error" className="rounded border border-kn-danger-text bg-kn-danger-soft px-2 py-1.5 text-fs-12 text-kn-danger-text">
            {error}
          </p>
        )}

        {loading ? (
          <p className="py-3 text-center text-fs-12 text-kn-text-2">
            <Loader2 size={12} className="inline animate-spin" /> Memuat riwayat perubahan…
          </p>
        ) : rows.length === 0 ? (
          <p data-testid="amd-trail-empty" className="py-2 text-fs-12 leading-snug text-kn-text-2">
            Pesanan ini belum pernah diubah.
          </p>
        ) : (
          rows.map((a) => {
            const sm = statusMeta(a.status);
            const mm = methodMeta(a.method);
            const delta = Number(a.impact?.delta || 0);
            return (
              <button type="button" key={a.id} data-testid={`amd-trail-row-${a.id}`} onClick={() => setDibuka(a.id)}
                className="kn-row-button block w-full rounded-md border border-kn-divider px-2 py-1.5 text-left hover:bg-kn-neutral-soft">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-fs-12 font-bold text-kn-action">{a.number}</span>
                  <span className="flex items-center gap-1"><StatusBadge status={a.status} tone={sm.tone} label={sm.label} /><ChevronRight size={14} className="text-kn-text-2" aria-hidden="true" /></span>
                </div>
                <p className="text-fs-12 text-kn-text">{ringkasPerubahan(a) || a.reason_label}</p>
                {Math.abs(delta) >= 0.005 && <p className="text-fs-12 text-kn-text-2 tabular-nums">
                  {delta < 0 ? "−" : "+"} {formatCurrency(Math.abs(delta))}{adalahPerubahan(a) && a.method === "re_derive" ? "" : `, ${mm.label}`}
                </p>}
                <p className="text-fs-12 text-kn-text-2">
                  Diusulkan {a.proposed_by || "—"} · {shortDate(a.proposed_at)}
                  {a.decided_by ? ` · diputus ${a.decided_by}` : ""}
                </p>
                {a.note && <p className="mt-0.5 text-fs-12 text-kn-text-2">{a.note}</p>}
              </button>
            );
          })
        )}

        {notes.length > 0 && (
          <div data-testid="amd-trail-notes" className="border-t border-kn-divider pt-2">
            <p className="flex items-center gap-1 text-fs-12 font-bold text-kn-action mb-1">
              <ReceiptText size={11} /> Nota koreksi ({notes.length})
            </p>
            {notes.some((x) => x.source === "perubahan_pesanan") && (
              <p className="mb-1.5 text-fs-12 text-kn-text-2" data-testid="amd-trail-nota-perubahan">
                Nilai pesanan sudah memuat perubahan ini. Notanya bukti selisih terhadap faktur yang sudah terbit, tidak menambah tagihan lagi.
              </p>
            )}
            {notes.some((x) => !["od_item_cancel", "perubahan_pesanan"].includes(x.source)) && (
              <p className="mb-1.5 text-fs-12 leading-snug text-kn-text">
                Nilai dokumen asal sengaja tidak diubah. Koreksinya berdiri sendiri sebagai nota di bawah ini.
              </p>
            )}
            {notes.some((x) => x.source === "od_item_cancel") && (
              <p className="mb-1.5 text-fs-12 leading-snug text-kn-text" data-testid="amd-trail-od-note-hint">
                Batal item Pesanan Khusus: barisnya keluar dari pesanan; nota kredit mencatat nilai yang dibatalkan dan
                menunggu tinjauan Finance.
              </p>
            )}
            {notes.map((n) => (
              <div key={n.id} data-testid={`amd-note-${n.id}`}
                className="flex items-start justify-between gap-2 rounded bg-white px-2 py-1 border border-kn-divider mb-1 last:mb-0">
                <div className="min-w-0 space-y-0.5">
                  <NoteNumber note={n} className="text-fs-12" />
                  <div className="flex flex-wrap items-center gap-1.5">
                    {n.source !== "od_item_cancel" && <NoteStatusPill note={n} />}
                    <span className="text-fs-12 text-kn-text-2">
                      {n.kind === "debit_note" ? "Nota Debit" : "Nota Kredit"} · {n.reason_label}
                    </span>
                  </div>
                  {n.source !== "od_item_cancel" && <NoteRecognitionHints note={n} />}
                  {n.source === "od_item_cancel" && (
                    <>
                      <OdCancelNoteInfo note={n} />
                      <OdCancelNoteActions note={n} currentUser={currentUser} onDone={handleDone} />
                    </>
                  )}
                </div>
                <span className={`text-fs-12 font-bold tabular-nums shrink-0 ${n.direction === "decrease" ? "text-kn-danger-text" : "text-kn-success-text"}`}>
                  {n.direction === "decrease" ? "−" : "+"} {formatCurrency(n.gross_amount)}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>

      {dibuka && (
        <DetailPopup open onClose={() => setDibuka("")} title="Rincian perubahan" testId="amd-trail-rincian">
          <AmendmentDetailPanel amdId={dibuka} currentUser={currentUser} onDecided={handleDone} />
        </DetailPopup>
      )}
    </div>
  );
}
