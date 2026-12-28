/** Anggaran dan realisasi kampanye per bulan, dengan peringatan kampanye yang anggarannya hampir atau sudah habis. */
import { useEffect, useState } from "react";
import { AlertTriangle } from "lucide-react";
import { Kotak } from "../../components/Kotak";
import Grafik from "../../components/Grafik";
import EmptyState from "../../components/EmptyState";
import { WARNA_UANG } from "../../utils/warnaGrafik";
import { mktApi, fmtN } from "./marketingShared";
import { formatDecimal } from "../../utils/formatters";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];
const monthLabel = (m) => `${MONTHS[Number(m.slice(5, 7)) - 1]} ${m.slice(2, 4)}`;

export default function CampaignBudgetChart({ version }) {
  const [d, setD] = useState(null);
  useEffect(() => { mktApi.budgetSummary().then(setD).catch(() => setD(null)); }, [version]);
  if (!d) return null;
  const data = d.months.map((m) => ({ ...m, label: monthLabel(m.month) }));
  return (
    <Kotak testId="mkt-budget-chart" judul="Anggaran dan realisasi per bulan" kelasIsi="grid gap-2"
      bantuan={`Anggaran dibagi rata ke bulan masa kampanye. Peringatan muncul saat realisasi mencapai ${formatDecimal(d.near_pct)}% anggaran.`}
      kanan={<span className="text-fs-12 text-kn-text-2" data-testid="mkt-budget-total">Realisasi Rp {fmtN(d.total_realized)} dari anggaran Rp {fmtN(d.total_budget)}</span>}>
        {d.alerts.length > 0 && (
          <div className="grid gap-1" data-testid="mkt-budget-alerts">
            {d.alerts.map((a) => (
              <div key={a.campaign_id} data-testid={`mkt-budget-alert-${a.campaign_id}`} className={`notice-bar ${a.level === "over" ? "danger" : "warning"}`}>
                <AlertTriangle size={14} aria-hidden="true" />
                <span>{a.name}: terpakai {formatDecimal(a.pct)}% (Rp {fmtN(a.realized)} dari Rp {fmtN(a.budget)}), {a.level === "over" ? `lewat Rp ${fmtN(-a.remaining)}` : `sisa Rp ${fmtN(a.remaining)}`}</span>
              </div>
            ))}
          </div>
        )}
        {data.length ? (
          <Grafik testId="mkt-budget-bars" label="Anggaran dan realisasi per bulan" data={data} judulKolom="Bulan" tinggi={230} seri={[
            { key: "budget", nama: "Anggaran", warna: WARNA_UANG.pembanding }, { key: "realized", nama: "Realisasi", warna: WARNA_UANG.masuk }]} />
        ) : <EmptyState compact testId="mkt-budget-empty" title="Belum ada kampanye bermasa dan beranggaran." />}
    </Kotak>
  );
}
