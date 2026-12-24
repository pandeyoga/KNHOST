/**
 * POListTable — daftar Pesanan Pembelian. Satu baris teks, satu status; tagihan, gudang, sales, warna, dan keterangan ada di
 * jendela rinciannya, begitu juga tahap pengerjaannya (saringan Tahap ada di bilah; Papan PO per Lini digabung ke sini, G7-L2).
 */
import QtyDual from "../../../components/QtyDual";
import ResponsiveTable from "../../../components/ResponsiveTable";
import { formatCurrency, formatDateShort, formatQty } from "../../../utils/formatters";
import { Samping } from "../../purchasing/daftarBagian";
import { getStatusBadge, lateState } from "./poUtils";
import { receiptVarianceSummary } from "./POReceiptVariancePanel";

const barangDari = (po) => {
  const n = [...new Set((po.items || []).map((i) => i.product_name || i.sku).filter(Boolean))];
  return n.length > 1 ? `${n[0]} +${n.length - 1} lainnya` : n[0] || "—";
};
/** Satuan campuran tidak dijumlah: yang tampil hanya angkanya bila semua baris bersatuan sama. */
const satuanDari = (po) => { const u = [...new Set((po.items || []).map((i) => i.unit).filter(Boolean))]; return u.length === 1 ? u[0] : ""; };
const jumlahkan = (po, f) => (po.items || []).reduce((s, i) => s + Number(i[f] || 0), 0);

const COLUMNS = [
  { key: "po_number", header: "Nomor", mobile: "title", lebar: 140,
    render: (po) => <span data-testid={`po-number-${po.id}`} className="font-semibold text-kn-action">{po.po_number}</span> },
  { key: "supplier", header: "Pemasok", mobile: "subtitle", lebar: 150,
    render: (po) => <span data-testid={`po-supplier-${po.id}`}>{po.supplier_name || "—"}</span> },
  { key: "barang", header: "Barang", priority: 1, lebar: 150, render: barangDari },
  { key: "terima", header: "Diterima", align: "right", priority: 3,
    render: (po) => {
      const selisih = receiptVarianceSummary(po.receipt_variances);
      return (
        <span data-testid={`po-terima-${po.id}`}>
          <QtyDual rolls={po.papan?.received_rolls} measure={jumlahkan(po, "received_qty")} unit={satuanDari(po)} />
          {/* Oranye = penerimaan selisih dari pesanan; angkanya di jendela rincian. */}
          <span title={selisih ? `Selisih ${selisih.label}` : undefined}><Samping perlu={Boolean(selisih)} testId={`po-qty-${po.id}`}>dari {formatQty(jumlahkan(po, "quantity"))}</Samping></span>
        </span>
      );
    } },
  { key: "total", header: "Total", align: "right", mobile: "amount",
    render: (po) => <span className="font-semibold" data-testid={`po-total-${po.id}`}>{formatCurrency(po.grand_total ?? po.total_amount)}</span> },
  { key: "eta", header: "Perkiraan tiba", priority: 2,
    render: (po) => {
      const telat = lateState(po);
      return (
        <span>{po.expected_delivery_date ? formatDateShort(po.expected_delivery_date) : "—"}
          {telat && <span data-testid={`po-row-late-${po.id}`} className="ml-1.5 text-fs-12 text-kn-danger-text">telat {telat.days} hari</span>}
        </span>
      );
    } },
  { key: "status", header: "Status", mobile: "badge", render: (po) => getStatusBadge(po.status) },
];

export default function POListTable({ rows = [], onOpen, selectedId, footer, ...keadaan }) {
  return (
    <ResponsiveTable testId="po-list" what="pesanan pembelian" rows={rows} rowKey="id" columns={COLUMNS} activeKey={selectedId}
      onRowClick={(po) => onOpen?.(po.id)} rowTestId={(po) => `po-card-${po.id}`} footer={footer} {...keadaan} />
  );
}
