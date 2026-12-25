import { formatQty } from "../utils/formatters";
import Button from "./Button";
import FormModal from "./FormModal";

/**
 * Dialog konfirmasi pemenuhan lintas-lot (Mixed-Lot Confirmation).
 * Muncul saat allocation policy = prefer_single tapi qty harus diambil dari >1 lot.
 * Backend juga menggerbang via 409 MIXED_LOT_CONFIRMATION_REQUIRED (defense-in-depth).
 */
export function MixedLotConfirmModal({ open, lines = [], onCancel, onConfirm }) {
  if (!open) return null;
  return (
    <FormModal open onClose={onCancel} testId="mixed-lot-modal" size="sm" dirty={false} title="Ambil dari beberapa lot?"
      footer={(
        <div className="kn-modal-actions">
          <Button testId="mixed-lot-cancel" onClick={onCancel}>Batal</Button>
          <Button jenis="utama" testId="mixed-lot-confirm" onClick={onConfirm}>Campur lot dan buat pesanan</Button>
        </div>
      )}>
      <div className="space-y-3 text-fs-13">
        <p>Satu lot tidak cukup untuk barang di bawah ini, jadi diambil dari beberapa lot. Warnanya bisa sedikit berbeda antar-lot.</p>
        <ul className="divide-y divide-kn-divider">
          {lines.map((l) => (
            <li key={l.product_id} data-testid={`mixed-lot-line-${l.product_id}`} className="py-2">
              <p className="font-semibold">{l.product_name}</p>
              <p className="text-kn-text-2">
                Lot {(l.lots_used || []).join(", ") || "belum ada"}. Terpenuhi {formatQty(l.reserved_qty)}
                {Number(l.backorder_qty) > 0 ? `, Pending ${formatQty(l.backorder_qty)}` : ""}
              </p>
              {l.explanation && <p className="text-fs-12 text-kn-text-2">{l.explanation}</p>}
            </li>
          ))}
        </ul>
      </div>
    </FormModal>
  );
}
