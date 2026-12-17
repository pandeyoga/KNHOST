import { X } from "lucide-react";
import { PhotoPicker } from "../../ReturnRollClaims";
import { formatQty } from "../../../../utils/formatters";
import { estBatasText } from "./qc2Text";

const Sakelar = ({ label, on, onChange, testId, disabled }) => (
  <label className="flex items-center justify-between gap-2 py-1 text-[12.5px]">
    <span>{label}</span>
    <input type="checkbox" className="h-5 w-5" checked={on} disabled={disabled} onChange={(e) => onChange(e.target.checked)} data-testid={testId} />
  </label>
);

/** Kartu satu roll pemeriksaan awal: hangtag, label, dipotong pelanggan + perkiraan, foto (disimpan lokal sampai retur dibuat). */
export default function PrecheckRollCard({ roll, onChange, onRemove, locked }) {
  const id = roll.roll_id;
  const batas = estBatasText(roll);
  return (
    <div className="m-card space-y-1 p-3" data-testid={`m-rqc-roll-${id}`}>
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <p className="text-[14px] font-bold">Roll {roll.roll_no}</p>
          <p className="text-[11.5px] m-muted">{roll.product_name} · {formatQty(roll.shipped_qty)} {roll.unit} di Surat Jalan · {roll.order_number}</p>
        </div>
        {!locked && <button type="button" aria-label="Buang roll" className="m-press p-1 text-[#A8221A]" onClick={onRemove} data-testid={`m-rqc-remove-${id}`}><X size={16} /></button>}
      </div>
      <Sakelar label="Hangtag masih ada" on={roll.hangtag_ok} disabled={locked} onChange={(v) => onChange({ hangtag_ok: v })} testId={`m-rqc-hangtag-${id}`} />
      <Sakelar label="Label roll masih baik" on={roll.label_ok} disabled={locked} onChange={(v) => onChange({ label_ok: v })} testId={`m-rqc-label-${id}`} />
      <Sakelar label="Dipotong pelanggan" on={roll.cut} disabled={locked} onChange={(v) => onChange({ cut: v, est: v ? roll.est : "" })} testId={`m-rqc-cut-${id}`} />
      {roll.cut && (
        <div>
          <label className="text-[11px] font-semibold m-muted">Perkiraan panjang sisa ({roll.unit})
            <input type="number" inputMode="decimal" min="0" step="0.01" className="form-input mt-1 w-full text-right tabular-nums" value={roll.est} disabled={locked}
              onChange={(e) => onChange({ est: e.target.value })} data-testid={`m-rqc-est-${id}`} />
          </label>
          {batas && <p className="mt-1 text-[11.5px] text-[#A8221A]" data-testid={`m-rqc-est-error-${id}`}>{batas}</p>}
        </div>
      )}
      <div className="pt-1">
        <p className="mb-1 text-[11px] font-semibold m-muted">Foto roll ({(roll.photos || []).length})</p>
        <PhotoPicker files={roll.photos} onChange={(photos) => !locked && onChange({ photos })} testId={`m-rqc-photo-${id}`} compact />
      </div>
    </div>
  );
}
