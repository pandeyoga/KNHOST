/**
 * PK-32 (K-14) — bagian **Tagihan tambahan** di rincian pesanan: baris tagihan dari nota debit amandemen
 * (`extra_billing_lines`). Kolom Nota Debit · Keterangan · Nilai · Jatuh tempo; total tagihan = nilai tagihan
 * (grand total + tagihan tambahan). Tidak tampil bila pesanan tidak punya tagihan tambahan.
 */
import ResponsiveTable from "../../components/ResponsiveTable";
import { formatCurrency } from "../../utils/formatters";
import { billingTotal, extraBillingLines, extraBillingTotal } from "../../utils/orderBilling";

function tanggal(iso) {
  if (!iso) return "—";
  const [y, m, d] = String(iso).slice(0, 10).split("-");
  return y && m && d ? `${d}/${m}/${y}` : String(iso);
}

const KOLOM = [
  { key: "nota", header: "Nota Debit", mobile: "title", render: (x) => x.debit_note_number },
  { key: "ket", header: "Keterangan", wrap: true, mobileWrap: true, render: (x) => x.description },
  { key: "nilai", header: "Nilai", align: "right", mobile: "amount", render: (x) => formatCurrency(x.gross) },
  { key: "tempo", header: "Jatuh tempo", mobile: "subtitle", render: (x) => tanggal(x.due_date) },
];

export default function OrderExtraBilling({ order }) {
  const rows = extraBillingLines(order);
  if (!rows.length) return null;
  return (
    <section className="section-card" data-testid="order-extra-billing">
      <div className="section-head">
        <h3>Tagihan tambahan</h3>
      </div>
      <div className="section-body space-y-2">
        <ResponsiveTable testId="order-extra-billing-tabel" columns={KOLOM} rows={rows} rowKey={(x) => x.id || x.debit_note_id} rowTestId={(x) => `order-extra-billing-row-${x.debit_note_id}`} what="tagihan" />
        <div className="flex flex-wrap items-center justify-between gap-2 text-fs-13">
          <span className="text-kn-text-2">Tagihan tambahan {formatCurrency(extraBillingTotal(order))}</span>
          <span className="font-bold text-kn-text" data-testid="order-extra-billing-total">
            Total tagihan {formatCurrency(billingTotal(order))}
          </span>
        </div>
      </div>
    </section>
  );
}
