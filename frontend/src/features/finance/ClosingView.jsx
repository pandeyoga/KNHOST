/**
 * ClosingView (FINANCE) — Tutup Buku bulanan & tahunan.
 * Buat jurnal penutup otomatis (Laba Bersih → Laba Ditahan 3-2000) + kunci periode
 * (soft). Admin dapat Reopen. Sumber: /api/finance/closing/*. Gaya modul GL.
 * PK-43 (UX-16) — panel Daftar Periksa (`ClosingChecklistPanel`) di antara pemilih periode dan pratinjau, dimuat bersama
 * Pratinjau; butir "perlu dilihat" ikut ditulis di konfirmasi Tutup Buku.
 * MN-T2 — dua seksi lipat di bawah pratinjau (`ClosingSections`: persediaan & akun sementara, dulu tab Jurnal).
 * G7-L5 — tiga langkah bernomor: 1 Periksa (daftar periksa langsung dimuat) → 2 Lihat jurnal penutup → 3 Tutup buku;
 * riwayat satu baris per periode, keterangannya di rincian (klik baris).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, Eye, Lock, RefreshCw, RotateCcw, Unlock } from "lucide-react";
import { apiErrorText } from "../../utils/apiError";
import { AskKnButton } from "../../components/AskKnButton";
import Button, { IconButton } from "../../components/Button";
import DesktopOnlyNotice from "../../components/DesktopOnlyNotice";
import DetailPopup from "../../components/DetailPopup";
import EmptyState from "../../components/EmptyState";
import EntityRequiredNotice from "../../components/EntityRequiredNotice";
import FilterSelect from "../../components/FilterSelect";
import LangkahList from "../../components/LangkahList";
import { HelpTip, ListToolbar } from "../../components/ListPageParts";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import usePagedRows from "../../hooks/usePagedRows";
import { TabelJurnal } from "./ConsolidationPeriodParts";
import FinReportLink from "./FinReportLink";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import { formatCurrency, formatDateTime, todayWib } from "../../utils/formatters";
import { angkaRp } from "./ReportTable";
import { yearOptions } from "./financeShared";
import { askConfirm, askReason } from "../../services/confirmService";
import { can } from "../../config/roles";
import ClosingChecklistPanel, { checklistTone, checklistWarnings, useClosingChecklist } from "./ClosingChecklistPanel";   // PK-43
import ClosingSections, { useClosingSections } from "./ClosingParts";   // MN-T2

// PK-11 — "2026-12-01" → "1 Desember 2026" (bulan penuh, sama dengan pesan server).
function tanggalPenuh(iso) {
  const [y, m, d] = String(iso || "").slice(0, 10).split("-");
  const bulan = MONTHS.find((x) => x.value === m)?.label;
  return y && bulan ? `${Number(d)} ${bulan} ${y}` : iso || "";
}

export function notEndedText(pv) {
  return pv && pv.period_ended === false
    ? `Periode ini belum berakhir. Tutup buku baru bisa dilakukan mulai ${tanggalPenuh(pv.earliest_close_date)}.`
    : "";
}

const MONTHS = [
  { value: "01", label: "Januari" }, { value: "02", label: "Februari" },
  { value: "03", label: "Maret" }, { value: "04", label: "April" },
  { value: "05", label: "Mei" }, { value: "06", label: "Juni" },
  { value: "07", label: "Juli" }, { value: "08", label: "Agustus" },
  { value: "09", label: "September" }, { value: "10", label: "Oktober" },
  { value: "11", label: "November" }, { value: "12", label: "Desember" },
];

const RIWAYAT = {
  closed: { label: "Tertutup", tone: "neutral", icon: "lock" },
  closing: { label: "Sedang ditutup", tone: "info", icon: "clock" },
};
/** Lencana satu catatan tutup buku; alasan lengkapnya di rincian (klik baris). */
function LencanaTutup({ c }) {
  const st = RIWAYAT[c.status] || { label: "Dibuka kembali", tone: "warning", icon: "circle" };
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5">
      <StatusBadge testId={c.status === "closing" ? `closing-in-progress-${c.id}` : undefined} tone={st.tone} icon={st.icon} label={st.label} />
      {/* KF-T6 — pengajuan buka kembali yang menunggu orang kedua */}
      {c.status === "closed" && c.reopen_request && <StatusBadge testId={`closing-reopen-pending-${c.id}`} tone="warning" icon="clock"
        label={`Menunggu orang kedua — diajukan ${c.reopen_request.by || "—"}`} />}
      {c.stale && c.status === "closed" && <StatusBadge testId={`closing-stale-${c.id}`} tone="danger" icon="alert" label="Perlu tutup ulang"
        title={c.stale_reason || "Angka berubah setelah periode ditutup"} />}
      {/* K-15 — penutupan yang menembus blokir akun sementara ditandai; saldo & alasannya di rincian. */}
      {c.suspense_override && <StatusBadge testId={`closing-suspense-override-${c.id}`} tone="warning" icon="alert" label="Menembus blokir"
        title={`Akun sementara ${formatCurrency(c.suspense_override.suspense_balance)}, alasan: ${c.suspense_override.reason || "—"}, oleh ${c.suspense_override.by || "—"}`} />}
    </span>
  );
}

