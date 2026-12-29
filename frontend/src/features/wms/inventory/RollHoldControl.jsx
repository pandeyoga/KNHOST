/** RollHoldControl — QC-06: tombol Tahan / Lepas Tahan satu roll + dialog alasan.
 *  PP-06 — dialognya DetailPopup, yang digambar di atas semuanya: tombolnya ada di kolom tabel yang menempel, dan jendela yang digambar di dalam
 *  kolom itu tertutup kepala tabel. Alasan yang sudah diketik tidak hilang tanpa ditanya: `dirty`, ditanya jendelanya sekali. Testid `roll-hold-dialog`, `roll-hold-dialog-close`,
 *  `roll-hold-reason-input`, `roll-{mode}-submit` tetap. */
import { useState } from "react";
import { PauseCircle, PlayCircle } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import JanjiTerdampak from "../../../components/JanjiTerdampak";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";

export function RollHoldControl({ roll, onChanged, size = "sm" }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // PP-06 — server yang menentukan (`roll_hold_service.aksi_tahan`): roll pesanan pun boleh ditahan, dan alasannya sepanjang alasan di SPK.
  const { aksi: mode, minimal = 5 } = roll.aksi_tahan || {};
  const isHold = mode === "hold";
  if (!mode) return null;

  const tutup = () => { setOpen(false); setText(""); };

  async function submit() {
    setBusy(true); setError("");
    try {
      const body = mode === "hold" ? { reason: text } : { note: text };
      const { data } = (await axios.post(`${API}/inventory/rolls/${roll.id}/${mode}`, body)) || {};
      if (!isHold && data?.sisa_tahanan?.length) notifySuccess(`Tahanan dilepas. ${roll.roll_no || "Roll ini"} masih ditahan ${data.sisa_tahanan.join(" dan ")}.`);
      setOpen(false); setText("");
      onChanged?.();
    } catch (e) {
      setError(apiErrorText(e, isHold ? "Roll ini belum bisa ditahan." : "Tahanannya belum bisa dilepas."));
    } finally { setBusy(false); }
  }

  return (
    <>
      <Button kecil icon={isHold ? PauseCircle : PlayCircle} onClick={() => { setError(""); setOpen(true); }} testId={`roll-${mode}-btn-${roll.id}`}>
        {isHold ? "Tahan" : "Lepas tahan"}
      </Button>
      <DetailPopup open={open} onClose={tutup} maxWidth="max-w-md" busy={busy} dirty={Boolean(text.trim())} error={error} onDismissError={() => setError("")}
        testId="roll-hold-dialog" title={`${isHold ? "Tahan roll" : "Lepas tahanan roll"} ${roll.roll_no || ""}`.trim()}
        footer={({ tutup: batal }) => <>
          <Button onClick={batal} disabled={busy} testId="roll-hold-dialog-cancel">Batal</Button>
          <Button jenis="utama" sibuk={busy} disabled={text.trim().length < minimal} onClick={submit} testId={`roll-${mode}-submit`}>{isHold ? "Tahan roll" : "Lepas tahanan"}</Button>
        </>}>
        <p className="mb-2 text-fs-12 text-kn-text-2" data-testid="roll-hold-dialog-info">
          {isHold
            ? `Roll ini tidak bisa dijual atau diambil sampai tahanannya dilepas.${roll.reserved_ref?.id ? " Rollnya sudah dipesan: pesanannya diganti roll lain dan salesnya dikabari." : ""}`
            : `Alasan ditahan: ${roll.hold?.reason || roll.inspection?.hold?.reason || roll.tahanan?.gudang?.reason || roll.bucket_ref?.reason || "tidak dicatat"}. Bila tidak ada yang lain menahannya, ${
              roll.reserved_ref?.id ? "roll ini bisa dikirim lagi untuk pesanannya." : "roll ini bisa dijual lagi."}`}
        </p>
        {isHold && <div className="mb-2"><JanjiTerdampak alamat={`/inventory/rolls/${roll.id}/janji-terdampak`} testId="roll-hold-janji" /></div>}
        <textarea data-testid="roll-hold-reason-input" aria-label="Alasan" autoFocus className="field w-full text-fs-12" rows={3}
          placeholder={isHold ? "Kenapa ditahan?" : `Kenapa boleh dilepas? (minimal ${minimal} huruf)`}
          value={text} onChange={(e) => setText(e.target.value)} />
      </DetailPopup>
    </>
  );
}

export default RollHoldControl;
