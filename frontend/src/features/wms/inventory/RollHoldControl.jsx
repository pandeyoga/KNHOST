/** RollHoldControl — QC-06: tombol Tahan / Lepas Tahan satu roll + dialog alasan.
 *  Fase 4 · R3 (L-03) — dialog `fixed inset-0` buatan sendiri → FormModal (layar penuh di HP, Esc berlapis, galat di
 *  pop-up). Dialognya digambar di <body>, seperti DetailPopup: tombolnya ada di kolom tabel yang menempel, dan di dalam kolom itu kepala tabel
 *  menutupi dialognya (PP-06). Testid `roll-hold-dialog`, `roll-hold-dialog-close`, `roll-hold-reason-input`, `roll-{mode}-submit` tetap. */
import { useState } from "react";
import { createPortal } from "react-dom";
import { PauseCircle, PlayCircle } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import FormModal from "../../../components/FormModal";
import JanjiTerdampak from "../../../components/JanjiTerdampak";

export function RollHoldControl({ roll, onChanged, size = "sm" }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // PP-06 — server yang menentukan (`roll_hold_service.aksi_tahan`): roll pesanan pun boleh ditahan, dan alasannya sepanjang alasan di SPK.
  const { aksi: mode, minimal = 5 } = roll.aksi_tahan || {};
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
      {open && createPortal(<FormModal open onClose={() => setOpen(false)} size="sm" busy={busy} error={error}
        icon={isHold ? PauseCircle : PlayCircle} testId="roll-hold-dialog"
        title={`${isHold ? "Tahan roll" : "Lepas tahanan roll"} ${roll.roll_no || ""}`.trim()}
        onSubmit={submit} submitDisabled={text.trim().length < minimal} submitTestId={`roll-${mode}-submit`}
        submitLabel={busy ? "…" : isHold ? "Tahan roll" : "Lepas tahanan"}>
        <p className="mb-2 text-fs-12 text-kn-text-2" data-testid="roll-hold-dialog-info">
          {isHold
            ? `Roll ini tidak bisa dijual atau diambil sampai tahanannya dilepas.${roll.reserved_ref?.id ? " Rollnya sudah dipesan: pesanannya diganti roll lain dan salesnya dikabari." : ""}`
            : `Alasan ditahan: ${roll.hold?.reason || roll.inspection?.hold?.reason || roll.bucket_ref?.reason || "tidak dicatat"}. Bila tidak ada yang lain menahannya, roll ini bisa dijual lagi.`}
        </p>
        {isHold && <div className="mb-2"><JanjiTerdampak alamat={`/inventory/rolls/${roll.id}/janji-terdampak`} testId="roll-hold-janji" /></div>}
        <textarea data-testid="roll-hold-reason-input" className="field w-full text-fs-12" rows={3}
          placeholder={isHold ? "Kenapa ditahan?" : `Kenapa boleh dilepas? (minimal ${minimal} huruf)`}
          value={text} onChange={(e) => setText(e.target.value)} />
      </FormModal>, document.body)}
    </>
  );
}

export default RollHoldControl;
