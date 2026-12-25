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
import ErrorNotice from "../../components/ErrorNotice";
import KNMonthPicker from "@/components/KNMonthPicker";
import { DaftarNilai } from "../purchasing/daftarBagian";
import { apiText, myDesignerReport } from "./designRequestsApi";
import { formatDecimal } from "../../utils/formatters";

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
      setError(apiText(e, "Rapor Anda belum bisa dimuat."));
    } finally { setLoading(false); }
  }, [period, line, selectedEntity]);

  useEffect(() => { load(); }, [load]);

  const me = data.me || null;
  const t = data.totals || {};
  const team = data.team || {};

  const hari = (v) => (v === null || v === undefined ? "—" : `${v} hari kerja`);
  return (
    <div data-testid="my-designer-report-panel" className="grid gap-4">
      {error && <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="dsr-myreport-error" />}
      <div className="w-[170px] max-sm:w-full"><KNMonthPicker data-testid="dsr-myreport-period" value={period} onChange={setPeriod} /></div>
      {loading ? <p data-testid="dsr-myreport-loading" className="text-fs-14 text-kn-text-2">Memuat</p>
        : !me ? <p data-testid="dsr-myreport-empty" className="text-fs-14 text-kn-text-2">Belum ada permintaan desain untuk Anda. Angkanya terisi sesudah ada permintaan yang ditugaskan.</p> : (
          <>
            <DaftarNilai isi={[
              ["Ditugaskan", t.requests ?? 0, "dsr-myreport-total"], ["Diserahkan", t.delivered ?? 0, "dsr-myreport-delivered"],
              ["Disetujui", t.approved ?? 0, "dsr-myreport-approved"], ["Bagian yang disetujui", `${formatDecimal(me.acc_rate_pct ?? 0)}%`, "dsr-myreport-acc-rate"],
              ["Ronde revisi", t.revision ?? 0, "dsr-myreport-revision"], ["Lewat tenggat", t.overdue ?? 0, "dsr-myreport-overdue"],
              ["Rata-rata lama mengerjakan", hari(me.avg_days), "dsr-myreport-avg-days"], ["Rata-rata nilai desain", nOrDash(me.avg_stars), "dsr-myreport-avg-stars"],
              ["Urutan menurut jumlah pekerjaan", data.rank ? `${data.rank} dari ${data.total_designers}` : "—", "dsr-myreport-rank"],
            ]} />
            <p data-testid="dsr-myreport-team" className="text-fs-12 text-kn-text-2">
              {team.designers ? `Rata-rata ${team.designers} desainer: ditugaskan ${nOrDash(team.avg_assigned)}, diserahkan ${nOrDash(team.avg_delivered)}, disetujui ${nOrDash(team.avg_approved)}.`
                : "Belum ada pembanding tim di bulan ini."}
            </p>
          </>
        )}
    </div>
  );
}
