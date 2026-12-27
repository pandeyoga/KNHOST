/**
 * DesignScoreTrendChart — grafik **Tren Nilai Desain per Bulan** (Design Studio).
 *
 * Pendamping DesignerKpiTrendChart: titik = rata-rata nilai versi desain (0–2) yang
 * dinilai pada bulan itu (tanggal penilaian, fallback tanggal unggah versi).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import ErrorNotice from "../../components/ErrorNotice";
import KNSelect from "../../components/KNSelect";
import { errMsg } from "../rnd/rndMeta";
import { designerKpiTrend } from "./designerApi";
import { actorLabel } from "../../utils/actorLabel";   // audit UI 24 Okt — akun teknis tidak tampil mentah
import { Kotak } from "../../components/Kotak";
import Grafik from "../../components/Grafik";

const MONTH_OPTIONS = [
  { value: "3", label: "3 bulan terakhir" },
  { value: "6", label: "6 bulan terakhir" },
  { value: "12", label: "12 bulan terakhir" },
];

const fmt = (v) => (v == null ? "—" : String(v).replace(".", ","));

export default function DesignScoreTrendChart({ params = {}, accMin = 1.5, testId = "design-score-trend" }) {
  const [months, setMonths] = useState("6");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await designerKpiTrend({ ...params, metric: "design_score", months: Number(months) });
      setData(res || null);
      setError("");
    } catch (e) {
      setError(errMsg(e, "Gagal memuat tren nilai desain."));
    } finally {
      setLoading(false);
    }
  }, [params, months]);

  useEffect(() => { load(); }, [load]);

  const series = data?.series || [];
  const labels = data?.month_labels || [];
  const rows = useMemo(() => {
    if (!data) return [];
    return (data.months || []).map((_, i) => {
      const row = { month: labels[i] };
      series.forEach((s) => { row[s.designer] = s.points?.[i]?.score ?? null; });
      return row;
    });
  }, [data, labels, series]);
  const hasData = series.some((s) => (s.points || []).some((p) => p.score !== null));

  return (
    <Kotak judul="Tren nilai desain per bulan" testId={testId} kanan={(
      <KNSelect data-testid={`${testId}-months`} value={months} aria-label="Rentang bulan"
        onValueChange={setMonths} options={MONTH_OPTIONS} className="field !w-[170px]" />)}>
        <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")}
          testId={`${testId}-error`} />
        <p className="mb-1 text-fs-12 text-kn-text-2" data-testid={`${testId}-note`}>
          Rata-rata nilai versi desain (0–2) yang dinilai penilai pada bulan itu. Garis putus-putus adalah batas ACC ({fmt(accMin)}).
          {" "}Titik kosong berarti tidak ada versi yang dinilai.
        </p>

        {loading && !data ? (
          <p className="py-10 text-center text-fs-12 text-kn-text-2"
            data-testid={`${testId}-loading`}>Memuat grafik tren…</p>
        ) : !hasData ? (
          <div className="py-10 text-center" data-testid={`${testId}-empty`}>
            <p className="text-fs-12 font-semibold text-kn-text">Belum ada nilai desain</p>
            <p className="text-fs-12 text-kn-text-2">
              Versi desain yang sudah dinilai di Design Studio akan muncul sebagai titik bulanan di sini.
            </p>
          </div>
        ) : (
          <Grafik testId={`${testId}-chart`} label="Tren nilai desain per bulan" data={rows} x="month" judulKolom="Bulan" tinggi={320} semuaTitik
            rentang={[0, 2]} titik={[0, 0.5, 1, 1.5, 2]} batas={{ nilai: accMin, nama: "Batas ACC" }} format={(v) => (v == null ? "–" : fmt(v))} sumbu={fmt}
            seri={series.map((s) => ({ key: s.designer, nama: actorLabel(s.designer), jenis: "garis", ket: `rata-rata ${fmt(s.avg)}/2 dari ${s.versions} versi` }))} />
        )}
    </Kotak>
  );
}
