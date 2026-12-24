/**
 * G1-B — antrean cetak label yang belum selesai, dalam pop-up. Dipakai HP gudang (dan kartu status printer) supaya
 * petugas bisa melihat label yang "menunggu printer menyala", memindahkannya ke printer lain, atau membatalkannya —
 * sama dengan layar Antrean Printer di komputer.
 */
import { useCallback, useEffect, useState } from "react";
import DetailModal from "../../components/DetailModal";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import StatusBadge from "../../components/StatusBadge";
import axios, { API } from "../../services/apiClient";
import { formatDateTime } from "../../utils/formatters";
import { PrintJobModal } from "./PrinterQueuePanel";
import { jobProgress } from "./printerLabels";
import { RFID_TOPICS, useRfidLive, useTurnLoader } from "./useRfidLive";

export default function AntreanCetakModal({ warehouseId = "", onClose }) {
  const [jobs, setJobs] = useState([]);
  const [memuat, setMemuat] = useState(true);
  const [err, setErr] = useState(null);
  const [buka, setBuka] = useState("");
  const ambil = useCallback(() => axios.get(`${API}/rfid/printers/queue`, {
    params: { ...(warehouseId ? { warehouse_id: warehouseId } : {}), limit: 200 } }), [warehouseId]);
  const load = useTurnLoader(ambil, (r) => setJobs((r.data.jobs || []).filter((j) => ["queued", "printing"].includes(j.status))),
    { setBusy: setMemuat, setError: setErr });
  useEffect(() => { load(); }, [load]);
  useRfidLive(RFID_TOPICS.printer, load);
  return (
    <DetailModal open onClose={onClose} framed size="md" label="Antrean cetak label" testId="antrean-cetak">
      <h3 className="mb-2 pr-8 text-fs-16 font-bold">Antrean cetak label</h3>
      {err && <ErrorNotice message={err} onRetry={load} testId="antrean-cetak-error" />}
      {memuat && !jobs.length && <EmptyState kind="loading" what="antrean cetak" compact testId="antrean-cetak-memuat" />}
      {!memuat && !err && !jobs.length && <EmptyState kind="empty" what="label yang menunggu dicetak" compact testId="antrean-cetak-kosong" />}
      <ul className="space-y-2" data-testid="antrean-cetak-daftar">
        {jobs.map((j) => (
          <li key={j.id} className="m-card p-3" data-testid={`antrean-cetak-${j.id}`}>
            <span className="flex items-center justify-between gap-2"><b className="text-fs-14">{j.job_number}{j.source_label ? ` · ${j.source_label}` : ""}</b>
              <StatusBadge status={j.status} domain="print_job" /></span>
            <span className="block text-fs-14 text-kn-text-2">{jobProgress(j)} · {j.target_device_name || `printer di ${j.warehouse_name || "gudang roll"}`}</span>
            {j.printer_warning && <span className="block text-fs-14 text-kn-warning-text" data-testid={`antrean-cetak-peringatan-${j.id}`}>{j.printer_warning}</span>}
            <span className="block text-fs-14 text-kn-text-2">{formatDateTime(j.created_at)}{j.created_by ? ` · ${j.created_by}` : ""}</span>
            <button type="button" className="secondary-button btn-touch mt-2 w-full" onClick={() => setBuka(j.id)}
              data-testid={`antrean-cetak-buka-${j.id}`}>Rincian, pindah printer, batalkan</button>
          </li>))}
      </ul>
      {buka && <PrintJobModal jobId={buka} onClose={() => setBuka("")} onChanged={load} />}
    </DetailModal>
  );
}
