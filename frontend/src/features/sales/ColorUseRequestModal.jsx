/** ColorUseRequestModal — minta izin manajer memakai warna milik pelanggan untuk produk umum / pelanggan lain. */
import { useState } from "react";
import axios, { API } from "../../services/apiClient";
import FormModal from "../../components/FormModal";
import PelangganSelect from "../crm/picker/PelangganSelect";

export default function ColorUseRequestModal({ color, ownerId, ownerName, onClose, onDone }) {
  const [target, setTarget] = useState("");
  const [reason, setReason] = useState("");
  const [context, setContext] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const pilihTarget = (c) => {
    if (c && c.id === ownerId) { setError(`Warna ini sudah milik ${ownerName}. Pilih pelanggan lain.`); return; }
    setError(""); setTarget(c?.id || "");
  };

  const submit = async () => {
    setSaving(true); setError("");
    try {
      await axios.post(`${API}/color-library/${color.id}/use-requests`, { target_customer_id: target, reason, context });
      onDone(`Permintaan izin ${color.code} dikirim ke manajer.`);
    } catch (e) {
      setError(e.response?.data?.detail || "Gagal mengirim permintaan izin.");
      setSaving(false);
    }
  };

  return (
    <FormModal open onClose={onClose} testId="color-use-request" size="sm" title="Minta izin pakai warna" subtitle={`${color.code} ${color.name}, milik ${ownerName}. Pemakaian lain butuh persetujuan.`}
      onSubmit={submit} busy={saving} error={error} submitDisabled={reason.trim().length < 5} submitLabel="Kirim permintaan" submitTestId="color-use-request-submit">
      <div className="space-y-3">
        <div className="h-12 w-full rounded-lg border border-kn-divider" style={{ backgroundColor: color.hex }} aria-hidden="true" />
        <div>
          <span className="field-label">Dipakai untuk</span>
          <PelangganSelect testId="color-use-request-target" value={target} label="Produk umum, semua pelanggan" onSelect={pilihTarget} />
        </div>
        <label className="block"><span className="field-label">Keperluan, boleh dikosongkan</span>
          <input data-testid="color-use-request-context" className="field w-full" placeholder="mis. SKU atau nomor pesanan" value={context} onChange={(e) => setContext(e.target.value)} /></label>
        <label className="block"><span className="field-label">Alasan, minimal 5 huruf</span>
          <textarea data-testid="color-use-request-reason" className="field min-h-[72px] w-full" value={reason} onChange={(e) => setReason(e.target.value)} /></label>
      </div>
    </FormModal>
  );
}
