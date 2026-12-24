/**
 * FinancialStatementsView (FINANCE) — Laporan Keuangan: Laba-Rugi & Neraca.
 * Diturunkan dari GL (journal_entries + gl_accounts). Akses admin/manager.
 * Sumber: /api/finance/income-statement, /api/finance/balance-sheet (+ export.csv).
 *
 * G7-L5 — susunan baku Laporan: jenis laporan, rentang tanggal, dan Unduh dalam SATU bilah; empat kartu angka; satu tabel satu
 * baris teks per akun (`ReportTable`). Laba Rugi dibaca Pendapatan → HPP → Laba Kotor → Beban → Laba Bersih.
 *
 * PK-16 (UX-06, RC-01, RP-02, K-15) — tiap tab menyebut PT angkanya (`EntityScopeBanner`, `scope_meta` server);
 * gagal memuat → data dikosongkan (tidak ada angka periode lama); nama berkas unduhan memuat PT / `gabungan`.
 *
 * PK-43 (UX-13, `02` L8) — tiap baris akun Laba-Rugi/Neraca = tautan ke mutasinya di Jurnal & Buku Besar › Buku Besar
 * (`go("general-ledger", { preset: { tab: "ledger", code, start, end, from: "financial-statements", fromTab } })`;
 * Laba-Rugi mengirim rentang periodenya, Neraca `end` = tanggal neraca). Tombol kembali di buku besar membawa tab dan
 * periode yang sama (`preset.start`/`preset.end`) supaya laporan yang tadi dilihat terbuka lagi.
 */
import { apiErrorText } from "../../utils/apiError";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Building2, Download, Layers, PiggyBank, Receipt, RefreshCw, Scale, TrendingDown, TrendingUp, Wallet } from "lucide-react";
import KNDatePicker from "@/components/KNDatePicker";
import axios, { API } from "../../services/apiClient";
import Button, { IconButton } from "../../components/Button";
import DateRangeFilter from "../../components/DateRangeFilter";
import DesktopOnlyNotice from "../../components/DesktopOnlyNotice";
import EntityScopeBanner, { useScopeMeta, scopeFileTag } from "../../components/EntityScopeBanner";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import KNMonthPicker from "../../components/KNMonthPicker";
import { HelpTip, ListToolbar, MetricRow } from "../../components/ListPageParts";
import { useAppNav } from "../../context/AppNavContext";
import useViewPreset from "../../hooks/useViewPreset";
import { formatCurrency, formatDate, formatPct, todayWib } from "../../utils/formatters";
import CashFlowTab from "./CashFlowTab";
import EquityChangesTab from "./EquityChangesTab";
import { barisLabaRugi, barisNeraca, statusNeraca } from "./FinancialStatementsParts";
import ReportTable from "./ReportTable";
import { endOfPrevMonthWib, entityParam, saveBlob, yearOptions, ytdRangeWib } from "./financeShared";
import { TraceNotice, traceDecision } from "./traceLedger";   // MN-T3 — Semua PT: petunjuk, bukan buku besar gabungan

const pad = (n) => String(n).padStart(2, "0");
const lastDay = (y, m) => new Date(Number(y), Number(m), 0).getDate();   // jumlah hari bulan itu (tak bergantung zona)

const TABS = [
  { key: "pl", label: "Laba Rugi" },
  { key: "bs", label: "Neraca" },
  { key: "cf", label: "Arus Kas" },
  { key: "eq", label: "Perubahan Ekuitas" },
];
// Cara memilih periode Laba Rugi: rentang bebas, satu bulan, atau satu tahun penuh.
const CARA = [{ key: "range", label: "Rentang tanggal" }, { key: "month", label: "Satu bulan" }, { key: "year", label: "Satu tahun" }];

