import { useEffect, useState } from "react";
import { Info, Loader2 } from "lucide-react";
import FilterSelect from "../../components/FilterSelect";
import HelpTip from "../../components/HelpTip";
import ListToolbar from "../../components/ListToolbar";
import MetricRow from "../../components/MetricRow";
import { TanyaCostChart } from "./TanyaCostChart";
import { TanyaCostTable } from "./TanyaCostTables";
import { fetchUsageDaily } from "./tanyaApi";
import { COST_METRICS, fmtInt, fmtUsd } from "./tanyaFormat";

const RANGES = [[7, "7 hari"], [30, "30 hari"], [90, "90 hari"]];
const SCOPES = [["bi", "Tanya KN"], ["all", "Semua fitur AI"]];

function Kpis({ data }) {
  const b = data.budget;
  const lewat = b.limit_usd && b.projected_usd > b.limit_usd;
  return (
    <MetricRow testId="tanya-cost-kpis" items={[
      { label: "Biaya rentang ini", value: fmtUsd(data.totals.usd), hint: `Rata-rata ${fmtUsd(data.totals.avg_usd_per_day)} per hari`, testId: "tanya-cost-kpi-total" },
      { label: "Panggilan AI", value: fmtInt(data.totals.calls), hint: "Pada rentang ini", testId: "tanya-cost-kpi-calls" },
      { label: "Anggaran bulan ini", value: `${fmtUsd(b.spent_usd)} dari ${fmtUsd(b.limit_usd)}`, testId: "tanya-cost-kpi-budget",
        hint: b.used_pct == null ? "" : `${b.used_pct.toLocaleString("id-ID")}% terpakai` },
      { label: "Perkiraan akhir bulan", value: fmtUsd(b.projected_usd), hint: lewat ? "Melebihi anggaran" : "Menurut pemakaian sampai hari ini",
        tone: lewat ? "danger" : undefined, testId: "tanya-cost-kpi-projection" },
    ]} />
  );
}

/** Halaman Biaya AI: grafik harian per fitur & per pengguna + rincian, untuk memantau anggaran. */
export function TanyaCostView() {
  const [days, setDays] = useState(30);
  const [scope, setScope] = useState("bi");
  const [metric, setMetric] = useState("usd");
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  useEffect(() => {
    setBusy(true); setError("");
    fetchUsageDaily({ days, scope }).then(setData)
      .catch((e) => setError(e?.response?.data?.detail || "Data biaya AI tidak dapat dimuat."))
      .finally(() => setBusy(false));
  }, [days, scope]);

  return (
    <div className="tanya-cost" data-testid="tanya-cost-page">
      <ListToolbar testId="tanya-cost-toolbar" actions={<HelpTip label="Tentang Biaya AI"
        text="Biaya harian per fitur dan per pengguna, dihitung dari catatan setiap panggilan (tanggal WIB)." />}>
        <h2 className="text-fs-16 font-semibold text-kn-text">Biaya AI</h2>
        <FilterSelect testId="tanya-cost-range" ariaLabel="Rentang hari" value={days} onChange={(v) => setDays(Number(v) || 30)}
          options={RANGES.map(([key, label]) => ({ key, label }))} />
        <FilterSelect testId="tanya-cost-scope" ariaLabel="Fitur" value={scope} onChange={setScope} options={SCOPES.map(([key, label]) => ({ key, label }))} />
        <FilterSelect testId="tanya-cost-metric" ariaLabel="Angka di grafik" value={metric} onChange={setMetric}
          options={Object.entries(COST_METRICS).map(([key, m]) => ({ key, label: m.label }))} />
      </ListToolbar>
      {error && <div className="tanya-error section-card" data-testid="tanya-cost-error">{error}</div>}
      {!data && busy && <div className="tanya-loading" data-testid="tanya-cost-loading"><Loader2 className="h-5 w-5 animate-spin" /> Memuat biaya AI…</div>}
      {data && (
        <div className={`tanya-cost ${busy ? "tanya-dim" : ""}`}>
          {data.demo_rows > 0 && (
            <div className="tanya-cost-notice" data-testid="tanya-cost-demo-notice">
              <Info className="h-4 w-4 shrink-0" />
              <span className="min-w-0">Termasuk {fmtInt(data.demo_rows)} baris data contoh. Data contoh tidak dihitung ke anggaran.</span>
            </div>
          )}
          <Kpis data={data} />
          <TanyaCostChart title="Per fitur, per hari" daily={data.daily_feature} series={data.feature_series} metric={metric} testId="tanya-cost-chart-feature" />
          <TanyaCostChart title="Per pengguna, per hari" daily={data.daily_user} series={data.user_series} metric={metric} testId="tanya-cost-chart-user" />
          <div className="tanya-cost-grid">
            <TanyaCostTable title="Rincian per fitur" nameLabel="Fitur" rows={data.features} testId="tanya-cost-table-feature" />
            <TanyaCostTable title="Rincian per pengguna" nameLabel="Pengguna" rows={data.users} testId="tanya-cost-table-user" />
          </div>
          <TanyaCostTable title="Rincian per model" nameLabel="Model" rows={data.models} testId="tanya-cost-table-model" />
        </div>
      )}
    </div>
  );
}
