/** Tabel pengiriman: klik baris = rincian, nomor pesanan = perjalanan pesanannya. Yang lewat perkiraan tiba ditandai. */
import { useMemo } from "react";
import { formatDateId } from "../../components/KNDatePicker";
import { QcStatusBadge } from "../../components/QcStatusBadge";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";   // FIX-8: lencana status baku
import usePagedRows from "../../hooks/usePagedRows";
import { carrierText, uniqueNos } from "./logisticsApi";
import { openOrderJourney } from "./logisticsDeepLink";

const ORDER = ["prepared", "loaded", "in_transit", "delivered", "completed", "failed"];
export const URUTAN = [
  { key: "", label: "Terbaru dulu" },
  { key: "eta", label: "Perkiraan tiba terdekat" },
  { key: "order_number", label: "Nomor pesanan" },
  { key: "mode_label", label: "Cara kirim" },
  { key: "status", label: "Keadaan" },
];
const nilai = (d, k) => (k === "status" ? ORDER.indexOf(d.status) : k === "eta" ? (d.eta || "9999") : String(d[k] ?? ""));

export default function DeliveryTable({ rows, onOpen, canOpenOrder, urut = "", ...keadaan }) {
  const sorted = useMemo(() => [...rows].sort((a, b) => {
    const k = urut || "number"; const x = nilai(a, k), y = nilai(b, k);
    return (x > y ? 1 : x < y ? -1 : 0) * (urut ? 1 : -1);
  }), [rows, urut]);
  const hal = usePagedRows(sorted, { testId: "logistics-table-pager" });
  return (
    <ResponsiveTable testId="logistics-table" rows={hal.pageRows} rowKey="id" rowTestId={(d) => `logistics-row-${d.id}`} footer={hal.pager} what="pengiriman" onRowClick={(d) => onOpen(d.id)} {...keadaan} columns={[
      { key: "number", header: "Nomor", render: (d) => <b>{d.number}</b> },
      { key: "customer_name", header: "Pelanggan", mobile: "subtitle", lebar: 160 },
      { key: "order_number", header: "Pesanan dan surat jalan", wrap: true, lebar: 180, render: (d) => (
        <span className="inline-flex flex-wrap items-center gap-1">
          {canOpenOrder ? <button type="button" className="link-button" data-testid={`logistics-open-order-${d.id}`} onClick={(e) => { e.stopPropagation(); openOrderJourney(d.order_id); }}>{d.order_number}</button> : d.order_number}
          <QcStatusBadge status={d.qc_status} testId={`logistics-qc-status-${d.id}`} />
          <span className="block w-full text-fs-12 text-kn-text-2">{uniqueNos(d).join(", ")}</span>
        </span>) },
      { key: "carrier", header: "Dibawa oleh", lebar: 190, render: (d) => <>{d.mode_label}<span className="block truncate text-fs-12 text-kn-text-2" title={carrierText(d)}>{carrierText(d)}</span></> },
      { key: "eta", header: "Perkiraan tiba", priority: 1, render: (d) => (d.eta ? <span data-testid={`logistics-eta-${d.id}`} className={d.is_late ? "text-kn-danger-text" : ""}>{formatDateId(d.eta, "dd MMM yyyy")}{d.is_late && <span className="block text-fs-12">terlambat</span>}</span> : null) },
      { key: "position", header: "Posisi terakhir", lebar: 120, render: (d) => d.last_position?.location },
      { key: "photos", header: "Foto", render: (d) => <>{d.photo_counts?.load || 0} muat<span className="block max-lg:inline">{" "}{d.photo_counts?.pod || 0} terima</span></> },
      { key: "status", header: "Keadaan", mobile: "badge", render: (d) => <StatusBadge status={d.status} domain="delivery" label={d.status_label} testId={`logistics-status-${d.id}`} /> },
    ]} />
  );
}
