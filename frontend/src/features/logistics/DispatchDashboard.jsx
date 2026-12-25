/**
 * Antrean pengiriman: yang masih harus dikerjakan saja. Surat jalan yang belum dibuatkan pengiriman, lalu pengiriman yang
 * belum selesai (terlambat di atas, urutan dari server). Yang sudah sampai ada di Daftar pengiriman; armada di tab Armada.
 */
import { useEffect, useState } from "react";
import Button from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import { formatDateId } from "../../components/KNDatePicker";
import MetricRow from "../../components/MetricRow";
import { QcStatusBadge } from "../../components/QcStatusBadge";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import usePagedRows from "../../hooks/usePagedRows";
import { apiErrorText } from "../../utils/apiError";
import { formatQty } from "../../utils/formatters";
import { carrierText, logisticsDashboard } from "./logisticsApi";

const jumlahSj = (s) => (s.qty_text && s.qty_text !== "0" ? s.qty_text : Number(s.qty) > 0 ? `${formatQty(s.qty)} ${s.unit || ""}` : "");

export default function DispatchDashboard({ params, refreshKey, canManage, canUpdate, onOpen, onCreate, onGotoList, onGotoFleet }) {
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(true);

  async function load() {
    setLoading(true);
    try { setD(await logisticsDashboard(params)); setErr(""); }
    catch (e) { setErr(apiErrorText(e, "Gagal memuat antrean pengiriman.")); }
    finally { setLoading(false); }
  }
  useEffect(() => { load(); }, [params, refreshKey]); // eslint-disable-line
  const aktif = usePagedRows(d?.active || [], { testId: "dispatch-active-pager" });

  if (err) return <ErrorNotice message={err} onRetry={load} testId="dispatch-error" />;
  if (!d) return loading ? <EmptyState kind="loading" what="antrean pengiriman" testId="dispatch-loading" /> : null;
  const k = d.kpi || {};
  const sj = d.unassigned || [];
  const kend = d.fleet?.vehicle_summary || {};
  const sopir = d.fleet?.driver_summary || {};

  return (
    <div className="space-y-5" data-testid="dispatch-dashboard">
      <MetricRow testId="dispatch-kpi" items={[
        { label: "Belum dibuatkan pengiriman", value: k.unassigned_sj ?? 0, testId: "dispatch-kpi-unassigned" },
        { label: "Di jalan", value: k.in_transit ?? 0, onClick: () => onGotoList("in_transit"), testId: "dispatch-kpi-in-transit" },
        { label: "Terlambat", value: k.late ?? 0, tone: "var(--kn-danger-text)", testId: "dispatch-kpi-late" },
        { label: "Menunggu diambil pelanggan", value: k.waiting_pickup ?? 0, testId: "dispatch-kpi-waiting-pickup" },
      ]} />
      <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-fs-13 text-kn-text-2" data-testid="dispatch-fleet">
        <span>Perkiraan tiba hari ini {k.eta_today ?? 0}, sudah terkirim hari ini {k.delivered_today ?? 0}.</span>
        <span>Kendaraan: {kend.available ?? 0} tersedia, {kend.on_trip ?? 0} di jalan, {kend.maintenance ?? 0} perawatan.</span>
        <span data-testid="dispatch-drivers">Sopir: {sopir.available ?? 0} tersedia, {sopir.on_trip ?? 0} di jalan.</span>
        <Button jenis="teks" kecil testId="dispatch-goto-fleet" onClick={onGotoFleet}>Buka armada</Button>
      </p>

      <section className="space-y-2" data-testid="dispatch-quick-actions">
        <h3 className="text-fs-14 font-bold">Surat jalan yang belum dibuatkan pengiriman
          {k.unassigned_sj > sj.length && <span className="ml-2 text-fs-13 font-normal text-kn-text-2">{sj.length} dari {k.unassigned_sj}, sisanya lewat tombol Buat pengiriman</span>}</h3>
        <ResponsiveTable testId="dispatch-unassigned" rows={sj} rowKey="id" rowTestId={(s) => `dispatch-sj-${s.id}`} what="surat jalan" empty="Semua surat jalan yang keluar gudang sudah punya pengiriman." columns={[
          { key: "shipment_no", header: "Surat jalan", render: (s) => <b>{s.shipment_no}</b> },
          { key: "customer_name", header: "Pelanggan", mobile: "subtitle", lebar: 220 },
          { key: "order_number", header: "Pesanan", render: (s) => ((s.order_number || s.customer_name || s.product_name) ? s.order_number
            : <span className="text-kn-text-2" data-testid={`dispatch-sj-incomplete-${s.id}`}>Data surat jalan tidak lengkap</span>) },
          { key: "product_name", header: "Barang", lebar: 230, render: (s) => (s.product_name ? `${s.product_name}${Number(s.lines) > 1 ? ` dan ${s.lines - 1} barang lain` : ""}` : null) },
          { key: "qty", header: "Jumlah", align: "right", mobile: "amount", render: jumlahSj },
          { key: "fulfillment_method", header: "Cara", mobile: "badge", render: (s) => (s.fulfillment_method === "ambil" ? `Diambil${s.pickup_date ? ` ${formatDateId(s.pickup_date, "dd MMM")}` : ""}` : "Dikirim") },
        ]} actions={canManage ? (s) => (
          <Button kecil testId={`dispatch-create-${s.id}`} onClick={() => onCreate(s.id)}>{s.fulfillment_method === "ambil" ? "Siapkan diambil" : "Buat pengiriman"}</Button>
        ) : undefined} />
      </section>

      <section className="space-y-2" data-testid="dispatch-active">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-fs-14 font-bold">Pengiriman yang belum selesai</h3>
          <Button jenis="teks" kecil testId="dispatch-goto-history" onClick={() => onGotoList("history")}>Lihat yang sudah selesai</Button>
        </div>
        <ResponsiveTable testId="dispatch-aktif" rows={aktif.pageRows} rowKey="id" rowTestId={(r) => `dispatch-row-${r.id}`} footer={aktif.pager} what="pengiriman" onRowClick={(r) => onOpen(r.id)} empty="Tidak ada pengiriman yang berjalan." columns={[
          { key: "number", header: "Nomor", render: (r) => <b>{r.number}</b> },
          { key: "customer_name", header: "Pelanggan", mobile: "subtitle", lebar: 220 },
          { key: "order_number", header: "Pesanan", render: (r) => <span className="inline-flex flex-wrap items-center gap-1">{r.order_number}<QcStatusBadge status={r.qc_status} testId={`dispatch-qc-status-${r.id}`} /></span> },
          { key: "mode_label", header: "Cara" },
          { key: "carrier", header: "Kendaraan atau resi", lebar: 200, render: (r) => carrierText(r) },
          { key: "eta", header: "Perkiraan tiba", render: (r) => (r.eta ? <span className={r.is_late ? "text-kn-danger-text" : ""}>{formatDateId(r.eta, "dd MMM yyyy")}{r.is_late ? ", terlambat" : ""}</span> : null) },
          { key: "status", header: "Keadaan", mobile: "badge", render: (r) => <StatusBadge status={r.status} domain="delivery" label={r.status_label} /> },
        ]} actions={(r) => (r.mode === "self_pickup" && canUpdate && r.boleh_diurus !== false
          ? <Button kecil testId={`dispatch-handover-${r.id}`} onClick={() => onOpen(r.id)}>Serah terima</Button> : null)} />
      </section>
    </div>
  );
}
