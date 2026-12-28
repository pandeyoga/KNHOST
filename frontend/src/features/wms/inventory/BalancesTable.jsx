/**
 * BalancesTable — saldo stok di atas `ResponsiveTable` baku. Keadaannya lencana dari server (`state`, satu aturan dengan layar stok lain).
 * Kolom "Lainnya" = Fisik − Dipesan − Tersedia (definisi Tersedia: K-04); ditekan membuka rinciannya (`RincianLainnya`).
 */
import { useState } from "react";
import LencanaStok from "@/components/LencanaStok";
import RincianLainnya, { lainnya } from "./RincianLainnya";
import { formatQty } from "./inventoryConstants";

import ResponsiveTable from "@/components/ResponsiveTable";
import usePagedRows from "@/hooks/usePagedRows";

const kolom = (buka) => [
  { key: "sku", header: "SKU", mobile: "subtitle", lebar: 200, render: (b) => <span className="font-bold text-kn-action">{b.sku}</span> },
  { key: "product_name", header: "Produk", mobile: "title", lebar: 250, render: (b) => {
    // FASE SL — alias pemasok (kode & nama versi pabrik)
    const pabrik = (b.supplier_codes || []).map((c) => `${c.supplier_sku}${c.supplier_item_name ? ` — ${c.supplier_item_name}` : ""}`).join(" · ");
    return (
      <span title={pabrik ? `${b.product_name} · pabrik: ${pabrik}` : b.product_name}>{b.product_name}
        {pabrik && <span className="ml-1.5 text-kn-text-2" data-testid={`balance-supplier-alias-${b.id}`}>pabrik: {pabrik}</span>}
      </span>
    );
  } },
  { key: "warehouse_name", header: "Gudang", priority: 1, lebar: 150, render: (b) => <span title={b.warehouse_city || undefined}>{b.warehouse_name}</span> },
  { key: "on_hand_qty", header: "Fisik", align: "right", mobile: "amount", render: (b) => <b>{formatQty(b.on_hand_qty)} {b.base_unit || "meter"}</b> },
  { key: "on_hand_roll_count", header: "Roll", align: "right", priority: 5,
    render: (b) => <span data-testid={`balance-onhand-rolls-${b.id}`}>{b.on_hand_roll_count || 0}</span> },
  { key: "reserved_qty", header: "Dipesan", align: "right", priority: 3, render: (b) => formatQty(b.reserved_qty) },
  { key: "available_qty", header: "Tersedia", align: "right", priority: 0, render: (b) => (
    <span title={`${b.roll_count || 0} roll tersedia`} data-testid={`balance-avail-rolls-${b.id}`}><b>{formatQty(b.available_qty)}</b></span>) },
  { key: "other", header: "Lainnya", align: "right", priority: 1, render: (b) => <span data-testid={`balance-other-${b.id}`}>{lainnya(b) > 0.005 ? (
    <button type="button" className="link-button tabular-nums" aria-label={`Rincian ${formatQty(lainnya(b))} ${b.base_unit || ""} yang tidak tersedia`}
      data-testid={`balance-other-buka-${b.id}`} onClick={(e) => { e.stopPropagation(); buka(b); }}>{formatQty(lainnya(b))}</button>) : "0"}</span> },
  { key: "owner_entity_name", header: "Pemilik", priority: 6 },
  { key: "status", header: "Status", mobile: "badge", render: (b) => <LencanaStok keadaan={b.state} /> },
];

/** Saldo stok per produk × gudang × pemilik; klik baris = Kartu Stok segmen itu. */
export default function BalancesTable({ loading, error = null, filtered = false, onRetry, onReset, rows = [], selectedRow, onRowClick }) {
  const [rinci, setRinci] = useState(null);
  const { pageRows, pager } = usePagedRows(rows, { pageSize: 20, testId: "balances-table-pager" });
  return (
    <>
    <ResponsiveTable testId="balances-table" columns={kolom(setRinci)} rows={pageRows} loading={loading} error={error} filtered={filtered}
      onRetry={onRetry} onReset={onReset} what="data stok" empty="Belum ada stok." rowTestId={(b) => `balance-row-${b.id}`}
      onRowClick={onRowClick} activeKey={selectedRow?.id} footer={rows.length > 20 ? pager : null} />
    <RincianLainnya saldo={rinci} onClose={() => setRinci(null)} />
    </>
  );
}
