/**
 * PendingSoTab (F2b) — pesanan yang menunggu stok: kekurangan aktif yang dijanjikan dari barang akan datang (PO maupun
 * pembelian antar-PT, E9.2), perkiraan cukup atau tidaknya, tanggal janji, dan PT yang menjanjikan barangnya.
 * Sumber: GET /api/stock/pending-so. Hanya dibaca.
 */
import { useState } from "react";
import DetailPopup from "../../components/DetailPopup";
import EntityBadge from "../../components/EntityBadge";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import usePagedRows from "../../hooks/usePagedRows";
import { formatDate, formatQty } from "../../utils/formatters";

const PASOKAN = {
  covered: { label: "Perkiraan cukup", tone: "success" },
  partial: { label: "Perkiraan sebagian", tone: "warning" },
  uncovered: { label: "Belum ada pasokan", tone: "danger" },
};
const pasokan = (r) => PASOKAN[r.coverage] || PASOKAN.uncovered;
const kunci = (r) => r.backorder_id || `${r.order_id}-${r.product_id}`;

export default function PendingSoTab({ rows = [], entities = [], loading = false, ...keadaan }) {
  const [buka, setBuka] = useState(null);
  const { pageRows, pager } = usePagedRows(rows, { testId: "pending-so-pager" });
  return (
    <>
      <ResponsiveTable testId="sb-pending" rows={pageRows} rowKey={kunci} rowTestId={(r) => `sb-pending-row-${r.order_id}-${r.product_id}`}
        loading={loading} what="pesanan menunggu" empty="Tidak ada pesanan yang menunggu stok." {...keadaan} footer={pager} onRowClick={setBuka}
        columns={[
          { key: "order_number", header: "Pesanan", mobile: "subtitle", render: (r) => <b className="text-kn-action">{r.order_number || "Tanpa nomor"}</b> },
          { key: "customer_name", header: "Pelanggan", mobile: "title", render: (r) => [r.customer_name, r.customer_city].filter(Boolean).join(", ") },
          { key: "product_name", header: "Barang", lebar: 220, priority: 1 },
          { key: "owner_entity_id", header: "Pemilik", priority: 4, render: (r) => <EntityBadge entityId={r.owner_entity_id} entities={entities} /> },
          { key: "backorder_qty", header: "Menunggu", align: "right", mobile: "amount", render: (r) => <b>{formatQty(r.backorder_qty)} {r.unit}</b> },
          { key: "incoming_total", header: "Akan datang", align: "right", priority: 2, render: (r) => formatQty(r.incoming_total) },
          { key: "coverage", header: "Pasokan", mobile: "badge", render: (r) => <StatusBadge tone={pasokan(r).tone} label={pasokan(r).label} /> },
          { key: "promise_date", header: "Janji", priority: 3, render: (r) => formatDate(r.promise_date) },
        ]} />
      {buka && (
        <DetailPopup open onClose={() => setBuka(null)} title={buka.order_number || "Pesanan tanpa nomor"} testId="sb-pending-rinci" maxWidth="max-w-xl"
          subtitle={[buka.customer_name, buka.customer_city].filter(Boolean).join(", ")}
          badges={<StatusBadge tone={pasokan(buka).tone} label={pasokan(buka).label} />}>
          <dl className="grid gap-2 text-fs-14">
            {[["Barang", `${buka.product_name} (${buka.sku})`], ["Menunggu", `${formatQty(buka.backorder_qty)} ${buka.unit}`],
              ["Perkiraan akan datang", `${formatQty(buka.incoming_total)} ${buka.unit}, tidak dijamin`],
              buka.uncovered_qty > 0 && ["Masih kurang", `${formatQty(buka.uncovered_qty)} ${buka.unit}`],
              ["Tanggal janji", formatDate(buka.promise_date)]].filter(Boolean).map(([l, v]) => (
                <div key={l} className="flex justify-between gap-4"><dt className="text-kn-text-2">{l}</dt><dd className="text-right font-semibold">{v}</dd></div>
            ))}
          </dl>
          {buka.incoming_claimed_by_older > 0 && (
            <p data-testid={`sb-pending-claimed-${buka.order_id}-${buka.product_id}`} className="mt-3 text-fs-13 text-kn-warning-text">
              {formatQty(buka.incoming_claimed_by_older)} dari {formatQty(buka.incoming_total_all)} sudah diperkirakan untuk pesanan yang lebih lama.
            </p>
          )}
          {/* E9.2 — sebut PT yang menjanjikan barangnya, supaya tidak ada permintaan beli kedua untuk barang yang sudah di jalan. */}
          {(buka.interco_promises || []).map((ic) => (
            <p key={ic.interco_id} data-testid={`sb-pending-interco-${buka.order_id}-${ic.interco_id}`} className="mt-3 text-fs-13">
              {formatQty(ic.qty)} {buka.unit} dari {ic.from_entity_name || "PT lain"} lewat {ic.interco_number}.
            </p>
          ))}
        </DetailPopup>
      )}
    </>
  );
}
