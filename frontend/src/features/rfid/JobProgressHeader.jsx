/**
 * Paket A (20 Des 2026) — kepala PANEL PROGRES job cetak: asal dokumen, bilah progres (tercetak x/N · gagal · perlu
 * tindak lanjut), label yang sedang dicetak, posisi antrean, kesiapan printer + peringatan (tidak ada printer /
 * connector mati / printer jeda-kertas habis), roll yang dilewati, dan langkah C5 sesudah selesai.
 * Data dari `GET /rfid/print-jobs/{id}` (server menambah `printer`, `printer_warning`, `ahead_*`, `now_printing`,
 * `verify_open`). Dipakai rincian job di Antrean Printer, Cetak & Verifikasi, dan dialog cetak dari dokumen.
 */
import { AlertTriangle, CheckCircle2 } from "lucide-react";
import { Pill } from "./rfidShared";
import { KIND_LABEL, PRINTER_READINESS, c5StepText, progressOf, queueText } from "./printerLabels";

export default function JobProgressHeader({ job, testId = "job-progress" }) {
  if (!job) return null;
  const p = progressOf(job);
  const [pc, pl] = PRINTER_READINESS[job.printer?.state] || ["gray", "Printer belum diketahui"];
  const open = ["queued", "printing"].includes(job.status);
  const skipped = job.skipped || [];
  return (
    <div data-testid={testId} className="mb-2 space-y-1.5 rounded-lg border border-[#DCE6F5] bg-[#F7FAFF] p-2.5 text-[12px]">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-bold">{job.job_number}</span>
        <span className="text-[#6B6B73]">· {KIND_LABEL[job.kind] || job.kind} · {job.item_count} label</span>
        {job.source_label && <span data-testid={`${testId}-source`}
          className="rounded bg-white px-1.5 py-0.5 text-[11px] font-semibold text-[#0058CC]">{job.source_label}</span>}
        {open && <span className="ml-auto"><Pill color={pc} testId={`${testId}-printer`}>{pl}</Pill></span>}
      </div>
      <div className="h-2 w-full overflow-hidden rounded bg-[#E5E5EA]" role="progressbar" aria-label="Progres cetak"
        aria-valuenow={p.pct} aria-valuemin={0} aria-valuemax={100} data-testid={`${testId}-bar`}>
        <div className="h-full bg-[#1B7F4B]" style={{ width: `${p.pct}%` }} />
      </div>
      <div className="font-semibold" data-testid={`${testId}-counts`}>{p.text}</div>
      {job.now_printing && (
        <div data-testid={`${testId}-now`}>Sedang dicetak: #{job.now_printing.seq || "?"} {job.now_printing.roll_no}</div>)}
      {job.status === "queued" && queueText(job) && <div data-testid={`${testId}-queue`}>Antrean: {queueText(job)}</div>}
      {open && job.printer_warning && (
        <div data-testid={`${testId}-warning`} className="flex items-start gap-1 font-semibold text-[#8C4A00]">
          <AlertTriangle size={13} className="mt-0.5 shrink-0" /> {job.printer_warning}</div>)}
      {skipped.length > 0 && (
        <details data-testid={`${testId}-skipped`} className="text-[11px] text-[#6B6B73]">
          <summary className="cursor-pointer">{skipped.length} roll dilewati (tidak dicetak)</summary>
          <ul className="mt-1 list-disc pl-4">{skipped.slice(0, 50).map((s) => <li key={s.roll_id}>{s.roll_no}: {s.reason}</li>)}</ul>
        </details>)}
      {!open && job.kind === "rfid_tag" && p.done > 0 && (
        <div data-testid={`${testId}-c5`} className="flex items-start gap-1 text-[#1B7E3B]">
          <CheckCircle2 size={13} className="mt-0.5 shrink-0" /> {p.done} tercetak. {c5StepText(job)}</div>)}
      {p.follow > 0 && (
        <div className="text-[11px] text-[#C0341D]" data-testid={`${testId}-follow`}>
          {p.follow} label tidak pasti/gagal — putuskan lewat Tinjau (izin persetujuan); tidak ada cetak ulang otomatis.</div>)}
    </div>
  );
}
