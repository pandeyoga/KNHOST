/**
 * GeneralLedger (EPIC7-C) — Jurnal Umum, Neraca Saldo, Buku Besar.
 * Akses admin/manager (permission "accounting"). Sumber: /api/gl/*.
 * PK-16 — SATU banner PT (`scope_meta` /gl/summary) di atas KPI berlaku untuk tab Jurnal, Neraca Saldo & Buku Besar
 * (cakupan ketiganya sama: header PT); gagal memuat ringkasan → KPI dikosongkan.
 * PK-43 (UX-13, `02` L8) — preset navigasi (`useViewPreset`): `{tab, code, start, end, from, fromTab}`. Dari Laporan
 * Keuangan (`from: "financial-statements"`) tampil tombol **← Kembali ke Laporan Keuangan** di atas tab (tab & periode
 * asal). Baris buku besar membuka rincian jurnal; rincian jurnal membuka dokumen sumbernya (`onOpenDocument`) dan
 * bilah kembali dokumen itu membawa preset buku besar yang sama.
 * MN-T2 — tab "Rekonsiliasi Persediaan" dan "Suspense" pindah ke Tutup Buku (seksi lipat "Persediaan vs buku besar" dan
 * "Akun sementara"); layar ini tinggal Jurnal · Neraca Saldo · Buku Besar + satu tautan ke Tutup Buku. Preset lama
 * `{tab: "recon" | "suspense"}` dialihkan ke `closing` `{seksi}` (bila peran boleh membuka Tutup Buku).
 * G7-L5 — jurnal satu baris teks per jurnal + saringan rentang tanggal (`start`/`end` server); kepala & tombol memakai komponen baku.
 */
import { apiErrorText } from "../../utils/apiError";
import { useCallback, useEffect, useMemo, useState } from "react";
import { RefreshCw, FileStack, Scale, BookOpen, Plus, ArrowLeft, ArrowRight } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import Button, { IconButton } from "../../components/Button";
import DateRangeFilter from "../../components/DateRangeFilter";
import EmptyState from "../../components/EmptyState";
import ListToolbar from "../../components/ListToolbar";
import MetricRow from "../../components/MetricRow";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import { usePagedList } from "../../hooks/usePagedList";
import KNSelect from "../../components/KNSelect";
import { formatCurrency, formatDate } from "../../utils/formatters";
import JournalEntryModal from "./JournalEntryModal";
import JournalDetailModal from "./JournalDetailModal";
import { TrialBalanceTab, LedgerTab } from "./GeneralLedgerTabs";
import DesktopOnlyNotice from "../../components/DesktopOnlyNotice";
import EntityScopeBanner from "../../components/EntityScopeBanner";
import PageTabs from "../../components/PageTabs";
import { SOURCE_LABELS, sourceLabel } from "./glSourceLabels";
import { askConfirm } from "../../services/confirmService";
import useIntentKey from "../../hooks/useIntentKey";
import { moneyPost } from "../../utils/moneyRequest";
import useViewPreset from "../../hooks/useViewPreset";
import { useAppNav } from "../../context/AppNavContext";
import useJournalActions, { izinAkuntansi } from "./useJournalActions";   // PK-43 — anulir/balik dari tab Jurnal & Buku Besar
import JournalProposalsPanel, { JournalProposalBanner } from "./JournalProposalsPanel";   // KF-T6
import FilterSelect from "../../components/FilterSelect";   // pola UI 16 Nov — saringan dropdown (dulu FilterChips)
import EntityGatedButton, { EntityGateNote } from "../../components/EntityGatedButton";   // PK-42 (UX-05)

