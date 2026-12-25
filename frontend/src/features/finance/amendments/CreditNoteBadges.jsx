/**
 * PK-32 — satu kosakata status nota kredit / nota debit untuk semua layar (Koreksi & Amandemen, jejak koreksi di
 * rincian pesanan, nota batal item, rincian retur):
 *   pending_finance → Menunggu Finance · issued → Terbit (efek belum tuntas) · posted → Selesai · void → Batal.
 * Nilai lama `offset` dibaca Selesai. Status selalu ikon + teks + warna (`StatusBadge`). Lencana jurnal = PK-18
 * `JournalStatusBadge` di samping nomor nota.
 */
import JournalStatusBadge from "../../../components/JournalStatusBadge";
import { docStatusLabel } from "../../../utils/docStatus";
import { formatCurrency } from "../../../utils/formatters";
import StatusBadge from "../../../components/StatusBadge";

export const NOTE_STATUS = {
  pending_finance: { label: "Menunggu Finance", tone: "warning", icon: "clock" },
  issued: { label: "Terbit", tone: "info", icon: "dot" },
  posted: { label: "Selesai", tone: "success", icon: "check" },
  void: { label: "Batal", tone: "neutral", icon: "x" },
};

export const noteStatusOf = (status) => (status === "offset" ? "posted" : status || "");
export const noteStatusLabel = (status) => NOTE_STATUS[noteStatusOf(status)]?.label || docStatusLabel(status);

/** Pil status nota (ikon + teks + warna). */
export function NoteStatusPill({ note, testId }) {
  const key = noteStatusOf(note?.status);
  const meta = NOTE_STATUS[key];
  return <StatusBadge testId={testId || `note-status-${note?.id}`} status={key} tone={meta?.tone || "neutral"} icon={meta?.icon || "circle"}
    label={noteStatusLabel(note?.status)} />;
}

/** Nomor nota + lencana jurnal (PK-18) — lencana tidak tampil untuk nota lama tanpa penanda / tanpa jurnal. */
export function NoteNumber({ note, className = "" }) {
  return (
    <span className={`inline-flex flex-wrap items-center gap-1.5 ${className}`}>
      <span className="font-semibold text-kn-action" data-testid={`note-number-${note?.id}`}>{note?.number}</span>
      <JournalStatusBadge status={note?.gl_status} error={note?.gl_error} journalEntryId={note?.journal_entry_id}
        testId={`note-journal-${note?.id}`} />
    </span>
  );
}

/** Kalimat bagian tertangguh & kelebihan bayar (spesifikasi PK-32 §Layar). */
export function NoteRecognitionHints({ note }) {
  const deferred = Number(note?.deferred_net || 0);
  const excess = Number(note?.excess_payment || 0);
  const debit = note?.kind === "debit_note";
  if (deferred <= 0 && excess <= 0) return null;
  return (
    <div className="space-y-0.5 text-fs-12 text-kn-text-2" data-testid={`note-hints-${note?.id}`}>
      {deferred > 0 && (
        <p data-testid={`note-deferred-${note?.id}`}>
          {formatCurrency(deferred)} belum {debit ? "menambah" : "mengurangi"} pendapatan karena barangnya belum dikirim.
        </p>
      )}
      {excess > 0 && (
        <p data-testid={`note-excess-${note?.id}`}>
          Kelebihan bayar {formatCurrency(excess)} tetap sebagai uang muka pelanggan.
        </p>
      )}
    </div>
  );
}
