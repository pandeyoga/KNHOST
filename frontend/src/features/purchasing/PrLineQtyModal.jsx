import { useState } from "react";
import { Pencil } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { formatQty } from "../../utils/formatters";
import { apiErrorText } from "../../utils/apiError";
import FormModal from "../../components/FormModal";
import { Angka, DaftarNilai, Isian } from "./daftarBagian";
import { teksBaku } from "../../utils/decimalInput";

/**
 * PrLineQtyModal (AS-02) — MD/pembelian mengubah qty beli satu baris PR. Qty boleh NAIK
 * di atas kebutuhan pesanan (SO); tidak boleh turun di bawah kebutuhan pesanan / yang
 * sudah terealisasi. PATCH /purchase-requisitions/{id}/lines/{line_no}.
 */
export default function PrLineQtyModal({ pr, line, onClose, onDone }) {
  const [qty, setQty] = useState(teksBaku(line.quantity ?? ""));
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const orderQty = line.order_qty ?? (["so_repeat", "so"].includes(pr.source) || line.source_ref_id ? line.quantity : null);
  const n = Number(qty);
  const canSave = n > 0 && reason.trim().length >= 5 && !busy && Math.abs(n - Number(line.quantity)) > 0.0005;

  const save = async () => {
    setBusy(true); setErr("");
    try {
      await axios.patch(`${API}/purchase-requisitions/${pr.id}/lines/${line.line_no}`, { quantity: n, reason: reason.trim() });
      onDone?.();
    } catch (e) {
      setErr(apiErrorText(e, "Jumlah tidak bisa diubah."));
    } finally { setBusy(false); }
  };

  // Fase 4 · R3 (L-03) — `.modal-card` buatan sendiri → FormModal (layar penuh di HP, Esc berlapis, galat di kaki
  // pop-up). Testid `pr-line-qty-modal/-close/-cancel/-confirm/-error`, isian tetap.
  return (
    <FormModal open onClose={onClose} size="sm" icon={Pencil} testId="pr-line-qty-modal"
      title={`Ubah jumlah beli baris ${line.line_no}`} subtitle={`${line.product_name || line.description || ""} · ${pr.number}`}
      onSubmit={save} busy={busy} error={err} submitDisabled={!canSave}
      submitTestId="pr-line-qty-confirm" cancelTestId="pr-line-qty-cancel" submitLabel={busy ? "Menyimpan…" : "Simpan jumlah"}>
      <div className="grid gap-3">
        <DaftarNilai kolom={1} isi={[
          ["Jumlah sekarang", `${formatQty(line.quantity)} ${line.unit}`],
          ["Kebutuhan pesanan", orderQty != null ? `${formatQty(orderQty)} ${line.unit}` : "bukan dari pesanan", "pr-line-qty-order"],
        ]} />
        <Isian label={`Jumlah beli baru (${line.unit}) *`}>
          <Angka penuh testId="pr-line-qty-input" label="Jumlah beli baru" min="0" step="0.01" value={qty} onChange={setQty} />
        </Isian>
        {orderQty != null && n > orderQty && (
          <p className="text-fs-14 text-kn-text-2" data-testid="pr-line-qty-extra">Kelebihan {formatQty(n - orderQty)} {line.unit} masuk stok.</p>)}
        {orderQty != null && n > 0 && n < orderQty && <p className="text-fs-14 text-kn-danger-text">Tidak boleh di bawah kebutuhan pesanan.</p>}
        <Isian label="Alasan * (minimal 5 huruf)">
          <textarea className="field" rows="2" value={reason} onChange={(e) => setReason(e.target.value)} data-testid="pr-line-qty-reason"
            placeholder="Contoh: batas pesan pemasok 200 m" />
        </Isian>
      </div>
    </FormModal>
  );
}
