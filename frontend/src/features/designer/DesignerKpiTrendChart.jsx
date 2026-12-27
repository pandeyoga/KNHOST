/**
 * DesignerKpiTrendChart (PS-18 lanjutan) — grafik **Tren Nilai Desainer per Bulan**.
 *
 * Menjawab pertanyaan pemilik: "arah kinerja tiap desainer ke mana?" — bukan sekadar
 * angka bulan ini. Titik grafik dihitung server memakai rumus grade yang SAMA dengan
 * tabel KPI (disaring per bulan) atau rata-rata skor mutu. Komponen ini mandiri:
 * mengambil datanya sendiri dan punya kendali metrik + rentang bulan, sehingga tidak
 * terikat pada periode tabel di atasnya.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import KNSelect from "../../components/KNSelect";
import { errMsg } from "../rnd/rndMeta";
import { designerKpiTrend } from "./designerApi";
import { actorLabel } from "../../utils/actorLabel";   // audit UI 24 Okt — akun teknis tidak tampil mentah
import { Kotak } from "../../components/Kotak";
import Grafik from "../../components/Grafik";
import { formatDecimal } from "../../utils/formatters";

const MONTH_OPTIONS = [
  { value: "3", label: "3 bulan terakhir" },
  { value: "6", label: "6 bulan terakhir" },
  { value: "12", label: "12 bulan terakhir" },
];

export default function DesignerKpiTrendChart({ params = {}, testId = "designer-kpi-trend" }) {
  const [metric, setMetric] = useState("avg_score");
  const [months, setMonths] = useState("6");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await designerKpiTrend({ ...params, metric, months: Number(months) });
      setData(res || null);
      setError("");
    } catch (e) {
      setError(errMsg(e, "Gagal memuat tren nilai desainer."));
    } finally {
      setLoading(false);
    }
  }, [params, metric, months]);

  useEffect(() => { load(); }, [load]);

  const series = data?.series || [];
  const labels = data?.month_labels || [];

  // Ubah ke bentuk baris-per-bulan yang dimengerti Recharts:
  // [{ month: "Mar 2026", "Rina Kartika": 79, ... }, ...]
  const rows = useMemo(() => {
    if (!data) return [];
    return (data.months || []).map((_, i) => {
      const row = { month: labels[i] };
      series.forEach((s) => { row[s.designer_key || s.designer] = s.points?.[i]?.score ?? null; });
      return row;
    });
  }, [data, labels, series]);

  const hasData = series.some((s) => (s.points || []).some((p) => p.score !== null));

  return (
    <Kotak judul="Tren nilai desainer per bulan" testId={testId} kanan={(
      <div className="flex flex-wrap items-center gap-2">
        <FilterSelect testId={`${testId}-metric`} value={metric} onChange={setMetric} ariaLabel="Ukuran tren"
          options={[{ key: "avg_score", label: "Rata-rata skor" }, { key: "grade", label: "Grade" }]} />
        <KNSelect data-testid={`${testId}-months`} value={months} aria-label="Rentang bulan"
          onValueChange={setMonths} options={MONTH_OPTIONS} className="field !w-[170px]" />
      </div>)}>
        <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")}
          testId={`${testId}-error`} />
        <p className="mb-1 text-fs-12 text-kn-text-2" data-testid={`${testId}-note`}>
          {metric === "grade"
            ? "Nilai komposit (0–100) bila desainer dinilai dari pekerjaan bulan itu, rumusnya sama dengan tabel."
            : "Rata-rata skor mutu ronde (0–100) yang disetor pada bulan itu."}
          {" "}Titik kosong berarti tidak ada ronde pada bulan tersebut.
        </p>

        {loading && !data ? (
          <p className="py-10 text-center text-fs-12 text-kn-text-2"
            data-testid={`${testId}-loading`}>Memuat grafik tren…</p>
        ) : !hasData ? (
          <div className="py-10 text-center" data-testid={`${testId}-empty`}>
            <p className="text-fs-12 font-semibold text-kn-text">Belum ada data tren</p>
            <p className="text-fs-12 text-kn-text-2">
              Ronde sample yang sudah dinilai akan muncul sebagai titik bulanan di sini.
            </p>
          </div>
        ) : (
          <Grafik testId={`${testId}-chart`} label="Tren nilai desainer per bulan" data={rows} x="month" judulKolom="Bulan" tinggi={320} semuaTitik
            rentang={[0, 100]} format={(v) => (v == null ? "–" : formatDecimal(v, 1))} sumbu={(v) => v} seri={series.map((s) => ({
              key: s.designer_key || s.designer, nama: actorLabel(s.designer), jenis: "garis", ket: `rata-rata ${s.avg == null ? "–" : formatDecimal(s.avg, 1)}` }))} />
        )}
    </Kotak>
  );
}
