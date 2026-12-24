/**
 * MyDesignerReportPanel — FASE D · **Rapor Saya** untuk peran `designer`.
 *
 * KENAPA PANEL TERSENDIRI, bukan `DesignerReportPanel` dengan sebuah `prop`:
 * keduanya menjawab pertanyaan yang berbeda dan berbeda pula wewenangnya.
 *  · `DesignerReportPanel`  → menilai ORANG (tabel lintas desainer) — atasan.
 *  · panel ini              → "bagaimana pekerjaan SAYA" — siapa pun atas dirinya.
 * Menggabungkannya berarti satu komponen memegang dua izin sekaligus, dan cabang
 * `if (isDesigner)` di dalam tabel adalah tempat kebocoran nama rekan akan lahir.
 *
 * Server (`GET /api/design/reports/mine`) sengaja TIDAK mengirim baris rekan —
 * pembanding tim hanya berupa rata-rata (pola privasi PS-18). Jadi panel ini tidak
 * bisa membocorkan apa pun walau kelak dipakai peran lain.
 */
import { useCallback, useEffect, useState } from "react";
import { BarChart3, CalendarClock, RefreshCw, Star, Trophy } from "lucide-react";
import ErrorNotice from "../../components/ErrorNotice";
import KNMonthPicker from "@/components/KNMonthPicker";
import { EmptyState } from "../finance/financeShared";
import { apiText, myDesignerReport } from "./designRequestsApi";

function Kpi({ label, value, hint, testId }) {
  return (
    <div className="rounded-lg border border-kn-divider bg-white px-3 py-2">
      <p className="text-fs-12 font-bold text-kn-text-2">{label}</p>
      <p data-testid={testId} className="text-fs-14 font-bold tabular-nums text-kn-text">{value}</p>
      {hint ? <p className="mt-0.5 text-fs-12 text-kn-text-2">{hint}</p> : null}
    </div>
  );
}

const nOrDash = (v) => (v === null || v === undefined ? "—" : v);

export default function MyDesignerReportPanel({ selectedEntity = "all", line = "" }) {
  const [period, setPeriod] = useState("");
  const [data, setData] = useState({ me: null, totals: {}, team: {} });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = {};
      if (period) params.period = period;
      if (line) params.line = line;
      if (selectedEntity && selectedEntity !== "all") params.entity_id = selectedEntity;
      setData(await myDesignerReport(params));
      setError("");
    } catch (e) {
      setError(apiText(e, "Gagal memuat rapor Anda."));
    } finally { setLoading(false); }
  }, [period, line, selectedEntity]);

  useEffect(() => { load(); }, [load]);

  const me = data.me || null;
  const t = data.totals || {};
  const team = data.team || {};

  return (
    <div data-testid="my-designer-report-panel" className="grid gap-3">
      {error && (
        <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")}
          testId="dsr-myreport-error" />
      )}

      <div className="section-card">
        <div className="section-head">
          <div className="flex items-center gap-2">
            <BarChart3 size={14} className="text-kn-action" />
            <div className="min-w-0">
              <span className="kicker">Desain</span>
              <h2 className="text-fs-13 font-bold">Rapor Saya</h2>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <div className="w-[170px]"><KNMonthPicker data-testid="dsr-myreport-period" className="!py-1.5 !text-fs-12"
              value={period} onChange={setPeriod} /></div>
            <button data-testid="dsr-myreport-refresh" className="secondary-button !py-1.5"
              onClick={load}>
              <RefreshCw size={12} /> Muat ulang
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-2 sm:grid-cols-5">
          <Kpi label="Ditugaskan" value={t.requests ?? 0} testId="dsr-myreport-total" />
          <Kpi label="Diserahkan" value={t.delivered ?? 0} testId="dsr-myreport-delivered" />
          <Kpi label="Disetujui (ACC)" value={t.approved ?? 0} testId="dsr-myreport-approved" />
          <Kpi label="Putaran revisi" value={t.revision ?? 0} testId="dsr-myreport-revision" />
          <Kpi label="Lewat tenggat" value={t.overdue ?? 0} testId="dsr-myreport-overdue" />
        </div>
      </div>

      <div className="section-card section-pad">
        {loading ? (
          <div data-testid="dsr-myreport-loading" className="grid gap-2">
            {[0, 1, 2].map((i) => (
              <div key={i} className="h-8 animate-pulse rounded-md bg-kn-neutral-soft" />
            ))}
          </div>
        ) : !me ? (
          <EmptyState icon={BarChart3} title="Belum ada permintaan desain untuk Anda"
            hint="Begitu atasan menugaskan sebuah permintaan, angkanya muncul di sini."
            testId="dsr-myreport-empty" />
        ) : (
          <div className="grid gap-3">
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-4">
              <Kpi label="Rata-rata hari kerja" value={nOrDash(me.avg_days)}
                hint="dari ditugaskan sampai diserahkan" testId="dsr-myreport-avg-days" />
              <div className="rounded-lg border border-kn-divider bg-white px-3 py-2">
                <p className="text-fs-12 font-bold text-kn-text-2">
                  Rata-rata bintang
                </p>
                <p data-testid="dsr-myreport-avg-stars"
                  className="inline-flex items-center gap-1 text-fs-14 font-bold tabular-nums text-kn-text">
                  {me.avg_stars === null || me.avg_stars === undefined ? "—" : (
                    <>
                      <Star size={12} className="text-kn-warning-text" /> {me.avg_stars}
                    </>
                  )}
                </p>
                <p className="mt-0.5 text-fs-12 text-kn-text-2">nilai artwork di Galeri Desain</p>
              </div>
              <Kpi label="% ACC" value={`${me.acc_rate_pct ?? 0}%`}
                hint="disetujui / ditugaskan" testId="dsr-myreport-acc-rate" />
              <div className="rounded-lg border border-kn-divider bg-white px-3 py-2">
                <p className="text-fs-12 font-bold text-kn-text-2">
                  Posisi saya
                </p>
                <p data-testid="dsr-myreport-rank"
                  className="inline-flex items-center gap-1 text-fs-14 font-bold tabular-nums text-kn-text">
                  <Trophy size={12} className="text-kn-action" />
                  {data.rank ? `${data.rank} dari ${data.total_designers}` : "—"}
                </p>
                <p className="mt-0.5 text-fs-12 text-kn-text-2">berdasarkan jumlah pekerjaan</p>
              </div>
            </div>

            <div className="rounded-lg bg-kn-neutral-soft px-3 py-2">
              <p className="flex items-center gap-1.5 text-fs-12 font-bold text-kn-neutral">
                <CalendarClock size={12} className="text-kn-text-2" />
                Pembanding tim (rata-rata, tanpa nama rekan)
              </p>
              <p data-testid="dsr-myreport-team" className="mt-1 text-fs-12 text-kn-text-2">
                {team.designers
                  ? `${team.designers} desainer aktif · rata-rata ditugaskan `
                    + `${nOrDash(team.avg_assigned)} · diserahkan ${nOrDash(team.avg_delivered)} `
                    + `· ACC ${nOrDash(team.avg_approved)}`
                  : "Belum ada pembanding untuk periode ini."}
              </p>
              <p className="mt-1 text-fs-12 text-kn-text-2">
                Rapor lintas desainer (per orang) adalah wewenang atasan — di sini Anda
                hanya melihat angka Anda sendiri.
              </p>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
