import { formatDate, formatDecimal } from "../../../utils/formatters";

const fmt = (n) => new Intl.NumberFormat("id-ID", { maximumFractionDigits: 2 }).format(Number(n || 0));

/** Ringkasan satu baris untuk badge (baris PO, papan PO, form tagihan). */
export function receiptVarianceSummary(variances) {
  const list = Array.isArray(variances) ? variances : [];
  if (!list.length) return null;
  const diffQty = list.reduce((s, v) => s + Number(v.diff_qty || 0), 0);
  const flagged = list.reduce((s, v) => s + (v.label_variance_rolls || []).length, 0);
  const unit = list[list.length - 1]?.unit || "";
  const parts = [];
  if (Math.abs(diffQty) > 1e-6) parts.push(`${diffQty > 0 ? "+" : "−"}${fmt(Math.abs(diffQty))} ${unit}`.trim());
  if (flagged) parts.push(`${flagged} roll label≠aktual`);
  return { count: list.length, diffQty, flagged, label: parts.join(" · ") || "ada selisih" };
}

/**
 * POReceiptVariancePanel — catatan selisih penerimaan vs PO (FASE SL) yang ditulis
 * gudang saat GR selesai (qty/roll kurang-lebih, roll ber-flag label vs aktual).
 * Dibaca purchasing (detail PO) dan finance (form Vendor Bill) sebelum menagih.
 */
export default function POReceiptVariancePanel({ variances, testId = "po-receipt-variances", compact = false }) {
  const list = Array.isArray(variances) ? variances : [];
  if (!list.length) return null;
  return (
    <div data-testid={testId} className="notice-bar warning">
      <span>
        <b>Yang diterima berbeda dengan PO</b>
        {list.map((v, i) => (
          <span key={i} data-testid={`${testId}-item-${i}`} className="block">{v.note || "Ada selisih"}
            {!compact && <span className="block text-fs-12">{[
              `dipesan ${fmt(v.expected_qty)} ${v.unit}, diterima ${fmt(v.received_qty)} ${v.unit}${v.diff_pct != null ? ` (${v.diff_pct > 0 ? "+" : ""}${formatDecimal(v.diff_pct)}%)` : ""}`,
              v.expected_rolls != null && `${v.received_rolls} dari ${v.expected_rolls} roll`,
              (v.label_variance_rolls || []).length > 0 && `perlu diperiksa QC: ${v.label_variance_rolls.join(", ")}`,
              v.recorded_by, v.recorded_at && formatDate(v.recorded_at)].filter(Boolean).join(", ")}</span>}
          </span>
        ))}
      </span>
    </div>
  );
}
