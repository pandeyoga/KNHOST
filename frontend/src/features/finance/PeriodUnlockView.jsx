/**
 * PeriodUnlockView (FINANCE · FASE G-5) — Buka Periode: membuka periode TERTUTUP sementara untuk koreksi mundur.
 *
 * Alur: ajukan (alasan wajib) → disetujui orang lain (pengusul ≠ penyetuju) → terbuka selama batas waktu
 * (config periode.unlock_window_hours, bawaan 24 jam); jurnal yang lahir saat itu ditandai backdated_in_unlock →
 * lewat batas = tertutup sendiri.
 * Sumber: /api/finance/period-unlocks/* & /api/finance/closing.
 * G7-L5 — satu baris per pengajuan (klik = rincian), pengajuan lewat jendela form, istilah disederhanakan, dan yang
 * menolak ikut tercatat (kolom "Diputuskan oleh"). Sisa waktu kini benar-benar berkurang selama layar terbuka.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { CheckCircle2, Clock, Lock, RefreshCw, Timer, Unlock, XCircle } from "lucide-react";
import { askConfirm, askReason } from "@/services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import axios, { API } from "../../services/apiClient";
import Button, { IconButton } from "../../components/Button";
import DesktopOnlyNotice from "../../components/DesktopOnlyNotice";
import DetailPopup from "../../components/DetailPopup";
import EmptyState from "../../components/EmptyState";
import EntityRequiredNotice from "../../components/EntityRequiredNotice";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import { HelpTip, ListToolbar, MetricRow, SearchInput } from "../../components/ListPageParts";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { can } from "../../config/roles";
import usePagedRows from "../../hooks/usePagedRows";
import { formatDateTime } from "../../utils/formatters";

/** Sisa waktu buka: "5 jam 20 menit lagi". */
export function sisaWaktu(secs) {
  if (!secs || secs <= 0) return "berakhir";
  const h = Math.floor(secs / 3600);
  const m = Math.floor((secs % 3600) / 60);
  if (h >= 1) return `${h} jam ${m} menit lagi`;
  return m >= 1 ? `${m} menit lagi` : "kurang dari 1 menit";
}

const STATUS = {
  pending: { label: "Menunggu", tone: "warning", icon: "clock" },
  approved: { label: "Sedang dibuka", tone: "success", icon: "check" },
  reclosed: { label: "Sudah tertutup lagi", tone: "neutral", icon: "lock" },
  expired: { label: "Lewat batas waktu", tone: "neutral", icon: "clock" },
  rejected: { label: "Ditolak", tone: "danger", icon: "x" },
};
const LencanaBuka = ({ r }) => { const st = STATUS[r.status] || STATUS.pending; return <StatusBadge status={r.status} tone={st.tone} icon={st.icon} label={st.label} />; };
/** Yang memutuskan: penyetuju, atau penolak bila ditolak. */
export const pemutus = (r) => (r.status === "rejected" ? { oleh: r.rejected_by, pada: r.rejected_at } : { oleh: r.approved_by, pada: r.approved_at });

