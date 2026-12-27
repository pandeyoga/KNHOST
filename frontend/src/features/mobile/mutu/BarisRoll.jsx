/** BarisRoll — satu roll di dalam SPK: nomornya, ukurannya, dan hasilnya sejauh ini. `onBuka` = barisnya bisa ditekan. */
import { ChevronRight } from "lucide-react";
import StatusBadge from "../../../components/StatusBadge";
import { formatQty } from "../../../utils/formatters";
import { INS_COLOR_LABEL, INS_HANDFEEL_LABEL } from "../../inspections/inspectionsApi";
import { antreanRoll, perluUlang, sudahDiperiksa } from "./isiRoll";

/** Hasil roll dalam satu baris teks; "" bila belum ada. */
export const hasilRoll = (ln) => [ln.qc_at && [ln.grade_after && `grade ${ln.grade_after}`, ln.points_snapshot !== null && ln.points_snapshot !== undefined && `${formatQty(ln.points_snapshot)} poin`].filter(Boolean).join(", "),
  ln.color_result && `warna: ${INS_COLOR_LABEL[ln.color_result] || ln.color_result}`, ln.handfeel_result && `handfeel: ${INS_HANDFEEL_LABEL[ln.handfeel_result] || ln.handfeel_result}`].filter(Boolean).join(" · ");

function Tanda({ doc, line, bagian, antrean }) {
  const antre = antreanRoll(antrean, doc.id, line.id, bagian);
  if (antre) return antre.galat ? <StatusBadge tone="danger" icon="alert">{perluUlang(antre) ? "Perlu diperiksa ulang" : "Perlu diperbaiki"}</StatusBadge> : <StatusBadge tone="warning" icon="clock">Menunggu sinyal</StatusBadge>;
  if (line.md_quality_decision?.action === "reject") return <StatusBadge status="rejected">Ditolak</StatusBadge>;
  if (line.hold && line.random_check_result !== "lulus" && doc.kind !== "random_check") return <StatusBadge status="hold" tone="danger" icon="lock">Ditahan</StatusBadge>;
  if (line.decision === "tolak") return <StatusBadge status="failed" tone="danger">Tidak lolos</StatusBadge>;
  if (doc.kind === "sales_order" && sudahDiperiksa(line, bagian)) return <StatusBadge status="passed" tone="success">Lolos</StatusBadge>;   // GQ-1
  if (sudahDiperiksa(line, bagian)) return <StatusBadge status="done" tone="success">Sudah</StatusBadge>;
  return <StatusBadge tone="neutral">Belum</StatusBadge>;
}

export default function BarisRoll({ doc, line, bagian, antrean = [], onBuka }) {
  const isi = (
    <>
      <span className="min-w-0 flex-1"><span className="block kn-hp-info font-semibold">{line.roll_no || line.article || "Barang tanpa nomor roll"}</span>
        <span className="block kn-hp-support">{[`${formatQty(line.quantity)} ${line.unit || ""}`.trim(), line.roll_no && line.article].filter(Boolean).join(" · ")}</span>
        {doc.kind === "sales_order" && line.decision === "tolak" && (line.qc_remark || line.remark) && <span className="block kn-hp-support">{line.qc_remark || line.remark}</span>}
        {hasilRoll(line) && <span className="block kn-hp-support" data-testid={`hp-roll-hasil-${line.roll_no || "barang"}`}>{hasilRoll(line)}</span>}</span>
      <Tanda doc={doc} line={line} bagian={bagian} antrean={antrean} />
      {onBuka && <ChevronRight size={18} className="shrink-0 text-kn-text-2" aria-hidden="true" />}
    </>
  );
  const testId = `hp-roll-${line.roll_no || "barang"}`;
  return onBuka ? <button type="button" className="m-list-row m-press min-h-touch w-full text-left" onClick={onBuka} data-testid={testId}>{isi}</button>
    : <div className="m-list-row min-h-touch" data-testid={testId}>{isi}</div>;
}