const TONE_GRAY = "bg-kn-neutral-soft text-kn-text-2";
const SOURCE_META_BASE = {
  manual: { label: "Manual", tone: "bg-kn-action-soft text-kn-action" },
  sales_order: { label: "Penjualan", tone: "bg-kn-success-soft text-kn-success-text" },
  cash_transaction: { label: "Kas", tone: "bg-kn-action-soft text-kn-action" },
  reversal: { label: "Pembalik", tone: "bg-kn-warning-soft text-kn-warning-text" },
};
// Audit UI 24 Okt (069): kolom Sumber dulu menampilkan kode mentah ("shipment_cogs", …). Peta label kini di
// glSourceLabels.js (G1-07: dipakai juga panel "Kenapa berselisih?"); kode baru tetap dibaca manusiawi.
const SOURCE_META = {
  ...Object.fromEntries(Object.entries(SOURCE_LABELS).map(([k, label]) => [k, { label, tone: TONE_GRAY }])),
  ...SOURCE_META_BASE,
};
const sourceMeta = (code) => SOURCE_META[code] || { label: sourceLabel(code), tone: TONE_GRAY };
const TABS = [
  { id: "journal", label: "Jurnal", icon: FileStack },
  { id: "trial", label: "Neraca Saldo", icon: Scale },
  { id: "ledger", label: "Buku Besar", icon: BookOpen },
];
/** MN-T2 — preset tab lama → seksi di layar Tutup Buku. */
export const TAB_PINDAH_KE_TUTUP_BUKU = { recon: "persediaan", suspense: "akun-sementara" };
export const TEKS_PINDAH = "Rekonsiliasi persediaan dan akun sementara kini di Tutup Buku";

// UAT 24 Okt (audit UI tahap 2) — G1-15: tanggal tampilan satu format ("25 Okt 2026", WIB) via formatDate.
const fmtDate = (iso) => formatDate(iso);

// FASE P6 — kolom Unduh CSV jurnal. Label "Sumber" & "Status" memakai kata yang SAMA
// dengan yang terbaca di tabel (bukan kode mentah `void`/`sales_order`), supaya berkasnya
// bisa dibaca orang yang tidak menghafal kode internal.
const JOURNAL_CSV_COLUMNS = [
  { key: "number", header: "No Jurnal" },
  { key: "date", header: "Tanggal", type: "date" },
  { header: "Sumber", get: (je) => (je.source_type ? sourceMeta(je.source_type).label : "") },
  { key: "source_label", header: "Rujukan Sumber" },
  { key: "description", header: "Keterangan" },
  { key: "total_debit", header: "Nilai", type: "num" },
  { header: "Status", get: (je) => (je.status === "void" ? "Anulir" : "Terposting") },
];

const TAB_IDS = TABS.map((t) => t.id);
// PK-43 — asal "Laporan Keuangan": tab & periode laporan untuk tombol kembali. MN-T3 — juga Arus Kas & Perubahan Ekuitas.
const REPORT_LABEL = { pl: "Laba-Rugi", bs: "Neraca", cf: "Arus Kas", eq: "Perubahan Ekuitas" };
const reportOrigin = (p) => (p?.from === "financial-statements"
  ? { tab: p.fromTab || "pl", start: p.fromTab === "bs" ? "" : (p.start || ""), end: p.end || "" } : null);

