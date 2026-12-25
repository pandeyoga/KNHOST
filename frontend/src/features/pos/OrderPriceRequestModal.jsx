import { useState } from "react";
import { BadgePercent } from "lucide-react";
import Button from "../../components/Button";
import FormModal from "../../components/FormModal";
import MoneyInput from "../../components/MoneyInput";
import { formatCurrency, formatQty, formatDecimal } from "../../utils/formatters";
import { useSaatBuka } from "../../hooks/useSaatBuka";
import { teksBaku } from "../../utils/decimalInput";

/**
 * Trial 22 Okt 2026 (E10, keputusan pemilik) — "Minta harga khusus UNTUK PESANAN INI" dari checkout.
 * Tidak membuat pengajuan langsung: harga & alasan ikut baris pesanan, lalu server mengikatnya ke SO saat pesanan dibuat
 * (SO lahir berharga normal + entri ACC harga menunggu). Dulu checkout membuat harga LANGGANAN tanpa SO, sehingga
 * ACC Manajer tidak pernah mengubah pesanan yang sedang dibuat.
 */
export default function OrderPriceRequestModal({ open, item, normalPrice, value, onSave, onClear, onClose }) {
  const [price, setPrice] = useState("");
  const [reason, setReason] = useState("");
  useSaatBuka(open && (item?.product?.id || "baris"), () => { setPrice(value?.price ? teksBaku(value.price) : ""); setReason(value?.reason || ""); });
  if (!open || !item) return null;
  const unit = item.unit || item.product?.base_unit || "";
  const p = Number(price || 0);
  const pct = normalPrice > 0 && p > 0 ? Math.round(((p - normalPrice) / normalPrice) * 1000) / 10 : null;
  const ok = p > 0 && reason.trim().length >= 5;   // K-14
  return (
    <FormModal open onClose={onClose} size="sm" testId="order-price-request-modal" icon={BadgePercent} title="Minta harga khusus untuk pesanan ini"
      subtitle={`${item.product?.name || ""} · harga normal ${formatCurrency(normalPrice)}/${unit} · ${formatQty(item.quantity)} ${unit}`}
      footer={({ tutup }) => (
        <div className="kn-modal-actions">
          {value ? <Button testId="order-price-request-clear" className="mr-auto text-kn-danger-text" onClick={onClear}>Hapus permintaan</Button> : <Button onClick={tutup}>Batal</Button>}
          <Button jenis="utama" testId="order-price-request-save" disabled={!ok} onClick={() => onSave({ price: p, reason: reason.trim() })}>Simpan</Button>
        </div>
      )}>
      <div className="grid gap-3 text-fs-13">
        <label className="block"><span className="field-label">Harga diminta (per {unit})</span>
          <MoneyInput testId="order-price-request-price" showPreview={false} className="field"
            value={price} onChange={(v) => setPrice(v)} placeholder="Contoh: 105000" />
        </label>
        {pct != null && (
          <p data-testid="order-price-request-pct" className={pct < 0 ? "text-kn-warning-text" : "text-kn-text-2"}>
            {pct > 0 ? "+" : ""}{formatDecimal(pct)}% dari harga normal, selisih {formatCurrency((p - normalPrice) * Number(item.quantity || 0))}
          </p>
        )}
        <label className="block"><span className="field-label">Alasan (wajib)</span>
          <textarea data-testid="order-price-request-reason" rows={2} className="textarea" value={reason}
            onChange={(e) => setReason(e.target.value)} placeholder="Contoh: order rutin, pesaing menawar 104.000" />
        </label>
        <p className="text-kn-text-2">
          Berlaku <b>hanya untuk pesanan ini</b>. Pesanan dibuat dengan harga normal dan stoknya ditahan, Manajer memutuskan
          harganya, lalu pesanan lanjut ke gudang. Bila ditolak: ajukan harga lain, lanjut harga normal, atau batalkan.
        </p>
      </div>
    </FormModal>
  );
}
