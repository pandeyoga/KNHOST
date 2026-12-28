/**
 * PREP-F: antrean printer label RFID per gudang (Chainway CP30EN). Tiga hal yang sengaja dipisah: kesehatan alat (PC printer
 * bukan printer), status cetakan dan tiap label, lalu pemeriksaan tag dengan alat genggam. Label yang perlu ditindaklanjuti
 * diputuskan petugas berizin dengan bukti; tidak ada cetak ulang otomatis.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowRightLeft, Ban, Eye } from "lucide-react";
import Button, { IconButton } from "../../components/Button";
import DetailModal from "../../components/DetailModal";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";   // pola UI 16 Nov: saringan dropdown
import ListToolbar from "../../components/ListToolbar";
import LoadingLine from "../../components/LoadingLine";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import { canCurrent } from "../../config/roles";
import axios, { API } from "../../services/apiClient";
import JobProgressHeader from "./JobProgressHeader";   // Paket A: panel progres (bilah, printer, antrean, C5)
import LabelPreview from "./LabelPreview";
import PindahPrinterModal from "./PindahPrinterModal";   // G1-B: label menunggu ke printer lain
import { CancelPrintItemsModal, PrinterProfileModal, ResolvePrintItemModal } from "./PrinterModals";
import {
  EVIDENCE_SOURCE, FOLLOW_UP_CSV_COLUMNS, FOLLOW_UP_REASON, ITEM_STATUS, JOB_CSV_COLUMNS, JOB_STATUS, KIND_LABEL,
  RESULT_TEXT, ageText, cancellableItems, capabilityText, epcTail, jobProgress, printerHealth,
} from "./printerLabels";
import { Pill, SectionCard, fmtTime } from "./rfidShared";
import { RFID_TOPICS, useRfidLive, useTurnLoader } from "./useRfidLive";   // DS-T17: data seketika
import SaringanPt from "../../components/SaringanPt";
import { useEntityScope } from "../../context/EntityScopeContext";

const PAGE = 20;
const FILTERS = [
  { key: "open", label: "Sedang berjalan", statuses: ["queued", "printing"] },
  { key: "review", label: "Perlu ditinjau", statuses: ["needs_review", "partial", "failed"] },
  { key: "done", label: "Tercetak", statuses: ["printed", "verified", "verified_with_issues"] },
  { key: "cancelled", label: "Dibatalkan", statuses: ["cancelled"] },
  { key: "all", label: "Semua", statuses: null },
];

function usePaged(rows) {
  const [page, setPage] = useState(1);
  const pages = Math.max(1, Math.ceil(rows.length / PAGE));
  useEffect(() => { if (page > pages) setPage(1); }, [page, pages]);
  return { page, setPage, pages, pageRows: rows.slice((page - 1) * PAGE, page * PAGE) };
}

/** Kesehatan printer: PC printer tersambung belum berarti printernya siap, jadi dua-duanya ditampilkan. */
export function PrinterHealthCards({ warehouses = [], canConfigure, onProfile, loading = false, error = null, onRetry }) {
  const printers = warehouses.flatMap((w) => (w.printers || []).map((p) => ({ ...p, warehouse_name: w.warehouse_name, h: printerHealth(p) })));
  return (
    <ResponsiveTable testId="printer-health" rows={printers} rowKey="id" rowTestId={(p) => `printer-health-${p.id}`} what="printer" loading={loading} error={error} onRetry={onRetry}
      empty="Belum ada printer label terdaftar di gudang ini." columns={[
        { key: "name", header: "Printer", render: (p) => <><b>{p.name || p.code}</b><span className="block text-fs-12 text-kn-text-2">{p.warehouse_name}</span></> },
        { key: "state", header: "Keadaan printer", mobile: "badge", render: (p) => (
          <span title={p.printer_detail || undefined}><Pill color={p.h.printer[0]} testId={`printer-health-state-${p.id}`}>{p.h.printer[1]}</Pill>
            <span className="block text-fs-12 text-kn-text-2">Dicek {ageText(p.printer_checked_at)}</span></span>) },
        { key: "conn", header: "PC printer", wrap: true, lebar: 230, render: (p) => (
          <span title={[p.connector?.host && `PC ${p.connector.host}`, p.connector?.version && `versi ${p.connector.version}`].filter(Boolean).join(", ") || undefined}>
            <Pill color={p.h.connector[0]} testId={`printer-health-conn-${p.id}`}>{p.h.connector[1]}</Pill>
            <span className="block text-fs-12 text-kn-text-2">Terlihat {ageText(p.last_heartbeat)}</span>
            {p.connector?.ledger?.pending_results > 0 && <span className="block text-fs-12 text-kn-warning-text">{p.connector.ledger.pending_results} hasil menunggu terkirim</span>}
            {p.connector_conflict && <span className="block text-fs-12 text-kn-danger-text" data-testid={`printer-health-conflict-${p.id}`}>Dua PC memakai kunci printer yang sama. Matikan salah satu.</span>}
          </span>) },
        { key: "last", header: "Label terakhir jadi", render: (p) => ageText(p.last_confirmed_output_at) },
        { key: "caps", header: "Bisa mencetak", wrap: true, lebar: 190, render: (p) => <span data-testid={`printer-health-caps-${p.id}`}>{capabilityText(p.capabilities)}</span> },
      ]} actions={(p) => <Button kecil testId={`printer-profile-open-${p.id}`} onClick={() => onProfile(p.id)}>{canConfigure ? "Atur profil" : "Lihat profil"}</Button>} />
  );
}

