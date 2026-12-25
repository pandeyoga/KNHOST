/**
 * BudgetView (R6.3 — Budget Control penuh) — Anggaran vs Komitmen vs Realisasi.
 * Dua dimensi: **Akun COA** & **Kategori Beban**. Sumber: /api/finance/budget-vs-actual,
 * CRUD /api/finance/budgets, /api/finance/budget-keys, GET|PUT /api/finance/budget-rules.
 * Komitmen = PO terbuka + LPJ petty cash pending · Realisasi = jurnal GL / LPJ terposting.
 *
 * Fase 3 · P4 (L-03) — "Tambah Anggaran" kini membuka pop-up FormModal (dulu form inline di atas tabel);
 * banner "paling nyaman di desktop" di HP (L-04 kelas C).
 * PK-16 — banner PT (`scope_meta`) di atas KPI; gagal memuat → data dikosongkan.
 * PK-39 — mode gabungan: kolom PT + pita "penjumlahan, belum dieliminasi"; ubah pagu lewat pop-up beralasan,
 * hapus meminta alasan (opsional), tombol Riwayat per baris; mode pemeriksaan dibaca dari Pusat Pengaturan.
 *
 * G7-L5 — kartu angka dan tabel memakai SATU dimensi yang dipilih (dulu akun + kategori dijumlah, jadi belanja yang sama
 * terhitung dua kali; pagu bulanan akun yang juga punya pagu tahunan ikut dikeluarkan dari jumlah — `by_dimension[].tanpa_ganda`).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from "recharts";
import { ClipboardList, Info, Plus, RefreshCw, Target, TrendingDown, Wallet } from "lucide-react";
import { apiErrorText } from "../../utils/apiError";
import axios, { API } from "../../services/apiClient";
import { IconButton } from "../../components/Button";
import DesktopOnlyNotice from "../../components/DesktopOnlyNotice";
import EmptyState from "../../components/EmptyState";
import EntityGatedButton from "../../components/EntityGatedButton";   // PK-42 (UX-05)
import EntityScopeBanner from "../../components/EntityScopeBanner";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import { HelpTip, ListToolbar, SearchInput } from "../../components/ListPageParts";
import OkNotice from "../../components/OkNotice";
import StatusBadge from "../../components/StatusBadge";
import { can } from "../../config/roles";
import { useEntityScope } from "../../context/EntityScopeContext";
import { askReason } from "../../services/confirmService";
import { todayWib } from "../../utils/formatters";
import { moneyMessage } from "../../utils/moneyConfirm";
import { FC, KpiCard, Panel, chartTooltip, compactIDR, entityParam, fmtPct, formatCurrency, yearOptions } from "./financeShared";
import { AlertsStrip, BudgetFormModal, BudgetRulesPanel, BudgetTable, COMMITMENT_HINT, DIM_TABS, STATUS_META, UnbudgetedPanel } from "./BudgetParts";
import { BudgetDetailModal, BudgetEditModal, BudgetHistoryModal } from "./BudgetDialogs";
import { TraceNotice, useLedgerTrace } from "./traceLedger";   // MN-T3 — realisasi per akun → buku besar

export default function BudgetView({ selectedEntity, currentUser }) {
  const { entities } = useEntityScope();
  const [year, setYear] = useState(() => todayWib().slice(0, 4));   // tahun berjalan WIB
  const years = useMemo(() => yearOptions(), []);
  const tr = useLedgerTrace({ from: { view: "budget" }, selectedEntity });
  const [tab, setTab] = useState("account");
  const [data, setData] = useState(null);
  const [keys, setKeys] = useState({ accounts: [], categories: [], default_po_account: "" });
  const [rules, setRules] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [formBusy, setFormBusy] = useState(false);
  const [formError, setFormError] = useState("");
  const [editRow, setEditRow] = useState(null);       // PK-39 — pop-up ubah pagu (nominal + alasan)
  const [editBusy, setEditBusy] = useState(false);
  const [editError, setEditError] = useState("");
  const [historyRow, setHistoryRow] = useState(null);  // PK-39 — pop-up "Riwayat Pagu"
  const [detailRow, setDetailRow] = useState(null);    // G7-L5 — klik baris = rincian pagu
  const [search, setSearch] = useState("");             // PK-39 — puluhan baris (gabungan 2× PT) → kotak cari
  const [status, setStatus] = useState("");
  const canConfigRules = can(currentUser?.permissions, "budget", "configure");   // Sisir gerbang peran (2026-10-20) — PUT /finance/budget-rules

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const [rep, rl] = await Promise.all([
        axios.get(`${API}/finance/budget-vs-actual`, { params: { year, ...entityParam(selectedEntity) } }),
        axios.get(`${API}/finance/budget-rules`, { params: entityParam(selectedEntity) }).catch(() => ({ data: null })),
      ]);
      setData(rep.data || null);
      setRules(rl.data || rep.data?.rules || null);
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat anggaran."));
      setData(null);   // PK-16 (RP-04) — tidak ada angka dari permintaan sebelumnya
    } finally { setLoading(false); }
  }, [year, selectedEntity]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    axios.get(`${API}/finance/budget-keys`, { params: entityParam(selectedEntity) })
      .then((r) => setKeys(r.data || {}))
      .catch(() => { /* opsional */ });
  }, [selectedEntity]);

  const notify = setMsg;

  const allRows = useMemo(() => data?.rows || [], [data]);
  const tabRows = useMemo(() => allRows.filter((r) => r.dimension === tab), [allRows, tab]);
  const rows = useMemo(() => {
    const k = search.trim().toLowerCase();
    return tabRows.filter((r) => (!status || r.status === status)
      && (!k || [r.key, r.label, r.entity_name].some((v) => String(v || "").toLowerCase().includes(k))));
  }, [tabRows, search, status]);
  // Angka kartu = dimensi yang dilihat saja, tanpa hitung ganda (server); jawaban lama tanpa `tanpa_ganda` → jumlah dimensi itu.
  const dim = data?.by_dimension?.[tab] || data?.totals || {};
  const tot = dim.tanpa_ganda || dim;
  const unbudgeted = useMemo(
    () => (data?.unbudgeted_commitments || []).filter((u) => u.dimension === tab), [data, tab]);
  // G1-19 — KPI Komitmen hanya menjumlah baris yang punya pagu; komitmen tanpa anggaran disebut di sub-teks
  // supaya KPI "Rp 0" tidak bertentangan dengan kartu "Komitmen Tanpa Anggaran".
  const unbudgetedTotal = useMemo(() => unbudgeted.reduce((s, u) => s + Number(u.committed || 0), 0), [unbudgeted]);

  // PK-39 — mode gabungan: batang diberi nama PT supaya dua PT dengan akun sama tidak tampak sebagai dua batang kembar.
  const combined = !!data?.is_combined;
  const chartData = useMemo(() => rows.slice(0, 8).map((r) => {
    const base = (r.label || r.key || "").length > 14 ? `${(r.label || r.key).slice(0, 13)}\u2026` : (r.label || r.key);
    return { name: combined && r.entity_name ? `${base} · ${r.entity_name}` : base,
      Anggaran: r.budget, Komitmen: r.committed, Realisasi: r.actual };
  }), [rows, combined]);

  async function submitForm(form) {
    if (!form.key || !form.amount) { setFormError("Pilih akun/kategori dan isi nominal anggaran."); return false; }
    setFormBusy(true); setFormError("");
    try {
      const res = await axios.post(`${API}/finance/budgets`, {
        ...entityParam(selectedEntity), year: Number(year), month: Number(form.month),
        dimension: tab, key: form.key, amount: Number(form.amount), note: form.note,
      });
      notify(`Anggaran ${res.data?.label || form.key} tersimpan (${formatCurrency(res.data?.amount)}).`);
      setShowForm(false); await load();
      return true;
    } catch (e) {
      setFormError(apiErrorText(e, "Gagal menyimpan anggaran."));
      return false;
    } finally { setFormBusy(false); }
  }

  async function saveEdit(row, amount, reason) {
    setEditBusy(true); setEditError("");
    try {
      await axios.patch(`${API}/finance/budgets/${row.id}`, { amount: Number(amount), reason, dari: row.budget });
      setEditRow(null); setDetailRow(null); notify("Nominal anggaran diperbarui."); await load();
    } catch (e) { setEditError(apiErrorText(e, "Gagal memperbarui anggaran.")); }
    finally { setEditBusy(false); }
  }

  // PK-13 (FY-17) — hapus pagu bertanya dulu (nominal pagu baris & PT pagu). PK-39 — alasan (opsional) ke riwayat.
  async function removeBudget(row) {
    const reason = await askReason({
      title: `Hapus anggaran ${row.label || row.key}?`,
      message: moneyMessage({
        effect: "Pagu baris ini dihapus. Realisasi tidak berubah, tetapi perbandingan anggarannya hilang.",
        amount: row.budget, entityId: row.entity_id || selectedEntity, entities }),
      reasonLabel: "Alasan perubahan (opsional)", reasonRequired: false,
      confirmLabel: "Hapus Anggaran", danger: true, testId: "budget-delete-confirm",
    });
    if (reason === null) return;
    try {
      await axios.delete(`${API}/finance/budgets/${row.id}`, { params: reason.trim() ? { reason: reason.trim() } : {} });
      setDetailRow(null); notify("Anggaran dihapus."); await load();
    } catch (e) { setError(apiErrorText(e, "Gagal menghapus anggaran.")); }
  }

  async function saveRules(patch) {
    try {
      const res = await axios.put(`${API}/finance/budget-rules`, { ...entityParam(selectedEntity), ...patch });
      setRules(res.data);
      notify("Aturan pemeriksaan anggaran disimpan.");
      await load();
      return true;
    } catch (e) {
      setError(apiErrorText(e, "Gagal menyimpan kebijakan anggaran."));
      return false;
    }
  }

  const ubah = (r) => { setEditError(""); setEditRow({ ...r, year: Number(year) }); };
  const riwayat = (r) => setHistoryRow({ ...r, year: Number(year) });
  const gantiDimensi = (v) => { setTab(v); setStatus(""); setShowForm(false); };
  const dimLabel = DIM_TABS.find((t) => t.value === tab)?.label.toLowerCase();
  const disaring = Boolean(search || status);
  const tombolTambah = (
    <EntityGatedButton selectedEntity={selectedEntity} what="menambah anggaran" data-testid="budget-add-toggle"
      onClick={() => { setFormError(""); setShowForm(true); }} className="primary-button">
      <Plus size={16} aria-hidden="true" /> Tambah anggaran
    </EntityGatedButton>
  );

  return (
    <div data-testid="budget-view">
      <DesktopOnlyNotice testId="budget-desktop-notice" what="Anggaran vs Realisasi" hint="Semua fungsi tetap bisa dipakai di HP." />
      <EntityScopeBanner meta={data?.scope_meta} />
      <div className="kn-metrics mb-3" data-jumlah="4">
        <KpiCard testId="budget-kpi-total" label={`Anggaran ${year} ${dimLabel}`} value={formatCurrency(tot.budget)} icon={Target}
          sub={`${tot.rows || 0} pos${tot.bulanan_termasuk ? `; ${tot.bulanan_termasuk} pagu bulanan sudah termasuk pagu tahunannya` : ""}`} />
        <KpiCard testId="budget-kpi-actual" label="Realisasi" value={formatCurrency(tot.actual)} icon={Wallet} sub={`Terpakai ${fmtPct(tot.used_pct)}`} />
        {/* G1-19 — komitmen tanpa anggaran disebut supaya "Rp 0" tidak bertentangan dengan daftar di bawah. */}
        <KpiCard testId="budget-kpi-commitment" label="Komitmen" value={formatCurrency(tot.committed)} icon={ClipboardList}
          sub={unbudgetedTotal > 0 ? `di luar anggaran ${formatCurrency(unbudgetedTotal)}` : "belanja terikat, belum realisasi"} />
        <KpiCard testId="budget-kpi-remaining" label="Sisa" value={formatCurrency(tot.remaining)} icon={TrendingDown}
          tone={(tot.remaining ?? 0) >= 0 ? "" : "text-kn-danger-text"} sub="anggaran dikurangi komitmen dan realisasi" />
      </div>

      <ListToolbar testId="budget-toolbar" count={loading ? null : `${rows.length} pagu`} actions={(
        <><IconButton icon={RefreshCw} label="Muat ulang" testId="budget-refresh" onClick={load} />{tombolTambah}</>
      )}>
        <SearchInput testId="budget-search" className="sm:!max-w-[230px]" value={search} onChange={setSearch} placeholder="Cari akun, kategori, atau PT" />
        <FilterSelect testId="budget-year" ariaLabel="Tahun" value={year} onChange={setYear} options={years.map((y) => ({ key: y.value, label: y.label }))} />
        <FilterSelect testId="budget-dim" ariaLabel="Anggaran menurut" value={tab} onChange={gantiDimensi} options={DIM_TABS.map((t) => ({ key: t.value, label: t.label }))} />
        <FilterSelect testId="budget-status" ariaLabel="Status" value={status} onChange={(v) => setStatus(v || "")} options={[
          { key: "", label: "Semua status" }, ...Object.entries(STATUS_META).map(([key, m]) => ({ key, label: m.label, count: tabRows.filter((r) => r.status === key).length }))]} />
        <HelpTip label="Cara membaca" testId="budget-committed-hint" text={`Komitmen = ${COMMITMENT_HINT.charAt(0).toLowerCase()}${COMMITMENT_HINT.slice(1)}. `
          + "Realisasi = jurnal tahun ini: beban dan pendapatan dari jurnalnya, akun persediaan = penerimaan barang dikurangi retur beli, kategori beban = LPJ pada bulan jurnalnya. "
          + "Nilai pesanan beli dihitung sebelum pajak. Tiap PT dibandingkan dengan anggarannya sendiri."} />
      </ListToolbar>

      {showForm && (
        <BudgetFormModal open dimension={tab} keys={keys} busy={formBusy} error={formError}
          onSubmit={submitForm} onCancel={() => setShowForm(false)} />
      )}
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="budget-error" />
      <OkNotice message={msg} onDismiss={() => setMsg("")} testId="budget-notice" />
      <BudgetRulesPanel rules={rules} isAdmin={canConfigRules} onSave={saveRules} defaultAccount={keys.default_po_account} />
      <AlertsStrip alerts={data?.alerts || []} dimension={tab} onStatus={setStatus} onDimension={gantiDimensi} />
      {data?.is_combined && (   /* PK-39 (N3, K-15) — angka gabungan berlabel belum dieliminasi */
        <div className="notice-bar info mb-3" role="note" data-testid="budget-combined-note">
          <Info size={14} className="shrink-0" /><span>{data.combined_note}</span>
        </div>
      )}
      <TraceNotice notice={tr.notice} onDismiss={tr.clear} testId="budget-trace-notice" />

      {/* PK-16 — gagal memuat: hanya galat + "Coba lagi", bukan "belum ada anggaran". */}
      {(loading || data || !error) && (
        <BudgetTable rows={loading ? [] : rows} loading={loading} showEntity={combined} onOpen={(r) => setDetailRow({ ...r, year: Number(year) })} activeKey={detailRow?.id}
          what="anggaran" filtered={disaring} onReset={() => { setSearch(""); setStatus(""); }}
          empty={disaring ? <p className="py-4 text-center" data-testid="budget-search-empty">Tidak ada pagu yang cocok{search ? ` dengan “${search}”` : ""}.</p>
            : <EmptyState testId="budget-empty" title={`Belum ada anggaran ${dimLabel} untuk ${year}.`} text="Tambah anggaran untuk menetapkan batas belanja tiap akun atau kategori beban." />}
          onTrace={tab === "account" && tr.enabled
            ? (r) => tr.trace(r.key, { start: `${year}-01-01`, end: `${year}-12-31` }, r.entity_id || "", r.entity_name || "") : null}
          onEdit={ubah} onHistory={riwayat} onDelete={removeBudget} />
      )}
      {!loading && <UnbudgetedPanel items={unbudgeted} dimension={tab} keys={keys} showEntity={combined} />}
      {!loading && chartData.length > 0 && (
        <Panel title={`Anggaran, komitmen, dan realisasi ${dimLabel}`} icon={Target} testId="budget-chart" className="mt-3">
          <ResponsiveContainer width="100%" height={280}>
            <BarChart data={chartData} margin={{ top: 8, right: 12, left: 4, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke={FC.grid} />
              <XAxis dataKey="name" tick={{ fontSize: 12 }} interval={0} angle={-12} textAnchor="end" height={50} />
              <YAxis tick={{ fontSize: 12 }} tickFormatter={compactIDR} width={58} />
              <Tooltip formatter={(v, n) => [formatCurrency(v), n]} {...chartTooltip} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Bar dataKey="Anggaran" fill={FC.muted} radius={[4, 4, 0, 0]} maxBarSize={18} />
              <Bar dataKey="Komitmen" fill={FC.amber} radius={[4, 4, 0, 0]} maxBarSize={18} />
              <Bar dataKey="Realisasi" fill={FC.cash} radius={[4, 4, 0, 0]} maxBarSize={18} />
            </BarChart>
          </ResponsiveContainer>
        </Panel>
      )}

      {detailRow && (
        <BudgetDetailModal row={detailRow} akhiran={`-${combined ? `${detailRow.entity_id}-` : ""}${detailRow.key}`} onClose={() => setDetailRow(null)}
          onEdit={ubah} onHistory={riwayat} onDelete={removeBudget}
          lencana={<StatusBadge tone={STATUS_META[detailRow.status]?.tone} icon={STATUS_META[detailRow.status]?.icon} label={STATUS_META[detailRow.status]?.label || "Aman"} />} />
      )}
      {editRow && (
        <BudgetEditModal row={editRow} busy={editBusy} error={editError} onSubmit={saveEdit}
          onCancel={() => setEditRow(null)} />
      )}
      {historyRow && <BudgetHistoryModal row={historyRow} onClose={() => setHistoryRow(null)} />}
    </div>
  );
}
