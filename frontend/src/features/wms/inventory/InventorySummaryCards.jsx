/** InventorySummaryCards — empat angka di atas tab Stok (MetricRow baku).
 *  UAT 24 Okt (audit UI 051) — total PER SATUAN ({ kg: …, yard: … }); kg dan yard tidak pernah dijumlahkan.
 *  K-04 (keputusan pemilik 26 Okt) — `lowHint` menyebut cakupan "Stok rendah" (definisi tunggal server, per produk),
 *  `availHint` definisi "Tersedia", supaya angka beda cakupan tidak dibaca sebagai angka yang sama. */
import { AlertTriangle, Layers, TrendingDown, TrendingUp } from "lucide-react";
import MetricRow from "../../../components/MetricRow";
import { formatQty } from "./inventoryConstants";

function UnitLines({ byUnit }) {
  const parts = Object.entries(byUnit || {}).filter(([, q]) => Math.abs(Number(q) || 0) > 0.0001).sort(([a], [b]) => a.localeCompare(b));
  if (!parts.length) return 0;
  return parts.map(([unit, qty]) => <span key={unit} className="block">{formatQty(qty)} <small className="font-normal">{unit}</small></span>);
}

export default function InventorySummaryCards({ onHandByUnit, availByUnit, reservedByUnit, lowCount, lowHint = "", availHint = "" }) {
  const isZero = (byUnit) => !Object.values(byUnit || {}).some((q) => Math.abs(Number(q) || 0) > 0.0001);
  const isi = (byUnit) => (isZero(byUnit) ? 0 : <UnitLines byUnit={byUnit} />);
  return (
    <MetricRow testId="inventory-summary-cards" items={[
      { label: "Stok fisik", value: isi(onHandByUnit), icon: Layers, testId: "summary-card-total-stok-fisik" },
      { label: <span title={availHint || undefined}>Tersedia</span>, value: isi(availByUnit), icon: TrendingUp, testId: "summary-card-tersedia" },
      { label: "Dipesan", value: isi(reservedByUnit), icon: TrendingDown, testId: "summary-card-dipesan" },
      { label: "Stok rendah", value: lowCount, icon: AlertTriangle, hint: lowHint ? <span data-testid="summary-card-hint">{lowHint}</span> : "", testId: "summary-card-stok-rendah" },
    ]} />
  );
}
