/**
 * EquityChangesTab (FINANCE) — Laporan Perubahan Ekuitas (Statement of Changes in Equity).
 * Sumber: /api/finance/equity-changes (+ export.csv). Dipakai di FinancialStatementsView.
 * PK-16 — banner PT (`scope_meta`), gagal memuat → data dikosongkan, nama unduhan memuat PT / `gabungan`.
 */
import { apiErrorText } from "../../utils/apiError";
import { useCallback, useEffect, useState } from "react";
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from "recharts";
import { ArrowRightLeft, Download, Landmark, PiggyBank, RefreshCw, TrendingUp } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button, { IconButton } from "../../components/Button";
import DateRangeFilter from "../../components/DateRangeFilter";
import EmptyState from "../../components/EmptyState";
import EntityScopeBanner, { useScopeMeta, scopeFileTag } from "../../components/EntityScopeBanner";
import ErrorNotice from "../../components/ErrorNotice";
import { HelpTip, ListToolbar } from "../../components/ListPageParts";
import ReportTable from "./ReportTable";
import { FC, KpiCard, Panel, chartTooltip, compactIDR, entityParam, formatCurrency, saveBlob, ytdRangeWib } from "./financeShared";
import { TraceNotice, useLedgerTrace } from "./traceLedger";

export default function EquityChangesTab({ selectedEntity, pemilih = null }) {
  const [range, setRange] = useState(() => ytdRangeWib());   // WIB, dihitung saat layar dipasang
  // MN-T3 (bagian E) — baris komponen ekuitas berkode akun → buku besar akun itu pada rentang laporan.
  const tr = useLedgerTrace({ from: "financial-statements", fromTab: "eq", selectedEntity });
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const scope = useScopeMeta(data?.scope_meta);

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const params = { ...entityParam(selectedEntity) };
      if (range.start) params.start = range.start;
      if (range.end) params.end = range.end;
      const res = await axios.get(`${API}/finance/equity-changes`, { params });
      setData(res.data || null);
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat Laporan Perubahan Ekuitas."));
      setData(null);   // PK-16 (RP-04) — tidak ada angka dari permintaan sebelumnya
    } finally { setLoading(false); }
  }, [selectedEntity, range]);

  useEffect(() => { load(); }, [load]);

  const doExport = async () => {
    try {
      const res = await axios.get(`${API}/finance/equity-changes/export.csv`, {
        params: { ...entityParam(selectedEntity), start: range.start, end: range.end },
        responseType: "blob",
      });
      saveBlob(res.data, `perubahan-ekuitas_${scopeFileTag(scope)}_${range.start}_${range.end}.csv`);
    } catch { setError("Gagal mengunduh CSV."); }
  };

  const comps = data?.components || [];
  // UAT 24 Okt (audit UI tahap 2) — G1-50: label sumbu dipendekkan (dulu terpotong). Kolom "Saldo Awal" = saldo
  // H-1 tanggal mulai (equity_statement_service). Jurnal saldo awal/true-up (3-2900) yang BERTANGGAL di dalam
  // rentang wajar tampil sebagai pergerakan — bukan bug angka; kini diberi keterangan di baris itu.
  const chartData = comps
    .filter((c) => c.begin || c.end)
    .map((c) => ({
      name: c.name?.length > 12 ? `${c.name.slice(0, 11)}…` : c.name,
      "Saldo Awal": c.begin, "Saldo Akhir": c.end,
    }));

  const rows = !data ? [] : [
    ...comps.map((c) => ({ id: c.code, kode: c.code === "__pl__" ? "" : c.code, nama: c.name, jenis: "akun", awal: Number(c.begin || 0),
      gerak: Number(c.movement || 0), akhir: Number(c.end || 0), testId: `eq-row-${c.code}`, klikId: `eq-line-${c.code}`,
      ...(c.code === "3-2900" && !c.begin && Math.abs(Number(c.movement || 0)) > 0.005
        ? { catatan: "saldo awal dicatat di dalam rentang ini, jadi tampil sebagai pergerakan", catatanId: "eq-opening-note" } : {}) })),
    ...(comps.length ? [{ id: "total", nama: "Total Ekuitas", jenis: "akhir", awal: Number(data.begin_total || 0), gerak: Number(data.movement_total || 0),
      akhir: Number(data.end_total || 0), gerakId: "eq-movement-total", akhirId: "eq-end-total" }] : []),
  ];

  return (
    <div data-testid="fs-equity-changes">
      <ListToolbar testId="eq-toolbar" actions={(
        <>
          <IconButton icon={RefreshCw} label="Muat ulang" testId="eq-refresh" onClick={load} />
          <Button icon={Download} testId="eq-export" onClick={doExport}>Unduh</Button>
        </>
      )}>
        {pemilih}
        <DateRangeFilter startTestId="eq-start" endTestId="eq-end" start={range.start} end={range.end} clearable={false} onChange={setRange} />
        <HelpTip label="Perubahan Ekuitas" text="Diturunkan dari neraca. Ekuitas akhir = ekuitas awal + pergerakan modal + laba periode berjalan." />
      </ListToolbar>
      <EntityScopeBanner meta={scope} />
      <div className="kn-metrics mb-3" data-jumlah="4">
        <KpiCard testId="eq-kpi-begin" label="Ekuitas awal" value={formatCurrency(data?.begin_total)} icon={Landmark} />
        <KpiCard testId="eq-kpi-netincome" label="Laba periode berjalan" value={formatCurrency(data?.net_income)} icon={TrendingUp} tone={(data?.net_income ?? 0) >= 0 ? "" : "text-kn-danger-text"} />
        <KpiCard testId="eq-kpi-movement" label="Total pergerakan" value={formatCurrency(data?.movement_total)} icon={ArrowRightLeft} tone={(data?.movement_total ?? 0) >= 0 ? "" : "text-kn-danger-text"} />
        <KpiCard testId="eq-kpi-end" label="Ekuitas akhir" value={formatCurrency(data?.end_total)} icon={PiggyBank} />
      </div>
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="eq-error" />
      <TraceNotice notice={tr.notice} onDismiss={tr.clear} testId="eq-trace-notice" />
      {/* PK-16 — gagal memuat → area angka hanya memuat galat + "Coba lagi", bukan "belum ada data". */}
      {(loading || data || !error) && (
        <ReportTable testId="eq-table" kepala="Komponen ekuitas" loading={loading} rows={loading ? [] : rows} what="perubahan ekuitas"
          onAkun={tr.enabled ? (kode) => tr.trace(kode, { start: range.start, end: range.end }) : undefined}
          empty={<EmptyState testId="eq-empty" title="Belum ada data perubahan ekuitas untuk rentang ini."
            text="Lebarkan rentang tanggal, atau pastikan sudah ada jurnal pada periode tersebut." />}
          kolom={[{ key: "awal", header: "Saldo awal (Rp)" }, { key: "gerak", header: "Pergerakan (Rp)", selisih: true },
            { key: "akhir", header: "Saldo akhir (Rp)", utama: true }]} />
      )}
      {!loading && chartData.length > 0 && (
        <Panel title="Saldo awal dan akhir tiap komponen" icon={PiggyBank} testId="eq-chart" className="mt-3">
          <ResponsiveContainer width="100%" height={280}>
            <BarChart data={chartData} margin={{ top: 8, right: 8, left: 4, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke={FC.grid} />
              <XAxis dataKey="name" tick={{ fontSize: 12 }} interval={0} angle={-20} textAnchor="end" height={64} />
              <YAxis tick={{ fontSize: 12 }} tickFormatter={compactIDR} width={58} />
              <Tooltip formatter={(v, n) => [formatCurrency(v), n]} {...chartTooltip} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Bar dataKey="Saldo Awal" fill={FC.muted} radius={[4, 4, 0, 0]} maxBarSize={20} />
              <Bar dataKey="Saldo Akhir" fill={FC.blue} radius={[4, 4, 0, 0]} maxBarSize={20} />
            </BarChart>
          </ResponsiveContainer>
        </Panel>
      )}
    </div>
  );
}
