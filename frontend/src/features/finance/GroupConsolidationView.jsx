/**
 * GroupConsolidationView (FINANCE) — Konsolidasi Grup + Eliminasi Intercompany.
 * Matriks Per-PT + Eliminasi + Konsolidasi untuk Laba-Rugi (tahun) & Neraca (as_of).
 * Eliminasi manual + auto-deteksi kandidat intercompany.
 * Sumber: /api/finance/consolidation/*. Gaya ikut finance existing.
 *
 * Fase 3 · P4 — D-10: angka laba-rugi di sini DIBERI LABEL "setelah eliminasi antar-PT" (beda dengan Laporan
 * Keuangan per PT/gabungan yang belum dieliminasi). L-01: pil ungu tab → PageTabs (testid `cons-tab-*` tetap).
 * L-07: matriks → `.data-table`. L-03/L-08: pop-up & bilah alat di GroupConsolidationParts.jsx. L-04 kelas C:
 * DesktopOnlyNotice di HP.
 * Fase 4 · R2 (G1-33) — peringatan entri eliminasi otomatis basi (`eliminations_stale` dari ringkasan, R6).
 * PK-31 — persen kepemilikan per PT di kepala kolom + Bagian non-pengendali/pemilik induk (K-10); eliminasi otomatis
 * antar-PT per bulan (lencana Beku / Bulan berjalan) dari `auto_eliminations`; peringatan bulan beku yang berbeda dari
 * hitung ulang (`eliminations_period_stale`).
 * MN-T3 (bagian E) — angka per PT pada pos rincian (bukan total/laba) bisa ditelusuri: PT kolom = PT aktif → Laporan
 * Keuangan PT itu pada periode yang sama (Laba-Rugi tahun / Neraca per tanggal; dari sana tiap akun → buku besar →
 * dokumen, PK-43). PT kolom ≠ PT aktif → "Pindah ke {nama PT} untuk menelusuri angka ini."; Semua PT → "Pilih satu PT
 * untuk menelusuri angka ini.". Matriks ini tidak memuat baris berkode akun (pos = jumlah kelompok akun).
 * G7-L5 — susunan sama dengan Laba Rugi (Pendapatan → HPP → Laba kotor → Beban operasional → Laba bersih) memakai `ReportTable`;
 * jenis laporan = pilihan di bilah atas seperti Laporan Keuangan; istilah Inggris diganti.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Building2, PiggyBank, RefreshCw, Scale, TrendingUp, Wallet } from "lucide-react";
import KNDatePicker from "@/components/KNDatePicker";
import { askConfirm, askReason } from "@/services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import axios, { API } from "../../services/apiClient";
import { IconButton } from "../../components/Button";
import DesktopOnlyNotice from "../../components/DesktopOnlyNotice";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import { HelpTip, ListToolbar, MetricRow } from "../../components/ListPageParts";
import OkNotice from "../../components/OkNotice";
import { formatCurrency, formatDate, todayWib } from "../../utils/formatters";
import { stripInternalCodes } from "../../utils/cleanText";
import { useAppNav } from "../../context/AppNavContext";
import { useEntityScope } from "../../context/EntityScopeContext";
import { yearOptions } from "./financeShared";
import { statusNeraca } from "./FinancialStatementsParts";
import { AutoEliminationsByMonth, OwnershipShare, PeriodStaleNotice } from "./ConsolidationPeriodParts";
import { DetectModal, EliminationModal, EliminationsPanel, StaleEliminationsNotice } from "./GroupConsolidationParts";
import ReportTable, { angkaRp } from "./ReportTable";
import { TEKS_PILIH_PT_TELUSUR, TraceNotice, TraceValue, teksPindahPt } from "./traceLedger";

// PK-31 (K-10) — persen kepemilikan grup atas PT (bawaan 100 %).
const pct = (v) => `${Number(v ?? 100).toLocaleString("id-ID", { maximumFractionDigits: 2 })}%`;

const PNL_ROWS = [
  { key: "revenue", label: "Pendapatan" },
  { key: "cogs", label: "Harga pokok penjualan" },
  { key: "gross_profit", label: "Laba kotor", hasil: true },
  { key: "opex", label: "Beban operasional" },
  { key: "net_income", label: "Laba bersih", hasil: true },
];
const BS_ROWS = [
  { key: "assets", label: "Aset" },
  { key: "liabilities", label: "Kewajiban" },
  { key: "equity", label: "Ekuitas" },
];

export default function GroupConsolidationView({ entities = [] }) {
  const [tab, setTab] = useState("pnl");
  // Bawaan dari hari ini WIB, dihitung saat layar dipasang (dulu `NOW` tingkat modul, zona perangkat).
  const [year, setYear] = useState(() => todayWib().slice(0, 4));
  const [asOf, setAsOf] = useState(() => todayWib());
  const years = useMemo(() => yearOptions(), []);
  const [data, setData] = useState(null);
  const [elims, setElims] = useState([]);
  const [accounts, setAccounts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [modal, setModal] = useState(null); // {lines?, name?}
  const [detect, setDetect] = useState(null); // ic-candidates result
  const [busy, setBusy] = useState(false);
  const [traceNotice, setTraceNotice] = useState("");
  const { go, canOpen } = useAppNav();
  const { selectedEntity } = useEntityScope();
  const canTrace = canOpen("financial-statements");
  const traceCell = (e) => {
    if (!selectedEntity || selectedEntity === "all") { setTraceNotice(TEKS_PILIH_PT_TELUSUR); return; }
    if (e.entity_id !== selectedEntity) { setTraceNotice(teksPindahPt(e.short_name || e.entity_name)); return; }
    setTraceNotice("");
    go("financial-statements", { preset: tab === "pnl"
      ? { tab: "pl", start: `${year}-01-01`, end: `${year}-12-31`, from: { view: "group-consolidation" } }
      : { tab: "bs", end: asOf, from: { view: "group-consolidation" } } });
  };

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const [s, e] = await Promise.all([
        axios.get(`${API}/finance/consolidation/summary`, { params: { year, as_of: asOf } }),
        axios.get(`${API}/finance/consolidation/eliminations`),
      ]);
      setData(s.data); setElims(Array.isArray(e.data) ? e.data : []);
    } catch (err) {
      setError(apiErrorText(err, "Gagal memuat konsolidasi."));
    } finally { setLoading(false); }
  }, [year, asOf]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    axios.get(`${API}/gl/accounts`).then((r) => {
      const opts = (r.data || [])
        .filter((a) => !/-0000$/.test(a.code) && !/-\d000$/.test(a.code))
        .map((a) => ({ value: a.code, label: `${a.code} — ${a.name}` }));
      setAccounts(opts);
    }).catch(() => {});
  }, []);

  const removeElim = async (el) => {
    // Berdampak UANG (laporan konsolidasi grup) → alasan wajib & ikut tercatat di audit.
    const reason = await askReason({
      title: `Hapus eliminasi "${el.name}"?`,
      message: "Laporan konsolidasi grup akan berubah karena pasangan transaksi ini tidak "
        + "lagi dieliminasi.",
      reasonLabel: "Alasan penghapusan",
      confirmLabel: "Hapus eliminasi",
      danger: true,
      testId: "elim-delete-confirm",
    });
    if (reason === null) return;
    setBusy(true); setError("");
    try { await axios.delete(`${API}/finance/consolidation/eliminations/${el.id}`, { params: { reason } }); setNotice("Eliminasi dihapus."); load(); }
    catch (e) { setError(apiErrorText(e, "Gagal menghapus eliminasi.")); }
    finally { setBusy(false); }
  };

  const runDetect = async () => {
    setBusy(true); setError("");
    try {
      const r = await axios.get(`${API}/finance/consolidation/ic-candidates`, { params: { as_of: asOf } });
      setDetect(r.data);
    } catch (e) { setError(apiErrorText(e, "Gagal mencari saldo antar-PT.")); }
    finally { setBusy(false); }
  };

  /**
   * FASE G-6 (US7) — sinkronkan eliminasi transaksi antar-PT.
   *
   * Eliminasi ini SUDAH dijaga otomatis setiap transaksi antar-PT dikonfirmasi /
   * dilunasi / dibatalkan. Tombol ini untuk **data lama (backfill)** dan untuk
   * memastikan angkanya masih pas — laporan ini kehilangan artinya kalau margin
   * antar-PT masih ikut terhitung sebagai laba grup.
   */
  const syncG6 = async () => {
    if (!(await askConfirm({
      title: "Hitung ulang eliminasi antar-PT?",
      message: "Entri eliminasi otomatis per bulan dihitung ulang dari data antar-PT bertanggal; bulan yang sudah "
        + "ditutup di kedua PT tidak ditimpa. Jurnal tiap PT tidak berubah.",
      confirmLabel: "Hitung ulang",
    }))) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const r = await axios.post(`${API}/consolidation/sync-g6`, {}, { params: { as_of: asOf } });
      const d = r.data || {};
      setNotice(
        `Eliminasi antar-PT dihitung ulang dari ${d.pairs_seen || 0} transaksi: ${d.created || 0} baru, ` +
        `${d.updated || 0} diperbarui, ${d.removed || 0} dihapus, ${d.skipped_existing || 0} sudah pas.`
        + ((d.stale || []).length ? ` ${(d.stale || []).length} bulan beku berbeda dari hitung ulang.` : ""));
      load();
    } catch (e) {
      setError(stripInternalCodes(e.response?.data?.detail) || "Gagal menghitung ulang eliminasi antar-PT.");
    } finally { setBusy(false); }
  };

  /** M-3 — eliminasi dari PASANGAN jurnal transfer antar-PT lama (at-cost). */
  const syncPairs = async () => {
    if (!(await askConfirm({
      title: "Ambil eliminasi dari pasangan jurnal lama?",
      message: `Entri eliminasi baru dibuat dari pasangan jurnal transfer antar-PT lama (per ${formatDate(asOf)}). `
        + "Laporan konsolidasi grup ikut berubah; jurnal tiap PT tidak berubah.",
      confirmLabel: "Ambil",
    }))) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const r = await axios.post(`${API}/finance/consolidation/eliminations/sync-from-pairs`,
                                 {}, { params: { as_of: asOf } });
      const d = r.data || {};
      setNotice(
        `Eliminasi dari ${d.pairs_seen || 0} pasangan jurnal: ${d.created || 0} baru, ${d.skipped_existing || 0} sudah ada.`);
      load();
    } catch (e) {
      setError(apiErrorText(e, "Gagal mengambil eliminasi dari pasangan jurnal."));
    } finally { setBusy(false); }
  };

  const useCandidatesAsDraft = () => {
    const lines = (detect?.suggested_lines || []).map((l) => ({
      account_code: l.account_code, debit: l.debit || 0, credit: l.credit || 0, description: l.description || "",
    }));
    setDetect(null);
    setModal({ name: "Eliminasi antar-PT (dari saldo yang ditemukan)", lines: lines.length ? lines : undefined });
  };

  const entityCols = data?.entities || [];
  // PK-31 — entri eliminasi otomatis antar-PT per bulan datang dari ringkasan (dihitung dari data bertanggal);
  // daftar koleksi di tab Eliminasi tinggal entri manual & pasangan jurnal lama.
  const autoElims = Array.isArray(data?.auto_eliminations) ? data.auto_eliminations : [];
  const manualElims = elims.filter((e) => !e.source_g6_pair_id);
  const barisMatriks = (daftar) => (data ? daftar.map((row) => ({
    id: row.key, nama: row.label, jenis: row.hasil ? "akhir" : "akun", testId: `cons-row-${row.key}`,
    ...Object.fromEntries(entityCols.map((e) => [e.entity_id, (
      <TraceValue enabled={canTrace && !row.hasil} onClick={() => traceCell(e)} testId={`cons-trace-${row.key}-${e.entity_id}`} title="Telusuri angka ini">{angkaRp(e[row.key])}</TraceValue>
    )])),
    eliminasi: Number(data.elimination?.[row.key] || 0), eliminasiId: `cons-elim-${row.key}`,
    grup: Number(data.consolidated?.[row.key] || 0), grupId: `cons-consolidated-${row.key}`,
  })) : []);
  const kolomMatriks = [
    ...entityCols.map((e) => ({ key: e.entity_id, header: Number(e.ownership_pct ?? 100) < 100
      ? <span data-testid={`cons-ownership-${e.entity_id}`}>{e.short_name} ({pct(e.ownership_pct)})</span>
      : <span data-testid={`cons-ownership-${e.entity_id}`} title={`Kepemilikan ${pct(e.ownership_pct)}`}>{e.short_name}</span> })),
    { key: "eliminasi", header: "Eliminasi", selisih: true }, { key: "grup", header: "Grup", utama: true },
  ];
  const grup = data?.consolidated || {};
  const status = statusNeraca({ balanced: data?.balanced, loading });
  const kartu = {
    pnl: [
      { label: `Pendapatan grup ${year}`, value: formatCurrency(grup.revenue), icon: TrendingUp, hint: `${entityCols.length} PT, setelah eliminasi` },
      { label: "Laba kotor", value: formatCurrency(grup.gross_profit), icon: Wallet },
      { label: "Beban operasional", value: formatCurrency(grup.opex), icon: Building2 },
      { label: "Laba bersih", value: formatCurrency(grup.net_income), icon: PiggyBank, tone: Number(grup.net_income || 0) < 0 ? "var(--kn-danger-text)" : undefined },
    ],
    bs: [
      { label: "Aset grup", value: formatCurrency(grup.assets), icon: Building2, hint: `Per ${formatDate(asOf)}, setelah eliminasi` },
      { label: "Kewajiban", value: formatCurrency(grup.liabilities), icon: Wallet },
      { label: "Ekuitas", value: formatCurrency(grup.equity), icon: PiggyBank },
      { label: "Status neraca", value: status.teks, icon: Scale, tone: status.warna, testId: "cons-balanced" },
    ],
  }[tab];

  return (
    <div data-testid="group-consolidation-view">
      <DesktopOnlyNotice testId="cons-desktop-notice" what="Konsolidasi grup" hint="Semua fungsi tetap bisa dipakai di HP." />
      <ListToolbar testId="cons-toolbar" actions={(
        <>
          <HelpTip label="Konsolidasi" testId="cons-pnl-caption" text="Grup = jumlah semua PT ditambah eliminasi antar-PT. Eliminasi menghapus transaksi antar-PT supaya tidak terhitung dua kali; hanya mengubah laporan grup, bukan jurnal tiap PT." />
          <IconButton icon={RefreshCw} label="Muat ulang" testId="cons-refresh" onClick={load} />
        </>
      )}>
        <FilterSelect testId="cons-tab" ariaLabel="Laporan" value={tab} onChange={setTab} options={[
          { key: "pnl", label: "Laba Rugi" }, { key: "bs", label: "Neraca" }, { key: "elim", label: "Eliminasi antar-PT", count: manualElims.length + autoElims.length }]} />
        {tab === "pnl"
          ? <FilterSelect testId="cons-year" ariaLabel="Tahun" value={year} onChange={setYear} options={years.map((y) => ({ key: y.value, label: y.label }))} />
          : <span className="inline-flex items-center gap-2 text-fs-13"><span className="text-kn-text-2">Per tanggal</span>
            <KNDatePicker data-testid="cons-asof" className="w-[164px]" clearable={false} value={asOf} onChange={setAsOf} /></span>}
      </ListToolbar>
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="cons-error" />
      {/* Fase 4 · R2 (G1-33) — entri eliminasi basi dari server (R6); diam bila field tidak ada. */}
      <StaleEliminationsNotice stale={data?.eliminations_stale} />
      <PeriodStaleNotice stale={data?.eliminations_period_stale} />
      <TraceNotice notice={traceNotice} onDismiss={() => setTraceNotice("")} testId="cons-trace-notice" />
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="cons-notice" />

      {(loading || data) && (tab !== "elim" ? (
        <>
          <div className="mb-3"><MetricRow testId="cons-angka" items={kartu} /></div>
          <ReportTable testId={`cons-matrix-${tab}`} kepala={tab === "pnl" ? `Laba Rugi ${year} (Rp)` : `Neraca per ${formatDate(asOf)} (Rp)`} loading={loading}
            rows={loading ? [] : barisMatriks(tab === "pnl" ? PNL_ROWS : BS_ROWS)} kolom={kolomMatriks} what="konsolidasi" />
          {!loading && <OwnershipShare data={data} year={year} asOf={asOf} />}
        </>
      ) : (
        <>
          <AutoEliminationsByMonth entries={autoElims} />
          <EliminationsPanel elims={manualElims} hasAuto={autoElims.length > 0} onAdd={() => setModal({})} onDetect={runDetect}
            onDelete={removeElim} onSyncG6={syncG6} onSyncPairs={syncPairs} busy={busy} />
        </>
      ))}

      {modal && (
        <EliminationModal initial={modal} accounts={accounts} entities={entities}
          onClose={() => setModal(null)} onSaved={() => { setModal(null); load(); setNotice("Eliminasi tersimpan."); }} />
      )}
      {detect && (
        <DetectModal detect={detect} onClose={() => setDetect(null)} onUse={useCandidatesAsDraft} />
      )}
    </div>
  );
}
