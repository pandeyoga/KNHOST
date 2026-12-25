/**
 * LotRecallPanel (FASE C · keputusan pemilik 5d) — dampak penarikan satu lot: seluruh roll (termasuk lot turunannya), pesanan,
 * pengiriman, dan pelanggan beserta kontaknya. Hanya laporan, tidak mengubah data.
 */
import LoadingLine from "../../../components/LoadingLine";
import MetricRow from "../../../components/MetricRow";
import ResponsiveTable from "../../../components/ResponsiveTable";
import { formatQty } from "../../../utils/formatters";
import { shortDate } from "./lotApi";
import { docStatusLabel } from "../../../utils/docStatus";
import { STAGE_META, getSubStatus, subStatusLabel } from "../../../utils/soStatus";

// Fase 4 · R8 — `sub_status` berupa LARIK; tanpa larik dari server → label tahap (jangan diturunkan dari data yang ringkas).
const orderStatusText = (o) => (Array.isArray(o.sub_status) ? getSubStatus(o).map(subStatusLabel).filter(Boolean).join(", ") : "")
  || STAGE_META[o.status]?.label || docStatusLabel(o.status) || "Tidak diketahui";
const Judul = ({ children }) => <h4 className="mb-2 font-bold">{children}</h4>;

export default function LotRecallPanel({ data, loading }) {
  if (loading) return <LoadingLine text="Menghitung dampaknya…" testId="lot-recall-loading" />;
  if (!data) return <p data-testid="lot-recall-empty">Dampak penarikan belum tersedia.</p>;
  const t = data.totals || {};
  return (
    <div data-testid="lot-recall" className="grid gap-4">
      <p className="text-fs-13 text-kn-text-2">Laporan ini tidak mengubah data. Mencakup {t.lots ?? 0} lot, termasuk lot turunannya.</p>
      <MetricRow testId="lot-recall-stat" items={[
        { label: "Roll terdampak", value: formatQty(t.rolls ?? 0), hint: `sisa ${formatQty(t.qty_remaining)}` },
        { label: "Pelanggan perlu dihubungi", value: formatQty(t.customers ?? 0) },
        { label: "Pesanan", value: formatQty(t.orders ?? 0) },
        { label: "Pengiriman", value: formatQty(t.shipments ?? 0), hint: `keluar ${formatQty(t.qty_dispatched)}` },
      ]} />
      <section><Judul>Pelanggan</Judul>
        <ResponsiveTable testId="lot-recall-customers" rows={data.customers || []} rowKey={(c) => c.customer_id || c.customer_name} rowTestId={(c) => `lot-recall-customer-${c.customer_id || c.customer_name}`}
          empty="Belum ada pelanggan yang menerima barang lot ini." columns={[
            { key: "customer_name", header: "Pelanggan", mobile: "title", render: (c) => <b>{c.customer_name || "Tanpa nama"}</b> },
            { key: "city", header: "Kota", mobile: "subtitle" },
            { key: "contact_person", header: "Kontak" },
            { key: "phone", header: "Telepon", render: (c) => (c.phone ? <a className="text-kn-action" href={`tel:${c.phone}`}>{c.phone}</a> : "") },
            { key: "orders", header: "Pesanan", render: (c) => (c.orders || []).join(", ") },
          ]} /></section>
      <section><Judul>Pesanan</Judul>
        <ResponsiveTable testId="lot-recall-orders" rows={data.orders || []} rowKey="id" empty="Tidak ada pesanan." columns={[
          { key: "number", header: "Nomor", mobile: "subtitle", render: (o) => <b>{o.number}</b> },
          { key: "customer_name", header: "Pelanggan", mobile: "title" },
          { key: "created_at", header: "Tanggal", render: (o) => shortDate(o.created_at) },
          { key: "status", header: "Status", mobile: "badge", render: orderStatusText },
        ]} /></section>
      <section><Judul>Pengiriman</Judul>
        <ResponsiveTable testId="lot-recall-shipments" rows={data.shipments || []} rowKey="id" empty="Belum ada pengiriman." columns={[
          { key: "shipment_no", header: "Surat jalan", mobile: "title", render: (x) => <b>{x.shipment_no}</b> },
          { key: "order_number", header: "Pesanan", mobile: "subtitle" },
          { key: "qty", header: "Jumlah", align: "right", mobile: "amount", render: (x) => `${formatQty(x.qty)} ${x.unit || ""}` },
          { key: "status", header: "Status", mobile: "badge", render: (x) => docStatusLabel(x.status) },
        ]} /></section>
    </div>
  );
}
