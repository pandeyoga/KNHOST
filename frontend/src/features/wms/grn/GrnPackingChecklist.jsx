import { CheckCircle2, Circle } from "lucide-react";

/** Fase 6 — packing list = daftar centang roll yang diharapkan. Hitung buta: panjang tampil setelah roll diukur. */
export default function PackingChecklist({ ln, unit, picked, editable, onPick }) {
  const rows = ln.expected_rolls || [];
  const done = rows.filter((r) => r.status === "counted").length;
  const n = ln.line_no;
  const pc = ln.pl_check || {};
  return (
    <div data-testid={`grn-pl-list-${n}`} className="rounded-lg border border-kn-divider bg-kn-neutral-soft p-2">
      <div className="mb-1.5 flex items-center justify-between text-fs-12">
        <span className="font-bold text-kn-neutral">Packing list · roll diharapkan</span>
        <span data-testid={`grn-pl-progress-${n}`} className="font-semibold text-kn-action">{done}/{rows.length} diukur</span>
      </div>
      {pc.basis === "document" && (
        <p data-testid={`grn-pl-check-${n}`} className={`mb-1.5 text-fs-12 ${pc.rolls_match === false || pc.subtotal_match === false || pc.uncertain ? "text-kn-danger-text" : "text-kn-success-text"}`}>
          Dokumen: {pc.doc_rolls} roll · subtotal {pc.subtotal} {pc.subtotal_unit}
          {pc.declared_rolls != null ? ` · SJ ${pc.declared_rolls} roll` : ""}{pc.declared_qty != null ? ` / ${pc.declared_qty}` : ""}
          {pc.rolls_match === false ? " · jumlah roll beda" : ""}{pc.subtotal_match === false ? " · subtotal beda" : ""}
          {pc.uncertain ? ` · ${pc.uncertain} roll ragu` : ""}{pc.corrected ? ` · ${pc.corrected} dikoreksi (nilai dokumen tetap tersimpan)` : ""}
        </p>
      )}
      <div className="flex flex-wrap gap-1.5">
        {rows.map((r) => {
          const counted = r.status === "counted";
          const on = picked === r.seq;
          const bad = counted && r.diff != null && Math.abs(r.diff) > Math.max(0.5, (r.length || 0) * 0.01);
          return (
            <button key={r.seq} type="button" data-testid={`grn-pl-roll-${n}-${r.seq}`} disabled={counted || !editable}
              onClick={() => onPick(on ? null : r)}
              className={`flex min-w-[88px] flex-col items-start rounded-md border px-2 py-1 text-left text-fs-12 transition-colors ${
                counted ? (bad ? "border-kn-divider bg-kn-danger-soft" : "border-kn-divider bg-kn-success-soft") : on ? "border-kn-action bg-white ring-2 ring-kn-action" : "border-kn-divider bg-white hover:border-kn-action"}`}>
              <span className="flex items-center gap-1 font-semibold">
                {counted ? <CheckCircle2 size={11} className={bad ? "text-kn-danger-text" : "text-kn-success-text"} /> : <Circle size={11} className="text-kn-text-2" />}
                Roll #{r.seq}{r.lot ? ` · ${r.lot}` : ""}
                {["unclear", "missing"].includes(r.doc_status) && <span data-testid={`grn-pl-doubt-${n}-${r.seq}`} className="rounded bg-kn-danger-soft px-1 text-fs-12 text-kn-danger-text">ragu</span>}
                {r.corrected && <span data-testid={`grn-pl-corrected-${n}-${r.seq}`} className="rounded bg-kn-action-soft px-1 text-fs-12 text-kn-action" title={`Dokumen: ${r.doc_length ?? r.doc_length_text ?? "-"}`}>dok {r.doc_length ?? "?"}</span>}
              </span>
              {counted ? (
                <span data-testid={`grn-pl-result-${n}-${r.seq}`} className="font-mono tabular-nums">
                  {r.measured} {unit}{r.length != null ? ` / PL ${r.length}${r.length_unit ? ` ${r.length_unit}` : ""}` : ""}{r.diff ? ` (${r.diff > 0 ? "+" : ""}${r.diff})` : ""}
                </span>
              ) : <span className="text-kn-text-2">{on ? "ukur di bawah" : "belum diukur"}</span>}
            </button>
          );
        })}
      </div>
    </div>
  );
}
