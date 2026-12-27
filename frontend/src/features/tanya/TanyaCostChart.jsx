import { COST_METRICS, shortDay } from "./tanyaFormat";
import Grafik from "../../components/Grafik";
import { warnaSeri } from "../../utils/warnaGrafik";

/** Grafik batang bertumpuk harian: satu seri per fitur / pengguna. */
export function TanyaCostChart({ title, daily, series, metric, testId }) {
  const m = COST_METRICS[metric];
  const rows = (daily || []).map((d) => ({
    date: shortDay(d.date),
    ...Object.fromEntries(series.map((s) => [s.key, d.values?.[s.key]?.[metric] || 0])),
  }));
  const empty = !series.length || rows.every((r) => series.every((s) => !r[s.key]));
  return (
    <section className="tanya-cost-card" data-testid={testId}>
      <div className="tanya-block-title">{title}</div>
      {empty ? (
        <div className="tanya-empty" data-testid={`${testId}-empty`}>Belum ada pemakaian AI di rentang ini.</div>
      ) : (
        <Grafik testId={`${testId}-grafik`} label={title} data={rows} x="date" tumpuk judulKolom="Tanggal" format={(v) => m.fmt(v)}
          sumbu={(v) => (metric === "usd" ? `$${v}` : Number(v).toLocaleString("id-ID"))}
          seri={series.map((s, i) => ({ key: s.key, nama: s.label, warna: warnaSeri(i) }))} />
      )}
    </section>
  );
}
