/**
 * MyDesignerKpiCard (PS-18) — kartu **"KPI Saya (R&D)"** di layar Profil Saya.
 *
 * PRIVASI adalah inti kartu ini: yang tampil HANYA angka milik pengguna yang sedang
 * masuk. Nama & nilai rekan tidak pernah dikirim oleh server (`/rnd/reports/my-kpi`
 * menyaring di sisi server), jadi tidak mungkin bocor lewat layar ini. Pembanding
 * yang ditampilkan sengaja hanya **rata-rata tim** dan **posisi peringkat** — cukup
 * untuk tahu diri, tanpa membuka rapor orang lain.
 */
import { useCallback, useEffect, useState } from "react";
import apiErrorText from "../../utils/apiError";
import { RefreshCw } from "lucide-react";
import { gradeMeta, num, PERIOD_OPTIONS } from "../designer/designerMeta";
import { myDesignerKpi } from "../designer/designerApi";
import { IconButton } from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import { AngkaPendukung, Bagian } from "../../components/Kotak";
import { MetricRow } from "../../components/ListPageParts";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import EmptyState from "../../components/EmptyState";
import { formatDate } from "../../utils/formatters";

const RESULT_META = {
  acc: { label: "ACC", tone: "success" },
  revisi: { label: "Revisi", tone: "warning" },
  tolak: { label: "Ditolak", tone: "danger" },
  "": { label: "Menunggu", tone: "neutral" },
};

export function MyDesignerKpiCard() {
  const [data, setData] = useState(null);
  const [period, setPeriod] = useState("30d");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setData(await myDesignerKpi({ period }));
      setError("");
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat KPI R&D Anda."));
    } finally { setLoading(false); }
  }, [period]);
  useEffect(() => { load(); }, [load]);

  const me = data?.me || null;
  const rounds = data?.rounds || [];
  const overdue = data?.overdue || [];
  const team = data?.team || {};
  const g = gradeMeta(me?.grade_letter);
  const opts = data?.period_options?.length ? data.period_options : PERIOD_OPTIONS;

  // Belum pernah menyetor round R&D → kartu ringkas (bukan tabel kosong).
  if (!loading && !error && !me && rounds.length === 0) {
    return (
      <EmptyState compact testId="ess-designer-kpi-none" title="Belum ada ronde sample R&D atas nama Anda." text="Bagian ini terisi sendiri begitu Anda menyetor hasil ronde beserta buktinya." />
    );
  }

  return (
    <div className="space-y-3" data-testid="ess-designer-kpi-card">
      <div className="flex flex-wrap items-center gap-2">
        <FilterSelect testId="ess-designer-kpi-period" ariaLabel="Periode" value={period} onChange={(v) => setPeriod(v || "30d")}
          options={opts.map((o) => ({ key: o.value, label: o.label }))} />
        <IconButton icon={RefreshCw} label="Muat ulang" testId="ess-designer-kpi-refresh" onClick={load} disabled={loading} />
      </div>
        <ErrorNotice message={error} onRetry={load} testId="ess-designer-kpi-error" />
        {loading && !data ? (
          <p className="py-6 text-center text-fs-12 text-kn-text-2"
            data-testid="ess-designer-kpi-loading">Memuat KPI R&amp;D Anda…</p>
        ) : (
          <>
            {/* Nilai saya + posisi */}
            <MetricRow testId="ess-designer-kpi-ringkas" items={[
              { label: "Nilai saya", value: num(me?.grade_score), hint: data?.period_label, testId: "ess-designer-kpi-score" },
              { label: "Predikat", value: g.label, hint: me?.grade_meaning || undefined, testId: "ess-designer-kpi-grade" },
              data?.rank && { label: "Peringkat", value: `${data.rank} dari ${data.total_designers} desainer`, testId: "ess-designer-kpi-rank" },
              { label: "Rata-rata tim", value: num(team.avg_grade), hint: `tepat waktu tim ${num(team.on_time_pct, "%")}`, testId: "ess-designer-kpi-team" },
            ].filter(Boolean)} />

            {/* Metrik saya */}
            <AngkaPendukung testId="ess-designer-kpi-metrics" items={[
              { nama: "Round saya", nilai: num(me?.rounds) }, { nama: "Tepat waktu", nilai: num(me?.on_time_pct, "%") },
              { nama: "Diulang", nilai: num(me?.rework_pct, "%") }, { nama: "Rata-rata skor", nilai: num(me?.avg_score) },
              { nama: "Terlambat", nilai: num(me?.late_total) },
            ]} />

            {/* Yang harus saya kejar hari ini */}
            {overdue.length > 0 && (
              <Bagian garis judul={`${overdue.length} round Anda lewat tenggat`} ket="manajer sudah diberi tahu otomatis" testId="ess-designer-kpi-overdue">
                {overdue.map((r) => (
                  <p key={r.round_id} className="text-fs-13" data-testid={`ess-designer-kpi-overdue-${r.round_id}`}>
                    <b>{r.number}</b> round {r.round_no}, {r.supplier_name || "pemasok"}, tenggat {formatDate(r.due_date)}{" "}
                    <b className="text-kn-danger-text">({r.days_late} hari)</b>
                  </p>
                ))}
              </Bagian>
            )}

            {/* Riwayat round saya */}
            <Bagian garis judul="Round saya terbaru">
              <ResponsiveTable testId="ess-designer-kpi-rounds" rows={rounds} rowKey="round_id" rowTestId={(r) => `ess-designer-round-${r.round_id}`} what="round"
                empty={<span data-testid="ess-designer-kpi-rounds-empty">Belum ada round pada periode ini. Coba pilih periode yang lebih panjang.</span>}
                columns={[
                  { key: "number", header: "Sample", mobile: "title", render: (r) => <><b>{r.number}</b> round {r.round_no}</> },
                  { key: "title", header: "Judul", mobile: "subtitle", lebar: 260 },
                  { key: "supplier_name", header: "Pemasok", lebar: 180 },
                  { key: "setor", header: "Setor", render: (r) => (r.days_late > 0 ? <span className="text-kn-danger-text">Telat {r.days_late} hari</span>
                    : r.on_time === true ? "Tepat waktu" : r.on_time === false ? "Telat" : null) },
                  { key: "result", header: "Hasil", mobile: "badge", render: (r) => { const rm = RESULT_META[r.result || ""] || RESULT_META[""]; return <StatusBadge tone={rm.tone} label={rm.label} />; } },
                  { key: "score", header: "Skor", align: "right", mobile: "amount", render: (r) => num(r.score) },
                ]} />
            </Bagian>

            <p className="text-fs-12 leading-relaxed text-kn-text-2">
              Angka terbentuk sendiri dari round yang Anda setor. Anda hanya melihat nilai sendiri; nilai rekan tidak dikirim ke halaman ini.
            </p>
          </>
        )}
    </div>
  );
}

export default MyDesignerKpiCard;
