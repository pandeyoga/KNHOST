import { formatCurrency } from "../../../utils/formatters";

/**
 * PODeviationBanner — banner peringatan deviasi harga PO terhadap daftar harga pemasok.
 * Dipakai bersama di PODetailPanel & PurchaseApprovalView (antrian approval).
 */
export default function PODeviationBanner({ deviation }) {
  if (!deviation?.flagged) return null;
  return (
    <div data-testid="po-price-deviation" className="notice-bar danger">
      <span>
        <b>Harga di atas daftar harga pemasok</b>, paling jauh {deviation.max_deviation_pct}% (batasnya {deviation.threshold_pct}%)
        {(deviation.items || []).map((it, i) => (
          <span key={i} data-testid={`po-deviation-item-${i}`} className="block tabular-nums">{it.sku || it.product_name}: {formatCurrency(it.price)}, di daftar {formatCurrency(it.ref_price)} (+{it.deviation_pct}%)</span>
        ))}
      </span>
    </div>
  );
}
