/**
 * SchedulerParts (R6.5) — bagian layar Pengingat Otomatis: keadaan mesin pengingat, tabel pengingat + rinciannya (jadwal,
 * penerima, batas), dan riwayat jalan.
 *
 * G7-L6 — tabel sembilan kolom yang terpotong diringkas; ubah jadwal, penerima, dan batas ada di jendela rincian.
 */
import { useEffect, useMemo, useState } from "react";
import { Play } from "lucide-react";
import { Switch } from "@/components/ui/switch";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterSelect from "../../../components/FilterSelect";
import ListToolbar from "../../../components/ListToolbar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import useListSearch from "../../../hooks/useListSearch";
import { can } from "../../../config/roles";
import { formatDateTime, formatQty } from "../../../utils/formatters";
import { openConfig } from "../../settings/config/configDeepLink";   // KP-T7 — tautan Ubah ke Penerima Notifikasi
import Rincian from "../../settings/Rincian";

/**
 * Audit UI 098 — deskripsi pengingat datang dari server dan masih memuat kunci konfigurasi & jargon pengembang
 * ("(antar_entitas.settlement_reminder_days)", "config periode.unlock_window_hours", "Idempotent: …",
 * status mentah 'reclosed'/'expired'). Untuk layar, bagian itu dibersihkan; teks aslinya tetap di server.
 */
