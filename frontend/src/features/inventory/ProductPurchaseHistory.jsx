/**
 * ProductPurchaseHistory (S#2026-07-21) — "Kartu Asal Produk".
 * Riwayat pembelian per event penerimaan: tanggal, supplier, PO, invoice, lot,
 * qty diterima/tersisa, harga rata-rata, jumlah roll. Untuk tracking asal barang.
 * Sumber: GET /api/products/{id}/purchase-history
 */
import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import LoadingLine from "../../components/LoadingLine";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { formatDate, formatQty, formatCurrency } from "../../utils/formatters";

function rp(v) {
  const n = Number(v || 0);
  return n ? formatCurrency(n) : "—";   // 23 Okt — dulu tanpa batas desimal
}

export default function ProductPurchaseHistory({ productId, ownerEntityId }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState("");
  const [open, setOpen] = useState(null);

  useEffect(() => {
    let alive = true;
    (async () => {
      setLoading(true); setErr("");
      try {
        const params = {};
        if (ownerEntityId && ownerEntityId !== "all") params.entity_id = ownerEntityId;
        const r = await axios.get(`${API}/products/${productId}/purchase-history`, { params });
        if (alive) setData(r.data);
      } catch (e) {
        if (alive) setErr(e.response?.data?.detail || "Gagal memuat kartu asal.");
      } finally {
        if (alive) setLoading(false);
      }
    })();
    return () => { alive = false; };
  }, [productId, ownerEntityId]);

  if (loading) return <LoadingLine testId="pph-loading" text="Memuat riwayat pembelian…" />;
  if (err) return <ErrorNotice message={err} testId="pph-error" />;
  if (!data) return null;

  const s = data.summary || {};
  return (
    <section data-testid={`product-purchase-history-${productId}`} className="border-t border-kn-divider pt-4">
      <h4 className="mb-1 text-fs-14 font-bold">Riwayat pembelian</h4>
      <p className="mb-2 text-fs-13 text-kn-text-2">
        Diterima {formatQty(s.total_received)}, tersisa {formatQty(s.total_remaining)}, dari {s.event_count ?? 0} penerimaan dan {s.supplier_count ?? 0} pemasok.
      </p>
      <ResponsiveTable testId="pph" rows={data.events || []} rowKey={(e, i) => i} rowTestId={(e, i) => `pph-event-${i}`}
        empty="Belum ada riwayat penerimaan untuk barang ini." onRowClick={setOpen}
        columns={[
          { key: "date", header: "Tanggal", mobile: "subtitle", render: (e) => formatDate(e.date) },
          { key: "supplier_name", header: "Pemasok", mobile: "title", lebar: 200 },
          { key: "po_number", header: "PO" },
          { key: "supplier_invoice_no", header: "Faktur", render: (e) => e.supplier_invoice_no || <span className="text-kn-text-2">Belum ditagih</span> },
          { key: "lot", header: "Lot" },
          { key: "qty_received", header: "Diterima", align: "right", mobile: "amount", render: (e) => formatQty(e.qty_received) },
          { key: "qty_remaining", header: "Sisa", align: "right", render: (e) => formatQty(e.qty_remaining) },
          { key: "avg_unit_cost", header: "Harga", align: "right", render: (e) => rp(e.avg_unit_cost) },
          { key: "roll_count", header: "Roll", align: "right" },
        ]} />
      {open && (
        <DetailPopup open onClose={() => setOpen(null)} testId="pph-rolls" maxWidth="max-w-xl"
          title={open.po_number || "Penerimaan"} subtitle={[open.supplier_name, formatDate(open.date), open.lot && `lot ${open.lot}`].filter(Boolean).join(" · ")}>
          <ResponsiveTable testId="pph-roll" rows={open.rolls || []} rowKey="roll_id" empty="Tidak ada roll." columns={[
            { key: "roll_no", header: "Roll", mobile: "title", render: (r) => r.roll_no || "Tanpa nomor" },
            { key: "grade", header: "Grade" },
            { key: "qty_received", header: "Diterima", align: "right", render: (r) => formatQty(r.qty_received) },
            { key: "qty_remaining", header: "Sisa", align: "right", mobile: "amount", render: (r) => formatQty(r.qty_remaining) },
            { key: "status", header: "Status", mobile: "badge", render: (r) => <StatusBadge domain="roll" status={r.status} /> },
          ]} />
        </DetailPopup>
      )}
    </section>
  );
}
