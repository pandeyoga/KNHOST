/**
 * SchedulerParts (R6.5) — komponen bersama view Penjadwal & Notifikasi:
 * Modal, badge status, tabel job (dengan editor jadwal inline), tabel riwayat run.
 */
import { useEffect, useState } from "react";
import { X, Play, Clock, CheckCircle2, AlertTriangle, Loader2, Save, ExternalLink } from "lucide-react";
import { Badge } from "../../finance/financeShared";
import useListSearch from "@/hooks/useListSearch";
import { can } from "../../../config/roles";
import { openConfig } from "../../settings/config/configDeepLink";   // KP-T7 — tautan Ubah ke Penerima Notifikasi

export const inputCls = "w-full rounded-lg border border-[#E2E2E7] bg-white px-2.5 py-1.5 text-[12px] text-[#1C1C1E] focus:border-[#6B219A] focus:outline-none";
export const labelCls = "block text-[11px] font-bold text-[#3A3A3C] mb-1";

/**
 * Audit UI 098 — deskripsi job datang dari server dan masih memuat kunci konfigurasi & jargon pengembang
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
    .replace(/\s{2,}/g, " ")
    .trim();
}

// ── RBAC UI (selaras permissions_config: resource "scheduler") ───────────────
export function schedPerms(perms) {
  // Sisir lanjutan gerbang peran (2026-10-21) — izin efektif scheduler.view/run/configure (= endpoint), bukan nama peran.
  return { view: can(perms, "scheduler", "view"), run: can(perms, "scheduler", "run"), configure: can(perms, "scheduler", "configure") };
}

/**
 * Semua waktu di view ini ditampilkan dalam zona **WIB (Asia/Jakarta)** — sama dengan
 * zona scheduler backend. Tanpa `timeZone` eksplisit, browser/server memakai UTC
 * sehingga job "Harian 08:00 WIB" tampil "01.00" → menyesatkan operator.
 */
export function fmtWaktu(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return `${d.toLocaleString("id-ID", {
    day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit",
    timeZone: "Asia/Jakarta",
  })} WIB`;
}

export function Modal({ title, children, onClose, wide }) {
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/40 p-4"
         data-testid="sched-modal" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className={`mt-10 w-full ${wide ? "max-w-3xl" : "max-w-lg"} rounded-2xl border border-[#E7E7EC] bg-white shadow-xl`}>
        <div className="flex items-center gap-2 border-b border-[#F0F0F3] px-4 py-3">
          <h3 className="text-[13px] font-bold text-[#1C1C1E]">{title}</h3>
          <button data-testid="sched-modal-close" onClick={onClose}
                  className="ml-auto rounded-lg p-1 text-[#8E8E93] hover:bg-[#F2F2F5]"><X size={16} /></button>
        </div>
        <div className="p-4">{children}</div>
      </div>
    </div>
  );
}

export function RunStatusBadge({ status }) {
  if (status === "success") return <Badge tone="ok" testId="run-status-success">Sukses</Badge>;
  if (status === "sebagian") return <Badge tone="warning" testId="run-status-partial">Sebagian gagal</Badge>;
  if (status === "failed") return <Badge tone="over" testId="run-status-failed">Gagal</Badge>;
  if (status === "running") return <Badge tone="purple" testId="run-status-running">Berjalan</Badge>;
  return <Badge tone="neutral">Belum pernah</Badge>;
}

