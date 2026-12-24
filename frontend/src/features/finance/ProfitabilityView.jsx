/**
 * ProfitabilityView (FINANCE) — Analisis Profitabilitas / Margin (WAC).
 * Dimensi: Produk · Kategori · Pelanggan · Sales. Sumber: /api/finance/profitability.
 *
 * Fase 3 · P4 (D-11) — SATU layar margin: PageTabs "Realisasi (pelanggan/sales/produk)" | "Margin katalog (HPP/WAC)".
 * Tab kedua = `CostingView` (dulu menu Analitik › Margin & HPP). Alias `costing` → {tab:"katalog"} diaktifkan P8.
 * Gerbang per tab: katalog hanya bila peran boleh membuka `costing` (server: /costing/wac admin/manager);
 * realisasi dijaga izin akuntansi di server (/finance/profitability → accounting.view).
 * PK-16 — tab Realisasi menyebut PT angkanya (`scope_meta`), gagal memuat → data dikosongkan, nama berkas Excel
 * memuat PT / `gabungan`.
 * PK-41 (RP-08) — pendapatan & HPP sudah dikurangi nota kredit (sub-teks kartu Pendapatan) dan panel "Pencocokan ke
 * Laba-Rugi" (lima baris `reconciliation`; hanya untuk pemegang izin HPP & Margin — server tidak mengirimnya untuk lainnya).
 */
import { apiErrorText } from "../../utils/apiError";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ComposedChart, BarChart, Bar, Line, Cell, XAxis, YAxis, CartesianGrid, Tooltip,
  Legend, ResponsiveContainer,
} from "recharts";
import {
  RefreshCw, TrendingUp, Coins, Percent, Boxes, Package, Layers3, Users, UserCog, Building2, Download, Scale,
} from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button, { IconButton } from "../../components/Button";
import DateRangeFilter from "../../components/DateRangeFilter";
import ErrorNotice from "../../components/ErrorNotice";
import { HelpTip, ListToolbar } from "../../components/ListPageParts";
import ResponsiveTable from "../../components/ResponsiveTable";
import usePagedRows from "../../hooks/usePagedRows";
import EntityScopeBanner, { useScopeMeta, scopeFileTag } from "../../components/EntityScopeBanner";
import { formatUnitTotals } from "../../utils/qtyByUnit";
import PageTabs from "../../components/PageTabs";
import FilterSelect from "../../components/FilterSelect";   // pola UI 16 Nov — saringan dropdown (dulu FilterChips)
import useViewPreset from "../../hooks/useViewPreset";
import { useAppNav } from "../../context/AppNavContext";
import { canCurrent } from "../../config/roles";
import CostingView from "../costing/CostingView";
import ReportTable, { angkaRp } from "./ReportTable";
import {
  FC, ytdRangeWib, compactIDR, entityParam, chartTooltip, fmtPct, saveBlob,
  KpiCard, Panel, EmptyState, formatCurrency,
} from "./financeShared";

const DIMS = [
  { id: "by_product", label: "Produk", icon: Package },
  { id: "by_category", label: "Kategori", icon: Layers3 },
  { id: "by_customer", label: "Pelanggan", icon: Users },
  { id: "by_sales", label: "Sales", icon: UserCog },
  { id: "by_entity", label: "PT", icon: Building2 },
];

const TAB_KEYS = ["realisasi", "katalog"];

