/** Kolom berkas Unduh daftar pembelian. Satu tempat: berkas dari komputer dan HP isinya sama. */
import { qtyDualCsvColumns } from "../../utils/qtyDualCsv";
import { domainLabels } from "../../utils/statusVocab";
import { billingState, lateState, PO_PAYMENT_LABEL } from "../admin/po/poUtils";
import { SOURCE_LABEL } from "./prConstants";

export const sumberPR = (pr) => SOURCE_LABEL[pr.source] || String(pr.source || "—").replace(/_/g, " ");
export const KOLOM_UNDUH_PR = [
  { key: "number", header: "Nomor" }, { header: "Barang", get: (r) => (r.items || []).map((i) => i.product_name).join("; ") },
  { key: "warehouse_name", header: "Gudang" }, { header: "Sumber", get: sumberPR }, { key: "created_by", header: "Peminta" },
  { key: "needed_by_date", header: "Dibutuhkan", type: "date" }, { key: "total_est_amount", header: "Perkiraan", type: "money" },
  { header: "Status", get: (r) => domainLabels("purchase_requisition")[r.status] || r.status }, { key: "po_number", header: "Nomor PO" },
];

export const KOLOM_UNDUH_PO = [
  { key: "po_number", header: "Nomor PO" },
  { header: "Tanggal", type: "date", get: (r) => r.order_date || r.created_at },
  { key: "supplier_name", header: "Pemasok" },
  { key: "warehouse_name", header: "Gudang" },
  { header: "Jumlah barang", type: "int", get: (r) => r.items?.length || 0 },
  // FASE U — dua satuan, DUA pasang: yang DIPESAN (diketik saat memesan) dan yang
  // benar-benar DITERIMA (turunan dari roll yang lahir di gudang). Dipisah supaya
  // selisihnya terlihat di lembar kerja tanpa harus membuka dokumennya satu-satu.
  ...qtyDualCsvColumns({ rollHeader: "Roll Dipesan", measureHeader: "Jumlah Dipesan" }),
  ...qtyDualCsvColumns({ rollField: "received_rolls", rollHeader: "Roll Diterima",
    measureHeader: "Jumlah Diterima", measureFields: ["received_qty"] }),
  { header: "Total", type: "num", get: (r) => Number(r.grand_total ?? r.total_amount ?? 0) },
  { key: "status", header: "Status" },
  { header: "Status Tagihan", get: (r) => billingState(r)?.label || "" },
  { header: "Status Bayar", get: (r) => PO_PAYMENT_LABEL[r.payment_status] || "" },
  { header: "Tahap Berjalan", get: (r) => r.papan?.current_stage?.label || "" },
  { header: "Tahap Selesai", get: (r) => (r.papan?.stages || []).filter((s) => s.status === "done").map((s) => s.label).join(" · ") },
  { header: "Barang", get: (r) => r.papan?.items_label || "" },
  { header: "Warna", get: (r) => r.papan?.colors || "" },
  { header: "Sales", get: (r) => r.papan?.sales_name || "" },
  { header: "No Pesanan", get: (r) => (r.papan?.so_numbers || []).join(" · ") },
  { header: "No Permintaan", get: (r) => r.papan?.pr_number || "" },
  { header: "Barang Masuk", type: "date", get: (r) => r.papan?.first_receipt_at },
  { key: "notes", header: "Keterangan" },
  { header: "Tgl Kirim Diharap", get: (r) => String(r.expected_delivery_date || "").slice(0, 10) },
  { header: "Telat (hari)", type: "int", get: (r) => lateState(r)?.days || "" },
];

export const KOLOM_UNDUH_ORDER_MAKLOON = [
  { key: "mko_number", header: "Nomor" }, { key: "mitra_kini", header: "Mitra" }, { key: "material_name", header: "Bahan" },
  { key: "material_qty", header: "Jumlah bahan", type: "num" }, { key: "material_unit", header: "Satuan bahan" }, { key: "final_output_name", header: "Hasil" },
  { header: "Langkah", get: (r) => (r.steps || []).map((x) => x.process_label || x.process_type).filter(Boolean).join("; ") },
  { header: "PO bahan", get: (r) => r.po_number || (r.po_bahan_belum ? "belum dibuat" : "") },
  { key: "tenggat", header: "Tenggat", type: "date" }, { header: "Status", get: (r) => domainLabels("makloon_order")[r.status] || r.status },
];
