/** P9.3b: gudang tanpa RFID. Pindai label QR roll yang baru dihitung; roll yang cocok menjadi siap disimpan ke gudang lain. */
import { useState } from "react";
import Button from "../../../components/Button";
import FormModal from "../../../components/FormModal";
import axios, { API } from "../../../services/apiClient";
import { apiErrorText } from "../../../utils/apiError";
import { parseCodes } from "../putawayUtils";

export default function LabelRollDialog({ whId, onClose, onDone }) {
  const [teks, setTeks] = useState("");
  const [hasil, setHasil] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const cek = async () => {
    const codes = parseCodes(teks);
    if (!codes.length) return;
    setBusy(true); setError("");
    try {
      const r = await axios.post(`${API}/putaway-orders/verify-labels`, { warehouse_id: whId, codes });
      setHasil(r.data); setTeks("");
      await onDone?.();
    } catch (e) { setError(apiErrorText(e, "Gagal memeriksa label.")); } finally { setBusy(false); }
  };
  return (
    <FormModal open onClose={onClose} size="sm" testId="pa-label-verify" title="Pindai label roll" error={error}
      subtitle="Untuk gudang tanpa RFID. Roll yang cocok menjadi siap disimpan." dirty={false}
      footer={<><Button onClick={onClose}>Selesai</Button><Button jenis="utama" testId="pa-label-verify-btn" sibuk={busy} disabled={!teks.trim()} onClick={cek}>Cek label</Button></>}>
      <div className="space-y-3 text-fs-13">
        <label className="block"><span className="field-label">Nomor roll</span>
          <input data-testid="pa-label-input" className="field w-full" value={teks} onChange={(e) => setTeks(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); cek(); } }} placeholder="Pindai atau ketik, pisahkan dengan spasi" />
        </label>
        {hasil && (
          <div data-testid="pa-label-result" className="space-y-1">
            <p className="font-semibold text-kn-success-text">{hasil.verified.length} roll cocok.</p>
            {hasil.skipped.map((x) => <p key={x.roll_no}>{x.roll_no} dilewati: {x.why}</p>)}
            {hasil.not_found.length > 0 && <p className="text-kn-warning-text">Tidak ada di gudang ini: {hasil.not_found.join(", ")}</p>}
          </div>
        )}
      </div>
    </FormModal>
  );
}
