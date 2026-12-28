/** Papan tim: kunjungan tiap sales dalam seminggu dibanding target, tindak lanjut terlambat, dan prospek diam. Klik = rencananya. */
import MetricRow from "../../components/MetricRow";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import ListToolbar from "../../components/ListToolbar";
import { PilihMinggu } from "./RencanaMinggu";
import { formatDecimal } from "../../utils/formatters";

export default function PapanTim({ d, galat, onRetry, week, onWeek, onPilih, awalan }) {
  const t = d?.totals || {};
  const kolom = [
    { key: "sales_name", header: "Sales", mobile: "title" },
    { key: "planned", header: "Direncanakan", align: "right", priority: 1 },
    { key: "done", header: "Selesai", align: "right", mobile: "amount", render: (r) => (r.target > 0 ? `${r.done} dari ${r.target}` : r.done) },
    { key: "percent", header: "Capaian", align: "right", render: (r) => (r.percent == null ? "—" : `${formatDecimal(r.percent)}%`), priority: 0 },
    { key: "with_order", header: "Berbuah pesanan", align: "right", priority: 2 },
    { key: "far", header: "Jauh dari toko", align: "right", priority: 5 },
    { key: "follow_up_late", header: "Tindak lanjut terlambat", align: "right", priority: 3, render: (r) => (r.follow_up_late ? <StatusBadge tone="danger" label={String(r.follow_up_late)} /> : 0) },
    { key: "leads_silent", header: "Prospek diam", align: "right", priority: 4, render: (r) => (r.leads_silent ? <StatusBadge tone="warning" label={String(r.leads_silent)} /> : 0) },
  ];
  const target = (d?.target || 0) * (d?.rows || []).length;
  return (
    <div className="space-y-3">
      <MetricRow testId={`${awalan}-tim-angka`} items={[
        { label: "Kunjungan selesai", value: t.done || 0, hint: target ? `Target tim ${target}` : "Target belum diatur" },
        { label: "Berbuah pesanan", value: t.with_order || 0 },
        { label: "Tindak lanjut terlambat", value: t.follow_up_late || 0 },
        { label: "Prospek diam", value: t.leads_silent || 0 },
      ]} />
      <ListToolbar className="!mb-0" count={d ? `${(d.rows || []).length} sales` : ""}><PilihMinggu week={week} onUbah={onWeek} testId={`${awalan}-tim-minggu`} /></ListToolbar>
      <ResponsiveTable testId={`${awalan}-tim`} columns={kolom} rows={d?.rows || []} rowKey="sales_id" what="sales" loading={!d && !galat} error={galat} onRetry={onRetry}
        onRowClick={onPilih} empty="Belum ada sales di PT ini." />
    </div>
  );
}