export default function GeneralLedger({ selectedEntity, entities = [], focusDoc, onClearFocus, onOpenDocument }) {
  const { go, canOpen } = useAppNav();
  const bukaTutupBuku = canOpen("closing");
  const preset = useViewPreset("general-ledger", (p) => {
    if (TAB_PINDAH_KE_TUTUP_BUKU[p.tab] && bukaTutupBuku) {
      go("closing", { preset: { seksi: TAB_PINDAH_KE_TUTUP_BUKU[p.tab] } });
      return;
    }
    if (TAB_IDS.includes(p.tab)) setTab(p.tab);
    if (p.code) { setLedgerCode(p.code); setLedgerRange({ start: p.start || "", end: p.end || "" }); }
    setFromReport(reportOrigin(p));
  });
  const [tab, setTab] = useState(() => (TAB_IDS.includes(preset?.tab) ? preset.tab : "journal"));
  const [fromReport, setFromReport] = useState(() => reportOrigin(preset));
  const [focusJe, setFocusJe] = useState(null);
  // Dibuka dari Jejak Dokumen → langsung tampilkan jurnal yang diklik.
  useEffect(() => {
    if (!focusDoc?.focus_id) return;
    setTab("journal");
    axios.get(`${API}/gl/journal/${focusDoc.focus_id}`)
      .then((r) => setFocusJe({ ...r.data, _from_trace: focusDoc.from_trace || null }))
      .catch((e) => setError(apiErrorText(e, "Jurnal tidak ditemukan / di luar badan usaha aktif.")))
      .finally(() => onClearFocus && onClearFocus());
  }, [focusDoc?.focus_id]); // eslint-disable-line react-hooks/exhaustive-deps
  const [summary, setSummary] = useState(null);
  const [accounts, setAccounts] = useState([]);
  const [error, setError] = useState("");
  const [syncing, setSyncing] = useState(false);
  const [showModal, setShowModal] = useState(false);
  const [notice, setNotice] = useState("");
  const [ledgerCode, setLedgerCode] = useState(() => preset?.code || "");
  const [ledgerRange, setLedgerRange] = useState(() => ({ start: preset?.code ? preset.start || "" : "",
    end: preset?.code ? preset.end || "" : "" }));
  // PK-43 — buka dokumen sumber; bilah "← Kembali ke …" di layar dokumen membawa preset buku besar yang sedang dilihat.
  const openSource = onOpenDocument ? (link) => onOpenDocument({ ...link, origin: { view: "general-ledger",
    preset: tab === "ledger" && ledgerCode ? { tab: "ledger", code: ledgerCode, ...ledgerRange,
      ...(fromReport ? { from: "financial-statements", fromTab: fromReport.tab } : {}) } : { tab } } }) : undefined;
  // PK-12 — kunci idempotensi untuk tulis ke /gl/ (kirim ulang setelah koneksi putus diputar ulang server).
  const syncIntent = useIntentKey("glsync");

  // PK-36 — bagan akun PT yang sedang dibuka: tanda `manual_allowed` (akun kontrol) mengikuti pengaturan & pemetaan
  // PT itu; "Semua PT" → lapisan global.
  const accEntity = selectedEntity && selectedEntity !== "all" ? selectedEntity : "";
  const loadMeta = useCallback(async () => {
    try {
      const [s, a] = await Promise.all([
        axios.get(`${API}/gl/summary`),
        axios.get(`${API}/gl/accounts`, accEntity ? { params: { entity_id: accEntity } } : undefined),
      ]);
      setSummary(s.data || null);
      setAccounts(Array.isArray(a.data) ? a.data : []);
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat data GL."));
      setSummary(null);   // PK-16 (RP-04) — KPI tidak menyisakan angka permintaan sebelumnya
    }
  }, [accEntity]);

  useEffect(() => { loadMeta(); }, [loadMeta]);

  const [refreshKey, setRefreshKey] = useState(0);
  const refreshAll = () => { setRefreshKey((k) => k + 1); loadMeta(); };

  const runSync = async () => {
    // G1-16 — Sinkronkan memposting jurnal otomatis untuk transaksi yang belum berjurnal → konfirmasi dulu.
    if (!(await askConfirm({
      title: "Sinkronkan jurnal otomatis?",
      message: "Penjualan & transaksi kas yang belum berjurnal akan diposting ke buku besar sekarang. "
        + "Jurnal yang sudah ada tidak diubah.",
      confirmLabel: "Sinkronkan",
    }))) return;
    setSyncing(true); setError(""); setNotice("");
    try {
      const res = await syncIntent.send({ aksi: "sync" }, (k) => moneyPost(`${API}/gl/sync`, undefined, k));
      const r = res.data || {};
      setNotice(`Sinkron selesai: ${r.total || 0} jurnal baru (penjualan ${r.sales_orders || 0}, kas ${r.cash_transactions || 0}).`);
      refreshAll();
    } catch (e) {
      setError(apiErrorText(e, "Gagal sinkronisasi jurnal."));
    } finally {
      setSyncing(false);
    }
  };

  return (
    <div data-testid="gl-view">
      {/* Fase 3 · P4 (L-04 kelas C) — akuntansi: cukup pemberitahuan "paling nyaman di desktop" di HP. */}
      <DesktopOnlyNotice testId="gl-desktop-notice" what="Jurnal & Buku Besar" hint="Semua fungsi tetap bisa dipakai di HP." />
      {fromReport && (
        <div className="mb-3 flex flex-wrap items-center gap-2" data-testid="gl-back-bar">
          <button type="button" className="secondary-button btn-sm whitespace-nowrap" data-testid="gl-back-to-report"
            onClick={() => go("financial-statements", { preset: { tab: fromReport.tab, start: fromReport.start,
              end: fromReport.end } })}>
            <ArrowLeft size={13} aria-hidden="true" /> Kembali ke Laporan Keuangan
          </button>
          <span className="text-fs-12 text-kn-text-2">Mutasi akun dari {REPORT_LABEL[fromReport.tab] || "Laba-Rugi"}.</span>
        </div>
      )}
      <EntityScopeBanner meta={summary?.scope_meta} />
      <div className="mb-3">
        <MetricRow testId="gl-kpi" items={[
          { label: summary?.void_count ? "Jurnal (tanpa yang dianulir)" : "Jurnal", value: summary?.journal_count ?? "—", icon: FileStack, testId: "gl-kpi-count" },
          { label: "Total debit", value: formatCurrency(summary?.total_debit), icon: Scale, testId: "gl-kpi-debit" },
          { label: "Total kredit", value: formatCurrency(summary?.total_credit), icon: Scale, testId: "gl-kpi-credit" },
          { label: "Keadaan buku", value: !summary ? "—" : summary.balanced === false ? "Tidak seimbang" : "Seimbang", icon: BookOpen, testId: "gl-kpi-balanced",
            tone: !summary ? undefined : summary.balanced === false ? "var(--kn-danger-text)" : "var(--kn-success-text)" },
        ]} />
      </div>

      <div className="flex flex-wrap items-center gap-2">
        {/* Fase 4 · R2 (L-01) — PageTabs baku (testid `gl-tab-*` tetap). */}
        <PageTabs testId="gl-tabs" ariaLabel="Jurnal & Buku Besar" className="min-w-0 flex-1" value={tab} onChange={setTab}
          tabs={TABS.map((t) => ({ key: t.id, label: t.label, icon: t.icon, testId: `gl-tab-${t.id}` }))} />
        {/* MN-T2 — dua tab lama kini di Tutup Buku (tautan hanya bila peran boleh membukanya). */}
        {bukaTutupBuku && (
          <button type="button" className="link-button order-last inline-flex w-full min-w-0 items-center gap-1 text-left text-fs-12 md:order-none md:w-auto" data-testid="gl-moved-link"
            onClick={() => go("closing")}>{TEKS_PINDAH} <ArrowRight size={12} aria-hidden="true" /></button>
        )}
        <IconButton icon={RefreshCw} label="Muat ulang" testId="gl-refresh" onClick={refreshAll} />
      </div>
      <ErrorNotice message={error} onRetry={refreshAll} onDismiss={() => setError("")} testId="gl-error" />
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="gl-notice" />

          {tab === "journal" && <JournalTab refreshKey={refreshKey} onChanged={refreshAll} onError={setError} entities={entities} selectedEntity={selectedEntity}
            sources={summary?.sources} voidCount={summary?.void_count || 0} onNotice={setNotice}
            onCreate={() => setShowModal(true)} onSync={runSync} syncing={syncing} focusJe={focusJe} onFocusShown={() => setFocusJe(null)} onOpenDocument={openSource} />}
          {tab === "trial" && <TrialBalanceTab refreshKey={refreshKey} onError={setError} selectedEntity={selectedEntity}
            onDrill={(p) => { setTab("ledger"); setLedgerCode(p.code); setLedgerRange({ start: p.start || "", end: p.end || "" }); }} />}
          {tab === "ledger" && <LedgerTab accounts={accounts} refreshKey={refreshKey} code={ledgerCode} setCode={setLedgerCode} onError={setError}
            range={ledgerRange} setRange={setLedgerRange} entities={entities} selectedEntity={selectedEntity}
            sourceMeta={sourceMeta} onChanged={refreshAll} onOpenDocument={openSource} />}

      {showModal && (
        <JournalEntryModal accounts={accounts} onClose={() => setShowModal(false)}
          onSaved={async (res) => {
            setShowModal(false);
            // KF-T6 — aturan dua orang: jurnal tersimpan sebagai usulan (202), belum masuk buku.
            setNotice(res?.status === "menunggu_orang_kedua"
              ? "Jurnal manual tersimpan sebagai usulan — menunggu persetujuan orang kedua."
              : "Jurnal manual berhasil diposting.");
            refreshAll();
          }} />
      )}
    </div>
  );
}