export default function FinancialStatementsView({ selectedEntity }) {
  // Fase 3 · P4 (D-10) — layar UTAMA laba-rugi: Dasbor/BI/Konsolidasi/Tutup Buku menautkan ke sini dengan preset
  // tab (`{ tab: "pl" }`).
  const preset = useViewPreset("financial-statements", (p) => {
    if (p.tab && TABS.some((t) => t.key === p.tab)) setTab(p.tab);
  });
  const [tab, setTab] = useState(() => (TABS.some((t) => t.key === preset?.tab) ? preset.tab : "pl"));
  // PK-43 — kembali dari buku besar: periode laporan yang tadi dilihat (rentang Laba-Rugi / tanggal Neraca).
  const [restore] = useState(() => (preset?.end ? { start: preset.start || "", end: preset.end } : null));
  const { go, canOpen } = useAppNav();
  const [traceNotice, setTraceNotice] = useState("");
  const drill = (fromTab, range) => (canOpen("general-ledger") ? (code) => {
    const d = traceDecision({ code, range, selectedEntity, from: "financial-statements", fromTab });
    if (!d) return;
    if (d.notice) { setTraceNotice(d.notice); return; }
    go("general-ledger", { preset: d.preset });
  } : undefined);
  const pemilih = <FilterSelect testId="fs-tab" ariaLabel="Jenis laporan" value={tab} onChange={setTab} options={TABS} />;

  return (
    <div data-testid="financial-statements-view">
      <DesktopOnlyNotice testId="fs-desktop-notice" what="Laporan Keuangan" hint="Semua fungsi tetap bisa dipakai di HP." />
      <TraceNotice notice={traceNotice} onDismiss={() => setTraceNotice("")} testId="fs-trace-notice" />
      {tab === "pl" && <IncomeStatementTab selectedEntity={selectedEntity} drill={drill} restore={restore} pemilih={pemilih} />}
      {tab === "bs" && <BalanceSheetTab selectedEntity={selectedEntity} drill={drill} restore={restore} pemilih={pemilih} />}
      {tab === "cf" && <CashFlowTab selectedEntity={selectedEntity} pemilih={pemilih} />}
      {tab === "eq" && <EquityChangesTab selectedEntity={selectedEntity} pemilih={pemilih} />}
    </div>
  );
}