const RAW_STATUS = { reclosed: "ditutup ulang", expired: "kedaluwarsa", basi: "basi" };
export function jobDesc(text) {
  if (!text) return text;
  return String(text)
    .replace(/\s*\((?:config\s+)?[a-z][a-z0-9_]*\.[a-z0-9_.]+(?:,\s*([^)]*))?\)/g, (m, extra) => (extra ? ` (${extra})` : ""))
    .replace(/\bconfig\s+[a-z][a-z0-9_]*\.[a-z0-9_.]+/g, "pengaturan")
    .replace(/\(?\b[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*_(?:days|hours|minutes)\b\)?/g, "batas di Pusat Pengaturan")
    .replace(/\s*Idempotent:?[^.]*\./gi, "")
    .replace(/'(reclosed|expired|basi)'/g, (m, k) => `“${RAW_STATUS[k]}”`)
    .replace(/\s*→\s*/g, ", ")
    .replace(/\s{2,}/g, " ")
    .trim();
}
/** Rincian hasil berupa data mentah server ("[{'entity_id': …}]") tidak ditampilkan apa adanya. */
export const hasilTeks = (t) => (/^\s*[[{]/.test(String(t || "")) ? "" : String(t || ""));

// ── RBAC UI (selaras permissions_config: resource "scheduler") ───────────────
export function schedPerms(perms) {
  // Sisir lanjutan gerbang peran (2026-10-21) — izin efektif scheduler.view/run/configure (= endpoint), bukan nama peran.
  return { view: can(perms, "scheduler", "view"), run: can(perms, "scheduler", "run"), configure: can(perms, "scheduler", "configure") };
}

// G1-I (X1-15) — "sebagian": tugasnya jalan, tetapi sebagian butirnya gagal; jumlahnya ditulis di `gagal`.
const HASIL = { success: ["Berhasil", "success"], sebagian: ["Sebagian gagal", "warning"], failed: ["Gagal", "danger"],
  running: ["Sedang jalan", "info"] };
export function RunStatusBadge({ status }) {
  const [label, tone] = HASIL[status] || ["Belum pernah jalan", "neutral"];
  return <StatusBadge tone={tone} label={label} testId={status ? `run-status-${status}` : undefined} />;
}

// ── Keadaan mesin pengingat ─────────────────────────────────────────────────
/** Kalimat jujur tentang mesin pengingat: berjalan, atau tidak dan apa akibatnya. */
export function keadaanMesin(status) {
  if (!status) return null;
  const hidup = status.engine_alive ?? status.running;
  const terakhir = status.last_auto_run_at ? `Terakhir jalan sendiri ${formatDateTime(status.last_auto_run_at)}.` : "Belum pernah jalan sendiri.";
  return hidup
    ? { hidup: true, judul: "Mesin pengingat berjalan", teks: status.last_auto_run_at ? terakhir : "" }
    : { hidup: false, judul: "Mesin pengingat tidak berjalan",
      teks: `${terakhir} Tidak ada pengingat yang terkirim sesuai jadwal sampai mesinnya dinyalakan di server. Tombol Jalankan tetap bisa dipakai.` };
}
export function MesinPengingat({ status }) {
  const m = keadaanMesin(status);
  if (!m) return null;
  return (
    <div className="kn-toolbar text-fs-13" data-testid="scheduler-running-state" role="status">
      <StatusBadge tone={m.hidup ? "success" : "danger"} label={m.judul} />
      {m.teks ? <span className={m.hidup ? "text-kn-text-2" : "text-kn-text"}>{m.teks}</span> : null}
    </div>
  );
}

// ── Editor jadwal 1 pengingat (harian jam:menit ATAU selang menit/jam) ────────────
// KP-T7 (KP-09) — satuan selang dari server (`interval_unit`); nilai awal = selang yang DIPAKAI pemicu
// (`interval_value`). Dulu semua pengingat berselang mengirim `interval_hours` dan menampilkan "jam", sehingga yang
// bersatuan menit tidak pernah bisa diubah. Pengingat teknis (`locked`) hanya-baca.
export function ScheduleEditor({ job, onSave, saving }) {
  const menit = job.interval_unit === "menit";
  const awal = job.interval_value ?? (menit ? job.interval_minutes : job.interval_hours) ?? 4;
  const [hour, setHour] = useState(job.hour ?? 8);
  const [minute, setMinute] = useState(job.minute ?? 0);
  const [interval, setInterval] = useState(awal);
  useEffect(() => {
    setHour(job.hour ?? 8); setMinute(job.minute ?? 0); setInterval(awal);
  }, [job.hour, job.minute, awal]);

  if (job.locked) return <span data-testid={`job-locked-${job.id}`}>{job.schedule_label ? `${job.schedule_label}. ` : ""}Jadwal teknis, tidak diubah dari layar.</span>;
  const angka = (testId, label, value, set, min, max) => (
    <input data-testid={testId} type="number" aria-label={label} min={min} max={max} value={value}
      onChange={(e) => set(e.target.value)} className="field !w-20 text-center tabular-nums" />
  );
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5">
      {job.kind === "daily" ? (
        <>
          <span>Tiap hari pukul</span>{angka(`job-hour-${job.id}`, "Jam", hour, setHour, "0", "23")}<span>:</span>
          {angka(`job-minute-${job.id}`, "Menit", minute, setMinute, "0", "59")}<span>WIB</span>
        </>
      ) : (
        <>
          <span>Tiap</span>{angka(`job-interval-${job.id}`, "Selang", interval, setInterval, "1", menit ? "1440" : "24")}
          <span data-testid={`job-interval-unit-${job.id}`}>{menit ? "menit" : "jam"}</span>
        </>
      )}
      <Button kecil testId={`job-schedule-save-${job.id}`} disabled={saving}
        onClick={() => onSave(job.kind === "daily"
          ? { hour: Number(hour), minute: Number(minute) }
          : menit ? { interval_minutes: Number(interval) } : { interval_hours: Number(interval) })}>Simpan jadwal</Button>
    </span>
  );
}

// ── KP-T7 — Penerima & batas (nilai untuk PT aktif; Ubah → Pengaturan › Dokumen & Notifikasi › Aturan Pengingat & Dokumen) ──
function Kebijakan({ text, cfgKey, group, canEdit, testId, kosong }) {
  if (!text) return <span className="text-kn-text-2" data-testid={testId}>{kosong}</span>;
  return (
    <span data-testid={testId}>
      <span>{text}</span>
      {canEdit && cfgKey ? <button type="button" className="cfg-link-btn ml-2" data-testid={`${testId}-edit`} onClick={() => openConfig({ key: cfgKey, group })}>Ubah</button> : null}
    </span>
  );
}
export const PenerimaPengingat = ({ job, canEdit }) => (
  <Kebijakan text={job.recipients} cfgKey={job.recipient_key} group="notifikasi" canEdit={canEdit}
    testId={`job-recipients-${job.id}`} kosong="Tidak mengirim pemberitahuan" />
);
export function BatasPengingat({ job, canEdit }) {
  const th = job.thresholds || [];
  return <Kebijakan text={th.map((t) => `${t.label}: ${t.text}`).join("; ")} cfgKey={th[0]?.key} group={th[0]?.group} canEdit={canEdit}
    testId={`job-thresholds-${job.id}`} kosong="Tidak memakai batas" />;
}

// ── Tabel pengingat ────────────────────────────────────────────────────────
const NamaLayar = { "ar-aging": "Umur Piutang", "vendor-bills": "Tagihan Pemasok", "fixed-assets": "Aset Tetap", budget: "Anggaran",
  production: "Produksi", operations: "Operasi Gudang" };

export function JobTable({ jobs, loading, status, perms, busyId, onRun, onPatch, onNavigate, saring, onSaring, actions, error = "", onDismissError }) {
  const [bukaId, setBukaId] = useState("");
  const rows = useMemo(() => (jobs || []).filter((j) => (saring !== "aktif" || j.enabled) && (saring !== "nonaktif" || !j.enabled) && (saring !== "gagal" || ["failed", "sebagian"].includes(j.last_status))), [jobs, saring]);
  const srch = useListSearch(rows, (j) => [j.label, j.description, j.recipients], { testId: "jobs", pageSize: 20 });
  const buka = (jobs || []).find((j) => j.id === bukaId);
  const hidup = !!(status?.engine_alive ?? status?.running);
  const berikutnya = (j) => (!j.enabled ? "Dinonaktifkan" : j.next_run ? formatDateTime(j.next_run) : hidup ? "Menunggu jadwal" : "Mesin pengingat tidak berjalan");
  const jalankan = (j, di = "") => (perms.run
    ? <Button kecil={!di} jenis={di ? "utama" : "biasa"} icon={Play} sibuk={busyId === j.id} testId={`job-run-${j.id}${di}`} onClick={() => onRun(j.id)}>Jalankan</Button> : null);
  const kolom = [
    { key: "label", header: "Pengingat", mobile: "title", wrap: true, render: (j) => <span className="font-semibold">{j.label}</span> },
    { key: "schedule_label", header: "Jadwal", mobile: "subtitle" },
    { key: "recipients", header: "Penerima", mobile: "field", wrap: true, render: (j) => j.recipients || "Tidak mengirim pemberitahuan" },
    { key: "last_run_at", header: "Terakhir jalan", mobile: "field", render: (j) => (j.last_run_at ? formatDateTime(j.last_run_at) : "Belum pernah") },
    { key: "last_status", header: "Hasil", mobile: "badge", render: (j) => <RunStatusBadge status={j.last_status} /> },
    { key: "enabled", header: "Aktif", mobile: "field", render: (j) => (
      <span onClick={(e) => e.stopPropagation()} role="presentation">
        <Switch data-testid={`job-toggle-${j.id}`} aria-label={`${j.enabled ? "Nonaktifkan" : "Aktifkan"} ${j.label}`} checked={!!j.enabled}
          disabled={!perms.configure || busyId === j.id} onCheckedChange={() => onPatch(j.id, { enabled: !j.enabled })} />
      </span>) },
  ];
  return (
    <>
      <ListToolbar testId="job-bilah" count={loading ? "" : `${srch.shown.length} pengingat`} actions={actions}>
        <SearchInput value={srch.q} onChange={srch.setQ} placeholder="Cari pengingat atau penerima" testId="jobs-search" />
        <FilterSelect testId="job-saring" ariaLabel="Tampilkan" value={saring} onChange={onSaring}
          options={[{ key: "", label: "Semua pengingat" }, { key: "aktif", label: "Aktif" }, { key: "nonaktif", label: "Nonaktif" }, { key: "gagal", label: "Terakhir gagal" }]} />
      </ListToolbar>
      <ResponsiveTable testId="job-table" rows={srch.pageRows} columns={kolom} loading={loading} what="pengingat" footer={srch.pager}
        rowTestId={(j) => `job-row-${j.id}`} onRowClick={(j) => setBukaId(j.id)} activeKey={bukaId} actions={perms.run ? (j) => jalankan(j) : undefined}
        filtered={!!(srch.q.trim() || saring)} onReset={() => { srch.setQ(""); onSaring(""); }}
        empty={(srch.q.trim() || saring) ? null : <span data-testid="job-empty">Belum ada pengingat yang terdaftar.</span>} />
      <DetailPopup open={!!buka} onClose={() => setBukaId("")} error={error} onDismissError={onDismissError} title={buka?.label || ""} testId="job-detail-panel" maxWidth="max-w-2xl"
        badges={buka ? <RunStatusBadge status={buka.last_status} /> : null}
        footer={buka ? (
          <>
            {buka.link && onNavigate ? <Button testId="job-detail-open-module" onClick={() => { setBukaId(""); onNavigate(buka.link); }}>{NamaLayar[buka.link] ? `Buka ${NamaLayar[buka.link]}` : "Buka layarnya"}</Button> : null}
            {jalankan(buka, "-rincian")}
          </>
        ) : null}>
        {buka ? (
          <>
            <p className="mb-3 text-fs-14 text-kn-text">{jobDesc(buka.description)}</p>
            {buka.last_error ? <ErrorNotice message={`Terakhir gagal: ${buka.last_error}`} testId="job-detail-error" /> : null}
            <Rincian isi={[
              ["Jadwal", perms.configure ? <ScheduleEditor key="j" job={buka} saving={busyId === buka.id} onSave={(patch) => onPatch(buka.id, patch)} /> : buka.schedule_label],
              ["Jalan berikutnya", <span key="n" data-testid="job-detail-next">{berikutnya(buka)}</span>],
              ["Penerima", <PenerimaPengingat key="p" job={buka} canEdit={perms.configure} />],
              ["Batas", <BatasPengingat key="b" job={buka} canEdit={perms.configure} />],
              ["Terakhir jalan", buka.last_run_at ? `${formatDateTime(buka.last_run_at)}, ${formatQty(buka.last_created || 0)} pemberitahuan${buka.last_gagal ? `, ${formatQty(buka.last_gagal)} gagal` : ""}` : "Belum pernah"],
              hasilTeks(buka.last_detail) ? ["Hasil terakhir", hasilTeks(buka.last_detail)] : null,
            ]} />
          </>
        ) : null}
      </DetailPopup>
    </>
  );
}

// ── Riwayat jalan ─────────────────────────────────────────────────
const detik = (ms) => (ms >= 1000 ? `${(ms / 1000).toLocaleString("id-ID", { maximumFractionDigits: 1 })} detik` : "kurang dari 1 detik");
const pemicu = (r) => (r.trigger === "manual" ? `Tombol, oleh ${r.actor || "pengguna"}` : "Sesuai jadwal");

export function RunTable({ runs, loading, jobs, jobId, onJob, saring, onSaring, batas }) {
  const [buka, setBuka] = useState(null);
  const rows = useMemo(() => (runs || []).filter((r) => !saring || r.status === saring), [runs, saring]);
  const srch = useListSearch(rows, ["job_label", "actor", "detail", "error"], { testId: "runs", pageSize: 20 });
  const kolom = [
    { key: "started_at", header: "Waktu", mobile: "subtitle", render: (r) => formatDateTime(r.started_at) },
    { key: "job_label", header: "Pengingat", mobile: "title", render: (r) => <span className="font-semibold">{r.job_label || "Pengingat lama"}</span> },
    { key: "trigger", header: "Dijalankan", mobile: "field", render: pemicu },
    { key: "created", header: "Pemberitahuan", align: "right", mobile: "field", render: (r) => formatQty(r.created ?? 0) },
    { key: "gagal", header: "Gagal", align: "right", mobile: "field", render: (r) => (r.gagal ? <span className="font-semibold text-kn-danger-text">{formatQty(r.gagal)}</span> : "0") },
    { key: "wa_queued", header: "Pesan WhatsApp", align: "right", mobile: "field", render: (r) => formatQty(r.wa_queued ?? 0) },
    { key: "status", header: "Hasil", mobile: "badge", render: (r) => <RunStatusBadge status={r.status} /> },
  ];
  return (
    <>
      <ListToolbar testId="run-bilah" count={<span data-testid="run-count">{srch.shown.length} dari {batas} terbaru</span>}>
        <SearchInput value={srch.q} onChange={srch.setQ} placeholder="Cari pengingat atau hasil" testId="runs-search" />
        <FilterSelect testId="run-job-filter" ariaLabel="Pengingat" value={jobId} onChange={onJob}
          options={[{ key: "", label: "Semua pengingat" }, ...(jobs || []).map((j) => ({ key: j.id, label: j.label }))]} />
        <FilterSelect testId="run-status-filter" ariaLabel="Hasil" value={saring} onChange={onSaring}
          options={[{ key: "", label: "Semua hasil" }, { key: "success", label: "Berhasil" }, { key: "sebagian", label: "Sebagian gagal" }, { key: "failed", label: "Gagal" }]} />
      </ListToolbar>
      <ResponsiveTable testId="run-table" rows={srch.pageRows} columns={kolom} loading={loading} what="riwayat jalan" footer={srch.pager}
        rowTestId={(r) => `run-row-${r.id}`} onRowClick={setBuka} activeKey={buka?.id}
        filtered={!!(srch.q.trim() || jobId || saring)} onReset={() => { srch.setQ(""); onJob(""); onSaring(""); }}
        empty={(srch.q.trim() || jobId || saring) ? null : <span data-testid="run-empty">Belum ada pengingat yang jalan. Jalankan satu dari tab Pengingat, atau tunggu jadwalnya.</span>} />
      <DetailPopup open={!!buka} onClose={() => setBuka(null)} title={buka?.job_label || ""} testId="run-rincian" maxWidth="max-w-xl" badges={buka ? <RunStatusBadge status={buka.status} /> : null}>
        {buka ? (
          <Rincian isi={[["Waktu", formatDateTime(buka.started_at)], ["Dijalankan", pemicu(buka)], ["Diperiksa", `${formatQty(buka.scanned ?? 0)} data`],
            ["Pemberitahuan dibuat", formatQty(buka.created ?? 0)], buka.gagal ? ["Gagal", formatQty(buka.gagal)] : null, ["Pesan WhatsApp", formatQty(buka.wa_queued ?? 0)], ["Lama", detik(buka.duration_ms || 0)],
            buka.error ? ["Sebab gagal", buka.error] : hasilTeks(buka.detail) ? ["Hasil", hasilTeks(buka.detail)] : null]} />
        ) : null}
      </DetailPopup>
    </>
  );
}
