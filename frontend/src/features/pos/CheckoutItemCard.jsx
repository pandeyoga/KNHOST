import { XCircle, BadgePercent, Scissors } from "lucide-react";
import { formatCurrency, formatQty } from "../../utils/formatters";
import { sourceMeta } from "../../hooks/useEffectivePrices";
import { FulfillmentInfo } from "../../components/FulfillmentInfo";
import { SampleLineFields } from "./SampleLineFields";
import { sampleLimit, canSample } from "../../utils/sampleOrder";
import TitikWarna from "../../components/TitikWarna";
import { bagiBaris, kalimatPasokan } from "../../utils/pasokan";

/**
 * Kartu satu item di Checkout step-2 (Term & Lot). Dipisah dari CheckoutDrawer
 * agar file tetap di bawah batas guardrail (≤500 baris) & mudah diuji.
 * Menampilkan: badge harga khusus, qty, shortcut "Minta Harga Khusus" + notice,
 * (opsional) diskon per item, dan info fulfillment/alokasi.
 */
export function CheckoutItemCard({
  item, sp, notice, allowItemDiscount = false, selectedCustomer,
  onRemove, onUpdateQty, onUpdateDiscount, onRequestSpecial,
  allocationLine, allocationLoading = false, reqStatus, onRequestTransfer, stockEntityName = "",
  onToggleSample, onUpdateSample, sampleBilling = "",
}) {
  const pid = item.product.id;
  const isSample = !!item.is_sample;
  const lim = isSample ? sampleLimit(item.product, item.sample_kind) : null;
  const isSpecial = !isSample && !!(sp && sp.has_special);
  const baseUnit = item.product.base_unit || "meter";
  const rollCount = Number(item.product.roll_count || 0);
  // Trial 22 Okt (B6) — stok PT PENJUAL (pratinjau alokasi), bukan jumlah roll grup ("465 roll tersedia" padahal PT ini 0).
  const al = allocationLine;
  const short = al ? Math.max(0, Number(al.requested_qty || 0) - Number(al.own_available || 0)) : 0;
  const stockText = al
    ? `Stok ${stockEntityName || "PT penjual"}: ${formatQty(al.own_available)} ${al.unit || baseUnit}${short > 0 ? ` · kurang ${formatQty(short)} ${al.unit || baseUnit} (diatur Admin Sales)` : ""}`
    : `${rollCount} roll di grup`;
  const bagi = bagiBaris(al);   // G5-B — sisa dari kedatangan dibedakan dari yang belum ada pasokannya
  // F1b — harga baris = harga EFEKTIF pelanggan (khusus → pelanggan → PT → umum).
  const unitPrice = sp && sp.price != null ? Number(sp.price) : Number(item.product.price || 0);
  const srcMeta = sp ? sourceMeta(sp.source) : null;
  const showSource = !isSample && !!(srcMeta && ["special_approval", "customer"].includes(sp.source));
  const lineSubtotal = unitPrice * (item.quantity || 0);
  const dp = allowItemDiscount ? Number(item.discount_percent || 0) : 0;
  const lineTotal = lineSubtotal - (lineSubtotal * dp) / 100;

  return (
    <div data-testid={`cart-item-${pid}`} className="rounded-md border border-[#EFF0F2] bg-white p-2.5">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-[10.5px] font-bold uppercase tracking-wide text-[#0058CC]">{item.product.sku}</p>
          <p data-testid={`cart-item-name-${pid}`} className="text-[12.5px] font-semibold truncate">{item.product.name}</p>
          {item.product.color && (
            <p className="flex items-center gap-1 text-fs-12 text-kn-text-2"><TitikWarna barang={item.product} ukuran={12} testId={`cart-item-warna-${pid}`} /> {item.product.color}</p>
          )}
          {showSource && (
            <p data-testid={`cart-item-special-${pid}`}
              className="mt-0.5 inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[9.5px] font-bold"
              style={{ background: srcMeta.bg, color: srcMeta.fg }}>
              {srcMeta.label} {sp?.source === "sampel_gratis" ? "Free" : formatCurrency(unitPrice)}
              {Number(sp.normal_price) > unitPrice && (
                <span className="font-normal text-[#8E8E93] line-through">{formatCurrency(sp.normal_price)}</span>
              )}
            </p>
          )}
          {sp?.special_blocked_by_min && (
            <p data-testid={`cart-item-min-qty-${pid}`} className="mt-0.5 text-[9.5px] font-semibold text-[#B26A00]">
              Harga khusus baru berlaku dari {formatQty(sp.min_quantity)} {baseUnit}
            </p>
          )}
        </div>
        <div className="flex items-center gap-1">
          {isSample && (
            <span data-testid={`sample-badge-${pid}`} className="inline-flex items-center gap-1 rounded-full border border-[#9A5B00] bg-[#FFF3D6] px-2 py-0.5 text-[9.5px] font-bold text-[#9A5B00]"><Scissors size={10} /> Sample · maks {lim.max_qty} {lim.unit}</span>
          )}
          {onToggleSample && (isSample || canSample(item.product)) && (
            <button data-testid={`toggle-sample-${pid}`} onClick={() => onToggleSample?.(pid)} title={isSample ? "Kembalikan ke penjualan roll biasa" : "Jual sebagai sample (permintaan potong ke gudang)"}
              className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[9.5px] font-bold ${isSample ? "border-[#9A5B00] bg-[#FFF3D6] text-[#9A5B00]" : "border-[#E5E5EA] text-[#6B6B73] hover:bg-[#F5F5F7]"}`}>
              <Scissors size={10} /> {isSample ? "Sample" : "Jual sbg sample"}
            </button>
          )}
          <button data-testid={`remove-cart-item-button-${pid}`} className="icon-button" onClick={() => onRemove(pid)} aria-label="Hapus"><XCircle size={14} /></button>
        </div>
      </div>
      <div className="mt-2">
        <label className="text-[9px] font-bold uppercase tracking-wide text-[#8E8E93]">{isSample ? `Panjang sample (${baseUnit}) · maks ${lim.max_qty}` : `Qty (${baseUnit})`}</label>
        <input data-testid={`cart-item-qty-input-${pid}`} className="field" type="number" min={isSample ? "0.1" : "1"} step={isSample ? "0.5" : "1"} max={isSample ? lim.max_qty : undefined} value={item.quantity} onChange={(e) => onUpdateQty(pid, e.target.value)} />
        <p data-testid={`cart-item-rolls-${pid}`} className={`mt-1 text-[10px] ${short > 0 ? "font-semibold text-[#8C4A00]" : "text-[#9A9BA3]"}`}>{stockText} · {isSample ? `dipotong gudang dari roll (RFID) · kain ${lim.label} maks ${lim.max_qty} ${lim.unit}` : `dijual per ${baseUnit}`}</p>
        {!isSample && bagi.datang + bagi.kurang > 0 && (
          <p data-testid={`cart-item-pasokan-${pid}`} className="mt-0.5 text-fs-12 text-kn-warning-text">{kalimatPasokan(bagi, al.unit || baseUnit)}</p>
        )}
      </div>
      {isSample && <SampleLineFields item={item} onUpdateSample={onUpdateSample} billing={sampleBilling} onToggleSample={onToggleSample} />}
      {/* Shortcut Harga Khusus — ajukan tanpa pindah menu. Notice tetap tampil
          walau isSpecial (approve path) agar feedback 'diterapkan/menunggu'
          tidak hilang saat badge muncul. */}
      {!isSample && (notice || !isSpecial) && (
        <div className="mt-2">
          {notice ? (
            <p data-testid={`cart-item-sp-notice-${pid}`} role={notice.onEdit ? "button" : undefined} onClick={notice.onEdit}
              className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[9.5px] font-bold ${notice.onEdit ? "cursor-pointer" : ""} ${notice.applied ? "bg-[#E7F7EC] text-[#1B7E3B]" : "bg-[#FFF3D6] text-[#9A5B00]"}`}>
              {notice.message}
            </p>
          ) : (
            <button data-testid={`request-special-price-${pid}`}
              disabled={!selectedCustomer}
              onClick={onRequestSpecial}
              className="inline-flex items-center gap-1 rounded-md border border-[#6B219A] px-2 py-1 text-[10.5px] font-bold text-[#6B219A] hover:bg-[#F7EEFB] disabled:opacity-40">
              <BadgePercent size={12} /> Minta Harga Khusus
            </button>
          )}
        </div>
      )}
      {allowItemDiscount && (
        <div className="mt-2 grid grid-cols-[64px_1fr] items-end gap-2">
          <div>
            <label className="text-[9px] font-bold uppercase tracking-wide text-[#8E8E93]">Disc %</label>
            <input data-testid={`cart-item-discount-input-${pid}`} className="field" type="number" min="0" max="100" value={item.discount_percent || 0} onChange={(e) => onUpdateDiscount(pid, e.target.value)} />
          </div>
          <div className="text-right">
            <p className="text-[9px] font-bold uppercase tracking-wide text-[#8E8E93]">Subtotal</p>
            <p className="text-[12px] font-semibold tabular-nums">{sp?.source === "sampel_gratis" && !(lineTotal > 0) ? "Free" : formatCurrency(lineTotal)}{dp > 0 && <span className="ml-1 text-[10px] text-[#8E8E93] line-through">{formatCurrency(lineSubtotal)}</span>}</p>
          </div>
        </div>
      )}
      {!isSample && <FulfillmentInfo line={allocationLine} loading={allocationLoading} reqStatus={reqStatus} onRequestTransfer={onRequestTransfer} />}
    </div>
  );
}

/** Baris label→nilai untuk kartu ringkasan checkout. */
export function Row({ label, value, muted = false }) {
  return (
    <div className="flex items-center justify-between">
      <span className="text-kn-text-2">{label}</span>
      <span className={`tabular-nums ${muted ? "text-kn-text-2" : "font-semibold"}`}>{value}</span>
    </div>
  );
}
