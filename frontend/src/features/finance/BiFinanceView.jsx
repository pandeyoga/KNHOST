/**
 * BiFinanceView (FINANCE) — Dashboard BI Keuangan.
 * Tren bulanan (Pendapatan/Beban/Laba Bersih), KPI YTD, rasio, & perbandingan
 * antar PT. Sumber: /api/finance/bi. Chart: recharts.
 * G7-L4 — perbandingan PT hanya muncul bila lebih dari satu PT dipilih (dulu satu PT dibandingkan dengan dirinya sendiri).
 * PK-16 — banner PT (`scope_meta`) di bawah judul; gagal memuat → data dikosongkan dan area angka hanya memuat galat.
 */
import { apiErrorText } from "../../utils/apiError";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ComposedChart, BarChart, Bar, Line, XAxis, YAxis, CartesianGrid, Tooltip,
  Legend, ResponsiveContainer, Cell,
} from "recharts";
import { RefreshCw, Percent, Scale, Activity, Landmark } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import { IconButton } from "../../components/Button";
import FilterSelect from "../../components/FilterSelect";
import { MetricRow, PageHeader } from "../../components/ListPageParts";
import ListToolbar from "../../components/ListToolbar";
import ResponsiveTable from "../../components/ResponsiveTable";
import { formatCompactIDR, formatCurrency, formatPct, todayWib } from "../../utils/formatters";
import { yearOptions } from "./financeShared";
import FinReportLink from "./FinReportLink";
import EntityScopeBanner from "../../components/EntityScopeBanner";
import { Angka } from "./tabelUang";


const COLOR = {
  revenue: "var(--kn-success-text)",
  expense: "var(--kn-danger-text)",
  net: "var(--kn-action)",
  neutral: "var(--kn-action)",
};

// UAT 24 Okt (audit UI tahap 2) — G1-14: salinan lokal compactIDR ("150.0 jt") diganti formatter bersama id-ID.
const compactIDR = (v) => formatCompactIDR(Number(v || 0));

// Audit UI 24 Okt (092/093): rasio dulu "2722.02x" (desimal titik, tanpa batas). Desimal koma;
// di atas 50x angka tidak bermakna (kewajiban lancar hampir nol) → "> 50x", angka persis di tooltip.
const RATIO_CAP = 50;
const fmtRatio = (v) => {
  if (v == null || Number.isNaN(Number(v))) return "—";
  const n = Number(v);
  if (n > RATIO_CAP) return `> ${RATIO_CAP}x`;
  return `${n.toLocaleString("id-ID", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}x`;
};
const fmtPctId = (v, d = 1) => (v == null ? "—" : `${Number(v).toLocaleString("id-ID", { minimumFractionDigits: d, maximumFractionDigits: d })}%`);

const GAYA_TIP = { fontSize: 12, borderRadius: 8, border: "1px solid var(--kn-divider)" };

const TEKS_ANALISIS = "Tren dan rasio setahun penuh, termasuk jurnal yang sudah dicatat untuk tanggal mendatang dan tanpa "
  + "jurnal penutup. Angka sampai hari ini ada di tab Posisi. Perbandingan PT muncul bila pemilih PT di atas menampilkan "
  + "lebih dari satu PT.";

const entityParam = (selectedEntity) =>
  selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {};