// ── Editor jadwal 1 job (harian jam:menit ATAU selang menit/jam) ────────────
// KP-T7 (KP-09) — satuan selang dari server (`interval_unit`); nilai awal = selang yang DIPAKAI pemicu
// (`interval_value`). Dulu semua job berselang mengirim `interval_hours` dan menampilkan "jam", sehingga job bersatuan
// menit tidak pernah bisa diubah. Job teknis (`locked`) hanya-baca.
export function ScheduleEditor({ job, onSave, saving }) {
  const menit = job.interval_unit === "menit";
  const awal = job.interval_value ?? (menit ? job.interval_minutes : job.interval_hours) ?? 4;
  const [hour, setHour] = useState(job.hour ?? 8);
  const [minute, setMinute] = useState(job.minute ?? 0);
  const [interval, setInterval] = useState(awal);
  useEffect(() => {
    setHour(job.hour ?? 8); setMinute(job.minute ?? 0); setInterval(awal);
  }, [job.hour, job.minute, awal]);

  if (job.locked) {
    return (
      <span className="text-fs-12 text-kn-text-2" data-testid={`job-locked-${job.id}`}>
        Jadwal teknis — tidak diubah dari layar.
      </span>
    );
  }
  return (
    <div className="flex items-center gap-1.5">
      {job.kind === "daily" ? (
        <>
          <input data-testid={`job-hour-${job.id}`} type="number" min="0" max="23"
                 value={hour} onChange={(e) => setHour(e.target.value)}
                 className="w-14 rounded-lg border border-[#E2E2E7] bg-white px-1.5 py-1 text-center text-[11.5px]" />
          <span className="text-[11px] text-[#8E8E93]">:</span>
          <input data-testid={`job-minute-${job.id}`} type="number" min="0" max="59"
                 value={minute} onChange={(e) => setMinute(e.target.value)}
                 className="w-14 rounded-lg border border-[#E2E2E7] bg-white px-1.5 py-1 text-center text-[11.5px]" />
          <span className="text-[10px] text-[#9A9BA3]">WIB</span>
        </>
      ) : (
        <>
          <span className="text-[11px] text-[#8E8E93]">tiap</span>
          <input data-testid={`job-interval-${job.id}`} type="number" min="1" max={menit ? 1440 : 24}
                 value={interval} onChange={(e) => setInterval(e.target.value)}
                 className="w-14 rounded-lg border border-[#E2E2E7] bg-white px-1.5 py-1 text-center text-[11.5px]" />
          <span className="text-[10px] text-[#9A9BA3]" data-testid={`job-interval-unit-${job.id}`}>{menit ? "menit" : "jam"}</span>
        </>
      )}
      <button data-testid={`job-schedule-save-${job.id}`} disabled={saving}
              onClick={() => onSave(job.kind === "daily"
                ? { hour: Number(hour), minute: Number(minute) }
                : menit ? { interval_minutes: Number(interval) } : { interval_hours: Number(interval) })}
              title="Simpan jadwal"
              className="rounded-lg border border-[#E2E2E7] p-1 text-[#6B219A] hover:bg-[#F7F2FB] disabled:opacity-40">
        <Save size={13} />
      </button>
    </div>
  );
}

// ── KP-T7 — kolom Penerima & Ambang (nilai untuk PT aktif; Ubah → Pengaturan › Persetujuan › Ketegasan, Pengingat & Dokumen) ─────────
function PolicyCell({ text, title, cfgKey, group, canEdit, testId }) {
  if (!text) return <span className="text-kn-text-2" data-testid={testId}>—</span>;
  return (
    <div className="text-fs-12 text-kn-text" data-testid={testId}>
      <span title={title || undefined}>{text}</span>
      {canEdit && cfgKey ? (
        <button type="button" className="link-button ml-1" data-testid={`${testId}-edit`}
                onClick={() => openConfig({ key: cfgKey, group })}>
          Ubah
        </button>
      ) : null}
    </div>
  );
}

export function JobPolicyCells({ job, canEdit }) {
  const th = job.thresholds || [];
  return (
    <>
      <td className="px-3 py-2.5">
        <PolicyCell text={job.recipients} cfgKey={job.recipient_key} group="notifikasi" canEdit={canEdit}
                    testId={`job-recipients-${job.id}`} />
      </td>
      <td className="px-3 py-2.5">
        <PolicyCell text={th.map((t) => t.text).join(" · ")} title={th.map((t) => `${t.label}: ${t.text}`).join("\n")}
                    cfgKey={th[0]?.key} group={th[0]?.group} canEdit={canEdit}
                    testId={`job-thresholds-${job.id}`} />
      </td>
    </>
  );
}

