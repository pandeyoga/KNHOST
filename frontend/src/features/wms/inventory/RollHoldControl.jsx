/** RollHoldControl — QC-06: tombol Tahan / Lepas Tahan satu roll + dialog alasan.
 *  Fase 4 · R3 (L-03) — dialog `fixed inset-0` buatan sendiri → FormModal (layar penuh di HP, Esc berlapis, galat di
 *  pop-up). Testid `roll-hold-dialog`, `roll-hold-dialog-close`, `roll-hold-reason-input`, `roll-{mode}-submit` tetap. */
import { useState } from "react";
import { PauseCircle, PlayCircle } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import FormModal from "../../../components/FormModal";
import JanjiTerdampak from "../../../components/JanjiTerdampak";

const HOLDABLE = ["available", "quarantine"];

export function RollHoldControl({ roll, onChanged, size = "sm" }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const held = roll.status === "blocked";   // juga data lama yang catatannya tidak utuh: selalu ada yang bisa melepas
  const inspHeld = !!roll.inspection?.hold?.held;
  const mode = held || inspHeld ? "release" : HOLDABLE.includes(roll.status) ? "hold" : null;
  if (!mode) return null;

  async function submit() {
    setBusy(true); setError("");
    try {
      const body = mode === "hold" ? { reason: text } : { note: text };
      await axios.post(`${API}/inventory/rolls/${roll.id}/${mode}`, body);
      setOpen(false); setText("");
      onChanged?.();
    } catch (e) {
      setError(e.response?.data?.detail || e.message);
    } finally { setBusy(false); }
  }

  const isHold = mode === "hold";
  return (
    <>
      <Button kecil icon={isHold ? PauseCircle : PlayCircle} onClick={() => { setError(""); setOpen(true); }} testId={`roll-${mode}-btn-${roll.id}`}>
        {isHold ? "Tahan" : "Lepas tahan"}
      </Button>
      <FormModal open={open} onClose={() => setOpen(false)} size="sm" busy={busy} error={error}
        icon={isHold ? PauseCircle : PlayCircle} testId="roll-hold-dialog"
        title={`${isHold ? "Tahan roll" : "Lepas tahanan roll"} ${roll.roll_no || ""}`.trim()}
        onSubmit={submit} submitDisabled={text.trim().length < 5} submitTestId={`roll-${mode}-submit`}
        submitLabel={busy ? "…" : isHold ? "Tahan roll" : "Lepas tahanan"}>
        <p className="mb-2 text-[11.5px] text-[#6B6B73]" data-testid="roll-hold-dialog-info">
          {isHold
            ? "Roll akan berstatus Diblokir: tidak tersedia untuk dijual/dialokasikan dan keputusan QC tertahan sampai dilepas."
            : `Alasan ditahan: ${roll.hold?.reason || roll.inspection?.hold?.reason || "—"}. Roll kembali ke status ${roll.hold?.prev_status || roll.status}.`}
        </p>
        {isHold && open && <div className="mb-2"><JanjiTerdampak alamat={`/inventory/rolls/${roll.id}/janji-terdampak`} testId="roll-hold-janji" /></div>}
        <textarea data-testid="roll-hold-reason-input" className="field w-full text-[12px]" rows={3}
          placeholder={isHold ? "Alasan menahan (wajib)" : "Catatan pelepasan (wajib)"}
          value={text} onChange={(e) => setText(e.target.value)} />
      </FormModal>
    </>
  );
}

export default RollHoldControl;
