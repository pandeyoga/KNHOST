import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import FilterSelect from "../../components/FilterSelect";
import { Kotak } from "../../components/Kotak";
import { formatPeriod, formatQty } from "../../utils/formatters";
import { scoreBadge, weightedAvg } from "./kpiUtils";
import StatusBadge from "../../components/StatusBadge";

// ESS — kartu "KPI Saya" (karyawan lihat KPI sendiri). FASE H5 keputusan 4a.
/** `hideWhenEmpty` — tanpa nilai KPI sama sekali, kartunya tidak digambar (Profil Saya). */
export function MyKpiCard({ hideWhenEmpty = false } = {}) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [period, setPeriod] = useState("");

  useEffect(() => { load(); }, []); // eslint-disable-line
  async function load() {
    setLoading(true);
    try {
      const r = await axios.get(`${API}/hr/kpi/me`);
      setData(r.data || null);
      setPeriod(r.data?.latest_period || "");
    } catch (_) { /* noop */ } finally { setLoading(false); }
  }

  const all = data?.all || [];
  const periods = data?.periods || [];
  const shown = period ? all.filter((r) => r.period === period) : (data?.latest || []);
  const avg = period === data?.latest_period || !period ? (data?.latest_score ?? null) : weightedAvg(shown);
  const badge = scoreBadge(avg);

  if (hideWhenEmpty && !loading && all.length === 0 && (data?.latest || []).length === 0) return null;
  const jumlah = (v, satuan) => (typeof v === "number" || (v !== "" && v !== null && !Number.isNaN(Number(v))) ? `${formatQty(v)}${satuan ? ` ${satuan}` : ""}` : v || "—");

  return (
    <Kotak judul="KPI saya" testId="ess-kpi-card" kanan={periods.length > 0 && (
      <FilterSelect testId="ess-kpi-period" ariaLabel="Periode KPI" value={period} onChange={setPeriod}
        options={periods.map((p) => ({ key: p, label: formatPeriod(p) }))} />)}>
      {loading ? (
        <p className="py-3 text-fs-13 text-kn-text-2" data-testid="ess-kpi-loading">Memuat…</p>
      ) : shown.length === 0 ? (
        <p className="py-3 text-fs-13 text-kn-text-2" data-testid="ess-kpi-empty">Belum ada KPI yang dicatat untuk Anda. KPI desainer dihitung sendiri di kartunya.</p>
      ) : (
        <div data-testid="ess-kpi-content">
          <div className="mb-2 flex items-center justify-between border-b border-kn-divider pb-2">
            <div>
              <p className="text-fs-12 text-kn-text-2">Nilai rata-rata {formatPeriod(period)}</p>
              <p className="text-fs-16 font-semibold tabular-nums" data-testid="ess-kpi-score">{avg === null ? "—" : formatQty(avg)}</p>
            </div>
            <StatusBadge tone={badge.tone} icon={badge.icon} label={badge.label} />
          </div>
          <ul className="text-fs-12" data-testid="ess-kpi-list">
            {shown.map((r) => (
              <li key={r.id} className="border-b border-kn-divider py-1.5 last:border-0">
                <span className="flex items-baseline justify-between gap-2 text-fs-13"><span className="min-w-0">{r.metric}</span><b className="tabular-nums">{formatQty(r.score)}</b></span>
                <span className="text-kn-text-2">Tercapai {jumlah(r.actual, r.unit)} dari target {jumlah(r.target, r.unit)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Kotak>
  );
}
