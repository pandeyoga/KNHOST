/**
 * CashFlowForecastView (FINANCE) — Proyeksi Arus Kas (AR/AP jatuh tempo).
 * Sumber: /api/finance/cashflow-forecast.
 * PK-16 — banner PT (`scope_meta`); gagal memuat → data dikosongkan.
 * G7-L5 — tabel per jatuh tempo (klik = saring daftar di bawahnya), tanggal tidak lagi terpotong, dan uang keluar diberi
 * keterangan bahwa baru tagihan tercatat yang dihitung.
 */
import { useCallback, useEffect, useState } from "react";
import { ComposedChart, Bar, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer, ReferenceLine } from "recharts";
import { ArrowDownCircle, ArrowUpCircle, Info, LineChart as LineIcon, RefreshCw, Wallet } from "lucide-react";
import { apiErrorText } from "../../utils/apiError";
import axios, { API } from "../../services/apiClient";
import { IconButton } from "../../components/Button";
import EntityScopeBanner from "../../components/EntityScopeBanner";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import { HelpTip, ListToolbar } from "../../components/ListPageParts";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import usePagedRows from "../../hooks/usePagedRows";
import { formatDate } from "../../utils/formatters";
import { angkaRp } from "./ReportTable";
import { FC, KpiCard, Panel, chartTooltip, compactIDR, entityParam, formatCurrency } from "./financeShared";

/** FE-13 — tooltip mengikuti MAKNA seri: "Keluar (AP)" digambar negatif tetapi dibaca sebagai besaran
 *  (konvensi arus keluar); saldo kumulatif & arus masuk mempertahankan TANDA — defisit tetap negatif. */
export function forecastTooltip(value, name, item) {
  const v = Number(value) || 0;
  return [formatCurrency(item?.dataKey === "outflow" ? Math.abs(v) : v), name];
}

