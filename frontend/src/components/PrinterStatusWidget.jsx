import EmptyState from "./EmptyState";
import { useEffect, useRef, useState } from "react";
import { Printer, AlertTriangle, CheckCircle2 } from "lucide-react";
import axios, { API } from "../services/apiClient";
import { RFID_TOPICS, useRfidLive } from "../features/rfid/useRfidLive";   // DS-T17 — data seketika

const PRINTER_STATE_TEXT = { ready: "siap", printing: "mencetak", paused: "jeda", paper_out: "kertas habis",
  ribbon_out: "pita habis", head_open: "kepala terbuka", error: "bermasalah", offline: "tidak terjangkau", unknown: "status tidak diketahui" };
const ago = (iso) => { if (!iso) return "belum pernah"; const m = Math.round((Date.now() - new Date(iso).getTime()) / 60000); return m < 1 ? "baru saja" : m < 60 ? `${m} mnt lalu` : m < 1440 ? `${Math.round(m / 60)} jam lalu` : `${Math.round(m / 1440)} hari lalu`; };

/** Status printer label per gudang: tersambung atau tidak, label menunggu, yang paling lama menunggu. compact = versi HP. */
export default function PrinterStatusWidget({ warehouseId, compact = false }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState("");
  // DS-T17 — sinyal `rfid`: muat ulang diam (tanpa "Memuat…", data lama tetap bila gagal). `seq` membuang jawaban lama.
  const seq = useRef(0);
  const muat = (quiet) => {
    const my = ++seq.current;
    if (!quiet) setLoading(true);
    return axios.get(`${API}/rfid/printer-status`, { params: warehouseId ? { warehouse_id: warehouseId } : {} })
      .then((r) => { if (my === seq.current) { setData(r.data); setErr(""); } })
      .catch((e) => { if (my === seq.current && !quiet) setErr(e.response?.data?.detail || "Gagal memuat status printer."); })
      .finally(() => { if (my === seq.current) setLoading(false); });
  };
  useEffect(() => { muat(false); }, [warehouseId]); // eslint-disable-line react-hooks/exhaustive-deps
  useRfidLive(RFID_TOPICS.printer, (o) => muat(o.quiet === true));
  if (err) return <div className="notice-bar danger" data-testid="printer-status-error">{String(err)}</div>;
  if (loading || !data) return <div className="text-fs-12 text-kn-text-2 printer-status-note" data-testid="printer-status-loading">Memuat status printer…</div>;
  if (!data.warehouses.length) return compact
    ? <p className="text-fs-12 text-kn-text-2 printer-status-note" data-testid="printer-status-empty">Belum ada printer di gudang ini. Label bisa dikirim ke printer gudang lain.</p>
    : <EmptyState compact testId="printer-status-empty" title="Belum ada printer di gudang ini." text="Label bisa dikirim ke printer gudang lain." />;
  return (
    <div className={compact ? "space-y-1.5" : "grid gap-2 sm:grid-cols-2 lg:grid-cols-3"} data-testid="printer-status">
      {data.warehouses.map((w) => (
        <div key={w.warehouse_id || "-"} className={`rounded-xl border p-3 ${w.stuck ? "border-kn-danger" : "border-kn-divider bg-white"}`} data-testid={`printer-status-wh-${w.warehouse_id}`}>
          <div className="flex items-center gap-2 text-fs-13 font-bold">
            <Printer size={15} /> {w.warehouse_name || w.warehouse_id}
            {w.stuck ? <span className="ml-auto flex items-center gap-1 text-fs-12 text-kn-danger-text" data-testid={`printer-stuck-${w.warehouse_id}`}><AlertTriangle size={12} /> label tertahan</span>
              : <span className="ml-auto flex items-center gap-1 text-fs-12 text-kn-success-text"><CheckCircle2 size={12} /> {w.online_printers} dari {w.printers.length} printer tersambung</span>}
          </div>
          <div className="mt-1 text-fs-13 text-kn-text-2" data-testid={`printer-queue-${w.warehouse_id}`}>
            <b>{w.queued_labels}</b> label menunggu dalam {w.queued_jobs} cetakan{w.oldest_queued_at ? `, paling lama ${ago(w.oldest_queued_at)}` : ""}
          </div>
          {(w.review_items > 0) && (
            <div className="mt-1 text-fs-12 font-semibold text-kn-danger-text" data-testid={`printer-review-${w.warehouse_id}`}>
              {w.review_items} label perlu diputuskan</div>)}
          {!compact && w.printers.map((p) => (
            <div key={p.id} className="mt-1 flex items-center gap-1.5 text-fs-12" data-testid={`printer-dev-${p.id}`}>
              <span className={`inline-block h-2 w-2 rounded-full ${p.online ? "bg-kn-success-solid" : "bg-kn-danger-text"}`} />
              {p.name || p.code}: {p.online ? "tersambung" : "terputus"}, terlihat {ago(p.last_heartbeat)}
              {/* PREP-F — status PRINTER (dilapor connector) terpisah dari heartbeat connector */}
              {p.printer_state && <span data-testid={`printer-state-${p.id}`} className={p.printer_ready ? "text-kn-success-text" : "text-kn-danger-text"}>
                printer {PRINTER_STATE_TEXT[p.printer_state] || p.printer_state}</span>}
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}
