import { useCallback, useEffect, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import DetailPopup from "../../../components/DetailPopup";
import ResponsiveTable from "../../../components/ResponsiveTable";
import { formatQty, formatDecimal } from "../../../utils/formatters";

const warna = (p) => (p >= 20 ? "font-semibold text-kn-danger-text" : p >= 5 ? "font-semibold text-kn-warning-text" : undefined);

/** FASE SL P2 — jendela mutu label per pemasok: berapa roll yang labelnya tidak terbaca dan yang isinya beda dari label. */
export default function ScanLabelStatsCard({ onClose }) {
  const [rows, setRows] = useState(null);
  const [error, setError] = useState(null);
  const load = useCallback(() => {
    setError(null);
    axios.get(`${API}/inbound/scan-label/stats`).then((r) => setRows(r.data || [])).catch((e) => { setError(e); setRows([]); });
  }, []);
  useEffect(() => { load(); }, [load]);
  return (
    <DetailPopup open onClose={onClose} title="Mutu label pemasok" subtitle="Dari roll yang diterima dengan memindai label pemasok" testId="scan-label-stats-card">
      <ResponsiveTable testId="scan-label-stats" rows={rows || []} rowKey={(r) => r.supplier_id || "none"} loading={rows === null} error={error} onRetry={load} what="mutu label"
        empty="Belum ada roll yang diterima dengan pindai label."
        columns={[
          { key: "supplier_name", header: "Pemasok", mobile: "title", render: (r) => r.supplier_name || "Pemasok belum diisi" },
          { key: "total_rolls", header: "Roll dipindai", align: "right", mobile: "amount", render: (r) => formatQty(r.total_rolls) },
          { key: "manual_pct", header: "Tidak terbaca", align: "right", render: (r) => <span className={warna(r.manual_pct)}>{r.manual_override} ({formatDecimal(r.manual_pct)}%)</span> },
          { key: "variance_pct", header: "Beda dari label", align: "right", render: (r) => <span className={warna(r.variance_pct)}>{r.variance_flagged} ({formatDecimal(r.variance_pct)}%)</span> },
          { key: "confirmed", header: "Dikonfirmasi", align: "right", render: (r) => formatQty(r.confirmed) },
        ]} />
    </DetailPopup>
  );
}
