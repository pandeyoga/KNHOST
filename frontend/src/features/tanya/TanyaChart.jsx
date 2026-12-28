import Grafik, { GrafikPorsi } from "../../components/Grafik";
import EmptyState from "../../components/EmptyState";
import { formatValue, labelOf, shortIdr, unitOf } from "./tanyaFormat";

export function TanyaChart({ result, spec }) {
  const rows = result?.rows || [];
  const x = spec.x || (result?.columns || []).find((c) => c.type !== "metric")?.key || "period";
  const ys = (spec.y || []).filter((k) => rows.some((r) => typeof r[k] === "number"));
  if (!rows.length || !ys.length) {
    return <EmptyState compact testId="tanya-chart-empty" title="Belum ada data untuk grafik ini." />;
  }
  // Jenis dari jawaban AI: bar · stacked_bar · combo · line · area · hbar · pie. Rupanya satu, dari `Grafik`.
  const type = spec.type || "bar";
  const jenis = (i) => (type === "line" || (type === "combo" && i > 0) ? "garis" : type === "area" ? "luas" : "batang");
  const nilai = (v, s) => formatValue(unitOf(result, s?.key || ys[0]), v);
  return (
    <div className="tanya-chart" data-testid={`tanya-chart-${result.result_id}`}>
      {spec.title && <div className="tanya-block-title">{spec.title}</div>}
      {type === "pie" && rows.length <= 6
        ? <GrafikPorsi testId="tanya-chart-porsi" data={rows} x={x} y={ys[0]} format={nilai} label={spec.title || "Grafik"} />
        : <Grafik testId="tanya-chart-grafik" label={spec.title || "Grafik"} data={rows} x={x} tinggi={280} tabel={false} format={nilai} sumbu={shortIdr}
            bentuk={type === "hbar" || type === "pie" ? "datar" : "tegak"} tumpuk={type === "stacked_bar"} lebarNama={150}
            seri={ys.map((k, i) => ({ key: k, nama: labelOf(result, k), jenis: jenis(i) }))} />}
    </div>
  );
}
