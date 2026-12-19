/**
 * RFID-D — riwayat versi profil U300 (`GET /rfid/v2/ops/devices/{id}/config-versions`, berhalaman): versi, kapan,
 * siapa, sumber (form / JSON teknisi / pemulihan), alasan, ringkasan radio, perubahan terhadap versi sebelumnya.
 * "Pulihkan versi ini" (izin `rfid_device.configure`) = menerbitkan ulang isi versi lama sebagai versi BARU lewat
 * pratinjau yang sama (alasan wajib, tercatat audit) — versi lama tidak diubah.
 */
import { useCallback, useEffect, useState } from "react";
import { History } from "lucide-react";
import DetailModal from "../../components/DetailModal";
import ErrorNotice from "../../components/ErrorNotice";
import KNPager from "../../components/KNPager";
import StatusBadge from "../../components/StatusBadge";
import axios, { API } from "../../services/apiClient";
import { fmtTime } from "./rfidShared";
import { errorText } from "./u300Labels";
import { CHECK_LABEL, portsText } from "./u300RadioProfile";

const PAGE = 10;

export default function U300ConfigHistory({ device, open, onClose, isAdmin, onRestore }) {
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const r = await axios.get(`${API}/rfid/v2/ops/devices/${encodeURIComponent(device.id)}/config-versions`,
        { params: { skip: (page - 1) * PAGE, limit: PAGE } });
      setData(r.data);
    } catch (e) { setError(errorText(e)); } finally { setLoading(false); }
  }, [device.id, page]);
  useEffect(() => { if (open) load(); }, [open, load]);
  useEffect(() => { if (!open) { setPage(1); setData(null); } }, [open]);
  const rows = data?.versions || [];
  return (
    <DetailModal open={open} onClose={onClose} label={`Riwayat versi profil ${device.name}`} size="lg" framed
      testId="u300-history">
      <div className="space-y-3">
        <div className="section-head flex-wrap">
          <h2 className="flex items-center gap-2"><History size={14} /> Riwayat versi profil · {device.name}</h2>
          <span className="text-fs-12 text-kn-text-2">{data ? `${data.total} versi` : ""}</span>
        </div>
        {error && <ErrorNotice message={error} onRetry={load} testId="u300-history-error" />}
        {loading && !data && <div className="h-16 animate-pulse rounded bg-kn-neutral-soft" />}
        {data && data.total === 0 && <p className="text-fs-12 text-kn-text-2">Belum ada versi profil yang diterbitkan.</p>}
        <ul className="space-y-2" data-testid="u300-history-list">
          {rows.map((v) => (
            <li key={v.config_version} className="rounded-lg border border-kn-divider p-2"
              data-testid={`u300-history-${v.config_version}`}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <b className="text-fs-13">{v.config_version}</b>
                  {v.active && <StatusBadge tone="success" icon="check" label="Aktif" />}
                  {v.used_by_agent && <StatusBadge tone="info" icon="dot" label="Dipakai alat" />}
                </div>
                {isAdmin && !v.active && (
                  <button type="button" className="secondary-button" data-testid={`u300-history-restore-${v.config_version}`}
                    onClick={() => onRestore?.(v.config_version)}>Pulihkan versi ini</button>
                )}
              </div>
              <p className="text-fs-12 text-kn-text-2">
                {fmtTime(v.at)} · {v.actor_name || "—"} · {v.source_label}
                {v.restored_from ? ` dari ${v.restored_from}` : ""}</p>
              <p className="text-fs-12">
                Region {v.summary?.region_label || "—"} · daya {portsText(v.summary?.ports)} · batas {v.summary?.max_conducted_dbm} dBm
                {" "}· cek antena {CHECK_LABEL[v.summary?.antenna_connect_check] || "—"}</p>
              {v.reason && <p className="text-fs-12">Alasan: <i>{v.reason}</i></p>}
              {v.changes && v.changes.length > 0 && (
                <details className="text-fs-12">
                  <summary className="cursor-pointer text-kn-text-2">{v.changes.length} perubahan dari versi sebelumnya</summary>
                  <ul className="mt-1 list-disc pl-4">
                    {v.changes.map((c) => <li key={c.key}>{c.label}: {c.old} → <b>{c.new}</b></li>)}
                  </ul>
                </details>
              )}
            </li>
          ))}
        </ul>
        <KNPager page={page} pageSize={PAGE} total={data?.total || 0} onChange={setPage} testId="u300-history-pager"
          label="versi" loading={loading} />
        <div className="flex justify-end">
          <button type="button" className="secondary-button" onClick={onClose} data-testid="u300-history-close">Tutup</button>
        </div>
      </div>
    </DetailModal>
  );
}