// ═════════════════════════════════════════════════════════════════════════════
//  LABA-RUGI (Income Statement)
// ═════════════════════════════════════════════════════════════════════════════
function IncomeStatementTab({ selectedEntity, drill, restore, pemilih }) {
  const [mode, setMode] = useState("range");   // range | month | year
  // 15 Nov — bawaan dari hari ini WIB, dihitung saat tab dipasang (dulu `NOW` tingkat modul + tanggal zona perangkat:
  // di perangkat UTC pukul 00.00–07.00 WIB rentang berakhir kemarin → jurnal hari ini tidak tampil).
  // MN-T3 — rentang dari telusur (restore) tetap didahulukan.
  const [range, setRange] = useState(() => (restore?.start && restore?.end ? { start: restore.start, end: restore.end }
    : ytdRangeWib()));
  const [bulan, setBulan] = useState(() => todayWib().slice(0, 7));
  const [tahun, setTahun] = useState(() => todayWib().slice(0, 4));
  const years = useMemo(() => yearOptions(), []);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const scope = useScopeMeta(data?.scope_meta);

  const effRange = useMemo(() => {
    if (mode === "range") return { start: range.start, end: range.end };
    if (mode === "year") return { start: `${tahun}-01-01`, end: `${tahun}-12-31` };
    const [y, m] = bulan.split("-");
    return { start: `${y}-${m}-01`, end: `${y}-${m}-${pad(lastDay(y, m))}` };
  }, [mode, range, bulan, tahun]);

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const params = { ...entityParam(selectedEntity) };
      if (effRange.start) params.start = effRange.start;
      if (effRange.end) params.end = effRange.end;
      const res = await axios.get(`${API}/finance/income-statement`, { params });
      setData(res.data || null);
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat Laba-Rugi."));
      setData(null);   // PK-16 (RP-04) — angka periode sebelumnya tidak boleh tertinggal di layar saat periode baru gagal
    } finally {
      setLoading(false);
    }
  }, [selectedEntity, effRange]);

  useEffect(() => { load(); }, [load]);

  const doExport = async () => {
    try {
      const res = await axios.get(`${API}/finance/income-statement/export.csv`, {
        params: { ...entityParam(selectedEntity), start: effRange.start, end: effRange.end },
        responseType: "blob",
      });
      saveBlob(res.data, `laba-rugi_${scopeFileTag(scope)}_${effRange.start || "awal"}_${effRange.end || "akhir"}.csv`);
    } catch (e) { setError("Gagal mengunduh CSV."); }
  };

  const beban = (data?.sections || []).find((x) => x.key === "opex");
  const terbesar = [...(beban?.lines || [])].sort((x, y) => Number(y.amount || 0) - Number(x.amount || 0))[0];
  const rugi = Number(data?.net_income ?? 0) < 0;
  return (
    <div data-testid="fs-income-statement">
      <ListToolbar testId="fs-pl-toolbar" actions={(
        <>
          <HelpTip label="Laba Rugi" text="Diturunkan dari jurnal yang tidak dianulir. Laba bersih = pendapatan dikurangi HPP dan beban operasional. Klik nama akun untuk melihat mutasinya di buku besar." />
          <IconButton icon={RefreshCw} label="Muat ulang" testId="fs-pl-refresh" onClick={load} />
          <Button icon={Download} testId="fs-pl-export" onClick={doExport}>Unduh</Button>
        </>
      )}>
        {pemilih}
        <FilterSelect testId="fs-pl-mode" ariaLabel="Cara memilih periode" value={mode} onChange={setMode} options={CARA} />
        {mode === "range" && <DateRangeFilter startTestId="fs-pl-start" endTestId="fs-pl-end" start={range.start} end={range.end} clearable={false} onChange={setRange} />}
        {mode === "month" && <KNMonthPicker data-testid="fs-pl-period-month" value={bulan} onChange={setBulan} className="w-[180px]" />}
        {mode === "year" && <FilterSelect testId="fs-pl-period-year" ariaLabel="Tahun" value={tahun} onChange={setTahun}
          options={years.map((y) => ({ key: y.value, label: y.label }))} />}
      </ListToolbar>
      <EntityScopeBanner meta={scope} />
      <div className="mb-3"><MetricRow testId="fs-pl-angka" items={[
        { label: "Pendapatan", value: formatCurrency(data?.revenue_total), icon: TrendingUp, testId: "fs-pl-kpi-revenue",
          hint: `${formatDate(effRange.start)} s/d ${formatDate(effRange.end)}` },
        { label: "Laba kotor", value: formatCurrency(data?.gross_profit), icon: Layers, testId: "fs-pl-kpi-gross", hint: `Marjin ${formatPct(Number(data?.gross_margin ?? 0))}` },
        { label: "Beban operasional", value: formatCurrency(beban?.total), icon: Receipt, testId: "fs-pl-kpi-opex", hint: terbesar ? `Terbesar: ${terbesar.name}` : undefined },
        { label: rugi ? "Rugi bersih" : "Laba bersih", value: formatCurrency(data?.net_income), icon: rugi ? TrendingDown : PiggyBank, testId: "fs-pl-kpi-net",
          tone: rugi ? "var(--kn-danger-text)" : undefined, hint: `Marjin bersih ${formatPct(Number(data?.net_margin ?? 0))}` },
      ]} /></div>
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="fs-pl-error" />
      {(loading || data) && (
        <ReportTable testId="fs-pl-table" loading={loading} rows={loading ? [] : barisLabaRugi(data)} what="laba rugi"
          kolom={[{ key: "nilai", header: "Jumlah (Rp)" }]} onAkun={drill?.("pl", { start: effRange.start, end: effRange.end })} />
      )}
    </div>
  );
}

