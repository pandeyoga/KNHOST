/**
 * AmendmentChangeList — FASE G-1 · daftar "dari → menjadi" yang bisa dibaca orang.
 *
 * Bentuk `changes[]` identik di pratinjau maupun dokumen amandemen tersimpan:
 *   { product_id, product_name, field, label, from, to }
 * Nilai uang diformat sebagai uang, persen sebagai persen, jumlah sebagai qty —
 * supaya penyetuju tidak perlu menebak satuan angka yang sedang ia putuskan.
 */
import { ArrowRight } from "lucide-react";
import { formatCurrency, formatQty } from "../../../utils/formatters";
import { FIELD_LABEL } from "./amendmentApi";

function renderValue(field, value, unit = "") {
  if (typeof value === "string" && value.trim() !== "" && Number.isNaN(Number(value))) return value;
  const n = Number(value || 0);
  if (field === "price") return formatCurrency(n);
  if (field === "discount_percent" || field === "order_discount_percent") return `${formatQty(n)}%`;
  return unit ? `${formatQty(n)} ${unit}` : formatQty(n);
}

// UAT 24 Okt (audit UI tahap 2) — G1-17: keputusan pemenuhan dicatat sebagai "Kekurangan → 1.35 · KSC/IC-…" (teks vs
// angka tanpa satuan, dicoret). Dibaca sebagai satu kalimat: "Kekurangan dipenuhi 1,35 yard · KSC/IC-…".
function fulfillmentText(to, unit = "") {
  const [head, ...rest] = String(to ?? "").split(" · ");
  const n = Number(head);
  const qty = head.trim() !== "" && !Number.isNaN(n) ? `${formatQty(n)}${unit ? ` ${unit}` : ""}` : head;
  return [qty, ...rest].filter(Boolean).join(" · ");
}

export default function AmendmentChangeList({ changes = [], testId = "amd-changes" }) {
  if (!changes.length) {
    return (
      <p data-testid={`${testId}-empty`} className="text-fs-12 text-kn-text-2">
        Belum ada perubahan yang diusulkan.
      </p>
    );
  }
  return (
    <div data-testid={testId}>
      <p className="field-label">Rincian perubahan ({changes.length})</p>
      {changes.map((c, i) => (
        <div key={`${c.product_id || "order"}-${c.field}-${i}`}
          data-testid={`${testId}-row-${i}`}
          className="border-b border-kn-divider py-2 last:border-0">
          <p className="text-fs-14 font-semibold">{c.product_name || "Pesanan"}</p>
          {c.field === "fulfillment" ? (
            <div className="flex flex-wrap items-center gap-1.5 text-fs-14" data-testid={`${testId}-fulfillment-${i}`}>
              <span className="text-kn-text-2">{c.label || "Pemenuhan"}:</span>
              <span className="text-kn-text">{c.from || "Kekurangan"} dipenuhi</span>
              <span className="tabular-nums font-bold text-kn-action">{fulfillmentText(c.to, c.unit)}</span>
            </div>
          ) : (
            <div className="flex flex-wrap items-center gap-1.5 text-fs-14">
              <span className="text-kn-text-2">{c.label || FIELD_LABEL[c.field] || c.field}</span>
              <span className="tabular-nums text-kn-text-2 line-through">{renderValue(c.field, c.from, c.unit)}</span>
              <ArrowRight size={10} className="text-kn-action shrink-0" />
              <span className="tabular-nums font-bold text-kn-action">{renderValue(c.field, c.to, c.unit)}</span>
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
