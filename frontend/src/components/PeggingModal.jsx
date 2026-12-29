import { useEffect, useState } from "react";
import { Anchor } from "lucide-react";
import PelangganSelect from "../features/crm/picker/PelangganSelect";
import { apiErrorText } from "../utils/apiError";
import FormModal from "./FormModal";
import QtyDual from "./QtyDual";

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
    if (!customerId) { setErr("Pilih pelanggannya dulu."); return; }
    setBusy(true); setErr("");
    try {
      await onConfirm(customerId, note);
    } catch (e) {
      setErr(apiErrorText(e, "Roll gagal dipatok."));
      setBusy(false);
    }
  };

  return (
    <FormModal open onClose={onCancel} testId="pegging-modal" size="sm" icon={Anchor} title={`Patok roll ${roll.roll_no} untuk pelanggan`} busy={busy} error={err}
      onSubmit={submit} submitLabel="Patok untuk pelanggan" submitDisabled={!customerId} submitTestId="pegging-confirm" cancelTestId="pegging-cancel">
      <div className="space-y-3">
        <div className="text-fs-13">
          <p className="font-semibold">{roll.product_name} <span className="font-normal text-kn-text-2">{roll.sku}</span></p>
          <p className="text-kn-text-2">Lot {roll.lot || "belum ada"}, {roll.warehouse_name}, milik {roll.owner_entity_name}</p>
          <p>Sisa <QtyDual measure={roll.length_remaining} unit={roll.unit} /></p>
        </div>
        <div><span className="field-label">Pelanggan {roll.owner_entity_name} *</span>
          <PelangganSelect testId="pegging-customer-select" value={customerId} label="Pilih pelanggan"
            daftar={{ for_order: true, ...(roll.owner_entity_id ? { entity_id: roll.owner_entity_id } : {}) }} onSelect={(c) => setCustomerId(c?.id || "")} /></div>
        <label className="block"><span className="field-label">Catatan (opsional)</span>
          <input data-testid="pegging-note-input" className="field w-full" placeholder="Contoh: untuk pesanan besar" value={note} onChange={(e) => setNote(e.target.value)} /></label>
      </div>
    </FormModal>
  );
}
