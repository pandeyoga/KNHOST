import { Layers, X, AlertTriangle } from "lucide-react";
import { formatQty } from "../utils/formatters";

/**
 * Dialog konfirmasi pemenuhan lintas-lot (Mixed-Lot Confirmation).
 * Muncul saat allocation policy = prefer_single tapi qty harus diambil dari >1 lot.
 * Backend juga menggerbang via 409 MIXED_LOT_CONFIRMATION_REQUIRED (defense-in-depth).
 */
export function MixedLotConfirmModal({ open, lines = [], policy = {}, onCancel, onConfirm }) {
  if (!open) return null;
  return (
    <div
      data-testid="mixed-lot-modal"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
      onClick={onCancel}
    >
      <div className="w-full max-w-md rounded-lg bg-white shadow-xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between border-b border-kn-divider px-4 py-3">
          <div className="flex items-center gap-2">
            <Layers size={16} className="text-kn-special-text" />
            <h3 className="text-fs-13 font-bold text-kn-text">Konfirmasi Pemenuhan Lintas-Lot</h3>
          </div>
          <button className="icon-button" onClick={onCancel} aria-label="Tutup"><X size={14} /></button>
        </div>
        <div className="max-h-[60vh] space-y-2.5 overflow-y-auto px-4 py-3">
          <div className="flex items-start gap-2 rounded-md border border-kn-warning-text bg-kn-warning-soft p-2.5">
            <AlertTriangle size={14} className="mt-0.5 shrink-0 text-kn-warning-text" />
            <p className="text-fs-12 text-kn-warning-text">
              Sebagian item tidak dapat dipenuhi dari satu lot tunggal. Sistem akan menggabungkan beberapa lot (mixed lot) — warna/dye-lot bisa berbeda. Lanjutkan?
            </p>
          </div>
          {lines.map((l) => (
            <div key={l.product_id} data-testid={`mixed-lot-line-${l.product_id}`} className="rounded-md border border-kn-divider bg-kn-neutral-soft p-2.5">
              <p className="text-fs-12 font-semibold text-kn-text">{l.product_name}</p>
              <p className="mt-0.5 text-fs-12 text-kn-text-2">
                Lot: <span className="font-semibold text-kn-special-text">{(l.lots_used || []).join(" + ") || "—"}</span>
                {" · "}Terpenuhi {formatQty(l.reserved_qty)}
                {Number(l.backorder_qty) > 0 ? ` · Pending ${formatQty(l.backorder_qty)}` : ""}
              </p>
              {l.explanation && <p className="mt-0.5 text-fs-12 italic text-kn-text-2">{l.explanation}</p>}
            </div>
          ))}
          {policy?.lot_selection && (
            <p className="text-fs-12 text-kn-text-2">Kebijakan: {String(policy.lot_selection).toUpperCase()} · {policy.lot_mode}</p>
          )}
        </div>
        <div className="flex justify-end gap-2 border-t border-kn-divider px-4 py-3">
          <button data-testid="mixed-lot-cancel" className="secondary-button" onClick={onCancel}>Batal</button>
          <button data-testid="mixed-lot-confirm" className="primary-button" onClick={onConfirm}>
            <Layers size={13} /> Konfirmasi & Buat Pesanan
          </button>
        </div>
      </div>
    </div>
  );
}