export default function CashFlowForecastView({ selectedEntity }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const res = await axios.get(`${API}/finance/cashflow-forecast`, { params: { ...entityParam(selectedEntity) } });
      setData(res.data || null);
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat proyeksi kas."));
      setData(null);   // PK-16 (RP-04) — tidak ada angka dari permintaan sebelumnya
    } finally { setLoading(false); }
  }, [selectedEntity]);

  useEffect(() => { load(); }, [load]);

  const [daftar, setDaftar] = useState("ar");   // ar = uang masuk, ap = uang keluar
  const [waktu, setWaktu] = useState("");
  const buckets = data?.buckets || [];
  const ar = data?.ar_items || [];
  const ap = data?.ap_items || [];
  const saring = (it) => !waktu || it.bucket === waktu;
  const chartData = buckets.map((b) => ({
    label: b.label, inflow: b.inflow, outflow: -Math.abs(b.outflow), cumulative: b.cumulative_cash,
  }));
  const hasFlow = (data?.total_inflow || 0) !== 0 || (data?.total_outflow || 0) !== 0;

  return (
    <div data-testid="cashflow-forecast-view">
      <ListToolbar testId="fcst-toolbar" actions={(
        <>
          <HelpTip label="Proyeksi kas" text="Uang masuk = tagihan pelanggan yang belum lunas, jatuh tempo menurut termin pelanggan. Uang keluar = tagihan pemasok dan tagihan biaya yang sudah dicatat, menurut jatuh temponya. Kas awal = saldo buku besar akun kas dan bank." />
          <IconButton icon={RefreshCw} label="Muat ulang" testId="fcst-refresh" onClick={load} />
        </>
      )}>
        <FilterSelect testId="fcst-daftar" ariaLabel="Daftar yang dilihat" value={daftar} onChange={setDaftar} options={[
          { key: "ar", label: "Uang masuk", count: ar.length }, { key: "ap", label: "Uang keluar", count: ap.length }]} />
        <FilterSelect testId="fcst-waktu" ariaLabel="Jatuh tempo" value={waktu} onChange={(v) => setWaktu(v || "")}
          options={[{ key: "", label: "Semua jatuh tempo" }, ...buckets.map((b) => ({ key: b.key, label: b.label }))]} />
      </ListToolbar>
      <EntityScopeBanner meta={data?.scope_meta} />
      <div className="kn-metrics mb-3" data-jumlah="4">
        {/* K-02 (26 Okt) — label sumber: kas = saldo buku besar akun kas & bank (angka utama "Kas & Bank"). */}
        <KpiCard testId="fcst-kpi-cash" label="Kas saat ini" value={formatCurrency(data?.cash_now)} icon={Wallet} sub="Saldo buku besar akun kas dan bank" />
        <KpiCard testId="fcst-kpi-inflow" label="Perkiraan uang masuk" value={formatCurrency(data?.total_inflow)} icon={ArrowDownCircle} sub="Tagihan pelanggan yang belum lunas" />
        <KpiCard testId="fcst-kpi-outflow" label="Perkiraan uang keluar" value={formatCurrency(data?.total_outflow)} icon={ArrowUpCircle} sub="Belum lengkap: hanya tagihan tercatat" />
        <KpiCard testId="fcst-kpi-projected" label="Perkiraan kas akhir" value={formatCurrency(data?.projected_cash)} icon={LineIcon} tone={(data?.projected_cash ?? 0) >= 0 ? "" : "text-kn-danger-text"} />
      </div>
      <div className="notice-bar info mb-3" role="note" data-testid="fcst-outflow-note">
        <Info size={16} className="shrink-0" aria-hidden="true" />
        <span>Uang keluar belum lengkap: gaji, pajak, insentif, dan biaya yang belum ditagih belum dihitung, jadi kas akhir bisa lebih kecil dari perkiraan ini.</span>
      </div>
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="fcst-error" />

      {(loading || data) && (
        <>
          <ResponsiveTable testId="fcst-table" rows={buckets} rowKey="key" loading={loading} what="proyeksi kas" activeKey={waktu || undefined}
            onRowClick={(b) => setWaktu((w) => (w === b.key ? "" : b.key))}
            columns={[
              { key: "label", header: "Jatuh tempo", mobile: "title", render: (b) => <b>{b.label}</b> },
              { key: "inflow", header: "Uang masuk (Rp)", align: "right", priority: 1, render: (b) => angkaRp(b.inflow) },
              { key: "outflow", header: "Uang keluar (Rp)", align: "right", priority: 2, render: (b) => angkaRp(b.outflow) },
              { key: "cumulative_cash", header: "Kas sesudahnya (Rp)", align: "right", mobile: "amount",
                render: (b) => <b className={b.cumulative_cash < 0 ? "text-kn-danger-text" : ""}>{angkaRp(b.cumulative_cash)}</b> },
            ]} />
          <div className="mt-4">
            {daftar === "ar"
              ? <DueList judul="Tagihan pelanggan yang belum lunas" items={ar.filter(saring)} loading={loading} testId="fcst-ar" pihak="Pelanggan" penuh={ar.length >= 100} />
              : <DueList judul="Tagihan yang harus dibayar" items={ap.filter(saring)} loading={loading} testId="fcst-ap" pihak="Pemasok" penuh={ap.length >= 100} />}
          </div>
          {hasFlow && (
            <Panel title="Uang masuk, uang keluar, dan kas menurut jatuh tempo" icon={LineIcon} testId="fcst-chart" className="mt-4">
              <ResponsiveContainer width="100%" height={280}>
                <ComposedChart data={chartData} margin={{ top: 8, right: 12, left: 4, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke={FC.grid} />
                  <XAxis dataKey="label" tick={{ fontSize: 12 }} />
                  <YAxis tick={{ fontSize: 12 }} tickFormatter={compactIDR} width={58} />
                  <Tooltip formatter={forecastTooltip} {...chartTooltip} />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                  <ReferenceLine y={0} stroke={FC.muted} />
                  <Bar dataKey="inflow" name="Uang masuk" fill={FC.revenue} radius={[4, 4, 0, 0]} maxBarSize={30} />
                  <Bar dataKey="outflow" name="Uang keluar" fill={FC.expense} radius={[0, 0, 4, 4]} maxBarSize={30} />
                  <Line type="linear" dataKey="cumulative" name="Kas sesudahnya" stroke={FC.cash} strokeWidth={2.5} dot={{ r: 3 }} />
                </ComposedChart>
              </ResponsiveContainer>
            </Panel>
          )}
        </>
      )}
    </div>
  );
}

function DueList({ judul, items, loading, testId, pihak, penuh = false }) {
  const { pageRows, pager } = usePagedRows(items, { pageSize: 25, testId: `${testId}-pager` });
  return (
    <section>
      <h3 className="mb-2 text-fs-14 font-bold">{judul}{penuh ? <span className="ml-2 text-fs-12 font-normal text-kn-text-2">100 yang paling dekat jatuh temponya</span> : null}</h3>
      <ResponsiveTable testId={testId} rows={pageRows} rowKey={(it, i) => `${it.number}-${it.ref_number || ""}-${i}`} rowTestId={(_, i) => `${testId}-row-${i}`} loading={loading}
        empty="Tidak ada tagihan pada jatuh tempo ini." footer={pager}
        columns={[
          { key: "number", header: "Nomor", mobile: "title", render: (it) => <b>{it.number}</b> },
          { key: "party", header: pihak, mobile: "subtitle", lebar: 300 },
          { key: "amount", header: "Sisa tagihan (Rp)", align: "right", mobile: "amount", render: (it) => angkaRp(it.amount) },
          /* Audit UI 24 Okt (073): tanggal ISO "2026-11-22" → "22 Nov 2026". */
          { key: "due_date", header: "Jatuh tempo", priority: 1, render: (it) => (it.due_date ? formatDate(it.due_date) : "—") },
          { key: "ket", header: "Keterangan", mobile: "badge", render: (it) => (it.days_to_due < 0
            ? <StatusBadge tone="danger" icon="alert" label={`Telat ${Math.abs(it.days_to_due)} hari`} />
            : it.due_basis === "estimate_not_shipped" ? <StatusBadge tone="neutral" icon="clock" label="Perkiraan, belum dikirim" /> : `${it.days_to_due} hari lagi`) },
        ]} />
    </section>
  );
}
