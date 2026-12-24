/** FinalPanel — tahap sesudah ACC: mockup (WAJIB ≥1) + file desain asli (WAJIB ≥1, bisa diunduh kembali). Tidak ada varian warna. */
import { CheckCircle2, Circle } from "lucide-react";
import FilesPanel from "./FilesPanel";

function Row({ ok, text, testId }) {
  return (
    <li className={`flex items-center gap-1.5 text-fs-12 ${ok ? "text-kn-success-text" : "text-kn-text-2"}`} data-testid={testId}>
      {ok ? <CheckCircle2 size={13} /> : <Circle size={13} />} {text}
    </li>
  );
}

export default function FinalPanel({ design, canEdit, onDone, onError }) {
  const fin = design.final || {};
  const locked = !["approved", "final_submitted", "active"].includes(design.status);
  const editable = canEdit && !locked && design.status !== "active";
  return (
    <div className="space-y-4" data-testid="design-final-panel">
      <div className="rounded-lg border border-kn-divider bg-kn-neutral-soft p-3">
        <p className="text-fs-12 font-bold text-kn-text-2">Syarat berkas final (sesudah ACC)</p>
        <ul className="mt-1.5 space-y-1">
          <Row ok={(fin.mockup_files ?? 0) >= 1} testId="design-final-check-mockup"
            text={`Mockup hasil desain yang di-ACC: ${fin.mockup_files ?? 0} / 1 file (wajib)`} />
          <Row ok={(fin.source_files ?? 0) >= 1} testId="design-final-check-source"
            text={`File desain asli (AI / PSD / EPS / PDF / ZIP): ${fin.source_files ?? 0} / 1 file (wajib, bisa diunduh kembali)`} />
          <Row ok={(fin.print_png_files ?? 0) >= 1} testId="design-final-check-print-png"
            text={`PNG cetak (gambar pattern untuk surat perintah proofing): ${fin.print_png_files ?? 0} / 1 file (wajib)`} />
        </ul>
        {design.print_png_missing && (
          <p className="mt-2 text-fs-12 font-semibold text-kn-warning-text" data-testid="design-final-png-missing">PNG cetak belum ada — proofing desain ini belum bisa dikirim ke supplier sampai PNG cetak diunggah.</p>
        )}
        {locked && <p className="mt-2 text-fs-12 text-kn-warning-text" data-testid="design-final-locked">Tahap ini terbuka setelah desain di-ACC penilai.</p>}
      </div>
      <FilesPanel design={design} kind="mockup" canEdit={editable} onDone={onDone} onError={onError} />
      <FilesPanel design={design} kind="source" canEdit={editable} onDone={onDone} onError={onError} />
      <FilesPanel design={design} kind="print_png" canEdit={canEdit && !locked} onDone={onDone} onError={onError} />
    </div>
  );
}