// ─── JURNAL TAB ──────────────────────────────────────────────────────────────
function JournalTab({ refreshKey, onChanged, onError, entities = [], selectedEntity, focusJe, onFocusShown,
  sources = null, voidCount = 0, onNotice, onOpenDocument, onCreate, onSync, syncing = false }) {
  // KF-T6 — saringan "Menunggu persetujuan": usulan jurnal manual yang menunggu orang kedua.
  const [pendingView, setPendingView] = useState(false);
  // G1-26 — opsi sumber dari jenis yang benar-benar ada di buku (dulu hanya Manual/Penjualan/Kas).
  const sourceOptions = [{ value: "", label: "Semua sumber" },
    ...(sources && sources.length ? sources : ["manual", "sales_order", "cash_transaction"])
      .map((s) => ({ value: s, label: sourceLabel(s) }))];
  const [sourceFilter, setSourceFilter] = useState("");
  const [search, setSearch] = useState("");
  const [rentang, setRentang] = useState({ start: "", end: "" });   // G7-L5 — saringan tanggal jurnal
  const [detail, setDetail] = useState(null);
  useEffect(() => {
    if (!focusJe) return;
    setDetail(focusJe);
    setSearch(focusJe.number || "");
    onFocusShown && onFocusShown();
  }, [focusJe]); // eslint-disable-line react-hooks/exhaustive-deps

  // P2 — jurnal dipaginasi di server. Sebelumnya daftarnya dipotong keras di 500 baris
  // TANPA halaman berikutnya, jadi entri ke-501 tidak bisa dijangkau dari layar sama
  // sekali — dan `journal_entries` justru koleksi yang tumbuh paling cepat (setiap
  // transaksi memposting entri).
  const params = useMemo(() => ({ ...(sourceFilter ? { source: sourceFilter } : {}),
    ...(rentang.start ? { start: rentang.start } : {}), ...(rentang.end ? { end: rentang.end } : {}) }), [sourceFilter, rentang]);
  const paged = usePagedList("/gl/journal", { params, search, pageSize: 20 });
  const disaring = Boolean(search || sourceFilter || rentang.start || rentang.end);
  const bersihkan = () => { setSearch(""); setSourceFilter(""); setRentang({ start: "", end: "" }); };

  useEffect(() => { paged.refresh(); }, [refreshKey]); // eslint-disable-line

  // PK-12 — satu kunci per niat (anulir / balik); Fase 4 · R2 — galat DILEMPAR ke pop-up rincian. PK-43 — `useJournalActions`.
  const { voidEntry, reverseEntry, bolehBatal } = useJournalActions(() => { setDetail(null); onChanged(); });

  return (
    <div>
      {!pendingView && <JournalProposalBanner refreshKey={refreshKey} onOpen={() => setPendingView(true)} />}
      {izinAkuntansi("create") && <EntityGateNote selectedEntity={selectedEntity} what="membuat jurnal" testId="gl-new-journal-scope-note" />}
      <ListToolbar testId="gl-journal-bilah"
        count={pendingView ? "" : (
          <span data-testid="gl-journal-total">
            {paged.total} jurnal{voidCount > 0 && !disaring ? ` (termasuk ${voidCount} dianulir)` : ""}
          </span>
        )}
        actions={(
          <>
            {/* Pelatihan 18 Nov (F16) — Finance (lihat saja, K-09) tidak melihat tombol yang pasti ditolak. */}
            {izinAkuntansi("manage") && <Button testId="gl-sync" onClick={onSync} sibuk={syncing} title="Buat jurnal untuk transaksi yang belum berjurnal">Sinkronkan</Button>}
            {izinAkuntansi("create") && (
              <EntityGatedButton selectedEntity={selectedEntity} what="membuat jurnal" hint={false} aria-describedby="gl-new-journal-scope-note"
                data-testid="gl-new-journal" className="primary-button" onClick={onCreate}><Plus size={16} aria-hidden="true" /> Buat jurnal</EntityGatedButton>
            )}
          </>
        )}>
        {!pendingView && <SearchInput testId="gl-journal-search" value={search} onChange={setSearch} placeholder="Cari nomor jurnal atau keterangan" />}
        <FilterSelect testId="gl-journal-view" ariaLabel="Saringan jurnal" value={pendingView ? "pending" : "posted"}
          onChange={(k) => setPendingView(k === "pending")}
          options={[{ key: "posted", label: "Buku jurnal" },
            { key: "pending", label: "Menunggu persetujuan", testId: "gl-journal-pending-filter" }]} />
        {!pendingView && (
          <>
            <KNSelect data-testid="gl-journal-source-filter" aria-label="Sumber jurnal" className="field !w-auto min-w-[150px] max-w-[220px]"
              value={sourceFilter} onValueChange={setSourceFilter} placeholder="Semua sumber" searchable options={sourceOptions} />
            <DateRangeFilter testId="gl-journal-tanggal" start={rentang.start} end={rentang.end} onChange={setRentang} />
          </>
        )}
      </ListToolbar>
      {pendingView ? (
        <JournalProposalsPanel refreshKey={refreshKey} entities={entities} onChanged={onChanged} onNotice={onNotice} />
      ) : (
        <ResponsiveTable testId="gl-journal-table" rows={paged.items} loading={paged.loading} error={paged.error} onRetry={paged.refresh}
          what="jurnal" filtered={disaring} onReset={bersihkan} onRowClick={setDetail} activeKey={detail?.id}
          rowTestId={(je) => `gl-journal-row-${je.id}`}
          empty={disaring ? undefined : (
            <EmptyState testId="gl-journal-empty" title="Belum ada jurnal."
              text="Jurnal muncul sendiri dari transaksi; transaksi lama yang belum berjurnal dibuatkan lewat Sinkronkan." />
          )}
          columns={[
            { key: "number", header: "Nomor", mobile: "subtitle", render: (je) => <b className="text-kn-action">{je.number}</b> },
            { key: "date", header: "Tanggal", priority: 1, render: (je) => fmtDate(je.date) },
            { key: "source", header: "Sumber", priority: 2,
              render: (je) => <span title={je.source_label || undefined}>{sourceMeta(je.source_type).label}{je.source_label ? <span className="text-kn-text-2"> · {je.source_label}</span> : null}</span> },
            { key: "description", header: "Keterangan", mobile: "title", lebar: 380 },
            { key: "total_debit", header: "Nilai", align: "right", mobile: "amount", render: (je) => <b>{formatCurrency(je.total_debit)}</b> },
            { key: "status", header: "Status", mobile: "badge", render: (je) => <StatusBadge domain="journal" status={je.status === "void" ? "void" : "posted"} /> },
          ]}
          footer={<PaginationBar {...propHalaman(paged)} testId="gl-journal-pager" label="jurnal"
            exportConfig={{ columns: JOURNAL_CSV_COLUMNS, rows: paged.items, fetchAll: paged.fetchAll, filename: "jurnal-umum" }} />} />
      )}
      {detail && <JournalDetailModal je={detail} sourceMeta={sourceMeta} entities={entities} selectedEntity={selectedEntity} onClose={() => setDetail(null)} onVoid={bolehBatal ? voidEntry : undefined} onReverse={bolehBatal ? reverseEntry : undefined} onOpenDocument={onOpenDocument} />}
    </div>
  );
}
