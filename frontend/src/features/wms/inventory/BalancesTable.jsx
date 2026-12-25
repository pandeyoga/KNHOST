/** BalancesTable — saldo stok di atas `ResponsiveTable` baku (stok rendah/habis = lencana, bukan baris berwarna). */
import { formatQty, stockStatus, STATUS_BADGE } from "./inventoryConstants";

import ResponsiveTable from "@/components/ResponsiveTable";
import usePagedRows from "@/hooks/usePagedRows";

// UAT 24 Okt (audit UI tahap 2) — "STOK FISIK 562 · DIPESAN 8 · TERSEDIA 4" tak bisa dicocokkan: sisanya (terikat SO
// yang sudah dikonfirmasi, diambil/dikemas, ditahan QC, karantina, diblokir, rusak, WIP, makloon) tidak punya kolom.
// Kolom "Lainnya" = Fisik − Dipesan − Tersedia dengan rincian di tooltip. Definisi "Tersedia" TIDAK diubah (K-04).
const OTHER_BUCKETS = [
  ["committed_qty", "terikat pesanan (dikonfirmasi)"], ["picked_qty", "sudah diambil"], ["packed_qty", "sudah dikemas"],
  ["hold_qty", "ditahan"], ["quarantine_qty", "karantina"], ["blocked_qty", "diblokir"], ["damaged_qty", "rusak"],
  ["wip_qty", "dalam proses"], ["subcon_qty", "di makloon"],
];
const otherOf = (b) => Math.max(0, (Number(b.on_hand_qty) || 0) - (Number(b.reserved_qty) || 0) - (Number(b.available_qty) || 0));
const otherTitle = (b) => {
  const parts = OTHER_BUCKETS.filter(([k]) => Number(b[k]) > 0).map(([k, l]) => `${formatQty(b[k])} ${l}`);
  return `Fisik ${formatQty(b.on_hand_qty)} = Dipesan ${formatQty(b.reserved_qty)} + Tersedia ${formatQty(b.available_qty)} + Lainnya ${formatQty(otherOf(b))}${parts.length ? ` (${parts.join(", ")})` : ""}`;
};

const KOLOM = [
  { key: "sku", header: "SKU", mobile: "subtitle", lebar: 200, render: (b) => <span className="font-bold text-kn-action">{b.sku}</span> },
  { key: "product_name", header: "Produk", mobile: "title", lebar: 210, render: (b) => {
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
  { key: "available_qty", header: "Tersedia", align: "right", priority: 2, render: (b) => (
    <span title={`${b.roll_count || 0} roll tersedia`} data-testid={`balance-avail-rolls-${b.id}`}><b>{formatQty(b.available_qty)}</b></span>) },
  { key: "other", align: "right", priority: 4, mobileLabel: "Lainnya",
    header: <span title="Terikat pesanan dikonfirmasi, diambil/dikemas, ditahan QC, karantina, diblokir, rusak, dalam proses, di makloon">Lainnya</span>,
    render: (b) => <span title={otherTitle(b)} data-testid={`balance-other-${b.id}`}>{otherOf(b) > 0.005 ? formatQty(otherOf(b)) : "0"}</span> },
  { key: "owner_entity_name", header: "Pemilik", priority: 6 },
  { key: "status", header: "Status", mobile: "badge", render: (b) => STATUS_BADGE[stockStatus(b)] },
];

/** Saldo stok per produk × gudang × pemilik; klik baris = Kartu Stok segmen itu. */
export default function BalancesTable({ loading, error = null, filtered = false, onRetry, onReset, rows = [], selectedRow, onRowClick }) {
  const { pageRows, pager } = usePagedRows(rows, { pageSize: 20, testId: "balances-table-pager" });
  return (
    <ResponsiveTable testId="balances-table" columns={KOLOM} rows={pageRows} loading={loading} error={error} filtered={filtered}
      onRetry={onRetry} onReset={onReset} what="data stok" empty="Belum ada stok." rowTestId={(b) => `balance-row-${b.id}`}
      onRowClick={onRowClick} activeKey={selectedRow?.id} footer={rows.length > 20 ? pager : null} />
  );
}
