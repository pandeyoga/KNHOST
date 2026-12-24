/**
 * CashFlowTab (FINANCE) — Laporan Arus Kas (metode langsung, digolongkan per jenis transaksi — PK-41).
 * Sumber: /api/finance/cash-flow (+ export.csv). Dipakai di FinancialStatementsView.
 * PK-16 — banner PT (`scope_meta`), gagal memuat → data dikosongkan, nama unduhan memuat PT / `gabungan`.
 * PK-41 (RP-06) — baris "Saldo awal rekening yang didaftarkan periode ini" di bawah Kas Awal (menambah kas awal, bukan
 * arus pendanaan) dan keterangan metode dari server.
 * MN-T3 (bagian E) — baris yang membawa kode akun = tautan ke buku besar akun itu pada rentang laporan (`traceLedger`);
 * baris laba bersih, total, dan kas awal/akhir tidak bisa diklik. Semua PT → petunjuk memilih satu PT.
 */
import { apiErrorText } from "../../utils/apiError";
import { useCallback, useEffect, useState } from "react";
import { BarChart, Bar, Cell, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, ReferenceLine } from "recharts";
import { Download, Landmark, RefreshCw, TrendingUp, Wallet, Waves } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button, { IconButton } from "../../components/Button";
import DateRangeFilter from "../../components/DateRangeFilter";
import EntityScopeBanner, { useScopeMeta, scopeFileTag } from "../../components/EntityScopeBanner";
import ErrorNotice from "../../components/ErrorNotice";
import { ListToolbar } from "../../components/ListPageParts";
import StatusBadge from "../../components/StatusBadge";
import ReportTable from "./ReportTable";
import { FC, KpiCard, Panel, chartTooltip, compactIDR, entityParam, formatCurrency, saveBlob, ytdRangeWib } from "./financeShared";
import { TraceNotice, useLedgerTrace } from "./traceLedger";

/** Baris laporan arus kas: per kelompok, jumlahnya di bawah; lalu kenaikan bersih, kas awal, dan kas akhir. */
export function barisArusKas(data) {
  if (!data) return [];
  const kelompok = (id, k, lines, lead) => {
    const isi = [
      ...(lead ? [{ id: `${id}-lead`, nama: k.net_income_label || "Laba bersih", jenis: "akun", nilai: Number(k.net_income || 0), testId: `cf-${id}-lead` }] : []),
      ...(lines || []).map((l) => ({ id: `${id}-${l.code}`, kode: l.code, nama: l.name, jenis: "akun", nilai: Number(l.amount || 0), klikId: `cf-line-${l.code}` })),
    ];
    return [
      { id: `${id}-judul`, nama: k.label, jenis: "judul" },
      ...(isi.length ? isi : [{ id: `${id}-kosong`, nama: "Tidak ada perubahan.", jenis: "akun", nilai: 0 }]),
      { id: `${id}-jumlah`, nama: `Kas bersih dari ${String(k.label || "").replace("Arus Kas dari ", "")}`, jenis: "jumlah", nilai: Number(k.total || 0), nilaiId: `cf-${id}-total` },
    ];
  };
  const op = data.operating || {}; const inv = data.investing || {}; const fin = data.financing || {};
  return [
    ...kelompok("op", op, op.working_capital, true), ...kelompok("inv", inv, inv.lines), ...kelompok("fin", fin, fin.lines),
    { id: "bersih", nama: "Kenaikan (penurunan) kas bersih", jenis: "akhir", nilai: Number(data.net_change || 0), nilaiId: "cf-net-change" },
    { id: "awal", nama: "Kas Awal Periode", jenis: "akun", nilai: Number(data.begin_cash || 0) },
    { id: "saldo-awal", nama: data.opening_balance_label || "Saldo awal rekening yang didaftarkan periode ini", jenis: "akun",
      nilai: Number(data.opening_balance_additions || 0), testId: "cf-opening-row", nilaiId: "cf-opening" },
    { id: "akhir", nama: "Kas Akhir Periode", jenis: "akhir", nilai: Number(data.end_cash || 0), nilaiId: "cf-end-cash" },
  ];
}