export default function ProfitabilityView({ selectedEntity }) {
  const { role, canOpen } = useAppNav();
  // Di luar AppNavProvider (uji/komponen lepas) peran tak diketahui → kedua tab tampil; server tetap penjaga.
  const showKatalog = !role || canOpen("costing");
  // Fase 3 · P8 (D-11) — tab Realisasi dijaga izin akuntansi (server: /finance/profitability → accounting.view). Peran
  // kustom modul Laporan kini membuka layar ini untuk tab katalog saja (tanpa 403 di tab pertama). Satu tab selalu tampil.
  const showRealisasi = canCurrent("accounting", "view") || !showKatalog;
  const preset = useViewPreset("profitability", (p) => {
    if (TAB_KEYS.includes(p.tab)) setTab(p.tab);
  });
  const [tab, setTab] = useState(() => (TAB_KEYS.includes(preset?.tab) ? preset.tab : (showRealisasi ? "realisasi" : "katalog")));
  const active = tab === "katalog" && !showKatalog ? "realisasi" : (tab === "realisasi" && !showRealisasi ? "katalog" : tab);

  return (
    <div data-testid="profitability-view">
      <PageTabs testId="prof-tabs" ariaLabel="Jenis analisis margin" value={active} onChange={setTab} className="mb-3"
        tabs={[
          { key: "realisasi", label: "Realisasi penjualan", icon: TrendingUp, hidden: !showRealisasi },
          { key: "katalog", label: "Margin katalog dan HPP", icon: Layers3, hidden: !showKatalog },
        ]} />
      {active === "katalog"
        ? <CostingView selectedEntity={selectedEntity} />
        : <RealisasiPanel selectedEntity={selectedEntity} />}
    </div>
  );
}

