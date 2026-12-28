/**
 * SchedulerView (R6.5) — Pengaturan › Dokumen & Notifikasi › **Pengingat Otomatis** (`scheduler`, `only={["jobs","runs"]}`)
 * dan **WhatsApp** (`settings-whatsapp`, `only={["wa"]}`); KP-T9 — dibuka per bagian oleh AppViewRouter.
 *
 * Sumber: /api/scheduler/jobs · /summary · /runs · /settings · /wa-outbox. Semua pengingat dihitung dari data nyata.
 * G7-L6 — keadaan mesin pengingat ditulis jujur di atas (`engine_alive`: proses mana pun yang memegang jadwal); kartu angka =
 * saringan; WhatsApp dibuka di pengaturannya, riwayat pesan di tab sendiri.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { PlayCircle, RefreshCw } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button, { IconButton } from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import MetricRow from "../../../components/MetricRow";
import OkNotice from "../../../components/OkNotice";
import { StatusTabs } from "../../../components/ListControls";
import { askConfirm } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { formatQty } from "../../../utils/formatters";
import { JobTable, MesinPengingat, RunTable, schedPerms } from "./SchedulerParts";
import { DigestPreview, EscalationPanel } from "./SchedulerPolicy";
import { WaOutboxTable, WaSettingsPanel } from "./SchedulerWa";

const BATAS_RIWAYAT = 200;
const TABS = [
  { k: "jobs", label: "Pengingat", bagian: "jobs" },
  { k: "runs", label: "Riwayat jalan", bagian: "runs" },
  { k: "wa", label: "Pengaturan", bagian: "wa" },
  { k: "wa-outbox", label: "Riwayat pesan", bagian: "wa" },
];

export default function SchedulerView({ currentUser, onNavigate, only = null }) {
  const perms = useMemo(() => schedPerms(currentUser?.permissions), [currentUser]);
  const parts = TABS.filter((t) => !only || only.includes(t.bagian));
  const hasJobs = parts.some((t) => t.bagian !== "wa");
  const [tabState, setTab] = useState(parts[0]?.k || "jobs");
  const tab = parts.some((t) => t.k === tabState) ? tabState : (parts[0]?.k || "jobs");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [actErr, setActErr] = useState("");
  const [saring, setSaring] = useState("");             // tab Pengingat: "" | aktif | nonaktif | gagal
  const [runStatus, setRunStatus] = useState("");

  const [status, setStatus] = useState(null);   // {running, timezone, jobs[]}
  const [summary, setSummary] = useState(null);
  const [runs, setRuns] = useState([]);
  const [runJobFilter, setRunJobFilter] = useState("");
  const [settings, setSettings] = useState(null);
  const [outbox, setOutbox] = useState({ items: [], stats: {} });
  const [outFilter, setOutFilter] = useState("");

  const [busyId, setBusyId] = useState("");
  const [savingWa, setSavingWa] = useState(false);
  const [savingEsc, setSavingEsc] = useState(false);
  const [testing, setTesting] = useState(false);
  const [runningAll, setRunningAll] = useState(false);
  // Pratinjau Ringkasan Harian (R6.6)
  const [digest, setDigest] = useState(null);   // {role, loading, data} | null

  const flash = useCallback((msg, tone = "ok") => {
    setNotice(tone === "err" ? "" : msg);
    setActErr(tone === "err" ? msg : "");
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [j, s, r, st] = await Promise.all([
        axios.get(`${API}/scheduler/jobs`),
        axios.get(`${API}/scheduler/summary`),
        axios.get(`${API}/scheduler/runs`, {
          params: { limit: BATAS_RIWAYAT, ...(runJobFilter ? { job_id: runJobFilter } : {}) },
        }),
        axios.get(`${API}/scheduler/settings`),
      ]);
      setStatus(j.data || null);
      setSummary(s.data || null);
      setRuns(Array.isArray(r.data) ? r.data : []);
      setSettings(st.data || null);
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat pengingat."));
    } finally {
      setLoading(false);
    }
  }, [runJobFilter]);

  const loadOutbox = useCallback(async () => {
    try {
      const { data } = await axios.get(`${API}/scheduler/wa-outbox`, {
        params: { limit: 200, ...(outFilter ? { status: outFilter } : {}) },
      });
      setOutbox({ items: data?.items || [], stats: data?.stats || {} });
    } catch {
      /* outbox opsional */
    }
  }, [outFilter]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => { loadOutbox(); }, [loadOutbox]);

  // ── actions ───────────────────────────────────────────────────────────────
  const runJob = async (jobId) => {
    setBusyId(jobId);
    try {
      const { data } = await axios.post(`${API}/scheduler/jobs/${jobId}/run`, {});
      if (data.status === "failed") {
        flash(`Pengingat gagal: ${data.error || "sebabnya tidak tercatat"}`, "err");
      } else {
        flash(`${data.job_label}: ${data.created} pemberitahuan baru${data.gagal ? `, ${data.gagal} gagal. Rinciannya di Riwayat jalan` : ""}.`,
          data.status === "sebagian" ? "err" : "ok");
      }
      await Promise.all([load(), loadOutbox()]);
    } catch (e) {
      flash(apiErrorText(e, "Gagal menjalankan pengingat."), "err");
    } finally { setBusyId(""); }
  };

  const runAll = async () => {
    if (!(await askConfirm({
      title: "Jalankan semua pengingat sekarang?", confirmLabel: "Jalankan semua",
      message: `${summary?.jobs_enabled ?? 0} pengingat aktif dijalankan berurutan dan langsung mengirim pemberitahuannya${settings?.wa?.enabled ? ", juga lewat WhatsApp" : ""}.`,
    }))) return;
    setRunningAll(true);
    try {
      const { data } = await axios.post(`${API}/scheduler/jobs/all/run`, {});
      flash(`Semua pengingat dijalankan: ${data.created} pemberitahuan baru${data.failed ? `, ${data.failed} gagal` : ""}${data.partial ? `, ${data.partial} sebagian gagal` : ""}.`,
        data.failed || data.partial ? "err" : "ok");
      await Promise.all([load(), loadOutbox()]);
    } catch (e) {
      flash(apiErrorText(e, "Gagal menjalankan semua pengingat."), "err");
    } finally { setRunningAll(false); }
  };

  const patchJob = async (jobId, patch) => {
    setBusyId(jobId);
    try {
      await axios.put(`${API}/scheduler/settings`, { jobs: { [jobId]: patch } });
      flash("Pengingat diperbarui.");
      await load();
    } catch (e) {
      flash(apiErrorText(e, "Gagal menyimpan jadwal."), "err");
    } finally { setBusyId(""); }
  };

  const saveWa = async (waPatch) => {
    setSavingWa(true);
    try {
      await axios.put(`${API}/scheduler/settings`, { wa: waPatch });
      flash("Pengaturan WhatsApp disimpan.");
      await load();
    } catch (e) {
      flash(apiErrorText(e, "Gagal menyimpan pengaturan WhatsApp."), "err");
    } finally { setSavingWa(false); }
  };

  // ── R6.6: kebijakan eskalasi + pratinjau ringkasan ────────────────────────
  const saveEscalation = async (patch) => {
    setSavingEsc(true);
    try {
      await axios.put(`${API}/scheduler/settings`, { escalation: patch });
      flash(patch.enabled === false
        ? "Pemberitahuan yang belum dibaca tidak lagi naik ke atasan."
        : `Tersimpan: naik ke atasan sesudah ${patch.after_hours} jam belum dibaca.`);
      load();
      return { ok: true };
    } catch (e) {
      return { ok: false, error: apiErrorText(e, "Gagal menyimpan aturan naik ke atasan.") };
    } finally { setSavingEsc(false); }
  };

  const openDigest = async (role = "admin") => {
    setDigest({ role, loading: true, data: null });
    try {
      const { data } = await axios.get(`${API}/scheduler/digest-preview`, { params: { role } });
      setDigest({ role, loading: false, data });
    } catch (e) {
      setDigest(null);
      flash(apiErrorText(e, "Gagal memuat pratinjau ringkasan."), "err");
    }
  };

  const testWa = async (phone) => {
    setTesting(true);
    try {
      const { data } = await axios.post(`${API}/scheduler/wa-test`, { phone });
      flash(data.status === "sent" ? `Pesan uji terkirim ke ${data.to}.`
        : data.status === "simulated" ? `Mode simulasi: pesan uji untuk ${data.to} dicatat di Riwayat pesan, tidak dikirim.`
          : `Pesan uji gagal terkirim: ${data.error || "periksa sambungan WhatsApp"}`, data.status === "failed" ? "err" : "ok");
      await loadOutbox();
    } catch (e) {
      flash(apiErrorText(e, "Gagal mengirim pesan uji."), "err");
    } finally { setTesting(false); }
  };

  const retryWa = async (id) => {
    setBusyId(id);
    try {
      const { data } = await axios.post(`${API}/scheduler/wa-outbox/${id}/retry`, {});
      flash(data.status === "failed" ? `Kirim ulang gagal: ${data.error || "sebabnya tidak tercatat"}` : data.status === "simulated" ? "Mode simulasi: pesan dicatat, tidak dikirim." : "Pesan dikirim ulang.",
        data.status === "failed" ? "err" : "ok");
      await loadOutbox();
    } catch (e) {
      flash(apiErrorText(e, "Gagal kirim ulang."), "err");
    } finally { setBusyId(""); }
  };

  const jobs = status?.jobs || [];
  const wa = settings?.wa || {};

  const keTab = (k, fn) => () => { fn?.(); setTab(k); };
  const aksi = (
    <>
      <IconButton icon={RefreshCw} label="Muat ulang" testId="sched-refresh" disabled={loading} onClick={() => { load(); loadOutbox(); }} />
      {perms.run && hasJobs ? <Button icon={PlayCircle} testId="sched-run-all" sibuk={runningAll} onClick={runAll}>Jalankan semua</Button> : null}
    </>
  );

  return (
    <div data-testid="scheduler-view" className="space-y-3">
      <ErrorNotice message={error} onRetry={load} testId="scheduler-error" />
      <ErrorNotice message={actErr} onDismiss={() => setActErr("")} testId="scheduler-action-error" />
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="scheduler-notice" />
      {hasJobs ? (
        <>
          <MesinPengingat status={status} />
          <MetricRow testId="sched-angka" items={[
            { testId: "sched-kpi-jobs", label: "Pengingat aktif", value: `${summary?.jobs_enabled ?? 0} dari ${summary?.jobs_total ?? 0}`, active: tab === "jobs" && saring === "aktif",
              onClick: keTab("jobs", () => setSaring(tab === "jobs" && saring === "aktif" ? "" : "aktif")) },
            { testId: "sched-kpi-failed", label: "Gagal hari ini", value: summary?.failed_today ?? 0, tone: "var(--kn-danger-text)", active: tab === "runs" && runStatus === "failed",
              hint: summary?.partial_today ? `${formatQty(summary.partial_today)} lagi gagal sebagian` : "",
              onClick: keTab("runs", () => setRunStatus("failed")) },
            { testId: "sched-kpi-runs", label: "Jalan hari ini", value: summary?.runs_today ?? 0, active: tab === "runs" && !runStatus,
              hint: `${formatQty(summary?.notifications_today ?? 0)} pemberitahuan dibuat, ${formatQty(summary?.notifications_unread ?? 0)} belum dibaca siapa pun`, onClick: keTab("runs", () => setRunStatus("")) },
          ]} />
        </>
      ) : null}
      {parts.length > 1 ? (
        <StatusTabs testIdPrefix="sched-tab" value={tab} onChange={setTab}
          tabs={parts.map((t) => ({ key: t.k, label: t.label, count: t.k === "wa-outbox" ? summary?.wa?.total : undefined }))} />
      ) : null}

      {tab === "jobs" && (
        <>
          <EscalationPanel esc={settings?.escalation || {}} stats={summary?.escalation || {}} perms={perms} saving={savingEsc} onSave={saveEscalation} />
          <JobTable jobs={jobs} loading={loading && !status} status={status} perms={perms} busyId={busyId} onRun={runJob} onPatch={patchJob}
            onNavigate={onNavigate} saring={saring} onSaring={setSaring} actions={aksi} error={actErr} onDismissError={() => setActErr("")} />
        </>
      )}
      {tab === "runs" && <RunTable runs={runs} loading={loading && !runs.length} jobs={jobs} jobId={runJobFilter} onJob={setRunJobFilter} saring={runStatus} onSaring={setRunStatus} batas={runs.length} />}
      {tab === "wa" && settings && (
        <WaSettingsPanel wa={wa} perms={perms} saving={savingWa} onSave={saveWa} onTest={testWa} testing={testing} onPreviewDigest={() => openDigest("admin")} />
      )}
      {tab === "wa-outbox" && (
        <WaOutboxTable items={outbox.items} stats={outbox.stats} loading={loading && !outbox.items.length} perms={perms} busyId={busyId} onRetry={retryWa} filter={outFilter} onFilter={setOutFilter} error={actErr} onDismissError={() => setActErr("")} />
      )}

      {/* Contoh Ringkasan Harian (R6.6) */}
      <DetailPopup open={!!digest} onClose={() => setDigest(null)} title="Contoh ringkasan harian" testId="digest-preview" maxWidth="max-w-2xl">
        {digest ? <DigestPreview data={digest.data} role={digest.role} loading={digest.loading} onRole={(x) => openDigest(x)} /> : null}
      </DetailPopup>
    </div>
  );
}
