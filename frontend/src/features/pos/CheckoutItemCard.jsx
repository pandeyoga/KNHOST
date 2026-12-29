import { BadgePercent, Scissors, Trash2 } from "lucide-react";
import Button, { IconButton } from "../../components/Button";
import { formatCurrency, formatQty } from "../../utils/formatters";
import { sourceMeta } from "../../hooks/useEffectivePrices";
import { FulfillmentInfo } from "../../components/FulfillmentInfo";
import { SampleLineFields } from "./SampleLineFields";
import { sampleLimit, canSample } from "../../utils/sampleOrder";
import TitikWarna from "../../components/TitikWarna";
import { TandaVersi } from "../../components/VersiWarna";   // VP-3
import DecimalInput from "../../components/DecimalInput";
import { bagiBaris, kalimatPasokan } from "../../utils/pasokan";
import { kalimatBatasMutu } from "../../utils/batasMutu";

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
  onToggleSample, onUpdateSample, sampleBilling = "", customerId = "", entityId = "",
}) {
  const pid = item.product.id;
  const isSample = !!item.is_sample;
  const perRoll = !isSample && item.purchase_mode === "roll";   // P1-D — jumlahnya panjang roll pilihan: tidak diketik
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
    <div data-testid={`cart-item-${pid}`} className="rounded-lg border border-kn-divider bg-white p-3">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p data-testid={`cart-item-name-${pid}`} className="break-words text-fs-13 font-semibold">{item.product.name}</p>
          <p className="flex items-center gap-1 text-fs-12 text-kn-text-2 [overflow-wrap:anywhere]">
            {item.product.color && <><TitikWarna barang={item.product} ukuran={12} testId={`cart-item-warna-${pid}`} /> {item.product.color} · </>}{item.product.sku}<TandaVersi barang={item.product} testId={`cart-item-versi-${pid}`} className="font-semibold text-kn-text" />
          </p>
          {showSource && (
            <p data-testid={`cart-item-special-${pid}`}
              className={`mt-0.5 text-fs-12 ${srcMeta.kelas}`}>
              {srcMeta.label} {sp?.source === "sampel_gratis" ? "Gratis" : formatCurrency(unitPrice)}
              {Number(sp.normal_price) > unitPrice && (
                <span className="ml-1 text-kn-text-2 line-through">{formatCurrency(sp.normal_price)}</span>
              )}
            </p>
          )}
          {sp?.special_blocked_by_min && (
            <p data-testid={`cart-item-min-qty-${pid}`} className="mt-0.5 text-fs-12 text-kn-warning-text">
              Harga khusus baru berlaku dari {formatQty(sp.min_quantity)} {baseUnit}
            </p>
          )}
        </div>
        <IconButton icon={Trash2} kecil className="shrink-0" label="Hapus dari keranjang" testId={`remove-cart-item-button-${pid}`} onClick={() => onRemove(pid)} />
      </div>
      {/* S-6 — tombol ini di baris sendiri; dulu sebaris dengan nama sehingga warna dan jenis kainnya terpotong. */}
      {onToggleSample && (isSample || canSample(item.product)) && (
        <Button kecil jenis="teks" icon={Scissors} testId={`toggle-sample-${pid}`} onClick={() => onToggleSample?.(pid)}
          title={isSample ? "Kembalikan ke penjualan roll biasa" : "Dipotong gudang dari roll"}>{isSample ? "Jual biasa" : "Jual sebagai sample"}</Button>
      )}
      <div className="mt-2">
        {perRoll ? (
          <p data-testid={`cart-item-roll-${pid}`} className="text-fs-13"><b className="tabular-nums">{formatQty(item.quantity)} {baseUnit}</b>
            <span className="text-kn-text-2"> dari {(item.roll_lines || []).length} roll yang dipilih. Untuk mengubahnya, pilih ulang rollnya di katalog.</span></p>
        ) : (<>
        <label className="field-label" htmlFor={`qty-${pid}`} data-testid={isSample ? `sample-badge-${pid}` : undefined}>{isSample ? `Panjang sample (${baseUnit}), paling banyak ${formatQty(lim.max_qty)}` : `Jumlah (${baseUnit})`}</label>
        <DecimalInput id={`qty-${pid}`} data-testid={`cart-item-qty-input-${pid}`} className="field" min={isSample ? "0.1" : "1"} max={isSample ? lim.max_qty : undefined} value={item.quantity} onChange={(v) => onUpdateQty(pid, v)} />
        </>)}
        <p data-testid={`cart-item-rolls-${pid}`} className={`mt-1 text-fs-12 ${short > 0 ? "text-kn-warning-text" : "text-kn-text-2"}`}>{stockText}{isSample ? `, dipotong gudang dari roll. Kain ${lim.label} paling banyak ${formatQty(lim.max_qty)} ${lim.unit}` : ""}</p>
        {!isSample && !perRoll && Number(al?.mutu_tahan_qty || 0) + Number(al?.belum_diisi_qty || 0) > 0 && (
          <p data-testid={`cart-item-mutu-${pid}`} className="mt-0.5 text-fs-12 text-kn-warning-text">{kalimatBatasMutu(al.mutu_tahan_qty, al.unit || baseUnit, al.belum_diisi_qty)}</p>
        )}
        {!isSample && bagi.datang + bagi.kurang > 0 && (
          <p data-testid={`cart-item-pasokan-${pid}`} className="mt-0.5 text-fs-12 text-kn-warning-text">{kalimatPasokan(bagi, al.unit || baseUnit)}</p>
        )}
      </div>
      {isSample && <SampleLineFields item={item} onUpdateSample={onUpdateSample} billing={sampleBilling} onToggleSample={onToggleSample} customerId={customerId} entityId={entityId} />}
      {/* Shortcut Harga Khusus — ajukan tanpa pindah menu. Notice tetap tampil
          walau isSpecial (approve path) agar feedback 'diterapkan/menunggu'
          tidak hilang saat badge muncul. */}
      {!isSample && (notice || !isSpecial) && (
        <div className="mt-2">
          {notice ? (
            <p data-testid={`cart-item-sp-notice-${pid}`} role={notice.onEdit ? "button" : undefined} onClick={notice.onEdit}
              className={`rounded-md px-2.5 py-1.5 text-fs-13 ${notice.onEdit ? "cursor-pointer" : ""} ${notice.applied ? "bg-kn-success-soft text-kn-success-text" : "bg-kn-warning-soft text-kn-warning-text"}`}>
              {notice.message}
            </p>
          ) : (
            <Button kecil icon={BadgePercent} testId={`request-special-price-${pid}`} disabled={!selectedCustomer} onClick={onRequestSpecial}>Minta harga khusus</Button>
          )}
        </div>
      )}
      {allowItemDiscount && (
        <div className="mt-2 grid grid-cols-[64px_1fr] items-end gap-2">
          <div>
            <label className="field-label" htmlFor={`diskon-${pid}`}>Diskon %</label>
            <DecimalInput id={`diskon-${pid}`} data-testid={`cart-item-discount-input-${pid}`} className="field" min="0" max="100" value={item.discount_percent || 0} onChange={(v) => onUpdateDiscount(pid, v)} />
          </div>
          <div className="text-right">
            <p className="text-fs-12 text-kn-text-2">Subtotal</p>
            <p className="text-fs-13 font-semibold tabular-nums">{sp?.source === "sampel_gratis" && !(lineTotal > 0) ? "Gratis" : formatCurrency(lineTotal)}{dp > 0 && <span className="ml-1 text-fs-12 text-kn-text-2 line-through">{formatCurrency(lineSubtotal)}</span>}</p>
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