function RealisasiPanel({ selectedEntity }) {
  const [range, setRange] = useState(() => ytdRangeWib());   // WIB, dihitung saat layar dipasang
  const [dim, setDim] = useState("by_product");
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
      const res = await axios.get(`${API}/finance/profitability`, { params });
      setData(res.data || null);
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat analisis profitabilitas."));
      setData(null);   // PK-16 (RP-04) — tidak ada angka dari permintaan sebelumnya
    } finally { setLoading(false); }
  }, [selectedEntity, range]);

  useEffect(() => { load(); }, [load]);

  const [exporting, setExporting] = useState(false);
  const doExport = async () => {
    setExporting(true);
    try {
      const res = await axios.get(`${API}/finance/profitability/export.xlsx`, {
        params: { ...entityParam(selectedEntity), start: range.start, end: range.end }, responseType: "blob",
      });
      saveBlob(res.data, `profitabilitas_${scopeFileTag(scope)}_${range.start}_${range.end}.xlsx`);
    } catch { setError("Gagal mengunduh Excel profitabilitas."); } finally { setExporting(false); }
  };

  const tot = data?.totals || {};
  const rows = useMemo(() => (data?.[dim] || []), [data, dim]);
  const dimLabel = DIMS.find((d) => d.id === dim)?.label;
  const { pageRows, pager } = usePagedRows(rows, { pageSize: 25, testId: "prof-pager" });
  const topRows = useMemo(() => rows.slice(0, 8).map((r) => ({
    ...r, short: r.name?.length > 16 ? `${r.name.slice(0, 15)}…` : r.name,
  })), [rows]);
  const monthly = data?.monthly || [];
  const est = data?.estimate?.totals || {};
  const hasData = (tot.revenue || 0) !== 0 || rows.length > 0 || (est.revenue || 0) !== 0;

  return (
    <div data-testid="prof-realisasi">
      <ListToolbar testId="prof-toolbar" actions={(
        <>
          <IconButton icon={RefreshCw} label="Muat ulang" testId="prof-refresh" onClick={load} />
          <Button icon={Download} testId="prof-export-xlsx" onClick={doExport} sibuk={exporting} title="Excel realisasi dan estimasi">Unduh</Button>
        </>
      )}>
        <DateRangeFilter startTestId="prof-start" endTestId="prof-end" start={range.start} end={range.end} clearable={false} onChange={setRange} />
        {/* Fase 3 · P4 (L-01/L-08) — dimensi = saringan, bukan tab. */}
        <FilterSelect testId="prof-dim" ariaLabel="Dirinci menurut" value={dim} onChange={setDim}
          options={DIMS.map((d) => ({ key: d.id, label: `Per ${d.label.toLowerCase()}` }))} />
        <HelpTip label="Realisasi" text="Dihitung dari barang yang sudah dikirim; HPP dicatat saat kirim." />
      </ListToolbar>
      <EntityScopeBanner meta={scope} />
      <div className="kn-metrics mb-3" data-jumlah="4">
        <KpiCard testId="prof-kpi-revenue" label="Pendapatan barang terkirim" value={formatCurrency(tot.revenue)} icon={TrendingUp} sub={`sesudah nota kredit ${formatCurrency(tot.credit_notes || 0)} · estimasi nilai pesanan ${compactIDR(est.revenue || 0)}`} />
        <KpiCard testId="prof-kpi-cogs" label="HPP barang terkirim" value={formatCurrency(tot.cogs)} icon={Coins} sub={tot.landed_included ? `termasuk biaya masuk (landed) ${compactIDR(tot.cogs_landed || 0)}` : "belum ada biaya masuk (landed) yang dibebankan"} />
        <KpiCard testId="prof-kpi-margin" label="Marjin kotor" value={formatCurrency(tot.margin)} icon={Boxes} tone={(tot.margin ?? 0) >= 0 ? "" : "text-kn-danger-text"} />
        <KpiCard testId="prof-kpi-marginpct" label="Marjin" value={fmtPct(tot.margin_pct)} icon={Percent} sub={`${tot.orders || 0} pesanan terkirim`} />
      </div>

      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="prof-error" />

      {loading ? (
        <div className="grid gap-3" data-testid="prof-loading"><div className="h-[280px] bg-kn-neutral-soft rounded animate-pulse" /></div>
      ) : !data && error ? null /* PK-16 — gagal memuat: hanya galat + "Coba lagi", bukan "belum ada penjualan" */
        : !hasData ? (
        <Panel title="Profitabilitas" icon={Boxes}><EmptyState icon={Boxes} title="Belum ada penjualan pada periode ini" hint="Pilih rentang tanggal lain atau pastikan ada Pesanan Penjualan terkonfirmasi." testId="prof-empty" /></Panel>
      ) : (
        <>
          <ResponsiveTable testId="prof-table" rows={pageRows} rowKey="key" rowTestId={(r) => `prof-row-${r.key}`} what="penjualan" footer={pager}
            columns={[
              { key: "name", header: dimLabel, mobile: "title", lebar: 300, render: (r) => <b title={r.name}>{r.name}</b> },
              { key: "revenue", header: "Pendapatan (Rp)", align: "right", mobile: "amount", render: (r) => angkaRp(r.revenue) },
              { key: "base", header: "HPP dasar (Rp)", align: "right", priority: 3, render: (r) => <span data-testid={`prof-base-${r.key}`}>{angkaRp(r.cogs_base)}</span> },
              { key: "landed", header: "Biaya masuk (Rp)", align: "right", priority: 4, render: (r) => <span data-testid={`prof-landed-${r.key}`}>{(r.cogs_landed || 0) > 0 ? angkaRp(r.cogs_landed) : "—"}</span> },
              { key: "cogs", header: "Total HPP (Rp)", align: "right", priority: 2, render: (r) => angkaRp(r.cogs) },
              { key: "margin", header: "Marjin (Rp)", align: "right", priority: 1, render: (r) => <b className={r.margin < 0 ? "text-kn-danger-text" : ""}>{angkaRp(r.margin)}</b> },
              { key: "pct", header: "Marjin", align: "right", priority: 1, render: (r) => <span className={(r.margin_pct ?? 0) < 0 ? "text-kn-danger-text" : ""}>{fmtPct(r.margin_pct)}</span> },
              { key: "qty", header: "Jumlah barang", align: "right", priority: 5, render: (r) => <span data-testid={`prof-qty-${r.key}`}>{formatUnitTotals(r.qty_by_unit, r.qty)}</span> },
            ]} />
          {Array.isArray(data?.reconciliation) && data.reconciliation.length > 0 && (
            <Panel title="Pencocokan ke Laba Rugi" icon={Scale} testId="prof-reconciliation" className="mt-3">
              <ReportTable testId="prof-reconciliation-table" kepala="Uraian" kolom={[{ key: "nilai", header: "Jumlah (Rp)" }]}
                rows={data.reconciliation.map((r, i) => ({ id: r.key || r.label, nama: r.label, testId: `prof-rec-${r.key || i}`,
                  nilai: r.key === "unexplained" && Math.abs(Number(r.amount || 0)) >= 0.005 ? <b className="text-kn-danger-text">{angkaRp(r.amount)}</b> : Number(r.amount || 0),
                  jenis: i === 0 || i === data.reconciliation.length - 1 ? "jumlah" : "akun" }))} />
            </Panel>
          )}
          {/* Audit UI 24 Okt (072 HP): kolom grid minmax(0,1fr) supaya isi lebar tidak melebarkan halaman. */}
          <div className="grid grid-cols-[minmax(0,1fr)] lg:grid-cols-2 gap-3 mt-3">
            <Panel title="Pendapatan, HPP, dan marjin tiap bulan" icon={TrendingUp} testId="prof-trend">
              <ResponsiveContainer width="100%" height={260}>
                <ComposedChart data={monthly} margin={{ top: 8, right: 8, left: 4, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke={FC.grid} />
                  <XAxis dataKey="label" tick={{ fontSize: 12 }} />
                  <YAxis tick={{ fontSize: 12 }} tickFormatter={compactIDR} width={52} />
                  <Tooltip formatter={(v, n) => [formatCurrency(v), n]} {...chartTooltip} />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                  <Bar dataKey="revenue" name="Pendapatan" fill={FC.revenue} radius={[4, 4, 0, 0]} maxBarSize={24} />
                  <Bar dataKey="cogs" name="HPP" fill={FC.amber} radius={[4, 4, 0, 0]} maxBarSize={24} />
                  <Line type="linear" dataKey="margin" name="Marjin" stroke={FC.net} strokeWidth={2.5} dot={{ r: 2 }} />
                </ComposedChart>
              </ResponsiveContainer>
            </Panel>
            <Panel title={`Marjin terbesar per ${dimLabel?.toLowerCase()}`} icon={Boxes} testId="prof-topchart">
              <ResponsiveContainer width="100%" height={260}>
                <BarChart data={topRows} layout="vertical" margin={{ top: 4, right: 16, left: 8, bottom: 4 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke={FC.grid} horizontal={false} />
                  <XAxis type="number" tick={{ fontSize: 12 }} tickFormatter={compactIDR} />
                  <YAxis type="category" dataKey="short" tick={{ fontSize: 12 }} width={96} />
                  <Tooltip formatter={(v, n) => [formatCurrency(v), n]} {...chartTooltip} />
                  <Bar dataKey="margin" name="Marjin" radius={[0, 4, 4, 0]} maxBarSize={20}>
                    {topRows.map((r, i) => <Cell key={i} fill={r.margin >= 0 ? FC.net : FC.expense} />)}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </Panel>
          </div>
        </>
      )}
      <p className="mt-2 text-fs-12 text-kn-text-2" data-testid="prof-footnote">Marjin = pendapatan barang terkirim (tanpa PPN, dikurangi nota kredit) − biaya roll saat dikirim (dikurangi barang retur yang kembali ke stok). Pesanan lama tanpa surat jalan memakai harga pokok rata-rata.{tot.landed_included
          ? <> HPP <b>termasuk biaya masuk</b> (kolom Biaya masuk memisahkan ongkos angkut, bea, dan penanganan).</>
          : <> <b>Belum ada biaya masuk</b> yang dibebankan pada periode ini.</>} Pilihan <b>Per PT</b> menampilkan marjin tiap PT.</p>
    </div>
  );
}
