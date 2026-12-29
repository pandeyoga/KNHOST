import { useState } from "react";
import { CheckCircle2, Pencil, Trash2 } from "lucide-react";
import { KNSelect } from "../../../components/KNSelect";
import { LineDoubtBody, writtenQty } from "./GrnOcrBits";
import { AlasanCek, LineEditForm, MappingCaption, PoValue, ROLE_OPTIONS, lineState, tgtBody, tgtKey } from "./GrnLineRow";
import { grnApi } from "./grnApi";
import { targetLabel } from "./grnTargets";
import StatusBadge from "../../../components/StatusBadge";

/** Baris SJ versi HP: satu kartu per baris — angka besar, tombol besar, edit di tempat. */
export default function GrnLineCard({ grn, ln, targets, gradeOptions, run }) {
  const [edit, setEdit] = useState(false);
  const d = ln.declared || {};
  const [status, tone] = lineState(ln);
  const n = ln.line_no;
  const ocr = ln.read?.source === "ocr";
  const patch = (body) => run(() => grnApi.patch(grn.id, `lines/${n}`, { expected_version: grn.version, ...body }));
  return (
    <div data-testid={`grn-line-card-${n}`} className={`space-y-2 rounded-xl border p-3 ${ocr && !ln.verified ? "border-kn-divider bg-kn-warning-soft" : "border-kn-divider bg-white"}`}>
      <div className="flex items-start gap-2">
        <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-kn-neutral-soft text-fs-12 font-bold">{n}</span>
        <div className="min-w-0 flex-1">
          <p className="text-fs-13 font-semibold leading-snug">{ln.read?.description || ln.read?.item_code || "Tanpa deskripsi"}</p>
          {(ln.read?.po_ref || ln.ocr_po_ref !== undefined) && <p className="text-fs-12 text-kn-text-2">PO <PoValue ln={ln} /></p>}
        </div>
        <StatusBadge testId={`grn-line-card-status-${n}`} tone={tone} label={status} />
      </div>
      {edit ? (
        <LineEditForm ln={ln} gradeOptions={gradeOptions} onCancel={() => setEdit(false)} onSave={async (b) => { if (await patch(b)) setEdit(false); }} />
      ) : (<>
        <div className="grid grid-cols-3 gap-2 rounded-lg bg-kn-neutral-soft p-2 text-center">
          <div><p className="text-fs-12 font-bold text-kn-text-2">Qty</p><p data-testid={`grn-line-card-qty-${n}`} className="font-mono text-fs-16 font-bold tabular-nums">{d.qty ?? "-"} <span className="text-fs-12 font-semibold">{d.unit}</span></p></div>
          <div><p className="text-fs-12 font-bold text-kn-text-2">Roll</p><p className="font-mono text-fs-16 font-bold tabular-nums">{d.rolls ?? "-"}</p></div>
          <div><p className="text-fs-12 font-bold text-kn-text-2">Kg</p><p className="font-mono text-fs-16 font-bold tabular-nums">{d.weight_kg ?? "-"}</p></div>
        </div>
        {ocr && <p className="text-fs-12 text-kn-text-2">Tertulis di SJ: <span className="font-mono">{writtenQty(ln) || "-"}</span>{d.lot ? ` · lot ${d.lot}` : ""}{d.grade ? ` · grade ${d.grade}` : ""}</p>}
        <LineDoubtBody ln={ln} onPick={(declared) => patch({ declared })} />
        <KNSelect data-testid={`grn-line-card-target-${n}`} value={tgtKey(ln.target)} onValueChange={(v) => patch({ target: tgtBody(v) })}
          options={targets.map((t) => ({ value: tgtKey(t), label: targetLabel(t) }))} placeholder="Pilih target PO…" />
        {ln.target?.type === "mko_step" && !ln.is_non_stock && (
          <KNSelect data-testid={`grn-line-card-role-${n}`} value={ln.role || ""} onValueChange={(v) => patch({ role: v })} options={ROLE_OPTIONS} placeholder="Output atau barang sisa?" searchable={false} />
        )}
        {ocr && ln.target && <MappingCaption ln={ln} />}
        <AlasanCek ln={ln} />
        {ln.corrected && <p className="text-fs-12 font-semibold text-kn-action">Dikoreksi: {(ln.corrected_fields || []).join(", ")}</p>}
        {ln.checks?.uom_message && <p className="text-fs-12 text-kn-danger-text">{ln.checks.uom_message}</p>}
        <div className="flex flex-wrap items-center gap-2 pt-1">
          {ocr && !ln.verified && ln.decision !== "reject_line" && (
            <button data-testid={`grn-line-card-verify-${n}`} className="primary-button flex-1 justify-center !py-2" onClick={() => patch({ verified: true })}><CheckCircle2 size={14} /> Sesuai foto</button>
          )}
          <button data-testid={`grn-line-card-edit-${n}`} className="secondary-button flex-1 justify-center !py-2" onClick={() => setEdit(true)}><Pencil size={13} /> Ubah</button>
          <button data-testid={`grn-line-card-toggle-${n}`} className="ghost-button btn-sm" onClick={() => patch({ decision: ln.decision === "reject_line" ? "accept" : "reject_line" })}>{ln.decision === "reject_line" ? "Terima" : "Tolak"}</button>
          <button data-testid={`grn-line-card-delete-${n}`} aria-label="Hapus baris" className="p-2" onClick={() => run(() => grnApi.del(grn.id, `lines/${n}`, { expected_version: grn.version }))}><Trash2 size={14} className="text-kn-danger-text" /></button>
        </div>
      </>)}
    </div>
  );
}