export default function PeriodUnlockView({ selectedEntity, entities = [], currentUser }) {
  const canManage = can(currentUser?.permissions, "period", "unlock");   // Sisir gerbang peran (2026-10-20) — semua aksi buka periode = period.unlock
  const entityOptions = useMemo(
    () => entities.filter((e) => !e.is_group).map((e) => ({ value: e.id, label: e.short_name || e.legal_name || e.id })),
    [entities]);

  // Fase 3 · P4 (D-14) — PT diambil dari pemilih di HEADER (satu sumber); pemilih lokal `plu-entity-select` dihapus.
  // Header "Semua badan usaha" → EntityRequiredNotice (memilih PT = mengganti header). Akun satu-PT tidak terpengaruh.
  const entityId = useMemo(() => {
    if (selectedEntity && selectedEntity !== "all") return selectedEntity;
    return entityOptions.length === 1 ? entityOptions[0].value : "";
  }, [selectedEntity, entityOptions]);
  const entityLabel = entityOptions.find((e) => e.value === entityId)?.label || entityId;

  const [closings, setClosings] = useState([]);
  const [requests, setRequests] = useState([]);
  const [cari, setCari] = useState("");
  const [status, setStatus] = useState("");
  const [form, setForm] = useState(false);
  const [formError, setFormError] = useState("");
  const [rinci, setRinci] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const dimuatPada = useRef(Date.now());
  const [kini, setKini] = useState(() => Date.now());

  const [selPeriod, setSelPeriod] = useState("");   // "type:key"
  const [reason, setReason] = useState("");

  useEffect(() => {
    const t = setInterval(() => setKini(Date.now()), 20000);
    return () => clearInterval(t);
  }, []);
  const sisa = (r) => (r.window_seconds_left || 0) - (kini - dimuatPada.current) / 1000;   // hitungan server dikurangi waktu sejak dimuat

  const load = useCallback(async () => {
    if (!entityId) { setClosings([]); setRequests([]); setLoading(false); return; }
    setLoading(true); setError("");
    try {
      const [cRes, rRes] = await Promise.all([
        axios.get(`${API}/finance/closing`, { params: { entity_id: entityId } }),
        axios.get(`${API}/finance/period-unlocks`, { params: { entity_id: entityId } }),
      ]);
      setClosings(Array.isArray(cRes.data) ? cRes.data : []);
      setRequests(Array.isArray(rRes.data) ? rRes.data : []);
      dimuatPada.current = Date.now(); setKini(Date.now());
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat data buka periode."));
    } finally {
      setLoading(false);
    }
  }, [entityId]);

  useEffect(() => { load(); }, [load]);

  // Periode TERTUTUP yang belum punya usul hidup (pending/approved) → bisa diusulkan.
  const livePeriods = useMemo(() => new Set(
    requests.filter((r) => ["pending", "approved"].includes(r.status)).map((r) => `${r.period_type}:${r.period_key}`)
  ), [requests]);

  const closedOptions = useMemo(() => closings
    .filter((c) => c.status === "closed")
    .map((c) => ({ value: `${c.period_type}:${c.period_key}`, label: `${c.period_label}${livePeriods.has(`${c.period_type}:${c.period_key}`) ? " (sudah diajukan)" : ""}` })),
    [closings, livePeriods]);

  const activeCount = requests.filter((r) => r.is_active_now).length;
  // G1-16 — periode terbuka yang batas waktunya sudah lewat (yang akan ditutup tombol "Tutup yang lewat batas").
  const expiredOpenCount = requests.filter((r) => r.status === "approved" && !r.is_active_now).length;
  const pendingCount = requests.filter((r) => r.status === "pending").length;

  const doRequest = async () => {
    if (!selPeriod) { setFormError("Pilih periode yang ingin dibuka."); return; }
    if (!reason.trim()) { setFormError("Isi alasan membuka periode."); return; }
    const [period_type, period_key] = selPeriod.split(":");
    setFormError(""); setNotice(""); setBusy(true);
    try {
      await axios.post(`${API}/finance/period-unlocks`, { period_type, period_key, entity_id: entityId, reason: reason.trim() });
      setNotice("Pengajuan buka periode terkirim. Periode terbuka setelah disetujui orang lain.");
      setReason(""); setSelPeriod(""); setForm(false);
      load();
    } catch (e) {
      setFormError(apiErrorText(e, "Gagal mengirim pengajuan buka periode."));
    } finally { setBusy(false); }
  };

  const doApprove = async (r) => {
    setError(""); setNotice(""); setBusy(true);
    try {
      const res = await axios.post(`${API}/finance/period-unlocks/${r.id}/approve`);
      setNotice(`Periode ${res.data.period_label} dibuka sampai ${formatDateTime(res.data.window_until)} (${res.data.window_hours} jam).`);
      load();
    } catch (e) {
      setError(apiErrorText(e, "Gagal menyetujui pengajuan."));
    } finally { setBusy(false); }
  };

  const doReject = async (r) => {
    // FASE P5 — dulu `window.prompt`: alasan opsional, tapi tak bisa diberi konteks apa pun.
    const rsn = await askReason({
      title: `Tolak pengajuan buka periode ${r.period_label}?`,
      message: "Periode tetap tertutup; yang mengajukan melihat alasan Anda di daftar ini.",
      reasonLabel: "Alasan menolak (opsional)",
      reasonRequired: false,
      confirmLabel: "Tolak",
      danger: true,
      testId: "period-reject-confirm",
    });
    if (rsn === null) return;
    setError(""); setNotice(""); setBusy(true);
    try {
      await axios.post(`${API}/finance/period-unlocks/${r.id}/reject`, { reason: rsn });
      setNotice("Pengajuan buka periode ditolak.");
      load();
    } catch (e) {
      setError(apiErrorText(e, "Gagal menolak pengajuan."));
    } finally { setBusy(false); }
  };

  const doReclose = async () => {
    if (!(await askConfirm({
      danger: true,
      title: `Tutup ${expiredOpenCount} periode yang lewat batas waktu?`,
      message: "Periode yang dibuka sementara dikunci kembali; jurnal baru pada periode itu akan ditolak.",
      confirmLabel: "Tutup",
    }))) return;
    setError(""); setNotice(""); setBusy(true);
    try {
      const res = await axios.post(`${API}/finance/period-unlocks/reclose-expired`);
      setNotice(res.data.reclosed ? `${res.data.reclosed} periode yang lewat batas waktu ditutup.` : "Tidak ada periode yang perlu ditutup.");
      load();
    } catch (e) {
      setError(apiErrorText(e, "Gagal menutup periode yang lewat batas waktu."));
    } finally { setBusy(false); }
  };

  const tampil = useMemo(() => {
    const k = cari.trim().toLowerCase();
    return requests.filter((r) => (!status || (status === "aktif" ? r.is_active_now : r.status === status))
      && (!k || [r.period_label, r.reason, r.requested_by, r.approved_by, r.rejected_by].some((v) => String(v || "").toLowerCase().includes(k))));
  }, [requests, cari, status]);
  const { pageRows, pager } = usePagedRows(tampil, { pageSize: 25, testId: "plu-pager" });
  const saring = (k) => setStatus((s) => (s === k ? "" : k));
  const punyaSendiri = (r) => Boolean(currentUser?.id && currentUser.id === r.requested_by_id);
  const aksi = (r, akhiran = "") => (r.status === "pending" && canManage ? (
    <span className="inline-flex gap-1.5">
      <Button kecil testId={`plu-approve-${r.id}${akhiran}`} disabled={busy || punyaSendiri(r)} onClick={() => { setRinci(null); doApprove(r); }}
        title={punyaSendiri(r) ? "Harus disetujui orang lain, bukan yang mengajukan" : undefined}>Setujui</Button>
      <Button kecil testId={`plu-reject-${r.id}${akhiran}`} disabled={busy} onClick={() => { setRinci(null); doReject(r); }}>Tolak</Button>
    </span>
  ) : null);
  const adaPending = requests.some((r) => r.status === "pending");

  return (
    <div data-testid="period-unlock-view">
      <DesktopOnlyNotice testId="plu-desktop-notice" what="Buka Periode" hint="Semua fungsi tetap bisa dipakai di HP." />
      {!entityId ? (
        <div data-testid="plu-no-entity">
          <EntityRequiredNotice when what="buka periode" testId="plu-entity-required" />
        </div>
      ) : (
        <>
          <div className="mb-3"><MetricRow testId="plu-kpi" items={[
            { label: "Menunggu persetujuan", value: pendingCount, icon: Clock, testId: "plu-kpi-pending", onClick: () => saring("pending"), active: status === "pending" },
            { label: "Sedang dibuka", value: activeCount, icon: Unlock, testId: "plu-kpi-active", onClick: () => saring("aktif"), active: status === "aktif" },
            { label: "Periode tertutup", value: closedOptions.length, icon: Lock, testId: "plu-kpi-closed", hint: "bisa diajukan untuk dibuka" },
          ]} /></div>
          <ListToolbar testId="plu-toolbar" count={loading ? null : `${tampil.length} pengajuan`} actions={(
            <>
              <IconButton icon={RefreshCw} label="Muat ulang" testId="plu-refresh" onClick={load} />
              {canManage && expiredOpenCount > 0 && <Button icon={Timer} testId="plu-reclose-expired" onClick={doReclose} disabled={busy}>Tutup yang lewat batas ({expiredOpenCount})</Button>}
              <Button jenis="utama" icon={Unlock} testId="plu-request-open" disabled={!canManage || closedOptions.length === 0} onClick={() => { setFormError(""); setForm(true); }}
                title={!canManage ? "Butuh izin buka periode" : closedOptions.length === 0 ? "Belum ada periode yang ditutup" : undefined}>Ajukan buka periode</Button>
            </>
          )}>
            <SearchInput testId="plu-search" value={cari} onChange={setCari} placeholder="Cari periode, alasan, atau nama" />
            <FilterSelect testId="plu-status" ariaLabel="Status" value={status} onChange={(v) => setStatus(v || "")} options={[
              { key: "", label: "Semua status" }, { key: "aktif", label: "Sedang dibuka", count: activeCount },
              ...["pending", "rejected", "reclosed", "expired"].map((k) => ({ key: k, label: STATUS[k].label, count: requests.filter((r) => r.status === k).length }))]} />
            <HelpTip label="Buka periode" testId="plu-rule-note" text="Periode yang sudah ditutup menolak jurnal dan koreksi mundur. Untuk membukanya sementara, ajukan dulu lalu tunggu disetujui. Harus orang lain yang menyetujui atau tidak, diatur di Pengaturan › Persetujuan › Kontrol dua orang. Periode tertutup lagi sendiri saat waktunya habis. Bila ada jurnal baru selama dibuka, periode itu perlu ditutup ulang di Daftar Periksa & Tutup." />
            <span className="text-fs-13 text-kn-text-2" data-testid="plu-entity-label">{entityLabel}</span>
          </ListToolbar>
          <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="plu-error" />
          <OkNotice message={notice} onDismiss={() => setNotice("")} testId="plu-notice" />
          <ResponsiveTable testId="plu-table" rows={pageRows} loading={loading} rowTestId={(r) => `plu-row-${r.id}`} onRowClick={setRinci} activeKey={rinci?.id} footer={pager}
            what="pengajuan" filtered={Boolean(cari || status)} onReset={() => { setCari(""); setStatus(""); }}
            empty={cari || status ? undefined : (
              <EmptyState compact testId="plu-empty" title="Belum ada pengajuan buka periode."
                text={closedOptions.length ? "Periode yang sudah ditutup dibuka sementara lewat tombol Ajukan buka periode." : <span data-testid="plu-no-closed">Belum ada periode yang ditutup untuk PT ini.</span>} />
            )}
            columns={[
              { key: "period_label", header: "Periode", mobile: "title", render: (r) => <b>{r.period_label}</b> },
              { key: "reason", header: "Alasan", mobile: "subtitle", lebar: 300 },
              { key: "requested_by", header: "Diajukan oleh", priority: 1 },
              { key: "pemutus", header: "Diputuskan oleh", priority: 2, render: (r) => pemutus(r).oleh || "—" },
              { key: "window_until", header: "Dibuka sampai", priority: 3, render: (r) => (r.is_active_now
                ? <b data-testid={`plu-countdown-${r.id}`} className="text-kn-success-text">{sisaWaktu(sisa(r))}</b> : r.window_until ? formatDateTime(r.window_until) : "—") },
              { key: "je_ids", header: "Jurnal mundur", align: "right", priority: 4, render: (r) => (r.je_ids || []).length || "—" },
              { key: "status", header: "Status", mobile: "badge", render: (r) => <LencanaBuka r={r} /> },
            ]}
            actions={canManage && adaPending ? (r) => aksi(r) : undefined} />
        </>
      )}

      <FormModal open={form} onClose={() => setForm(false)} size="md" testId="plu-form" title="Ajukan buka periode" subtitle="Terbuka sementara setelah disetujui orang lain."
        onSubmit={doRequest} busy={busy} error={formError} submitLabel="Ajukan" submitTestId="plu-request-btn">
        <div className="grid gap-3">
          <div>
            <label className="field-label">Periode <span className="text-kn-danger-text">*</span></label>
            <KNSelect data-testid="plu-period-select" className="field" value={selPeriod} onValueChange={setSelPeriod} placeholder="Pilih periode" options={closedOptions} />
          </div>
          <div>
            <label className="field-label" htmlFor="plu-reason">Alasan <span className="text-kn-danger-text">*</span></label>
            <input id="plu-reason" data-testid="plu-reason-input" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Contoh: koreksi beban sewa salah akun" className="field" />
          </div>
        </div>
      </FormModal>

      {rinci && (
        <DetailPopup open onClose={() => setRinci(null)} testId="plu-detail" title={`Buka periode ${rinci.period_label}`} badges={<LencanaBuka r={rinci} />}
          footer={rinci.status === "pending" && canManage ? <div className="flex justify-end">{aksi(rinci, "-rinci")}</div> : null}>
          <dl className="grid gap-3 text-fs-13 sm:grid-cols-2">
            {[["Alasan", rinci.reason || "—"], ["Diajukan", `${rinci.requested_by || "—"}, ${formatDateTime(rinci.requested_at)}`],
              rinci.status === "rejected" ? ["Ditolak", `${rinci.rejected_by || "—"}, ${formatDateTime(rinci.rejected_at)}`]
                : rinci.approved_by && ["Disetujui", `${rinci.approved_by}, ${formatDateTime(rinci.approved_at)}`],
              rinci.status === "rejected" && ["Alasan penolakan", rinci.reject_reason || "Tidak ditulis"],
              rinci.window_until && ["Dibuka sampai", formatDateTime(rinci.window_until)],
              ["Jurnal yang dibuat saat dibuka", (rinci.je_ids || []).length || "Tidak ada"],
            ].filter(Boolean).map(([k, v]) => <div key={k}><dt className="text-kn-text-2">{k}</dt><dd className="font-semibold">{v}</dd></div>)}
          </dl>
        </DetailPopup>
      )}
    </div>
  );
}
