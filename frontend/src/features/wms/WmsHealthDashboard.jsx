/** Kesehatan gudang (hanya baca): alarm gerbang, tag, antrean simpan, akurasi opname terakhir, dan alat, per gudang. */
import { useEffect, useState } from "react";
import MetricRow from "../../components/MetricRow";
import PrinterStatusWidget from "../../components/PrinterStatusWidget";
import ResponsiveTable from "../../components/ResponsiveTable";
import ListToolbar from "../../components/ListToolbar";
import { LIVE_HEAVY_MIN_MS } from "../../hooks/useLive";
import axios, { API } from "../../services/apiClient";
import { formatQty } from "../../utils/formatters";
import { RFID_TOPICS, useRfidLive } from "../rfid/useRfidLive";   // DS-T17: data seketika
import { WH_ROLES } from "./warehouses/warehouseApi";

const PERAN = Object.fromEntries(WH_ROLES.map((r) => [r.key, r.label]));
const TOTAL = [
  ["open_incidents", "Alarm gerbang belum ditindak", "var(--kn-danger-text)"],
  ["red_reads_today", "Bacaan ditolak hari ini", "var(--kn-danger-text)"],
  ["putaway_ready", "Roll menunggu disimpan"],
  ["gate_exceptions", "Roll bermasalah saat tiba", "var(--kn-warning-text)"],
  ["untagged", "Roll tanpa tag"],
  ["devices_stale", "Alat tidak merespons", "var(--kn-warning-text)"],
];
const angka = (n, nada = "font-semibold") => (n ? <span className={nada}>{formatQty(n)}</span> : <span className="text-kn-text-2">0</span>);

export default function WmsHealthDashboard({ selectedEntity }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  // DS-T17: sinyal `rfid` memuat ulang diam; gagal diam tidak menimpa data lama.
  const load = (opts) => axios.get(`${API}/wms/health-dashboard`)
    .then((r) => { setData(r.data); setError(null); })
    .catch((e) => { if (!(opts && opts.quiet === true)) setError(e); });
  useEffect(() => { load(); }, [selectedEntity]); // eslint-disable-line
  useRfidLive(RFID_TOPICS.health, load, { minIntervalMs: LIVE_HEAVY_MIN_MS });   // agregat semua lokasi
  const opname = (w) => w.last_cc?.accuracy_pct ?? null;
  return (
    <div className="space-y-4" data-testid="wms-health-dashboard">
      <MetricRow testId="wms-health-totals" items={TOTAL.map(([k, label, tone]) => ({ label, value: data ? formatQty(data.totals[k] || 0) : "…",
        tone: data?.totals[k] ? tone : undefined, testId: `wms-health-${k}` }))} />
      <ResponsiveTable testId="wms-health-table" rows={data?.warehouses || []} rowKey="warehouse_id" rowTestId={(w) => `wms-health-row-${w.warehouse_id}`} what="kesehatan gudang"
        loading={!data && !error} error={error} onRetry={load} empty="Belum ada gudang." columns={[
          { key: "warehouse_name", header: "Gudang", wrap: true, lebar: 220, render: (w) => <b title={(w.roles || []).map((r) => PERAN[r] || r).join(", ") || undefined}>{w.warehouse_name}</b> },
          { key: "open_incidents", header: "Alarm", align: "right", priority: 1, render: (w) => angka(w.open_incidents, "font-semibold text-kn-danger-text") },
          { key: "red_reads_today", header: "Ditolak hari ini", align: "right", priority: 2, render: (w) => angka(w.red_reads_today, "font-semibold text-kn-danger-text") },
          { key: "putaway_ready", header: "Menunggu disimpan", align: "right", priority: 1, render: (w) => (
            <span data-testid={`wms-health-putaway-${w.warehouse_id}`} title={w.putaway_blocked ? Object.entries(w.putaway_blocked_by_reason || {}).map(([k, v]) => `${k}: ${v}`).join(", ") : undefined}>
              {angka(w.putaway_ready)}{w.putaway_blocked > 0 && <span className="block text-fs-12 text-kn-warning-text">{formatQty(w.putaway_blocked)} tertahan</span>}
            </span>
          ) },
          { key: "pa_open", header: "Dalam perjalanan", align: "right", render: (w) => angka(w.pa_open) },
          { key: "gate_exceptions", header: "Bermasalah", align: "right", render: (w) => angka(w.gate_exceptions, "font-semibold text-kn-warning-text") },
          { key: "untagged", header: "Tanpa tag", align: "right", render: (w) => angka(w.untagged) },
          { key: "cc", header: "Opname terakhir", align: "right", mobile: "amount", render: (w) => (
            <span data-testid={`wms-health-cc-${w.warehouse_id}`} title={w.last_cc?.cc_number || undefined}>
              {opname(w) === null ? <span className="text-kn-text-2">Belum pernah</span> : <span className={opname(w) < 95 ? "text-kn-danger-text" : opname(w) < 100 ? "text-kn-warning-text" : ""}>Cocok {formatQty(opname(w))}%</span>}
              {w.latest_cc_status?.status === "open" && <span className="block text-fs-12 text-kn-action" data-testid={`wms-health-cc-open-${w.warehouse_id}`}>Sedang dihitung</span>}
            </span>
          ) },
          { key: "devices", header: "Alat hidup", align: "right", render: (w) => (w.devices_total
            ? <span className={w.devices_stale ? "text-kn-warning-text" : ""}>{w.devices_total - w.devices_stale} dari {w.devices_total}</span> : null) },
        ]} />
      <section data-testid="wms-health-printers">
        <ListToolbar judul="Printer label" />
        <PrinterStatusWidget />
      </section>
    </div>
  );
}