// ═════════════════════════════════════════════════════════════════════════════
//  NERACA (Balance Sheet)
// ═════════════════════════════════════════════════════════════════════════════
function BalanceSheetTab({ selectedEntity, drill, restore, pemilih }) {
  const [asOf, setAsOf] = useState(() => (restore?.end && !restore.start ? restore.end : todayWib()));
  const onLine = drill?.("bs", { end: asOf });
  const [comparative, setComparative] = useState(true);
  const [compareAsOf, setCompareAsOf] = useState(() => endOfPrevMonthWib());
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const scope = useScopeMeta(data?.scope_meta);

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const params = { ...entityParam(selectedEntity) };
      if (asOf) params.as_of = asOf;
      if (comparative && compareAsOf) params.compare_as_of = compareAsOf;
      const res = await axios.get(`${API}/finance/balance-sheet`, { params });
      setData(res.data || null);
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat Neraca."));
      setData(null);   // FE-12 — jangan biarkan hasil periode lama tampil (dan "Seimbang") untuk periode yang gagal dimuat
    } finally {
      setLoading(false);
    }
  }, [selectedEntity, asOf, comparative, compareAsOf]);

  useEffect(() => { load(); }, [load]);

  const doExport = async () => {
    try {
      const res = await axios.get(`${API}/finance/balance-sheet/export.csv`, {
        params: { ...entityParam(selectedEntity), as_of: asOf, ...(comparative && compareAsOf ? { compare_as_of: compareAsOf } : {}) },
        responseType: "blob",
      });
      saveBlob(res.data, `neraca_${scopeFileTag(scope)}_${asOf}.csv`);
    } catch (e) { setError("Gagal mengunduh CSV."); }
  };

  const isComp = data?.comparative;
  const status = statusNeraca({ balanced: data?.balanced, loading });

  return (
    <div data-testid="fs-balance-sheet">
      <ListToolbar testId="fs-bs-toolbar" actions={(
        <>
          {/* Keputusan pemilik K-01/K-02 (26 Okt) — Neraca = buku besar; layar operasional memakai sub-buku. Disebut terang. */}
          <HelpTip label="Neraca" testId="bs-source-label" text={"Sumber: saldo buku besar. Ekuitas termasuk laba tahun berjalan sehingga aset = kewajiban + ekuitas. "
            + "Piutang Usaha hanya memuat penjualan yang sudah dikirim, sedangkan layar Piutang dan Dasbor Keuangan memakai dokumen yang belum lunas "
            + "(termasuk pesanan yang belum dikirim), jadi angkanya bisa lebih besar. Kas dan setara kas = saldo buku besar akun kas dan bank."} />
          <IconButton icon={RefreshCw} label="Muat ulang" testId="fs-bs-refresh" onClick={load} />
          <Button icon={Download} testId="fs-bs-export" onClick={doExport}>Unduh</Button>
        </>
      )}>
        {pemilih}
        <span className="inline-flex items-center gap-2 text-fs-13"><span className="text-kn-text-2">Per tanggal</span>
          <KNDatePicker tanpaHari data-testid="fs-bs-asof" className="w-[164px]" clearable={false} value={asOf} onChange={setAsOf} /></span>
        <label className="inline-flex cursor-pointer select-none items-center gap-2 text-fs-13" data-testid="fs-bs-compare-toggle">
          <input type="checkbox" className="h-4 w-4 accent-kn-action" checked={comparative} onChange={(e) => setComparative(e.target.checked)} />
          Bandingkan dengan
        </label>
        {comparative && <KNDatePicker tanpaHari data-testid="fs-bs-compare-asof" className="w-[164px]" clearable={false} value={compareAsOf} onChange={setCompareAsOf} />}
      </ListToolbar>
      <EntityScopeBanner meta={scope} />
      <div className="mb-3"><MetricRow testId="fs-bs-angka" items={[
        { label: "Total aset", value: formatCurrency(data?.assets_total), icon: Building2, testId: "fs-bs-kpi-assets", hint: `Per ${formatDate(asOf)}` },
        { label: "Total kewajiban", value: formatCurrency(data?.liabilities_total), icon: Wallet, testId: "fs-bs-kpi-liab" },
        { label: "Total ekuitas", value: formatCurrency(data?.equity_total), icon: PiggyBank, testId: "fs-bs-kpi-equity" },
        { label: "Status neraca", value: status.teks, icon: Scale, tone: status.warna, testId: "fs-bs-kpi-balanced" },
      ]} /></div>
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="fs-bs-error" />
      {(loading || data) && (
        <ReportTable testId="fs-bs-table" loading={loading} rows={loading ? [] : barisNeraca(data)} onAkun={onLine} what="neraca"
          kolom={[{ key: "nilai", header: `${formatDate(asOf)} (Rp)` },
            ...(isComp ? [{ key: "banding", header: `${formatDate(compareAsOf)} (Rp)` }, { key: "selisih", header: "Perubahan (Rp)", selisih: true }] : [])]} />
      )}
    </div>
  );
}