const Fakta = ({ judul, children }) => <div><dt className="field-label">{judul}</dt><dd className="space-y-0.5">{children}</dd></div>;

export function PrintJobDetail({ jobId, onChanged }) {
  const [job, setJob] = useState(null);
  const [err, setErr] = useState("");   // galat MUAT: dihapus muat yang berhasil
  const [aksiErr, setAksiErr] = useState("");   // ulasan akhir I3 — pratinjau gagal: sampai ditutup/diulang
  const [preview, setPreview] = useState(null);
  const [resolveRow, setResolveRow] = useState(null);
  const [cancelOpen, setCancelOpen] = useState(false);
  const [pindahOpen, setPindahOpen] = useState(false);
  const canApprove = canCurrent("wms", "approve");
  // DS-T17 — `{quiet}` (sinyal `rfid`): rincian dimuat ulang diam hanya bila id job ada di sinyal (atau sinyal tanpa ids);
  // galatnya tidak menimpa rincian yang sudah tampil. Ulasan akhir M3 — juga sesi verifikasi terakhir job ini
  // (`/rfid/verify-sessions/{sid}/…` membawa `ids=[sid]`).
  const load = useCallback(async (opts) => {
    try { setJob((await axios.get(`${API}/rfid/print-jobs/${jobId}`)).data); setErr(""); }
    catch (e) { if (!(opts && opts.quiet === true)) setErr(e); }
  }, [jobId]);
  useEffect(() => { load(); }, [load]);
  useRfidLive(RFID_TOPICS.printer, load, { ids: [String(jobId), job?.last_verify?.session_id].filter(Boolean) });
  const showPreview = async (it) => {
    setAksiErr("");
    try {
      const { data } = await axios.post(`${API}/rfid/printers/label-preview`, { job_id: jobId, item_id: it.item_id });
      setPreview({ ...data, roll_no: it.roll_no });
    } catch (e) { setAksiErr(e); }
  };
  if (err && !job) return <ErrorNotice message={err} onRetry={load} />;
  if (!job) return <LoadingLine what="rincian cetakan" />;
  const [jc, jl] = JOB_STATUS[job.status] || ["gray", job.status];
  const lv = job.last_verify;
  const menunggu = cancellableItems(job).length;
  const bolehBatal = job.bisa_batal ?? canApprove;   // G1-B: pembuat label boleh membatalkan labelnya sendiri (server)
  const followReason = (it) => {
    if (it.conflict) return "conflict";
    if (it.status === "unknown") return "unknown";
    if (it.status === "failed" && !it.resolution) return "failed";
    if (it.stale) return "stale_started";
    return null;
  };
  const tinjau = (it) => setResolveRow({ ...it, reason: followReason(it), job_id: job.id, job_number: job.job_number, kind: job.kind,
    chip_written: it.encode_status === "confirmed" && it.print_status === "failed",
    ...(it.check_read ? { device_read: { source: "verify_session", at: it.check_read.at } } : {}) });
  return (
    <SectionCard testId="print-job-detail" title={job.job_number}
      right={<div className="flex flex-wrap gap-2">
        {job.bisa_pindah && canCurrent("wms", "print") && <Button kecil icon={ArrowRightLeft} testId="print-job-pindah" onClick={() => setPindahOpen(true)}>Pindah printer</Button>}
        {bolehBatal && menunggu > 0 && <Button kecil jenis="bahaya" icon={Ban} testId="print-job-cancel" onClick={() => setCancelOpen(true)}>Batalkan yang menunggu ({menunggu})</Button>}
      </div>}>
      {err && <ErrorNotice message={err} onRetry={load} />}
      {aksiErr && <ErrorNotice message={aksiErr} onDismiss={() => setAksiErr("")} testId="print-job-action-error" />}
      <JobProgressHeader job={job} testId="print-job-progress" />
      <dl className="mb-3 grid gap-3 text-fs-13 sm:grid-cols-3" data-testid="print-job-dims">
        <Fakta judul="Status"><Pill color={jc} testId="print-job-status">{jl}</Pill><div>{jobProgress(job)}</div></Fakta>
        <Fakta judul="Printer">
          <div data-testid="print-job-target">Tujuan: {job.target_device_name || "printer di gudang roll"}</div>
          {job.lease ? (
            <div data-testid="print-job-lease">{job.lease_live ? "Sedang dikerjakan" : "Berhenti di"} {job.lease.device_name || "alat tanpa nama"}{job.lease_live ? `, sampai ${fmtTime(job.lease.expires_at)}` : ""}</div>
          ) : <div>{job.printed_by_device ? `Dicetak ${job.printed_by_device}` : job.printed_via === "manual" ? "Ditandai tercetak tanpa printer" : "Belum diambil printer"}</div>}
          {(job.print_attempts || 0) > 1 && <div className="text-kn-text-2">Diambil printer {job.print_attempts} kali{(job.attempts || []).some((x) => x.kind === "reclaim") ? ", pernah pindah printer" : ""}</div>}
        </Fakta>
        <Fakta judul="Pemeriksaan tag">
          <div data-testid="print-job-verify">{!lv ? "Belum diverifikasi dengan alat genggam."
            : lv.result === "clean" ? `Cocok semua, ${fmtTime(lv.at)}` : lv.result === "simulated" ? "Hanya simulasi, bukan bukti" : `Ada yang bermasalah, ${fmtTime(lv.at)}`}</div>
        </Fakta>
      </dl>
      {job.reason_note && <p className="mb-2 text-fs-13 text-kn-text-2">Alasan: {job.reason_note}</p>}
      {job.reprint_of && <p className="mb-2 text-fs-13 text-kn-text-2">Cetak ulang dari {job.reprint_of.job_number}</p>}
      <ResponsiveTable testId="print-job-items" rows={job.items || []} rowKey={(it) => it.item_id || it.roll_id} rowTestId={(it) => `print-item-${it.item_id}`} what="label" empty="Tidak ada label."
        columns={[
          { key: "seq", header: "No", align: "right", mobile: "hidden", render: (it) => <span data-testid={`print-item-seq-${it.item_id}`}>{it.seq || ""}</span> },
          { key: "roll_no", header: "Roll", render: (it) => <><b>{it.roll_no}</b>{it.sku && <span className="block text-fs-12 text-kn-text-2">{it.sku}</span>}</> },
          { key: "status", header: "Label", mobile: "badge", wrap: true, lebar: 230, render: (it) => {
            const [ic, il] = ITEM_STATUS[it.status] || ["gray", it.status || "Menunggu"];
            const fr = followReason(it);
            return (
              <span><Pill color={ic}>{il}</Pill>
                {fr && <span className="block text-fs-12 text-kn-danger-text">{FOLLOW_UP_REASON[fr]}</span>}
                {it.resolution && <span className="block text-fs-12 text-kn-text-2">{it.status === "cancelled" ? `Dibatalkan ${it.resolution.by}${it.resolution.note ? `: ${it.resolution.note}` : ""}` : `Diputuskan ${it.resolution.by}`}</span>}
                {it.reprint_error && <span className="block text-fs-12 text-kn-danger-text">Cetak ulangnya gagal dibuat. Buat cetakan baru untuk roll ini.</span>}
                {it.check_read && <span className="block text-fs-12 text-kn-success-text">Terbaca C5 saat diperiksa</span>}
                {it.superseded_by && <span className="block text-fs-12 text-kn-text-2">Diganti cetakan {it.superseded_by.job_number}</span>}
              </span>);
          } },
          { key: "hasil", header: "Cetak dan chip", render: (it) => `${RESULT_TEXT[it.print_status] || "belum"}, ${RESULT_TEXT[it.encode_status] || "belum"}` },
          { key: "bukti", header: "Bukti", wrap: true, lebar: 200, render: (it) => (it.evidence
            ? <span>{EVIDENCE_SOURCE[it.evidence.source] || it.evidence.source}{it.evidence.detail && <span className="block text-fs-12 text-kn-text-2">{it.evidence.detail}</span>}</span> : null) },
          { key: "epc", header: "Kode tag", render: (it) => <span className="font-mono" title={it.epc || ""}>{epcTail(it.epc)}</span> },
        ]} actions={(it) => (
          <span className="inline-flex gap-1">
            <IconButton kecil icon={Eye} label="Lihat label" testId={`print-item-preview-${it.item_id}`} onClick={() => showPreview(it)} />
            {followReason(it) && canApprove && <Button kecil testId={`print-item-resolve-${it.item_id}`} onClick={() => tinjau(it)}>Tinjau</Button>}
          </span>
        )} />
      {preview && (
        <div className="mt-3 border-t border-kn-divider pt-3" data-testid="print-job-preview">
          <h4 className="mb-1 text-fs-13 font-bold">Label {preview.roll_no}</h4>
          {preview.layout ? <LabelPreview layout={preview.layout} /> : <p className="text-fs-13">{preview.note}</p>}
          {preview.zpl && <details className="mt-1 text-fs-12"><summary className="cursor-pointer text-kn-action">Perintah printer (ZPL)</summary>
            <pre className="max-h-40 overflow-auto rounded bg-kn-neutral-soft p-2 font-mono text-fs-12">{preview.zpl}</pre></details>}
        </div>)}
      {resolveRow && <ResolvePrintItemModal row={resolveRow} onClose={() => setResolveRow(null)}
        onDone={async () => { setResolveRow(null); await load(); onChanged?.(); }} />}
      {pindahOpen && <PindahPrinterModal job={job} onClose={() => setPindahOpen(false)}
        onDone={async () => { setPindahOpen(false); await load(); onChanged?.(); }} />}
      {cancelOpen && <CancelPrintItemsModal job={job} onClose={() => setCancelOpen(false)}
        onDone={async () => { await load(); onChanged?.(); }} />}
    </SectionCard>
  );
}