export default function BiFinanceView({ selectedEntity }) {
  const [year, setYear] = useState(() => todayWib().slice(0, 4));   // tahun berjalan WIB, dihitung saat layar dipasang
  const years = useMemo(() => yearOptions(), []);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const res = await axios.get(`${API}/finance/bi`, { params: { year, ...entityParam(selectedEntity) } });
      setData(res.data || null);
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat data BI Keuangan."));
      setData(null);   // PK-16 (RP-04) — tidak ada angka dari permintaan sebelumnya
    } finally {
      setLoading(false);
    }
  }, [year, selectedEntity]);

  useEffect(() => { load(); }, [load]);

  const ratios = data?.ratios || {};
  const monthly = data?.monthly || [];
  const comparison = data?.entity_comparison || [];

  // Empty-state detection: BE selalu mengisi 12 bulan/entitas walau semua nol,
  // jadi cek "aktivitas nyata" (bukan sekadar length === 0) untuk trigger empty.
  const hasMonthlyData = monthly.length === 0 || monthly.some(
    (m) => Number(m?.revenue || 0) !== 0 || Number(m?.expense || 0) !== 0 || Number(m?.net_income || 0) !== 0,
  );
  const monthlyIsEmpty = monthly.length === 0 || !hasMonthlyData;
  const comparisonIsEmpty = !comparison.some(
    (c) => Number(c?.revenue || 0) !== 0 || Number(c?.expense || 0) !== 0 || Number(c?.net_income || 0) !== 0,
  );

  return (
    <div data-testid="bi-finance-view" className="grid min-w-0 gap-3">
      <PageHeader testId="bi-header" title="Analisis Keuangan" help={TEKS_ANALISIS} />
      {/* Fase 3 · P4 (D-10) — kartu Pendapatan/Beban/Laba tidak diulang di sini: angkanya di Posisi (ringkas) & Laporan
          Keuangan (rinci). Layar ini untuk tren, rasio, dan perbandingan PT. */}
      <ListToolbar testId="bi-toolbar" actions={<>
        <FinReportLink testId="bi-pl-link" />
        <IconButton icon={RefreshCw} label="Muat ulang" testId="bi-refresh" onClick={load} />
      </>}>
        <FilterSelect testId="bi-year-select" ariaLabel="Tahun" className="!min-w-[110px]" value={year} onChange={setYear}
          options={years.map((y) => ({ key: y.value ?? y, label: y.label ?? String(y) }))} />
      </ListToolbar>
      <EntityScopeBanner meta={data?.scope_meta} />
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="bi-error" />

      {loading ? (
        <div className="grid gap-3" data-testid="bi-loading">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">{[0, 1, 2, 3].map((i) => <div key={i} className="h-20 animate-pulse rounded bg-kn-neutral-soft" />)}</div>
          <div className="h-[280px] animate-pulse rounded bg-kn-neutral-soft" />
        </div>
      ) : !data && error ? null /* PK-16 — gagal memuat: tanpa rasio 0 %/grafik kosong, hanya galat + "Coba lagi" */ : (
        <>
          <MetricRow testId="bi-ratios" items={[
            { testId: "bi-ratio-gross", label: "Marjin Kotor", value: fmtPctId(ratios.gross_margin ?? 0), icon: Percent, hint: `tahun ${year}` },
            { testId: "bi-ratio-net", label: "Marjin Bersih", value: fmtPctId(ratios.net_margin ?? 0), icon: Percent, hint: `tahun ${year}` },
            { testId: "bi-ratio-current", label: "Rasio lancar", value: fmtRatio(ratios.current_ratio), icon: Scale,
              hint: `aset ${formatCurrency(ratios.current_assets)}, kewajiban ${formatCurrency(ratios.current_liabilities)}` },
            { testId: "bi-ratio-dte", label: "Hutang dibanding modal", value: fmtRatio(ratios.debt_to_equity), icon: Landmark,
              hint: `kewajiban ${formatCurrency(ratios.liabilities_total)}, modal ${formatCurrency(ratios.equity_total)}` },
          ]} />

          <section className="rounded-lg border border-kn-divider p-3" data-testid="bi-monthly-chart">
            <h3 className="mb-3 text-fs-14 font-semibold">Pendapatan, beban, dan laba bersih {year}</h3>
            {monthlyIsEmpty ? (
              <div className="flex h-[240px] flex-col items-center justify-center text-center" data-testid="bi-monthly-empty">
                <Activity size={22} className="mb-2 text-kn-text-2" />
                <p className="text-fs-14 font-semibold">Belum ada pendapatan atau beban di tahun {year}</p>
                <p className="mt-1 text-fs-13 text-kn-text-2">Pilih tahun lain untuk melihat trennya.</p>
              </div>
            ) : (
              <ResponsiveContainer width="100%" height={280}>
                <ComposedChart data={monthly} margin={{ top: 8, right: 12, left: 4, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--kn-neutral-soft)" />
                  <XAxis dataKey="label" tick={{ fontSize: 12 }} />
                  <YAxis tick={{ fontSize: 12 }} tickFormatter={compactIDR} width={62} />
                  <Tooltip formatter={(val, name) => [formatCurrency(val), name]} contentStyle={GAYA_TIP} />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                  <Bar dataKey="revenue" name="Pendapatan" fill={COLOR.revenue} radius={[4, 4, 0, 0]} maxBarSize={26} />
                  <Bar dataKey="expense" name="Beban" fill={COLOR.expense} radius={[4, 4, 0, 0]} maxBarSize={26} />
                  <Line type="linear" dataKey="net_income" name="Laba bersih" stroke={COLOR.net} strokeWidth={2.5} dot={{ r: 2 }} />
                </ComposedChart>
              </ResponsiveContainer>
            )}
          </section>

          {comparison.length > 1 && (
            <section className="grid gap-3" data-testid="bi-entity-section">
              <h3 className="text-fs-14 font-semibold">Perbandingan PT {year}</h3>
              {comparisonIsEmpty ? (
                <p className="text-fs-13 text-kn-text-2" data-testid="bi-entity-empty">Belum ada PT yang punya pendapatan atau beban di tahun {year}.</p>
              ) : (
                <div className="grid gap-4 lg:grid-cols-2">
                  <div className="rounded-lg border border-kn-divider p-3" data-testid="bi-entity-chart">
                    <ResponsiveContainer width="100%" height={Math.max(180, comparison.length * 56)}>
                      <BarChart data={comparison} layout="vertical" margin={{ top: 4, right: 16, left: 8, bottom: 4 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="var(--kn-neutral-soft)" horizontal={false} />
                        <XAxis type="number" tick={{ fontSize: 12 }} tickFormatter={compactIDR} />
                        <YAxis type="category" dataKey="name" tick={{ fontSize: 12 }} width={84} />
                        <Tooltip formatter={(val, name) => [formatCurrency(val), name]} contentStyle={GAYA_TIP} />
                        <Legend wrapperStyle={{ fontSize: 12 }} />
                        <Bar dataKey="revenue" name="Pendapatan" fill={COLOR.revenue} radius={[0, 4, 4, 0]} maxBarSize={18} />
                        <Bar dataKey="net_income" name="Laba bersih" fill={COLOR.net} radius={[0, 4, 4, 0]} maxBarSize={18}>
                          {comparison.map((r) => (
                            <Cell key={r.entity_id} fill={r.net_income >= 0 ? COLOR.net : COLOR.expense} />
                          ))}
                        </Bar>
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                  <ResponsiveTable testId="bi-entity-table" rows={comparison} rowKey="entity_id" rowTestId={(r) => `bi-entity-row-${r.entity_id}`}
                    columns={[
                      { key: "name", header: "PT", mobile: "title" },
                      { key: "revenue", header: "Pendapatan (Rp)", align: "right", render: (r) => <Angka v={r.revenue} /> },
                      { key: "expense", header: "Beban (Rp)", align: "right", render: (r) => <Angka v={r.expense} /> },
                      { key: "net_income", header: "Laba bersih (Rp)", align: "right", mobile: "amount",
                        render: (r) => <Angka v={r.net_income} tebal nada={r.net_income < 0 ? "bahaya" : ""} /> },
                      { key: "net_margin", header: "Marjin", align: "right", render: (r) => formatPct(Number(r.net_margin || 0)) },
                    ]} />
                </div>
              )}
            </section>
          )}
        </>
      )}
    </div>
  );
}
