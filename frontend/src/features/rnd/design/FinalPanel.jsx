/** FinalPanel — berkas sesudah desain disetujui: mockup, file desain asli, dan PNG cetak; masing-masing wajib satu. */
import { CheckCircle2, Circle } from "lucide-react";
import FilesPanel from "./FilesPanel";

const Syarat = ({ ok, text, testId }) => (
  <li className="flex items-center gap-2" data-testid={testId}>
    {ok ? <CheckCircle2 size={16} className="shrink-0 text-kn-success-text" aria-label="Sudah" /> : <Circle size={16} className="shrink-0 text-kn-text-2" aria-label="Belum" />}
    <span className={ok ? "" : "text-kn-text-2"}>{text}</span>
  </li>
);

export default function FinalPanel({ design, canEdit, onDone, onError }) {
  const fin = design.final || {};
  const locked = !["approved", "final_submitted", "active"].includes(design.status);
  const editable = canEdit && !locked && design.status !== "active";
  return (
    <div className="grid gap-5" data-testid="design-final-panel">
      {locked && <p className="notice-bar info" data-testid="design-final-locked"><span>Berkas final baru bisa diunggah sesudah desain disetujui.</span></p>}
      {design.print_png_missing && <p className="notice-bar warning" data-testid="design-final-png-missing"><span>PNG cetak belum ada. Proofing desain ini belum bisa dikirim ke pemasok.</span></p>}
      <ul className="flex flex-wrap gap-x-6 gap-y-1 text-fs-14">
        <Syarat ok={(fin.mockup_files ?? 0) >= 1} testId="design-final-check-mockup" text={(fin.mockup_files ?? 0) >= 1 ? "Mockup ada" : "Mockup belum ada"} />
        <Syarat ok={(fin.source_files ?? 0) >= 1} testId="design-final-check-source" text={(fin.source_files ?? 0) >= 1 ? "File desain asli ada" : "File desain asli belum ada"} />
        <Syarat ok={(fin.print_png_files ?? 0) >= 1} testId="design-final-check-print-png" text={(fin.print_png_files ?? 0) >= 1 ? "PNG cetak ada" : "PNG cetak belum ada"} />
      </ul>
      <FilesPanel design={design} kind="mockup" canEdit={editable} onDone={onDone} onError={onError} />
      <FilesPanel design={design} kind="source" canEdit={editable} onDone={onDone} onError={onError} />
      <FilesPanel design={design} kind="print_png" canEdit={canEdit && !locked} onDone={onDone} onError={onError} />
    </div>
  );
}