/** Panel progres cetakan sebagai jendela, dibuka dari dokumen maupun Cetak & Verifikasi. */
export function PrintJobModal({ jobId, onClose, onChanged }) {
  if (!jobId) return null;
  return (
    <DetailModal open onClose={onClose} size="xl" label="Rincian cetakan" testId="print-job-modal" framed tutupTestId="print-job-detail-close">
      <PrintJobDetail jobId={jobId} onChanged={onChanged} />
    </DetailModal>
  );
}

export default function PrinterQueuePanel({ whId }) {
  const [filter, setFilter] = useState("open");
  const [jobs, setJobs] = useState([]);
  const [follow, setFollow] = useState([]);
  const [status, setStatus] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [openJob, setOpenJob] = useState(null);
  const [resolveRow, setResolveRow] = useState(null);
  const [profileId, setProfileId] = useState(null);
  const canApprove = canCurrent("wms", "approve");
  const canConfigure = canCurrent("rfid_device", "configure");   // PRN-ERP K6 — izin, bukan nama peran
  // DS-T17 — sinyal `rfid` (job dibuat/diklaim/dicetak, hasil label, tindak lanjut): antrean, tindak lanjut & status printer
  // dimuat ulang diam (halaman & saringan tetap, tanpa spinner, data lama tetap bila gagal).
  const { saringPt } = useEntityScope() || {};
  const ambil = useCallback(async () => {
    const params = whId ? { warehouse_id: whId } : {};
    const [q, f, s] = await Promise.all([
      axios.get(`${API}/rfid/printers/queue`, { params: { ...params, limit: 500 } }),
      axios.get(`${API}/rfid/printers/follow-up`, { params }),
      axios.get(`${API}/rfid/printer-status`, { params }),
    ]);
    return { q, f, s };
  }, [whId, saringPt]);   // eslint-disable-line react-hooks/exhaustive-deps
  const terapkan = ({ q, f, s }) => { setJobs(q.data.jobs || []); setFollow(f.data.items || []); setStatus(s.data); };
  const load = useTurnLoader(ambil, terapkan, { setBusy: setLoading, setError });
  useEffect(() => { load(); }, [load]);
  useRfidLive(RFID_TOPICS.printer, load);
  const flt = FILTERS.find((x) => x.key === filter) || FILTERS[0];
  const shown = useMemo(() => (flt.statuses ? jobs.filter((j) => flt.statuses.includes(j.status)) : jobs), [jobs, flt]);
  const jp = usePaged(shown);
  const fp = usePaged(follow);
  const countOf = (f) => (f.statuses ? jobs.filter((j) => f.statuses.includes(j.status)).length : jobs.length);
  return (
    <div className="space-y-4" data-testid="printer-queue-panel">
      <PrinterHealthCards warehouses={status?.warehouses || []} canConfigure={canConfigure} onProfile={setProfileId} loading={loading && !status} error={error} onRetry={load} />

      {follow.length > 0 && (
        <section data-testid="printer-follow-up" className="space-y-2">
          <h3 className="text-fs-14 font-bold">Label yang perlu diputuskan ({follow.length})</h3>
          <ResponsiveTable halaman={false} testId="printer-follow-up-list" rows={fp.pageRows} rowKey={(r) => `${r.job_id}-${r.item_id}`} rowTestId={(r) => `printer-follow-up-${r.item_id}`} what="label"
            columns={[
              { key: "roll_no", header: "Roll", render: (r) => <><b>{r.roll_no}</b><span className="block font-mono text-fs-12 text-kn-text-2">{epcTail(r.epc)}</span></> },
              { key: "reason", header: "Alasan", mobile: "badge", render: (r) => <><Pill color={r.reason === "failed" ? "red" : "orange"}>{FOLLOW_UP_REASON[r.reason] || r.reason}</Pill>
                {r.chip_written && <span className="block text-fs-12 text-kn-danger-text">chip sudah tertulis</span>}</> },
              { key: "hasil", header: "Cetak dan chip", render: (r) => `${RESULT_TEXT[r.print_status] || "belum"}, ${RESULT_TEXT[r.encode_status] || "belum"}` },
              { key: "job_number", header: "Cetakan" },
              { key: "warehouse_name", header: "Gudang" },
              { key: "started_at", header: "Mulai dicetak", render: (r) => (r.started_at ? fmtTime(r.started_at) : null) },
            ]} actions={(r) => (
              <span className="inline-flex gap-1">
                <Button kecil testId={`printer-follow-up-job-${r.item_id}`} onClick={() => setOpenJob(r.job_id)}>Lihat cetakan</Button>
                {canApprove && <Button kecil testId={`printer-follow-up-resolve-${r.item_id}`} onClick={() => setResolveRow(r)}>Tinjau</Button>}
              </span>
            )} />
          {!canApprove && <p className="text-fs-12 text-kn-text-2" data-testid="printer-follow-up-noperm">Hanya petugas dengan izin persetujuan gudang yang bisa memutuskan.</p>}
          <PaginationBar page={fp.page} pageSize={PAGE} total={follow.length} hasMore={fp.page < fp.pages}
            onPrev={() => fp.setPage((p) => Math.max(1, p - 1))} onNext={() => fp.setPage((p) => Math.min(fp.pages, p + 1))}
            testId="printer-follow-up-pager" label="label"
            exportConfig={{ columns: FOLLOW_UP_CSV_COLUMNS, rows: fp.pageRows, fetchAll: async () => follow, filename: "tindak-lanjut-printer" }} />
        </section>
      )}

      <section data-testid="printer-jobs" className="space-y-2">
        <ListToolbar testId="printer-jobs-toolbar" count={`${shown.length} cetakan`}>
          <FilterSelect testId="printer-jobs-filter" ariaLabel="Saring status cetakan" value={filter} onChange={(k) => { setFilter(k); jp.setPage(1); }}
            options={FILTERS.map((f) => ({ key: f.key, label: f.label, count: countOf(f) }))} />
          <SaringanPt />
        </ListToolbar>
        <ResponsiveTable halaman={false} testId="printer-jobs-list" rows={jp.pageRows} rowKey="id" rowTestId={(j) => `printer-job-${j.id}`} what="cetakan" loading={loading && !jobs.length}
          filtered={filter !== "all"} onReset={() => setFilter("all")} empty="Tidak ada cetakan." onRowClick={(j) => setOpenJob(j.id)} columns={[
            { key: "job_number", header: "Cetakan", render: (j) => <><b>{j.job_number}</b>{j.source_label && <span className="block text-fs-12 text-kn-text-2" data-testid={`printer-job-source-${j.id}`}>{j.source_label}</span>}</> },
            { key: "status", header: "Status", mobile: "badge", wrap: true, lebar: 240, render: (j) => {
              const [c, l] = JOB_STATUS[j.status] || ["gray", j.status];
              return <><Pill color={c}>{l}</Pill>{j.review_open > 0 && <span className="block text-fs-12 text-kn-danger-text">{j.review_open} perlu ditindaklanjuti</span>}
                {j.printer_warning && <span className="block text-fs-12 text-kn-warning-text" data-testid={`printer-job-warning-${j.id}`}>{j.printer_warning}</span>}</>;
            } },
            { key: "counts", header: "Label", render: (j) => jobProgress(j) },
            { key: "kind", header: "Jenis", render: (j) => KIND_LABEL[j.kind] || j.kind },
            { key: "printer", header: "Printer", render: (j) => (j.lease ? `${j.lease.device_name || "alat tanpa nama"}${j.lease_live ? "" : " (berhenti)"}` : j.printed_by_device || j.target_device_name) },
            { key: "warehouse_name", header: "Gudang" },
            { key: "created_at", header: "Dibuat", render: (j) => <>{fmtTime(j.created_at)}<span className="block text-fs-12 text-kn-text-2">{j.created_by}</span></> },
          ]} />
        {shown.length > 0 && (
          <PaginationBar page={jp.page} pageSize={PAGE} total={shown.length} hasMore={jp.page < jp.pages}
            onPrev={() => jp.setPage((p) => Math.max(1, p - 1))} onNext={() => jp.setPage((p) => Math.min(jp.pages, p + 1))}
            testId="printer-jobs-pager" label="cetakan"
            exportConfig={{ columns: JOB_CSV_COLUMNS, rows: jp.pageRows, fetchAll: async () => shown, filename: "antrean-printer" }} />
        )}
      </section>

      {openJob && <PrintJobModal jobId={openJob} onClose={() => setOpenJob(null)} onChanged={load} />}
      {resolveRow && <ResolvePrintItemModal row={resolveRow} onClose={() => setResolveRow(null)}
        onDone={async () => { setResolveRow(null); await load(); }} />}
      {profileId && <PrinterProfileModal deviceId={profileId} canConfigure={canConfigure} onClose={() => setProfileId(null)} onSaved={load} />}
    </div>
  );
}