export default function ClosingView({ selectedEntity, entities = [], currentUser }) {
  // Sisir gerbang peran (2026-10-20): tutup ulang = accounting.manage. PR-T7 (#22) — buka kembali & menembus blokir
  // Suspense = accounting.manage + accounting.reopen (closing.py sejak PR-T2; dulu nama peran Admin).
  const canManageClosing = can(currentUser?.permissions, "accounting", "manage");
  const isAdmin = canManageClosing && can(currentUser?.permissions, "accounting", "reopen");
  const entityOptions = useMemo(
    () => entities.filter((e) => !e.is_group).map((e) => ({ value: e.id, label: e.short_name || e.legal_name || e.id })),
    [entities]);

  // Fase 3 · P4 (D-14) — PT diambil dari pemilih di HEADER (satu sumber). Dulu ada pemilih PT lokal
  // (`closing-entity-select`) + KPI "Entitas Aktif": layar bisa menutup buku PT A sementara header bertuliskan PT B.
  // Header "Semua badan usaha" → EntityRequiredNotice (memilih PT = mengganti header). Akun satu-PT tidak terpengaruh.
  const entityId = useMemo(() => {
    if (selectedEntity && selectedEntity !== "all") return selectedEntity;
    return entityOptions.length === 1 ? entityOptions[0].value : "";
  }, [selectedEntity, entityOptions]);
  const entityLabel = entityOptions.find((e) => e.value === entityId)?.label || entityId;

  const [periodType, setPeriodType] = useState("month");
  // Periode bawaan = bulan berjalan WIB, dihitung saat layar dipasang (dulu `NOW` tingkat modul, zona perangkat).
  const [month, setMonth] = useState(() => todayWib().slice(5, 7));
  const [year, setYear] = useState(() => todayWib().slice(0, 4));
  const years = useMemo(() => yearOptions(), []);

  const [closings, setClosings] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const [rinci, setRinci] = useState(null);

  const periodKey = periodType === "year" ? year : `${year}-${month}`;
  const ceklis = useClosingChecklist(entityId, periodType, periodKey);
  const seksi = useClosingSections(entityId);   // MN-T2 — dibuka "Buka" daftar periksa atau preset `{ seksi }`

  const load = useCallback(async () => {
    if (!entityId) { setClosings([]); setLoading(false); return; }
    setLoading(true); setError("");
    try {
      const res = await axios.get(`${API}/finance/closing`, { params: { entity_id: entityId } });
      setClosings(Array.isArray(res.data) ? res.data : []);
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat data tutup buku."));
    } finally {
      setLoading(false);
    }
  }, [entityId]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => { setPreview(null); }, [periodType, month, year, entityId]);
  const muatCeklis = ceklis.load;
  useEffect(() => { muatCeklis(); }, [muatCeklis]);   // G7-L5 — daftar periksa langsung tampil, tanpa menekan Pratinjau

  const doPreview = async () => {
    setError(""); setNotice(""); setBusy(true);
    if (ceklis.state !== "ok") ceklis.load();
    try {
      const res = await axios.get(`${API}/finance/closing/preview`, {
        params: { period_type: periodType, period_key: periodKey, entity_id: entityId },
      });
      setPreview(res.data || null);
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat pratinjau."));
    } finally {
      setBusy(false);
    }
  };

  // UAT 24 Okt (audit UI tahap 2) — G1-03: Tutup Buku mengunci periode penuh → wajib dialog konfirmasi yang
  // menyebut periode, entitas & peringatan pratinjau (pratinjau diambil dulu bila belum ada). Suspense ≠ 0 kini
  // MEMBLOKIR (K-15, di bawah).
  const doClose = async () => {
    setError(""); setNotice("");
    let pv = preview;
    if (!pv) {
      setBusy(true);
      try {
        const res = await axios.get(`${API}/finance/closing/preview`, {
          params: { period_type: periodType, period_key: periodKey, entity_id: entityId },
        });
        pv = res.data || null;
        setPreview(pv);
      } catch (e) {
        setError(apiErrorText(e, "Gagal memuat pratinjau."));
        setBusy(false);
        return;
      }
      setBusy(false);
    }
    if (pv && pv.can_close === false) return;   // blokir tumpang tindih sudah tampil di pratinjau
    const periodText = periodeTeks;
    const entityText = entityLabel;
    // Keputusan pemilik K-15 (26 Okt) — Suspense ≠ 0 MEMBLOKIR tutup buku. Non-admin berhenti di sini (pesan jelas,
    // tanpa POST). Admin boleh menembus lewat dialog alasan (≥ 5 huruf) yang tercatat di record & Jejak Audit.
    const suspenseBlocked = !!(pv?.suspense_blocks_close ?? pv?.suspense_warning);
    let overrideReason = "";
    if (suspenseBlocked) {
      const balText = formatCurrency(pv.suspense_balance);
      if (!isAdmin) {
        setError(`Tutup buku diblokir: saldo Suspense (1-9999) belum nol (${balText}). Pindahkan dulu di bagian Akun sementara, atau minta Admin menembus blokir dengan alasan.`);
        return;
      }
      const reason = await askReason({
        danger: true,
        title: `Tembus blokir Suspense — tutup buku ${periodText} — ${entityText}?`,
        message: (
          <>
            <span className="block">Saldo Suspense (1-9999) belum nol: <b>{balText}</b>. Tutup buku biasanya diblokir sampai saldo ini direklasifikasi.</span>
            <span className="block mt-1">Sebagai Admin Anda bisa tetap menutup periode. Alasan wajib dan tercatat di riwayat tutup buku & Jejak Audit.</span>
          </>
        ),
        reasonLabel: "Alasan menembus blokir",
        reasonMinLength: pv?.suspense_override_min_len || 5,
        confirmLabel: "Lanjut ke konfirmasi",
        testId: "closing-suspense-override",
      });
      if (typeof reason !== "string") return;   // dibatalkan
      overrideReason = reason.trim();
    }
    const warnings = [];
    if (suspenseBlocked) warnings.push(`Menembus blokir Suspense (${formatCurrency(pv.suspense_balance)}) — alasan: ${overrideReason}`);
    if (pv && Math.abs((pv.residual_net_income || 0) - (pv.net_income || 0)) > 0.01) {
      warnings.push(`Sebagian periode sudah ditutup bulanan — jurnal hanya menutup sisa ${formatCurrency(pv.residual_net_income)}.`);
    }
    warnings.push(...checklistWarnings(ceklis.data || await ceklis.load()));   // PK-43 — butir "perlu dilihat"
    const ok = await askConfirm({
      danger: true,
      title: `Tutup buku ${periodText} — ${entityText}?`,
      message: (
        <>
          <span className="block">Jurnal penutup (laba/rugi {pv ? formatCurrency(pv.net_income) : "periode ini"} → Laba Ditahan) akan dibuat dan periode terkunci: jurnal baru pada periode ini ditolak. Membuka lagi hanya lewat Buka Kembali (Admin, di Riwayat) atau usul Buka Periode (sementara, sesudah disetujui).</span>
          {warnings.map((w) => <span key={w} className="block mt-1 font-semibold text-kn-warning-text" data-testid="closing-confirm-warning">⚠ {w}</span>)}
        </>
      ),
      confirmLabel: "Tutup buku",
      testId: "closing-confirm",
    });
    if (!ok) return;
    setBusy(true);
    try {
      const res = await axios.post(`${API}/finance/closing/close`, {
        period_type: periodType, period_key: periodKey, entity_id: entityId,
        ...(overrideReason ? { suspense_override_reason: overrideReason } : {}),
      });
      setNotice(`Periode ${res.data.period_label} berhasil ditutup${res.data.suspense_override ? " (menembus blokir Suspense)" : ""}. Jurnal penutup: ${res.data.journal_entry_number || "—"}.`);
      setPreview(null);
      load();
    } catch (e) {
      setError(apiErrorText(e, "Gagal menutup periode."));
    } finally {
      setBusy(false);
    }
  };

  const doReopen = async (rec) => {
    if (!(await askConfirm({ danger: true, title: `Buka kembali periode ${rec.period_label}?`,
      message: `Jurnal penutup ${rec.journal_entry_number || ""} akan dianulir dan periode bisa dijurnal lagi.`,
      confirmLabel: "Buka kembali" }))) return;
    setError(""); setNotice(""); setBusy(true);
    try {
      const res = await axios.post(`${API}/finance/closing/${rec.id}/reopen`);
      // KF-T6 — aturan dua orang: panggilan pertama hanya mencatat pengajuan (202); orang kedua yang menjalankan.
      setNotice(res?.status === 202
        ? `Pengajuan buka kembali ${rec.period_label} tercatat — menunggu orang kedua untuk menjalankannya.`
        : `Periode ${rec.period_label} dibuka kembali (jurnal penutup dianulir).`);
      load();
    } catch (e) {
      setError(apiErrorText(e, "Gagal membuka kembali periode."));
    } finally {
      setBusy(false);
    }
  };

  const doReclose = async (rec) => {
    if (!(await askConfirm({ danger: true, title: `Tutup ulang periode ${rec.period_label}?`,
      message: "Jurnal penutup lama dianulir dan jurnal penutup baru dibuat dari angka terkini.",
      confirmLabel: "Tutup ulang" }))) return;
    setError(""); setNotice(""); setBusy(true);
    try {
      const res = await axios.post(`${API}/finance/closing/${rec.id}/reclose`);
      setNotice(`Periode ${res.data.period_label} ditutup ulang. Jurnal penutup baru: ${res.data.journal_entry_number || "—"}.`);
      load();
    } catch (e) {
      setError(apiErrorText(e, "Gagal menutup ulang periode."));
    } finally {
      setBusy(false);
    }
  };

  const periodeTeks = periodType === "year" ? `tahun ${year}` : `${MONTHS.find((m) => m.value === month)?.label || month} ${year}`;
  const { pageRows, pager } = usePagedRows(closings, { pageSize: 25, testId: "closing-pager" });
  const bolehTutupUlang = (c) => c.status === "closed" && c.stale && canManageClosing;
  const bolehBuka = (c) => c.status === "closed" && isAdmin;
  const belumBerakhir = notEndedText(preview);
  const sisa = preview && Math.abs((preview.residual_net_income || 0) - (preview.net_income || 0)) > 0.01;
  const terhalang = preview && (preview.can_close === false || preview.suspense_warning);
  const aksiRiwayat = (c, akhiran = "") => (
    <>
      {bolehTutupUlang(c) && <Button kecil icon={RotateCcw} testId={`closing-reclose-${c.id}${akhiran}`} disabled={busy} onClick={() => { setRinci(null); doReclose(c); }}>Tutup ulang</Button>}
      {/* Pelatihan 18 Nov (F18) — label Indonesia, sama dengan judul dialognya ("Buka kembali periode …"). */}
      {bolehBuka(c) && <Button kecil icon={Unlock} testId={`closing-reopen-${c.id}${akhiran}`} disabled={busy} onClick={() => { setRinci(null); doReopen(c); }}>Buka kembali</Button>}
    </>
  );

  return (
    <div data-testid="closing-view">
      <DesktopOnlyNotice testId="closing-desktop-notice" what="Tutup Buku" hint="Semua fungsi tetap bisa dipakai di HP." />
      <ListToolbar testId="closing-toolbar" actions={entityId ? (
        <>
          {/* AG-T3 — "Tanya soal layar ini" untuk periode terpilih (Asisten Keuangan; tampil menurut izin). */}
          <AskKnButton type="period" id={periodKey} label={`${periodType === "year" ? "Tahun" : "Bulan"} ${periodKey}`} buttonLabel="Tanya soal layar ini" className="secondary-button" />
          <IconButton icon={RefreshCw} label="Muat ulang" testId="closing-refresh" onClick={() => { load(); ceklis.load(); }} />
        </>
      ) : null}>
        <FilterSelect testId="closing-period-type" ariaLabel="Jenis periode" value={periodType} onChange={setPeriodType} options={[{ key: "month", label: "Bulanan" }, { key: "year", label: "Tahunan" }]} />
        {periodType === "month" && <FilterSelect testId="closing-month" ariaLabel="Bulan" value={month} onChange={setMonth} options={MONTHS.map((m) => ({ key: m.value, label: m.label }))} />}
        <FilterSelect testId="closing-year" ariaLabel="Tahun" value={year} onChange={setYear} options={years.map((y) => ({ key: y.value, label: y.label }))} />
        {entityId && <span className="text-fs-13 text-kn-text-2" data-testid="closing-entity-label">Tutup buku {periodeTeks} untuk <b className="text-kn-text">{entityLabel}</b></span>}
        <HelpTip label="Tutup buku" text="Jurnal penutup memindahkan laba atau rugi bersih ke akun Laba Ditahan. Sesudah ditutup, jurnal dan koreksi pada periode itu ditolak kecuali ada izin di tab Buka Periode." />
      </ListToolbar>
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="closing-error" />
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="closing-notice" />

      {!entityId ? (
        <div data-testid="closing-no-entity">
          <EntityRequiredNotice when what="tutup buku" testId="closing-entity-required" />
        </div>
      ) : (
        <>
          <LangkahList testId="closing-langkah" langkah={[
            { key: "periksa", judul: "Periksa", keadaan: ceklis.state === "ok" ? checklistTone(ceklis.data?.items) : "",
              isi: (
                <>
                  <ClosingChecklistPanel {...ceklis} onOpenSection={seksi.buka} />
                  <ClosingSections ctl={seksi} entityId={entityId} entities={entities} onError={setError} onNotice={setNotice} />
                </>
              ) },
            { key: "pratinjau", judul: "Lihat jurnal penutup", keadaan: preview ? (terhalang ? "danger" : "success") : "",
              aksi: <Button icon={Eye} testId="closing-preview-btn" onClick={doPreview} disabled={busy}>Pratinjau</Button>,
              isi: preview ? (
                <div data-testid="closing-preview">
                  {belumBerakhir && (
                    <div className="notice-bar warning mb-2" data-testid="closing-preview-not-ended"><AlertTriangle size={16} className="shrink-0" aria-hidden="true" /><span>{belumBerakhir}</span></div>
                  )}
                  {!preview.can_close && !belumBerakhir && (
                    <div className="notice-bar danger mb-2" data-testid="closing-preview-block"><AlertTriangle size={16} className="shrink-0" aria-hidden="true" />
                      <span>{!preview.blocking_closing && preview.earlier_open?.blocks ? preview.earlier_open.message : `Periode ini sudah tercakup penutupan yang masih berlaku${preview.blocking_closing ? ` (${preview.blocking_closing.period_label})` : ""}. Buka kembali dulu untuk menutup ulang.`}</span></div>
                  )}
                  {preview.suspense_warning && (
                    <div className="notice-bar danger mb-2" data-testid="closing-preview-suspense"><AlertTriangle size={16} className="shrink-0" aria-hidden="true" />
                      <span><b>Tutup buku diblokir:</b> saldo Suspense (1-9999) belum nol: {formatCurrency(preview.suspense_balance)}. Pindahkan dulu di bagian <b>Akun sementara</b> pada langkah 1.
                        {isAdmin ? " Sebagai Admin, Anda dapat menembus blokir dengan alasan (tercatat di jejak audit)." : " Hanya Admin yang dapat menembus blokir ini dengan alasan."}</span></div>
                  )}
                  {sisa && (
                    <div className="notice-bar info mb-2" data-testid="closing-preview-residual"><Lock size={16} className="shrink-0" aria-hidden="true" />
                      <span>Sebagian periode sudah ditutup bulanan. Jurnal ini hanya menutup <b>sisa</b>: {formatCurrency(preview.residual_net_income)} dari total {formatCurrency(preview.net_income)}.</span></div>
                  )}
                  <p className="mb-2 flex flex-wrap items-center gap-x-5 gap-y-1 text-fs-13 tabular-nums">
                    <span>Pendapatan <b>{formatCurrency(preview.revenue_total)}</b></span>
                    <span>Beban <b>{formatCurrency(preview.expense_total)}</b></span>
                    <span>{preview.net_income >= 0 ? "Laba" : "Rugi"} bersih ke Laba Ditahan <b className={preview.net_income >= 0 ? "" : "text-kn-danger-text"}>{formatCurrency(preview.net_income)}</b></span>
                    {/* Fase 3 · P4 (D-10) — pratinjau tetap (bagian dari konfirmasi); rincian laba-rugi di Laporan Keuangan. */}
                    <FinReportLink testId="closing-pl-link" />
                  </p>
                  {(preview.closing_lines || []).length === 0
                    ? <p className="text-fs-13 text-kn-text-2">Tidak ada saldo laba atau rugi untuk ditutup pada periode ini.</p>
                    : <TabelJurnal testId="closing-preview-lines" lines={preview.closing_lines.map((ln) => ({ ...ln, account_name: ln.account_name || ln.description }))} />}
                </div>
              ) : <p className="text-fs-13 text-kn-text-2">Tekan Pratinjau untuk melihat laba bersih dan baris jurnal yang akan dibuat.</p> },
            { key: "tutup", judul: "Tutup buku",
              isi: canManageClosing ? (
                /* Uji peran kustom 18 Nov (agen A) — [Tutup Buku] = POST /finance/closing/close (`accounting.manage`). */
                <div className="flex flex-wrap items-center gap-3 text-fs-13 text-kn-text-2">
                  <Button jenis="utama" icon={Lock} testId="closing-close-btn" onClick={doClose} disabled={busy || !!belumBerakhir} title={belumBerakhir || undefined}>Tutup buku {periodeTeks}</Button>
                  <span>{belumBerakhir || "Sesudah ditutup, jurnal pada periode ini ditolak."}</span>
                </div>
              ) : <span className="text-fs-13 text-kn-text-2" data-testid="closing-close-noaccess">Menutup buku butuh akses kelola Akuntansi & Tutup Buku.</span> },
          ]} />

          <div className="mb-2 mt-2 flex flex-wrap items-center gap-3">
            <h3 className="text-fs-14 font-bold">Riwayat tutup buku</h3>
            <span className="text-fs-13 text-kn-text-2" data-testid="closing-riwayat-jumlah">{closings.filter((c) => c.status === "closed").length} periode tertutup dari {closings.length} riwayat</span>
          </div>
          <ResponsiveTable testId="closing-riwayat" rows={pageRows} loading={loading} rowTestId={(c) => `closing-row-${c.id}`} onRowClick={setRinci} activeKey={rinci?.id} footer={pager}
            empty={<EmptyState compact testId="closing-empty" title="Belum ada periode yang ditutup untuk PT ini." />}
            columns={[
              { key: "period_label", header: "Periode", mobile: "title", render: (c) => <b>{c.period_label}</b> },
              { key: "period_type", header: "Jenis", mobile: "subtitle", render: (c) => (c.period_type === "year" ? "Tahunan" : "Bulanan") },
              { key: "net_income", header: "Laba bersih (Rp)", align: "right", mobile: "amount", render: (c) => <span className={c.net_income >= 0 ? "" : "text-kn-danger-text"}>{angkaRp(c.net_income)}</span> },
              { key: "journal_entry_number", header: "Jurnal penutup", priority: 2 },
              { key: "closed_by", header: "Ditutup oleh", priority: 1 },
              { key: "closed_at", header: "Waktu", priority: 3, render: (c) => formatDateTime(c.closed_at) },
              { key: "status", header: "Status", mobile: "badge", lebar: 460, render: (c) => <LencanaTutup c={c} /> },
            ]}
            actions={canManageClosing ? (c) => <span className="inline-flex gap-1.5">{aksiRiwayat(c)}</span> : undefined} />
        </>
      )}

      {rinci && (
        <DetailPopup open onClose={() => setRinci(null)} testId="closing-detail" title={`Tutup buku ${rinci.period_label}`} subtitle={rinci.period_type === "year" ? "Tahunan" : "Bulanan"}
          badges={<LencanaTutup c={rinci} />} footer={(bolehBuka(rinci) || bolehTutupUlang(rinci)) ? <div className="flex flex-wrap justify-end gap-2">{aksiRiwayat(rinci, "-rinci")}</div> : null}>
          <dl className="grid gap-3 text-fs-13 sm:grid-cols-2">
            {[["Laba bersih", formatCurrency(rinci.net_income)], ["Jurnal penutup", rinci.journal_entry_number || "—"],
              ["Ditutup oleh", `${rinci.closed_by || "—"}, ${formatDateTime(rinci.closed_at)}`],
              rinci.reopen_request && ["Pengajuan buka kembali", `${rinci.reopen_request.by || "—"}, ${formatDateTime(rinci.reopen_request.at)}`],
              rinci.stale && ["Perlu tutup ulang karena", rinci.stale_reason || "Angka berubah setelah periode ditutup"],
              rinci.suspense_override && ["Menembus blokir akun sementara", `${formatCurrency(rinci.suspense_override.suspense_balance)}, alasan: ${rinci.suspense_override.reason || "—"}, oleh ${rinci.suspense_override.by || "—"}`],
            ].filter(Boolean).map(([k, v]) => <div key={k}><dt className="text-kn-text-2">{k}</dt><dd className="font-semibold">{v}</dd></div>)}
          </dl>
        </DetailPopup>
      )}
    </div>
  );
}
