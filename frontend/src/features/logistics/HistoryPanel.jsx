/**
 * Pengiriman yang sudah selesai (terkirim, selesai, gagal): bagian dari Daftar pengiriman. Status, tanggal, dan kata kunci
 * dari bilah Daftar; cara kirim, angka ringkas, unduhan, dan halaman ada di sini. Tanggal = hari selesai atau terkirim (WIB).
 */
import { useEffect, useState } from "react";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import { formatDateId } from "../../components/KNDatePicker";
import ListToolbar from "../../components/ListToolbar";
import MetricRow from "../../components/MetricRow";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";   // FIX-8: lencana status baku
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency, wibDate } from "../../utils/formatters";
import { sebutSampai } from "./rencana/ekspedisiKirim";
import { carrierText, logisticsHistory, MODE_LABEL, uniqueNos } from "./logisticsApi";
import SaringanPt from "../../components/SaringanPt";

const SIZE = 25;
const when = (r) => wibDate(r.completed_at || r.delivered_at || r.created_at);   // tanggal WIB

export default function HistoryPanel({ params, onOpen, onBukaPengiriman, refreshKey, status = "", dateFrom = "", dateTo = "", q = "" }) {
  const [mode, setMode] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(true);

  async function load() {
    setLoading(true);
    try { setData(await logisticsHistory({ ...params, date_from: dateFrom, date_to: dateTo, mode, status, q, page, size: SIZE })); setErr(""); }
    catch (e) { setErr(apiErrorText(e, "Gagal memuat riwayat.")); }
    finally { setLoading(false); }
  }
  useEffect(() => { setPage(1); }, [dateFrom, dateTo, status, mode, q]);
  useEffect(() => { const t = setTimeout(load, q ? 300 : 0); return () => clearTimeout(t); }, [params, dateFrom, dateTo, mode, status, q, page, refreshKey]); // eslint-disable-line

  const rows = data?.rows || [];
  const st = data?.stats || {};
  const unduh = { dataset: "logistics_deliveries", label: "riwayat-pengiriman", scope: "work", search: q, sort: [{ key: "delivered_at", dir: "desc" }],
    filters: [status ? ["status", "eq", status] : ["status", "in", ["delivered", "completed", "failed"]], mode && ["mode", "eq", mode]],
    dateRange: { field: "delivered_at", from: dateFrom, to: dateTo } };
  return (
    <div className="space-y-3" data-testid="history-panel">
      <MetricRow testId="history-stats" items={[
        { label: "Terkirim atau selesai", value: st.delivered ?? 0, testId: "history-stat-delivered" },
        { label: "Gagal kirim", value: st.failed ?? 0, tone: "var(--kn-danger-text)", testId: "history-stat-failed" },
        { label: "Rata-rata lama kirim", value: st.avg_lead_days == null ? "Belum ada" : `${st.avg_lead_days} hari`, testId: "history-stat-lead" },
        ...(st.shipping_cost_total != null ? [{ label: "Ongkir tercatat", value: formatCurrency(st.shipping_cost_total), testId: "history-stat-cost" }] : []),
      ]} />
      <ListToolbar testId="history-toolbar" count={data ? `${data.total} pengiriman` : ""}>
        <FilterSelect testId="history-mode" ariaLabel="Cara kirim" value={mode} onChange={setMode} options={[{ key: "", label: "Semua cara kirim" }, ...Object.entries(MODE_LABEL).map(([key, label]) => ({ key, label }))]} />
        <SaringanPt />
      </ListToolbar>
      {err && rows.length > 0 && <ErrorNotice message={err} onRetry={load} testId="history-error" />}
      <ResponsiveTable testId="history-table" rows={rows} rowKey="id" rowTestId={(r) => `history-row-${r.id}`} what="riwayat pengiriman" loading={loading && !data} error={rows.length ? null : err} onRetry={load}
        filtered={!!(dateFrom || dateTo || mode || q || status)} empty="Belum ada pengiriman yang selesai." onRowClick={(r) => onOpen(r.id)}
        footer={data && <PaginationBar page={page} pageSize={SIZE} total={data.total || 0} hasMore={page * SIZE < (data.total || 0)} loading={loading} onPrev={() => setPage(page - 1)} onNext={() => setPage(page + 1)} label="pengiriman" testId="history-pager" exportSpec={unduh} />} columns={[
          { key: "tanggal", header: "Tanggal", render: (r) => (when(r) ? formatDateId(when(r), "dd MMM yyyy") : null) },
          { key: "number", header: "Nomor", mobile: "title", render: (r) => (r.perjalanan_number ? <Button jenis="teks" kecil className="!px-0" testId={`history-pengiriman-${r.id}`} title="Buka pengirimannya" onClick={(e) => { e.stopPropagation(); onBukaPengiriman?.(r.perjalanan_id); }}>{r.perjalanan_number}</Button> : <b>{r.number}</b>) },
          { key: "customer_name", header: "Pelanggan", mobile: "subtitle", lebar: 210 },
          { key: "order_number", header: "Pesanan" },
          { key: "carrier", header: "Dibawa oleh", wrap: true, mobileWrap: true, lebar: 230, render: (r) => <>{r.mode_label}, {carrierText(r)}
            {r.pod && r.mode !== "self_pickup" && (r.pod.receiver_name || r.mode === "expedition") && <span className="block text-fs-12 text-kn-text-2">{r.mode === "expedition" ? sebutSampai(r.pod) : `Diterima ${r.pod.receiver_name}`}</span>}
            {r.fail_reason && <span className="block text-fs-12 text-kn-danger-text">{r.fail_reason}</span>}</> },
          { key: "shipment", header: "Surat jalan", lebar: 130, render: (r) => uniqueNos(r).join(", ") },
          { key: "shipping_cost", header: "Biaya", align: "right", mobile: "amount", render: (r) => (r.shipping_cost ? formatCurrency(r.shipping_cost) : null) },
          { key: "status", header: "Keadaan", mobile: "badge", render: (r) => <StatusBadge status={r.status} domain="delivery" label={r.status_label} /> },
        ]} />
    </div>
  );
}