export default function CashFlowTab({ selectedEntity, pemilih = null }) {
  const [range, setRange] = useState(() => ytdRangeWib());   // WIB, dihitung saat layar dipasang
  const tr = useLedgerTrace({ from: "financial-statements", fromTab: "cf", selectedEntity });
  const traceRow = (code) => tr.trace(code, { start: range.start, end: range.end });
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
      const res = await axios.get(`${API}/finance/cash-flow`, { params });
      setData(res.data || null);
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat Laporan Arus Kas."));
      setData(null);   // PK-16 (RP-04) — tidak ada angka dari permintaan sebelumnya
    } finally { setLoading(false); }
  }, [selectedEntity, range]);

  useEffect(() => { load(); }, [load]);

  const doExport = async () => {
    try {
      const res = await axios.get(`${API}/finance/cash-flow/export.csv`, {
        params: { ...entityParam(selectedEntity), start: range.start, end: range.end },
        responseType: "blob",
      });
      saveBlob(res.data, `arus-kas_${scopeFileTag(scope)}_${range.start}_${range.end}.csv`);
    } catch { setError("Gagal mengunduh CSV."); }
  };

  const op = data?.operating || {};
  const inv = data?.investing || {};
  const fin = data?.financing || {};
  const waterfall = data ? [
    { name: "Operasi", value: op.total || 0, fill: FC.revenue },
    { name: "Investasi", value: inv.total || 0, fill: FC.blue },
    { name: "Pendanaan", value: fin.total || 0, fill: FC.amber },
    { name: "Perub. Kas", value: data.net_change || 0, fill: FC.purple },
  ] : [];

  return (
    <div data-testid="fs-cash-flow">
      <ListToolbar testId="cf-toolbar" actions={(
        <>
          <IconButton icon={RefreshCw} label="Muat ulang" testId="cf-refresh" onClick={load} />
          <Button icon={Download} testId="cf-export" onClick={doExport}>Unduh</Button>
        </>
      )}>
        {pemilih}
        <DateRangeFilter startTestId="cf-start" endTestId="cf-end" start={range.start} end={range.end} clearable={false} onChange={setRange} />
        {data && <StatusBadge testId="cf-reconcile" tone={data.reconciled ? "success" : "danger"} icon={data.reconciled ? "check" : "alert"}
          label={data.reconciled ? "Cocok dengan saldo kas" : "Ada selisih dengan saldo kas"} />}
      </ListToolbar>
      <EntityScopeBanner meta={scope} />
      <div className="kn-metrics mb-3" data-jumlah="4">
        <KpiCard testId="cf-kpi-begin" label="Kas awal periode" value={formatCurrency(data?.begin_cash)} icon={Wallet}
          sub={(data?.opening_balance_additions || 0) !== 0 ? `ditambah saldo awal rekening baru ${formatCurrency(data.opening_balance_additions)}` : undefined} />
        <KpiCard testId="cf-kpi-operating" label="Kas bersih operasi" value={formatCurrency(op.total)} icon={TrendingUp} tone={(op.total ?? 0) >= 0 ? "" : "text-kn-danger-text"} />
        <KpiCard testId="cf-kpi-netchange" label="Perubahan kas bersih" value={formatCurrency(data?.net_change)} icon={Waves} tone={(data?.net_change ?? 0) >= 0 ? "" : "text-kn-danger-text"} />
        <KpiCard testId="cf-kpi-end" label="Kas akhir periode" value={formatCurrency(data?.end_cash)} icon={Landmark} />
      </div>
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="cf-error" />
      <TraceNotice notice={tr.notice} onDismiss={tr.clear} testId="cf-trace-notice" />
      {(loading || data) && (
        <div className="grid items-start gap-3 lg:grid-cols-5">
          <div className="min-w-0 lg:col-span-3">
            <ReportTable testId="cf-table" kepala="Uraian" loading={loading} rows={loading ? [] : barisArusKas(data)} what="arus kas"
              kolom={[{ key: "nilai", header: "Jumlah (Rp)" }]} onAkun={tr.enabled ? traceRow : undefined} />
          </div>
          {!loading && (
            <div className="min-w-0 space-y-3 lg:col-span-2">
              <Panel title="Asal perubahan kas" icon={Waves} testId="cf-chart">
                <ResponsiveContainer width="100%" height={240}>
                  <BarChart data={waterfall} margin={{ top: 8, right: 8, left: 4, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke={FC.grid} />
                    <XAxis dataKey="name" tick={{ fontSize: 12 }} />
                    <YAxis tick={{ fontSize: 12 }} tickFormatter={compactIDR} width={58} />
                    <Tooltip formatter={(v) => formatCurrency(v)} {...chartTooltip} />
                    <ReferenceLine y={0} stroke={FC.muted} />
                    <Bar dataKey="value" radius={[4, 4, 0, 0]} maxBarSize={44}>
                      {waterfall.map((d, i) => <Cell key={i} fill={d.value >= 0 ? d.fill : FC.expense} />)}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </Panel>
              {data?.noncash_disclosure?.lines?.length > 0 && (
                <Panel title={data.noncash_disclosure.label} testId="cf-noncash">
                  {data.noncash_disclosure.lines.map((l) => (
                    <div key={l.code} className="flex justify-between gap-3 py-1 text-fs-13">
                      <span className="min-w-0 truncate" title={`${l.code} ${l.name}`}>{l.code} {l.name}</span><span className="tabular-nums">{formatCurrency(l.amount)}</span></div>))}
                </Panel>)}
            </div>
          )}
        </div>
      )}
      <p className="mt-2 text-fs-12 text-kn-text-2" data-testid="cf-method">{data?.method_label || "Metode langsung: tiap jurnal kas digolongkan menurut jenis transaksinya."} Saldo awal rekening yang didaftarkan dalam periode menambah kas awal, bukan arus pendanaan. Jurnal nonkas (penyusutan, reklasifikasi, beli aset kredit) tidak menjadi arus kas.</p>
    </div>
  );
}
