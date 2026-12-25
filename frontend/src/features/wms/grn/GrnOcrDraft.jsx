/** Draf roll hasil OCR — langsung terlihat setelah foto SJ dibaca (HP gudang & admin). Hitung buta tetap dihormati. */
import { AlertTriangle, FileText } from "lucide-react";

const RAGU = (r) => r.doc_status && r.doc_status !== "ok";

export default function GrnOcrDraft({ grn }) {
  if (!["review", "counting"].includes(grn.status)) return null;
  const lines = (grn.lines || []).filter((ln) => !ln.is_non_stock && (ln.expected_rolls || []).length);
  if (grn.blind) {
    if (grn.status !== "review") return null;
    return <p className="rounded-lg bg-kn-action-soft px-3 py-2 text-fs-12 text-kn-action" data-testid="grn-ocr-draft-blind">Surat jalan sudah dibaca otomatis dan menunggu dicek admin. Hitung buta aktif — ukur roll apa adanya saat tahap hitung dimulai.</p>;
  }
  if (!lines.length) return null;
  return (
    <div className="space-y-2 rounded-xl border border-kn-divider bg-kn-neutral-soft p-3" data-testid="grn-ocr-draft">
      <p className="flex items-center gap-1.5 text-fs-12 font-bold text-kn-action"><FileText size={12} /> Draf roll dari surat jalan{grn.status === "review" ? " · belum disimpan, menunggu dicek" : ""}</p>
      {lines.map((ln) => {
        const rolls = ln.expected_rolls;
        const unit = rolls[0]?.length_unit || ln.declared?.unit || "";
        const total = Math.round(rolls.reduce((a, r) => a + (Number(r.length) || 0), 0) * 100) / 100;
        const ragu = rolls.filter(RAGU).length;
        return (
          <div key={ln.line_no} data-testid={`grn-ocr-draft-line-${ln.line_no}`}>
            <p className="text-fs-12 font-bold">{ln.target?.product_name || ln.read?.description || `Baris ${ln.line_no}`}</p>
            <p className="text-fs-12 text-kn-text-2" data-testid={`grn-ocr-draft-total-${ln.line_no}`}>{rolls.length} roll · {total} {unit}{ragu ? ` · ${ragu} roll ragu` : ""}</p>
            <div className="mt-1 grid grid-cols-4 gap-1 sm:grid-cols-6">
              {rolls.map((r) => (
                <span key={r.seq} data-testid={`grn-ocr-draft-roll-${ln.line_no}-${r.seq}`}
                  className={`rounded-md px-1.5 py-1 text-center text-fs-12 tabular-nums ${RAGU(r) ? "bg-kn-warning-soft font-bold text-kn-warning-text" : r.status === "counted" ? "bg-kn-success-soft text-kn-success-text" : "bg-white text-kn-text"}`}>
                  #{r.seq} {r.length ?? "?"}{RAGU(r) && <AlertTriangle size={10} className="ml-0.5 inline" />}
                </span>
              ))}
            </div>
          </div>
        );
      })}
      {lines.some((ln) => ln.expected_rolls.some(RAGU)) && <p className="text-fs-12 text-kn-warning-text" data-testid="grn-ocr-draft-ragu-note">Angka bertanda kuning tidak terbaca jelas — wajib dicek/diukur ulang.</p>}
    </div>
  );
}
