/** Anggaran dan realisasi kampanye per bulan, dengan peringatan kampanye yang anggarannya hampir atau sudah habis. */
import { useEffect, useState } from "react";
import { AlertTriangle } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import HelpTip from "../../components/HelpTip";
import { mktApi, fmtN } from "./marketingShared";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];
const monthLabel = (m) => `${MONTHS[Number(m.slice(5, 7)) - 1]} ${m.slice(2, 4)}`;
const short = (v) => (v >= 1e6 ? `${(v / 1e6).toFixed(1).replace(".", ",")} jt` : v >= 1e3 ? `${Math.round(v / 1e3)} rb` : `${v}`);

export default function CampaignBudgetChart({ version }) {
  const [d, setD] = useState(null);
  useEffect(() => { mktApi.budgetSummary().then(setD).catch(() => setD(null)); }, [version]);
  if (!d) return null;
  const data = d.months.map((m) => ({ ...m, label: monthLabel(m.month) }));
  return (
    <section className="section-card" data-testid="mkt-budget-chart">
      <div className="section-head">
        <div className="flex items-center gap-1.5"><h2>Anggaran dan realisasi per bulan</h2>
          <HelpTip text={`Anggaran dibagi rata ke bulan masa kampanye. Peringatan muncul saat realisasi mencapai ${d.near_pct}% anggaran.`} /></div>
        <span className="text-fs-12 text-kn-text-2" data-testid="mkt-budget-total">Realisasi Rp {fmtN(d.total_realized)} dari anggaran Rp {fmtN(d.total_budget)}</span>
      </div>
      <div className="section-body grid gap-2">
        {d.alerts.length > 0 && (
          <div className="grid gap-1" data-testid="mkt-budget-alerts">
            {d.alerts.map((a) => (
              <div key={a.campaign_id} data-testid={`mkt-budget-alert-${a.campaign_id}`} className={`notice-bar ${a.level === "over" ? "danger" : "warning"}`}>
                <AlertTriangle size={14} aria-hidden="true" />
                <span>{a.name}: terpakai {a.pct}% (Rp {fmtN(a.realized)} dari Rp {fmtN(a.budget)}), {a.level === "over" ? `lewat Rp ${fmtN(-a.remaining)}` : `sisa Rp ${fmtN(a.remaining)}`}</span>
              </div>
            ))}
          </div>
        )}
        {data.length ? (
          <div className="h-56 w-full" data-testid="mkt-budget-bars">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data} margin={{ top: 4, right: 4, left: 0, bottom: 0 }}>
                <CartesianGrid stroke="var(--kn-divider)" vertical={false} />
                <XAxis dataKey="label" tick={{ fontSize: 12 }} tickLine={false} />
                <YAxis tickFormatter={short} tick={{ fontSize: 12 }} width={56} tickLine={false} axisLine={false} />
                <Tooltip formatter={(v) => `Rp ${fmtN(v)}`} />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar dataKey="budget" name="Anggaran" fill="var(--kn-field-border)" radius={[3, 3, 0, 0]} />
                <Bar dataKey="realized" name="Realisasi" fill="var(--kn-action)" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        ) : <p className="m-0 text-fs-14 text-kn-text-2" data-testid="mkt-budget-empty">Belum ada kampanye bermasa dan beranggaran.</p>}
      </div>
    </section>
  );
}
