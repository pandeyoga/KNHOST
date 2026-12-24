/**
 * FASE G-7 — tabel daftar kontrabon: satu baris menjawab "pemasok siapa · berapa faktur · nilai bersih · sisa · sudah
 * sampai mana". G7-L4: tabel baku satu baris teks; sisa hari ditulis di kolomnya sendiri ("Batas proses").
 */
import PaginationBar from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { SupplierCardLink } from "../../finance/cards/partyCards";
import { Angka, useHalaman } from "../../finance/tabelUang";
import { STATUS_TAMPIL, fmtDate, pendingExceptions, slaText } from "./contraBonApi";

const CSV = [
  { key: "number", header: "Nomor" }, { key: "cycle_date", header: "Tanggal", type: "date" }, { key: "supplier_name", header: "Pemasok" },
  { header: "Jumlah faktur", type: "int", get: (cb) => (cb.bills || []).length },
  { header: "Potongan", type: "num", get: (cb) => cb.totals?.deductions_total }, { header: "Nilai bersih", type: "num", get: (cb) => cb.totals?.net_payable },
  { header: "Sisa", type: "num", get: (cb) => cb.totals?.outstanding }, { header: "Status", get: (cb) => cb.status_label || cb.status },
  { header: "Batas proses", get: slaText }, { header: "Rencana bayar", type: "date", get: (cb) => cb.schedule?.planned_payment_date },
];

export default function ContraBonListTable({ rows, loading, activeId, onOpen, perms = {}, filtered = false, onReset }) {
  const h = useHalaman(rows);
  return (
    <ResponsiveTable testId="cb-list-table" rows={h.pageRows} rowTestId={(cb) => `cb-row-${cb.id}`} loading={loading} what="kontrabon"
      onRowClick={onOpen} activeKey={activeId} filtered={filtered} onReset={onReset} cardFields={3}
      empty={filtered ? "Tidak ada kontrabon pada saringan ini."
        : "Belum ada kontrabon. Buat saat pemasok datang menukar faktur: banyak faktur jadi satu tanda terima dan satu pembayaran."}
      columns={[
        { key: "number", header: "Nomor", mobile: "subtitle", render: (cb) => <b className="font-semibold">{cb.number}</b> },
        { key: "cycle_date", header: "Tanggal", priority: 4, render: (cb) => fmtDate(cb.cycle_date) },
        // MN-T3 — nama pemasok membuka kartu pemasok
        { key: "supplier_name", header: "Pemasok", mobile: "title", lebar: 230, render: (cb) => (
          <SupplierCardLink id={cb.supplier_id} name={cb.supplier_name} perms={perms} testId={`cb-supplier-card-${cb.id}`} />) },
        { key: "bills", header: "Faktur", priority: 2, render: (cb) => {
          const selisih = pendingExceptions(cb).length;
          return <>{(cb.bills || []).length}{selisih ? <span className="ml-1 text-kn-warning-text">({selisih} selisih)</span> : null}</>;
        } },
        { key: "status", header: "Status", mobile: "badge", render: (cb) => (
          <StatusBadge status={cb.status} {...STATUS_TAMPIL[cb.status]} label={cb.status_label || cb.status} testId={`cb-status-${cb.id}`} />) },
        { key: "sla", header: "Batas proses", priority: 1,
          render: (cb) => <span className={cb.sla?.overdue ? "font-semibold text-kn-danger-text" : ""} data-testid={`cb-sla-${cb.id}`}>{slaText(cb)}</span> },
        { key: "schedule", header: "Rencana bayar", priority: 3,
          render: (cb) => (cb.schedule?.planned_payment_date ? fmtDate(cb.schedule.planned_payment_date) : "") },
        { key: "net", header: "Nilai bersih (Rp)", align: "right", priority: 1, render: (cb) => <Angka v={cb.totals?.net_payable} /> },
        { key: "outstanding", header: "Sisa (Rp)", align: "right", mobile: "amount", render: (cb) => <Angka v={cb.totals?.outstanding} tebal /> },
      ]}
      footer={rows.length > 0 ? (
        <PaginationBar {...h.bar} testId="contrabon-pager" label="kontrabon" exportConfig={{ columns: CSV, ...h.unduh, filename: "kontrabon" }} />
      ) : null} />
  );
}
