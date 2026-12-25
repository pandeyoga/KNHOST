import { useState } from "react";
import FormModal from "../../components/FormModal";
import KNDatePicker from "../../components/KNDatePicker";
import MoneyInput from "../../components/MoneyInput";
import { Field } from "../rnd/RndField";
import { formatCurrency, todayWib } from "../../utils/formatters";
import { apiErrorText } from "../../utils/apiError";
import { internalPriceBulk } from "./internalPriceApi";
import useIntentKey from "../../hooks/useIntentKey";
import { parseMoney } from "../../utils/parseMoney";

const today = () => todayWib();

/** Form kecil: tetapkan harga internal SATU barang untuk satu pasangan PT penjual → pembeli. */
export default function InternalPriceModal({ target, onClose, onSaved }) {
  const [price, setPrice] = useState("");
  const [validFrom, setValidFrom] = useState(today());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const intent = useIntentKey("icp");   // PK-12 — satu niat simpan = satu Idempotency-Key
  const value = parseMoney(price) || 0;

  async function save() {
    setBusy(true); setError("");
    try {
      const body = { seller_entity_id: target.sellerId, buyer_entity_id: target.buyerId, valid_from: validFrom,
        notes: target.note || "", items: [{ product_id: target.productId, unit_price: value }] };
      await intent.send(body, (k) => internalPriceBulk(body, k));
      onSaved?.();
    } catch (e) { setError(apiErrorText(e, "Gagal menyimpan harga internal.")); }
    finally { setBusy(false); }
  }

  // Fase 4 · R3 (L-03) — `.modal-card` buatan sendiri → FormModal (layar penuh di HP, Esc berlapis: dibuka di atas
  // dialog Keputusan Pemenuhan dan hanya menutup dirinya; galat di kaki pop-up). Testid isian & tombol tetap.
  return (
    <FormModal open onClose={onClose} size="sm" title="Buat harga internal" testId="internal-price-modal"
      subtitle={<><b>{target.sku}</b> {target.productName}. {target.sellerName} ke {target.buyerName}</>}
      onSubmit={save} busy={busy} error={error} submitDisabled={value <= 0}
      submitTestId="internal-price-save" cancelTestId="internal-price-cancel"
      submitLabel={busy ? "Menyimpan…" : "Simpan harga"}>
      <div className="space-y-3">
        <Field label={`Harga per ${target.unit || "satuan"}`}>
          <MoneyInput testId="internal-price-input" value={price} onChange={setPrice} autoFocus />
        </Field>
        <div><span className="field-label">Berlaku mulai</span>
          <KNDatePicker data-testid="internal-price-valid-from" clearable={false} value={validFrom} onChange={setValidFrom} /></div>
        {value > 0 && <p className="text-fs-12 text-kn-text-2" data-testid="internal-price-preview">Tersimpan sebagai kontrak internal aktif: {formatCurrency(value)} per {target.unit || "satuan"}.</p>}
      </div>
    </FormModal>
  );
}
