/**
 * R6.2 — FixedAssetsView — Aset Tetap: registrasi, penyusutan straight-line & disposal.
 * Akses admin/manager (permission "fixed_asset"). Sumber: /api/fixed-assets*.
 * GL: Dr 6-6000 Beban Penyusutan / Cr 1-2900 Akumulasi Penyusutan.
 * Disposal: gain/loss = proceeds − nilai buku (append-only; aset → status disposed).
 *
 * PK-23 — daftar memakai tabel baku (`data-table head-wrap`, kolom Aksi `col-sticky-end`, token `kn-*`, tombol
 * `btn-sm`); kartu ringkasan tidak memotong angka (grid 2 → 3+2 → 5, `kpiValueParts`). Tombol Pindah PT & Lepas mati
 * BERALASAN TERTULIS untuk aset yang sudah dipindahkan, sedang diproses, atau belum berjurnal (server menolak hal yang
 * sama). Hasil Jalankan Penyusutan menyebut jumlah yang gagal dijurnal + tautan ke Posting Gagal.
 * G3-E2 (AT-1) — metode per aset (lima metode); kartu Jalankan Penyusutan (dengan status penyusutan otomatis PT),
 * Ubah Estimasi, dan Catat Pemakaian ada di FixedAssetMethodParts. Perkiraan nominal dari server (`next_depreciation`).
 * G7-L5 — satu baris teks per aset: empat tombol per baris menjadi satu menu (alasan tombol mati tertulis di menu dan di
 * rincian), klik baris = rincian + jadwal; kartu penyusutan menjadi satu bilah tipis supaya daftar muat di layar.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, Building2, CalendarClock, Layers3, PackageMinus, Plus, RefreshCw, TrendingDown, Wallet } from "lucide-react";
import { apiErrorText } from "../../utils/apiError";
import axios, { API } from "../../services/apiClient";
import BatalkanUang from "../../components/BatalkanUang";   // PP-41
import Button, { IconButton } from "../../components/Button";
import DesktopOnlyNotice from "../../components/DesktopOnlyNotice";
import EmptyState from "../../components/EmptyState";
import EntityGatedButton, { EntityGateNote } from "../../components/EntityGatedButton";   // PK-42 (UX-05)
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";   // pola UI 16 Nov — saringan dropdown (dulu FilterChips)
import FocusNotice from "../../components/FocusNotice";
import { HelpTip, ListToolbar, SearchInput } from "../../components/ListPageParts";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import RowMenu from "../../components/RowMenu";
import useFocusDoc from "../../hooks/useFocusDoc";
import usePagedRows from "../../hooks/usePagedRows";
import { formatCurrency, formatPeriod, todayWib } from "../../utils/formatters";
import { askConfirm } from "../../services/confirmService";
import { AssetStatusPill, AddAssetDialog, ScheduleDialog, DisposeDialog, TransferAssetDialog, assetActionBlock } from "./FixedAssetsParts";
import useIntentKey from "../../hooks/useIntentKey";
import { moneyPost } from "../../utils/moneyRequest";
import { confirmMoney } from "../../utils/moneyConfirm";
import { entityFullById } from "../../utils/entityLabel";
import { useAppNav } from "../../context/AppNavContext";
import { canCurrent } from "../../config/roles";
import { DepreciationRunCard, useAssetMethodActions } from "./FixedAssetMethodParts";   // G3-E2
import { namaLokasi, useAssetAt2Actions } from "./FixedAssetAt2";   // G6-C (AT-2)
import { angkaRp } from "./ReportTable";
import { KpiCard } from "./financeShared";

// Periode bawaan = bulan berjalan WIB (dulu potongan ISO UTC: 1 Des pukul 00.00–07.00 WIB masih "November").
const thisPeriod = () => todayWib().slice(0, 7);
// Saringan daftar (bukan tab): status kepemilikan aset.
const OWNED = ["active", "fully_depreciated", "transferring", "disposing", "in_progress"];   // G6-C — + ADP
const FILTERS = [
  { key: "all", label: "Semua aset", match: () => true },
  { key: "owned", label: "Dimiliki", match: (a) => OWNED.includes(a.status) },
  { key: "transferred", label: "Pindah PT", match: (a) => a.status === "transferred" },
  { key: "disposed", label: "Dilepas", match: (a) => a.status === "disposed" },
];

export default function FixedAssetsView({ selectedEntity, entities = [], focusDoc, onClearFocus }) {
  const { go } = useAppNav();
  const [assets, setAssets] = useState([]);
  const [summary, setSummary] = useState(null);
  const [meta, setMeta] = useState(null);
  const [loading, setLoading] = useState(true);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");
  const [depResult, setDepResult] = useState(null);       // PK-23 — hasil penyusutan yang punya kegagalan
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState("all");
  const [period, setPeriod] = useState(thisPeriod());
  const [showAdd, setShowAdd] = useState(false);
  const [scheduleFor, setScheduleFor] = useState(null);   // detail aset (schedule)
  const [scheduleLoading, setScheduleLoading] = useState(false);
  const [disposeFor, setDisposeFor] = useState(null);     // aset yang akan dilepas
  // FASE E-7 (E7g) — pindah aset tetap ANTAR BADAN USAHA (nilai buku + masa manfaat sisa).
  // Fase 3 · P4 (L-03) — isian pindah PT kini milik `TransferAssetDialog` (FormModal) di FixedAssetsParts.
  const [transferFor, setTransferFor] = useState(null);
  // PK-12 — satu kunci idempotensi per aksi aset (kirim ulang isi sama setelah koneksi putus tidak menggandakan jurnal).
  const createIntent = useIntentKey("fa");
  const runIntent = useIntentKey("fadep");
  const disposeIntent = useIntentKey("fadsp");
  const transferIntent = useIntentKey("fatrf");
  const settleIntent = useIntentKey("fastl");
  const canSeeFailures = canCurrent("accounting", "view");
  const canEditAsset = canCurrent("fixed_asset", "update");   // G3-E2 — Ubah Estimasi & Catat Pemakaian

  async function submitTransfer({ to_entity_id, transfer_price, reason }) {
    if (!transferFor) return;
    setBusy("transfer"); setError("");
    try {
      const body = { to_entity_id, transfer_price, reason };
      const res = await transferIntent.send({ id: transferFor.id, ...body },
        (k) => moneyPost(`${API}/fixed-assets/${transferFor.id}/transfer`, body, k));
      setMsg(`${transferFor.number} dipindah → ${res.data.new_asset.number} `
        + `(harga ${formatCurrency(res.data.price)}, nilai buku ${formatCurrency(res.data.book_value)}`
        + `${res.data.gain > 0 ? `, laba ${formatCurrency(res.data.gain)} dieliminasi di konsolidasi` : ""}). `
        + "Utang antar-PT terbentuk — catat pembayarannya bila uangnya sudah pindah.");
      setTransferFor(null);
      await load();
    } catch (e) {
      setError(apiErrorText(e, "Gagal memindahkan aset."));
      await load();   // PK-23 — pindah yang tertahan di jurnal tampil sebagai "Sedang Dipindah"
    } finally { setBusy(""); }
  }

  async function settleTransfer(a) {
    // PK-13 (FY-17) — kas dua PT berpindah: tanya dulu dengan nominal & PT penerima (pihak yang kasnya keluar).
    const tr = a.transfer || {};
    const ok = await confirmMoney({
      title: `Catat pembayaran pindah aset ${a.number}?`,
      effect: `Kas keluar dari ${tr.to_entity_name || entityFullById(entities, tr.to_entity_id)} dan masuk ke `
        + `${tr.from_entity_name || entityFullById(entities, tr.from_entity_id)}; utang antar-PT atas aset ini dilunasi.`,
      amount: tr.price, entityId: tr.to_entity_id, entities,
      confirmLabel: "Catat pembayaran", testId: "asset-settle-confirm",
    });
    if (!ok) return;
    setBusy(`settle-${a.id}`); setError("");
    try {
      const body = { note: "" };
      const res = await settleIntent.send({ id: a.id, aksi: "settle", ...body },
        (k) => moneyPost(`${API}/fixed-assets/${a.id}/transfer/settle`, body, k));
      setMsg(`Pembayaran pindah aset ${a.number} dicatat (${formatCurrency(res.data.paid)}) — `
        + `kas berpindah: ${(res.data.cash || []).join(" · ")}.`);
      await load();
    } catch (e) {
      setError(apiErrorText(e, "Gagal mencatat pembayaran pindah aset."));
    } finally { setBusy(""); }
  }

  const entParam = useMemo(
    () => (selectedEntity && selectedEntity !== "all" ? selectedEntity : ""),
    [selectedEntity],
  );

  const entityName = useCallback(
    (id) => {
      const e = (entities || []).find((x) => x.id === id);
      return e ? (e.short_name || e.legal_name || id) : (id || "—");
    },
    [entities],
  );

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = entParam ? { entity_id: entParam } : {};
      const [ls, sm, mt] = await Promise.all([
        axios.get(`${API}/fixed-assets`, { params }),
        axios.get(`${API}/fixed-assets/summary`, { params }),
        axios.get(`${API}/fixed-assets/meta`, { params }),
      ]);
      setAssets(Array.isArray(ls.data) ? ls.data : []);
      setSummary(sm.data || null);
      setMeta(mt.data || null);
      setError("");
      setLoaded(true);
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat data aset tetap."));
    } finally {
      setLoading(false);
    }
  }, [entParam]);

  useEffect(() => { load(); }, [load]);

  const notify = (m) => { setMsg(m); setTimeout(() => setMsg(""), 6000); };
  const methodActions = useAssetMethodActions({ methods: meta?.methods, reload: load, notify });
  const at2 = useAssetAt2Actions({ lokasi: meta?.lokasi, reload: load, notify,   // G6-C (AT-2)
    izin: { ubah: canEditAsset, lepas: canCurrent("fixed_asset", "dispose") } });

  async function createAsset(payload) {
    setBusy("create");
    try {
      const res = await createIntent.send(payload, (k) => moneyPost(`${API}/fixed-assets`, payload, k));
      // PK-23 — jawaban memuat status jurnal perolehan: gagal = aset tersimpan, jurnalnya diulang dari Posting Gagal.
      const d = res.data || {};
      notify(d.gl_status === "failed"
        ? `Aset ${d.number || ""} tersimpan, tetapi jurnal perolehannya gagal: ${d.gl_error || "galat tidak diketahui"}. `
          + "Ulangi di Keuangan › Posting Gagal."
        : `Aset ${d.number || ""} dibuat. Jurnal perolehan: ${d.acquisition_je || "—"}.`);
      setShowAdd(false);
      await load();
      return true;
    } catch (e) {
      setError(apiErrorText(e, "Gagal membuat aset."));
      return false;
    } finally { setBusy(""); }
  }

  // G1-25 — aset yang masih bisa disusutkan + perkiraan beban sebulan untuk dialog konfirmasi. G3-E2 — nominal dari
  // mesin server (`next_depreciation`, metode tiap aset); data lama tanpa field itu = garis lurus.
  // PK-23 — hanya aset aktif yang jurnal perolehannya terbit (server melewati yang lain beserta alasannya).
  const depreciable = useMemo(() => assets.filter((a) => a.status === "active" && !assetActionBlock(a)
    && Number(a.depreciated_months || 0) < Number(a.useful_life_months || 0)), [assets]);
  const estMonthly = useMemo(() => depreciable.reduce((s, a) => s + (a.next_depreciation
    ? Number(a.next_depreciation.amount || 0)
    : Math.max(0, Number(a.acquisition_cost || 0) - Number(a.salvage_value || 0))
      / Math.max(1, Number(a.useful_life_months || 1))), 0),
  [depreciable]);

  async function runDepreciation() {
    if (!/^\d{4}-\d{2}$/.test(period)) { setError("Format periode harus YYYY-MM (contoh 2026-07)."); return; }
    // UAT 24 Okt (audit UI tahap 2) — G1-25: menerbitkan jurnal → konfirmasi periode, jumlah aset & perkiraan nilai.
    const ok = await askConfirm({
      danger: true,
      title: `Jalankan penyusutan ${formatPeriod(period)} untuk ${depreciable.length} aset?`,
      message: `Jurnal Beban Penyusutan / Akumulasi Penyusutan diterbitkan ± ${formatCurrency(estMonthly)} `
        + "(perkiraan menurut metode tiap aset; aset yang sudah disusutkan pada periode ini dilewati).",
      confirmLabel: "Jalankan penyusutan",
    });
    if (!ok) return;
    setBusy("run"); setDepResult(null);
    try {
      const body = { period, entity_id: entParam };
      const res = await runIntent.send(body, (k) => moneyPost(`${API}/fixed-assets/run-depreciation`, body, k));
      const d = res.data || {};
      const gagal = (d.failed || []).length;
      const teks = `Penyusutan ${formatPeriod(d.period)}: ${d.posted} aset dijurnal (${formatCurrency(d.total_amount)}), `
        + `${d.skipped} dilewati${gagal ? `, ${gagal} gagal dijurnal` : ""}.`;
      if (gagal) setDepResult({ text: teks, failed: d.failed });
      else notify(teks);
      await load();
    } catch (e) {
      setError(apiErrorText(e, "Gagal menjalankan penyusutan."));
    } finally { setBusy(""); }
  }

  async function openSchedule(asset) {
    setScheduleFor({ ...asset, schedule: [], depreciation_entries: [] });
    setScheduleLoading(true);
    try {
      const res = await axios.get(`${API}/fixed-assets/${asset.id}`);
      setScheduleFor(res.data || null);
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat jadwal penyusutan."));
      setScheduleFor(null);
    } finally { setScheduleLoading(false); }
  }

  async function submitDispose(isi) {
    setBusy("dispose");
    try {
      const body = { ...isi };   // G6-C — + pembeli, cara terima, rekening, PPN, porsi
      const res = await disposeIntent.send({ id: disposeFor.id, ...body },
        (k) => moneyPost(`${API}/fixed-assets/${disposeFor.id}/dispose`, body, k));
      const d = res.data?.disposal || {};
      const label = d.result === "gain" ? "Laba" : d.result === "loss" ? "Rugi" : "Impas";
      notify(`${res.data?.number || "Aset"} dilepas. ${label} pelepasan ${formatCurrency(Math.abs(d.gain_loss || 0))}, jurnal ${d.je_number || "—"}.`);
      setDisposeFor(null);
      await load();
      return true;
    } catch (e) {
      setError(apiErrorText(e, "Gagal melepas aset."));
      return false;
    } finally { setBusy(""); }
  }

  const counts = useMemo(() => Object.fromEntries(FILTERS.map((f) => [f.key, assets.filter(f.match).length])),
    [assets]);
  const rows = useMemo(() => {
    const term = q.trim().toLowerCase();
    const f = FILTERS.find((x) => x.key === filter) || FILTERS[0];
    return assets.filter((a) => f.match(a)
      && (!term || `${a.number} ${a.name} ${a.category} ${a.holder_name || ""} ${a.serial_number || ""}`.toLowerCase().includes(term)));
  }, [assets, q, filter]);

  const s = summary || {};
  // PK-44 (IA-10) — tautan dokumen (Jejak Dokumen / rincian jurnal penyusutan) membuka rincian aset ber-id itu.
  const fokus = useFocusDoc(focusDoc, "fixed_asset", async (id) => {
    setScheduleFor((await axios.get(`${API}/fixed-assets/${id}`)).data || null);
  }, onClearFocus);

  const { pageRows, pager } = usePagedRows(rows, { pageSize: 50, testId: "fa-pager" });
  const bukaLepas = (a) => { setError(""); setDisposeFor(a); };
  const bukaPindah = (a) => { setError(""); setTransferFor(a); };
  const aksiBaris = (a) => {
    const block = assetActionBlock(a);
    const tr = a.transfer || {};
    return (
      <span className="inline-flex items-center gap-1.5">
        {at2.tombol(a)}
        {a.status === "transferred" && tr.to_entity_id && !tr.settled && (
          <Button kecil testId={`settle-transfer-${a.id}`} disabled={busy === `settle-${a.id}`} onClick={() => settleTransfer(a)}>Catat bayar</Button>
        )}
        <RowMenu label={`Aksi ${a.number}`} testId={`asset-menu-${a.id}`} items={[
          { key: "jadwal", label: "Rincian dan jadwal penyusutan", icon: CalendarClock, onClick: () => openSchedule(a), testId: `schedule-btn-${a.id}` },
          ...at2.butir(a),
          a.status !== "disposed" && { key: "pindah", label: "Pindah ke PT lain", icon: Building2, disabled: !!block, title: block || undefined, onClick: () => bukaPindah(a), testId: `transfer-btn-${a.id}` },
          a.status !== "disposed" && { key: "lepas", label: "Lepas aset", icon: PackageMinus, bahaya: true, disabled: !!block, title: block || undefined, onClick: () => bukaLepas(a), testId: `dispose-btn-${a.id}` },
        ]} />
      </span>
    );
  };
  const belumDibayar = Number(s.transferred_unsettled || 0);

  return (
    <div data-testid="fixed-assets-view">
      {/* Fase 3 · P4 (L-04 kelas C) — akuntansi aset: cukup pemberitahuan di HP, layar tetap bisa dipakai. */}
      <DesktopOnlyNotice testId="fa-desktop-notice" what="Aset Tetap" hint="Semua fungsi tetap bisa dipakai di HP." />
      <div className="kn-metrics mb-3" data-jumlah="4">
        <KpiCard testId="summary-count" label="Jumlah aset" icon={Layers3} value={`${s.count || 0}`}
          sub={`${s.active || 0} dimiliki, ${s.transferred || 0} pindah PT, ${s.disposed || 0} dilepas`} />
        <KpiCard testId="summary-gross-cost" label="Harga perolehan" icon={Building2} value={formatCurrency(s.gross_cost)} sub="aset yang masih dimiliki" />
        <KpiCard testId="summary-accumulated" label="Akumulasi penyusutan" icon={TrendingDown} value={formatCurrency(s.accumulated_depreciation)} />
        <KpiCard testId="summary-net-book-value" label="Nilai buku" icon={Wallet} value={formatCurrency(s.net_book_value)}
          sub={Number(s.disposal_gain_loss || 0) !== 0
            ? <span data-testid="summary-disposal-gain-loss">{Number(s.disposal_gain_loss) < 0 ? "rugi" : "laba"} pelepasan {formatCurrency(Math.abs(s.disposal_gain_loss))}</span> : "perolehan dikurangi penyusutan"} />
      </div>
      {belumDibayar > 0 && (
        <div className="notice-bar warning mb-3" data-testid="summary-transferred">
          <AlertTriangle size={16} className="shrink-0" aria-hidden="true" />
          <span>{belumDibayar} aset yang pindah ke PT lain belum dibayar (nilai buku seluruh aset pindah {formatCurrency(s.transferred_book_value)}).</span>
          {filter !== "transferred" && <Button jenis="teks" testId="summary-transferred-open" onClick={() => setFilter("transferred")}>Lihat asetnya</Button>}
        </div>
      )}

      {/* Kontrol penyusutan — G3-E2: komponen sendiri (+ status penyusutan otomatis PT) */}
      <DepreciationRunCard period={period} setPeriod={setPeriod} busy={busy === "run"} count={depreciable.length}
        loaded={loaded} onRun={runDepreciation} depResult={depResult} onCloseResult={() => setDepResult(null)}
        canSeeFailures={canSeeFailures} onOpenFailures={() => go("posting-failures")} auto={meta?.auto}
        entitySelected={!!entParam} />

      <ListToolbar testId="fa-toolbar" count={loaded ? `${rows.length} aset` : null} actions={(
        <>
          <IconButton icon={RefreshCw} label="Muat ulang" testId="fa-refresh" onClick={load} />
          <EntityGatedButton selectedEntity={selectedEntity} what="menambah aset tetap" data-testid="add-asset-btn"
            hint={false} aria-describedby="add-asset-btn-scope-note"
            className="primary-button whitespace-nowrap" onClick={() => { setError(""); setShowAdd(true); }}>
            <Plus size={16} aria-hidden="true" /> Tambah aset
          </EntityGatedButton>
        </>
      )}>
        <SearchInput testId="fa-search" value={q} onChange={setQ} placeholder="Cari nomor, nama, kategori, atau pemegang" />
        <FilterSelect testId="fa-filter" value={filter} onChange={(k) => setFilter(k || "all")} ariaLabel="Status aset"
          options={FILTERS.map((f) => ({ key: f.key, label: f.label, count: counts[f.key],
            hidden: f.key !== "all" && f.key !== filter && !counts[f.key] }))} />
        <HelpTip label="Aset tetap" text="Metode penyusutan (garis lurus, saldo menurun, saldo menurun ganda, jumlah angka tahun, unit produksi) ikut kategorinya dan bisa diganti per aset; bulan terakhir mengambil seluruh sisanya. Aset yang dilepas atau dipindah tidak dihapus, riwayatnya tetap tersimpan." />
      </ListToolbar>
      <EntityGateNote selectedEntity={selectedEntity} what="menambah aset tetap" testId="add-asset-btn-scope-note" />
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="fixed-assets-error" />
      <FocusNotice {...fokus} testId="fa-focus-notice" />
      <OkNotice message={msg} onDismiss={() => setMsg("")} testId="fa-notice" />

      {(loading || loaded) && (
        <ResponsiveTable testId="fa-table" rows={loaded ? pageRows : []} loading={loading && !loaded} rowTestId={(a) => `asset-row-${a.id}`} onRowClick={openSchedule}
          activeKey={scheduleFor?.id} footer={pager} what="aset" filtered={Boolean(q || filter !== "all")} onReset={() => { setQ(""); setFilter("all"); }}
          empty={q || filter !== "all" ? "Tidak ada aset yang cocok dengan pencarian atau saringan."
            : <EmptyState compact testId="fa-empty" title="Belum ada aset tetap." text="Daftarkan aset pertama lewat tombol Tambah aset." />}
          columns={[
            { key: "number", header: "Nomor", mobile: "subtitle", render: (a) => a.number },
            { key: "name", header: "Nama aset", mobile: "title", lebar: 220, render: (a) => <b title={a.name}>{a.name}</b> },
            !entParam && { key: "entity_id", header: "PT", priority: 3, render: (a) => entityName(a.entity_id) },
            { key: "category", header: "Kategori", priority: 2, lebar: 135 },
            { key: "acquisition_cost", header: "Perolehan (Rp)", align: "right", priority: 4, render: (a) => angkaRp(a.acquisition_cost) },
            { key: "accumulated_depreciation", header: "Penyusutan (Rp)", align: "right", priority: 5,
              render: (a) => <span title={`${a.depreciated_months || 0} dari ${a.useful_life_months} bulan sudah disusutkan`}>{angkaRp(a.accumulated_depreciation)}</span> },
            { key: "book_value", header: "Nilai buku (Rp)", align: "right", mobile: "amount", render: (a) => <b data-testid={`asset-bv-${a.id}`}>{angkaRp(a.book_value)}</b> },
            { key: "status", header: "Status", mobile: "badge", render: (a) => <AssetStatusPill asset={a} /> },
          ]}
          actions={aksiBaris} />
      )}

      {/* Fase 3 · P4 (L-03) — semua pop-up lewat FormModal/DetailModal; galat server tampil DI DALAM pop-up
          (dulu tertutup lapisan di belakangnya). */}
      {showAdd && (
        <AddAssetDialog
          meta={meta} entities={entities} selectedEntity={selectedEntity} busy={busy === "create"} error={error}
          onCancel={() => setShowAdd(false)} onSubmit={createAsset}
        />
      )}
      {scheduleFor && (
        <ScheduleDialog asset={scheduleFor} loading={scheduleLoading} onClose={() => setScheduleFor(null)}
          canEdit={canEditAsset} methods={meta?.methods} namaPt={entityName(scheduleFor.entity_id)}
          lokasi={scheduleFor.location_id ? namaLokasi(meta?.lokasi, scheduleFor.location_id) : ""}
          onEstimate={(a) => { setScheduleFor(null); methodActions.openEstimate(a); }}
          onUsage={(a) => { setScheduleFor(null); methodActions.openUsage(a); }}
          aksi={scheduleFor.status === "active" && !Number(scheduleFor.depreciated_months) && ["kas", "saldo_awal", "hutang"].includes(scheduleFor.funding_source) ? (
            <BatalkanUang jenis="perolehan_aset" docId={scheduleFor.id} label="Batalkan aset" kecil={false}
              onDone={(a) => { setScheduleFor(null); setMsg(`Aset ${a.number} dibatalkan.`); load(); }} />
          ) : scheduleFor.status === "transferred" && scheduleFor.transfer?.settled ? (
            <BatalkanUang jenis="bayar_pindah_aset" docId={scheduleFor.id} label="Batalkan pembayaran" kecil={false}
              onDone={(a) => { setScheduleFor(null); setMsg(`Pembayaran pindah aset ${a.number} dibatalkan.`); load(); }} />
          ) : null} />
      )}
      {disposeFor && (
        <DisposeDialog asset={disposeFor} busy={busy === "dispose"} error={error}
          onCancel={() => setDisposeFor(null)} onSubmit={submitDispose} />
      )}
      {methodActions.dialogs}
      {at2.dialogs}
      {/* FASE E-7 (E7g) — pindah aset tetap antar badan usaha */}
      {transferFor && (
        <TransferAssetDialog asset={transferFor} entities={entities} busy={busy === "transfer"} error={error}
          onCancel={() => setTransferFor(null)} onSubmit={submitTransfer} />
      )}
    </div>
  );
}
