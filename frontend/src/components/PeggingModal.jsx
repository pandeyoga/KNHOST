import { useEffect, useState } from "react";
import { Anchor, X } from "lucide-react";
import PelangganSelect from "../features/crm/picker/PelangganSelect";
import { overlayDismiss } from "@/utils/overlayDismiss";

/**
 * Dialog Pegging/Earmark satu roll ke customer (KN_15 — soft hold).
 * Customer dibatasi ke entitas pemilik roll (owner-scoped D3).
 */
export function PeggingModal({ roll, onCancel, onConfirm }) {
  const [customerId, setCustomerId] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  useEffect(() => { setCustomerId(""); setNote(""); setErr(""); setBusy(false); }, [roll?.id]);
  if (!roll) return null;

  const submit = async () => {
    if (!customerId) { setErr("Pilih customer untuk pegging."); return; }
    setBusy(true); setErr("");
    try {
      await onConfirm(customerId, note);
    } catch (e) {
      setErr(e?.response?.data?.detail || "Gagal pegging roll.");
      setBusy(false);
    }
  };

  return (
    <div data-testid="pegging-modal" className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" {...overlayDismiss(onCancel)}>
      <div className="w-full max-w-md rounded-lg bg-white shadow-xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between border-b border-kn-divider px-4 py-3">
          <div className="flex items-center gap-2">
            <Anchor size={16} className="text-kn-special-text" />
            <h3 className="text-fs-13 font-bold text-kn-text">Pegging Roll {roll.roll_no}</h3>
          </div>
          <button className="icon-button" onClick={onCancel} aria-label="Tutup"><X size={14} /></button>
        </div>
        <div className="space-y-3 px-4 py-3">
          <div className="rounded-md border border-kn-divider bg-kn-neutral-soft p-2.5 text-fs-12 text-kn-neutral">
            <p><span className="text-kn-text-2">Produk:</span> <span className="font-semibold">{roll.product_name}</span> ({roll.sku})</p>
            <p><span className="text-kn-text-2">Lot:</span> <span className="font-mono">{roll.lot}</span> · <span className="text-kn-text-2">Gudang:</span> {roll.warehouse_name} · <span className="text-kn-text-2">Pemilik:</span> {roll.owner_entity_name}</p>
            <p><span className="text-kn-text-2">Sisa:</span> <span className="font-bold tabular-nums">{roll.length_remaining} {roll.unit}</span></p>
          </div>
          <div className="grid gap-1 text-fs-12 font-semibold text-kn-text-2">
            Pelanggan (entitas {roll.owner_entity_name})
            <PelangganSelect testId="pegging-customer-select" value={customerId} label="— Pilih Pelanggan —"
              daftar={{ for_order: true, ...(roll.owner_entity_id ? { entity_id: roll.owner_entity_id } : {}) }} onSelect={(c) => setCustomerId(c?.id || "")} />
          </div>
          <label className="grid gap-1 text-fs-12 font-semibold text-kn-text-2">
            Catatan (opsional)
            <input data-testid="pegging-note-input" className="field" placeholder="cth: tahan untuk PO besar" value={note} onChange={(e) => setNote(e.target.value)} />
          </label>
          {err && <p data-testid="pegging-error" className="text-fs-12 font-semibold text-kn-danger-text">{err}</p>}
        </div>
        <div className="flex justify-end gap-2 border-t border-kn-divider px-4 py-3">
          <button data-testid="pegging-cancel" className="secondary-button" onClick={onCancel}>Batal</button>
          <button data-testid="pegging-confirm" className="primary-button" disabled={busy || !customerId} onClick={submit}>
            <Anchor size={13} /> {busy ? "Memproses…" : "Peg ke Customer"}
          </button>
        </div>
      </div>
    </div>
  );
}
