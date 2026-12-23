// PaymentBadge — SATU kamus status bayar untuk daftar, panel ringkas, dan detail SO.
// Tiga keadaan: Lunas · Bayar sebagian (opsional dengan sisa) · Belum bayar. Bentuknya `StatusBadge`.
// `teks` = tulisan biasa tanpa pil, untuk kolom "Pembayaran" di daftar (satu lencana per baris: tahapnya).
// Dulu `partial` jatuh ke "Belum bayar" (bohong) atau tampil mentah "partial" (Inggris).
import StatusBadge from "./StatusBadge";
import { NOMINAL_MASK, formatCurrency, isMasked } from "../utils/formatters";
import { billingTotal } from "../utils/orderBilling";   // PK-32 — nilai tagihan (+ tagihan tambahan nota debit)

export default function PaymentBadge({ order, showRemaining = false, teks = false, className = "", testId = "payment-badge" }) {
  const ps = String(order?.payment_status || "").toLowerCase();
  // Tinjauan akhir G3 (M-7) — nominal tersamar untuk peran pembaca: status dibaca dari `payment_status` (bukan angka),
  // sisa ditulis "Rp ••••" (dulu NaN → teks sisa hilang).
  const masked = [order?.paid_total, order?.grand_total, order?.total_amount].some(isMasked);
  const paid = masked ? 0 : Number(order?.paid_total || 0);
  const grand = masked ? 0 : billingTotal(order);
  const partial = ps === "partial" || (ps !== "paid" && paid > 0);
  const remaining = masked ? NOMINAL_MASK : Math.max(grand - paid, 0);

  if (teks) {
    const [tulisan, warna] = ps === "paid" ? ["Lunas", "text-kn-success-text"]
      : partial ? [masked || remaining > 0 ? `Sisa ${formatCurrency(remaining)}` : "Bayar sebagian", "text-kn-warning-text"]
        : ["Belum bayar", "text-kn-text-2"];
    return <span data-testid={testId} data-status={ps === "paid" ? "paid" : partial ? "partial" : "unpaid"} className={`${warna} ${className}`.trim()}>{tulisan}</span>;
  }
  if (ps === "paid") return <StatusBadge domain="payment" status="paid" testId={testId} className={className} />;
  if (partial) {
    // Lencana hanya "Bayar sebagian"; sisanya teks biasa di samping (satu baris, tidak masuk ke dalam pil).
    return (
      <span data-testid={testId} className={`inline-flex items-center gap-1.5 whitespace-nowrap ${className}`}>
        <StatusBadge domain="payment" status="partial" />
        {showRemaining && (masked || remaining > 0) && (
          <span className="text-fs-12 text-kn-warning-text">sisa {formatCurrency(remaining)}</span>
        )}
      </span>
    );
  }
  return <StatusBadge domain="payment" status="unpaid" testId={testId} className={className} />;
}