// ── Tabel job ────────────────────────────────────────────────────────
export function JobTable({ jobs, perms, busyId, onRun, onPatch, onOpenDetail }) {
  const srch = useListSearch(jobs, (j) => [j.id, j.label, j.description, j.module], { testId: "jobs", pageSize: 20, placeholder: "Cari job…" });
  return (
    <div className="overflow-x-auto rounded-xl border border-[#EFF0F2] bg-white" data-testid="job-table">
      <table className="w-full text-[12px]">
        <thead>
          <tr className="bg-[#FAFAFC] text-left text-[10.5px] uppercase tracking-wide text-[#8E8E93]">
            <th className="px-3 py-2.5 font-bold">Job</th>
            <th className="px-3 py-2.5 font-bold">Jadwal</th>
            <th className="px-3 py-2.5 font-bold">Penerima</th>
            <th className="px-3 py-2.5 font-bold">Ambang</th>
            <th className="px-3 py-2.5 font-bold">Berikutnya</th>
            <th className="px-3 py-2.5 font-bold">Terakhir Jalan</th>
            <th className="px-3 py-2.5 font-bold text-center">Hasil</th>
            <th className="px-3 py-2.5 font-bold text-center">Aktif</th>
            <th className="px-3 py-2.5 font-bold text-right">Aksi</th>
          </tr>
        </thead>
        <caption className="caption-top px-3 py-2 text-left">{srch.toolbar}</caption>
        <tbody className="divide-y divide-[#F2F2F5]">
          {srch.pageRows.map((j) => (
            <tr key={j.id} data-testid={`job-row-${j.id}`} className="hover:bg-[#FCFAFE]">
              <td className="px-3 py-2.5">
                <button data-testid={`job-detail-${j.id}`} onClick={() => onOpenDetail(j)}
                        className="text-left font-semibold text-[#6B219A] hover:underline">
                  {j.label}
                </button>
                <div className="mt-0.5 max-w-[420px] text-[11px] leading-snug text-[#8E8E93]">
                  {jobDesc(j.description)}
                </div>
              </td>
              <td className="px-3 py-2.5">
                {perms.configure ? (
                  <>
                    <ScheduleEditor job={j} saving={busyId === j.id}
                                    onSave={(patch) => onPatch(j.id, patch)} />
                    <div className="mt-0.5 text-[10px] text-[#9A9BA3]">
                      Tersimpan: {j.schedule_label}
                    </div>
                  </>
                ) : (
                  <span className="text-[#3A3A3C]">{j.schedule_label}</span>
                )}
              </td>
              <JobPolicyCells job={j} canEdit={perms.configure} />
              <td className="px-3 py-2.5 text-[#3A3A3C]">
                {j.enabled ? fmtWaktu(j.next_run) : <span className="text-[#9A9BA3]">Nonaktif</span>}
              </td>
              <td className="px-3 py-2.5 text-[#3A3A3C]">
                {fmtWaktu(j.last_run_at)}
                {j.last_detail && (
                  // Audit UI 098 — rincian berupa data mentah server ("[{'entity_id': …}]") tidak ditampilkan apa adanya.
                  <div className="mt-0.5 max-w-[260px] truncate text-[10px] text-[#9A9BA3]"
                       title={j.last_detail}>{/^\s*[[{]/.test(String(j.last_detail)) ? "Rincian teknis tersedia (arahkan kursor)" : j.last_detail}</div>
                )}
              </td>
              <td className="px-3 py-2.5 text-center">
                <RunStatusBadge status={j.last_status} />
                <div className="mt-0.5 text-[10px] text-[#9A9BA3]">
                  {j.last_status ? `${j.last_created} dibuat${j.last_gagal ? ` · ${j.last_gagal} gagal` : ""}` : "—"}
                </div>
              </td>
              <td className="px-3 py-2.5 text-center">
                <button data-testid={`job-toggle-${j.id}`}
                        disabled={!perms.configure || busyId === j.id}
                        onClick={() => onPatch(j.id, { enabled: !j.enabled })}
                        title={j.enabled ? "Nonaktifkan job" : "Aktifkan job"}
                        className={`inline-flex h-5 w-9 items-center rounded-full transition ${j.enabled ? "bg-[#1B7F4B]" : "bg-[#D1D1D6]"} disabled:opacity-50`}>
                  <span className={`h-4 w-4 rounded-full bg-white transition ${j.enabled ? "translate-x-4" : "translate-x-0.5"}`} />
                </button>
              </td>
              <td className="px-3 py-2.5 text-right">
                <button data-testid={`job-run-${j.id}`} disabled={!perms.run || busyId === j.id}
                        onClick={() => onRun(j.id)} title="Jalankan sekarang"
                        className="inline-flex items-center gap-1 rounded-lg border border-[#E2E2E7] px-2 py-1 text-[11.5px] font-semibold text-[#6B219A] hover:bg-[#F7F2FB] disabled:opacity-40">
                  {busyId === j.id ? <Loader2 size={12} className="animate-spin" /> : <Play size={12} />}
                  Jalankan
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ── Tabel riwayat run ─────────────────────────────────────────────────
export function RunTable({ runs }) {
  const srch = useListSearch(runs, null, { testId: "runs", pageSize: 20, placeholder: "Cari eksekusi…" });
  return (
    <div className="overflow-hidden rounded-xl border border-[#EFF0F2] bg-white" data-testid="run-table">
      <table className="w-full text-[12px]">
        <thead>
          <tr className="bg-[#FAFAFC] text-left text-[10.5px] uppercase tracking-wide text-[#8E8E93]">
            <th className="px-3 py-2.5 font-bold">Waktu</th>
            <th className="px-3 py-2.5 font-bold">Job</th>
            <th className="px-3 py-2.5 font-bold">Pemicu</th>
            <th className="px-3 py-2.5 font-bold text-center">Status</th>
            <th className="px-3 py-2.5 font-bold text-right">Dibuat</th>
            <th className="px-3 py-2.5 font-bold text-right">Gagal</th>
            <th className="px-3 py-2.5 font-bold text-right">WA</th>
            <th className="px-3 py-2.5 font-bold text-right">Durasi</th>
            <th className="px-3 py-2.5 font-bold">Keterangan</th>
          </tr>
        </thead>
        <caption className="caption-top px-3 py-2 text-left">{srch.toolbar}</caption>
        <tbody className="divide-y divide-[#F2F2F5]">
          {srch.pageRows.map((r) => (
            <tr key={r.id} data-testid={`run-row-${r.id}`} className="hover:bg-[#FCFAFE]">
              <td className="px-3 py-2 whitespace-nowrap text-[#3A3A3C]">{fmtWaktu(r.started_at)}</td>
              <td className="px-3 py-2 font-semibold text-[#1C1C1E]">{r.job_label || r.job_id}</td>
              <td className="px-3 py-2 text-[#8E8E93]">
                {r.trigger === "manual" ? `Manual · ${r.actor || "-"}` : "Terjadwal"}
              </td>
              <td className="px-3 py-2 text-center"><RunStatusBadge status={r.status} /></td>
              <td className="px-3 py-2 text-right tabular-nums">{r.created ?? 0}</td>
              <td className={`px-3 py-2 text-right tabular-nums ${r.gagal ? "font-bold text-kn-danger-text" : ""}`}>{r.gagal ?? 0}</td>
              <td className="px-3 py-2 text-right tabular-nums">{r.wa_queued ?? 0}</td>
              <td className="px-3 py-2 text-right tabular-nums text-[#8E8E93]">{r.duration_ms ?? 0} ms</td>
              <td className="px-3 py-2 text-[11px] text-[#8E8E93]">
                {r.error ? <span className="font-semibold text-[#C0392B]">{r.error}</span> : (r.detail || "—")}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ── Panel detail job ─────────────────────────────────────────────────
// Label modul tujuan untuk tombol deep-link (memakai field `link` dari backend).
export const LINK_LABEL = {
  "ar-aging": "Piutang (AR Aging)",
  "vendor-bills": "Tagihan Supplier",
  "fixed-assets": "Aset Tetap",
  budget: "Anggaran vs Realisasi",
  production: "Produksi (BOM & WO)",
  operations: "Operasi WMS",
};

export function JobDetail({ job, runs, onRun, busy, perms, onNavigate }) {
  const mine = runs.filter((r) => r.job_id === job.id).slice(0, 8);
  return (
    <div className="space-y-3" data-testid="job-detail-panel">
      <p className="text-[12px] leading-relaxed text-[#3A3A3C]">{jobDesc(job.description)}</p>
      <div className="grid grid-cols-2 gap-2 text-[11.5px]">
        <div className="rounded-lg border border-[#EFF0F2] bg-[#FCFCFD] px-3 py-2">
          <div className="text-[10px] font-bold uppercase text-[#9A9BA3]">Jadwal</div>
          <div className="mt-0.5 flex items-center gap-1 font-semibold text-[#1C1C1E]">
            <Clock size={12} /> {job.schedule_label}
          </div>
        </div>
        <div className="rounded-lg border border-[#EFF0F2] bg-[#FCFCFD] px-3 py-2">
          <div className="text-[10px] font-bold uppercase text-[#9A9BA3]">Jalan berikutnya</div>
          <div className="mt-0.5 font-semibold text-[#1C1C1E]" data-testid="job-detail-next">
            {job.enabled ? fmtWaktu(job.next_run) : "Job nonaktif"}
          </div>
        </div>
      </div>
      {job.last_error && (
        <div className="flex items-start gap-2 rounded-lg border border-[#F3D6D6] bg-[#FDECEC] px-3 py-2 text-[11.5px] text-[#C0392B]">
          <AlertTriangle size={13} className="mt-0.5 shrink-0" />
          <span><b>Error terakhir:</b> {job.last_error}</span>
        </div>
      )}
      <div>
        <div className="mb-1.5 text-[11px] font-bold text-[#3A3A3C]">8 eksekusi terakhir</div>
        {mine.length === 0 ? (
          <div className="rounded-lg border border-[#EFF0F2] bg-[#FCFCFD] px-3 py-4 text-center text-[11.5px] text-[#8E8E93]">
            Belum pernah dijalankan.
          </div>
        ) : (
          <div className="space-y-1">
            {mine.map((r) => (
              <div key={r.id} className="flex items-center gap-2 rounded-lg border border-[#F2F2F5] px-2.5 py-1.5 text-[11.5px]">
                {r.status === "success"
                  ? <CheckCircle2 size={13} className="text-[#1B7F4B]" />
                  : <AlertTriangle size={13}
                      className={r.status === "sebagian" ? "text-[#B45309]" : "text-[#C0392B]"} />}
                <span className="text-[#3A3A3C]">{fmtWaktu(r.started_at)}</span>
                <span className="text-[#8E8E93]">· {r.created ?? 0} dibuat{r.gagal ? ` · ${r.gagal} gagal` : ""}</span>
                <span className="ml-auto text-[10px] text-[#9A9BA3]">{r.duration_ms} ms</span>
              </div>
            ))}
          </div>
        )}
      </div>
      <div className="flex items-center justify-end gap-2 pt-1">
        {job.link && onNavigate && (
          <button data-testid="job-detail-open-module" onClick={() => onNavigate(job.link)}
                  className="mr-auto inline-flex items-center gap-1.5 rounded-lg border border-[#E2E2E7] px-3 py-2 text-[12px] font-semibold text-[#6B219A] hover:bg-[#F7F2FB]">
            <ExternalLink size={13} /> Buka {LINK_LABEL[job.link] || job.link}
          </button>
        )}
        <button data-testid="job-detail-run" disabled={!perms.run || busy} onClick={() => onRun(job.id)}
                className="primary-button inline-flex items-center gap-1.5">
          {busy ? <Loader2 size={13} className="animate-spin" /> : <Play size={13} />} Jalankan sekarang
        </button>
      </div>
    </div>
  );
}
