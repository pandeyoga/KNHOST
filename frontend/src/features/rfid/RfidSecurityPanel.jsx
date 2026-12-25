/** Alarm gerbang: roll yang ditahan dan tindak lanjutnya, ringkasan 30 hari per gudang, dan alat yang tidak melapor. */
import { useEffect, useState } from "react";
import Button from "../../components/Button";
import ExportMenu from "../../components/ExportMenu";   // FIX-4: tombol baku Unduh (Excel/CSV, Pusat Export)
import FilterSelect from "../../components/FilterSelect";
import FormModal from "../../components/FormModal";
import ListToolbar from "../../components/ListToolbar";
import MetricRow from "../../components/MetricRow";
import ResponsiveTable from "../../components/ResponsiveTable";
import { LIVE_HEAVY_MIN_MS } from "../../hooks/useLive";
import { useLoadTurn } from "../../hooks/useLiveList";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";
import { formatQty } from "../../utils/formatters";
import ListLimitNote from "../wms/ListLimitNote";   // FIX-5 (B3b LST-01)
import { Pill, fmtTime } from "./rfidShared";
import { RFID_TOPICS, useRfidLive } from "./useRfidLive";   // DS-T17: data seketika

const HEALTH = { online: ["green", "Hidup"], stale: ["orange", "Tidak melapor"], offline: ["gray", "Mati"] };
const STATUS = { open: ["red", "Belum ditindak"], acknowledged: ["orange", "Sedang ditindak"], resolved: ["green", "Selesai"] };
const umur = (d) => (d == null ? "Belum pernah" : d < 60 ? `${d} detik lalu` : d < 3600 ? `${Math.floor(d / 60)} menit lalu` : d < 86400 ? `${Math.floor(d / 3600)} jam lalu` : `${Math.floor(d / 86400)} hari lalu`);

export default function RfidSecurityPanel({ whId, selectedEntity }) {
  const [incidents, setIncidents] = useState([]);
  const [incMeta, setIncMeta] = useState(null);   // FIX-5 — dulu 100 insiden dipotong diam-diam
  const [statusFilter, setStatusFilter] = useState("open");
  const [shrink, setShrink] = useState(null);
  const [health, setHealth] = useState(null);
  const [noteFor, setNoteFor] = useState(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");   // galat aksi (di jendela tindak lanjut)
  // FIX-8 (B1b UI-49/UI-50) — memuat ≠ "Tidak ada insiden"; galat/403 tidak tampil kosong.
  const [listSt, setListSt] = useState({ loading: true, error: null });

  // DS-T17 — `{quiet}` (sinyal `rfid`): tanpa spinner/banner galat; data lama tetap bila muat ulang diam gagal.
  const loadTurn = useLoadTurn();
  const load = async (opts) => {
    const turn = loadTurn(opts);
    if (!turn.quiet) { setListSt((x) => ({ ...x, loading: true })); setError(""); }
    try {
      const [i, s, h] = await Promise.all([
        axios.get(`${API}/rfid/incidents`, { params: { status: statusFilter || undefined, warehouse_id: whId || undefined } }),
        axios.get(`${API}/rfid/shrinkage-report`, { params: { days: 30 } }),
        axios.get(`${API}/rfid/device-health`),
      ]);
      if (!turn.current()) return;
      setIncidents(i.data.incidents || []); setShrink(s.data); setHealth(h.data);
      setIncMeta(i.data.total !== undefined ? { total: i.data.total, truncated: !!i.data.truncated,
        shown: (i.data.incidents || []).length, skip: 0 } : null);
      setListSt({ loading: false, error: null });
    } catch (e) {
      if (!turn.current() || turn.quiet) return;
      setListSt({ loading: false, error: e });
    } finally { turn.end(); }
  };
  useEffect(() => { load(); }, [whId, statusFilter, selectedEntity]); // eslint-disable-line
  // Ulasan akhir I1 — laporan susut = agregasi 30 hari (pemuat berat): jarak minimum 5 dtk antar-muat ulang sinyal.
  useRfidLive(RFID_TOPICS.security, load, { minIntervalMs: LIVE_HEAVY_MIN_MS });

  const act = async (inc, action) => {
    setBusy(true); setError("");
    try {
      await axios.post(`${API}/rfid/incidents/${inc.id}/${action}`, { note });
      setNoteFor(null); setNote(""); await load();
    } catch (e) { setError(apiErrorText(e, "Gagal menyimpan tindak lanjut")); } finally { setBusy(false); }
  };

  return (
    <div className="space-y-4" data-testid="rfid-security-panel">
      {shrink && (
        <MetricRow testId="rfid-shrinkage-stats" items={[
          { label: "Bacaan ditolak, 30 hari", value: formatQty(shrink.totals.red_reads), tone: "var(--kn-danger-text)" },
          { label: "Alarm belum selesai", value: formatQty(shrink.totals.incidents_open), tone: "var(--kn-warning-text)", onClick: () => setStatusFilter("open"), active: statusFilter === "open" },
          { label: "Roll bermasalah di gerbang", value: formatQty(shrink.totals.gate_exception_rolls) },
        ]} />
      )}

      <section className="space-y-2">
        <ListToolbar testId="rfid-inc-toolbar" count={listSt.loading ? "" : `${formatQty(incMeta?.total ?? incidents.length)} alarm`} actions={(
          <ExportMenu dataset="rfid_incidents" label="insiden-rfid" testId="rfid-inc-export"
            filters={[statusFilter && ["status", "eq", statusFilter], whId && ["warehouse_id", "eq", whId]]} sort={[{ key: "created_at", dir: "desc" }]} />
        )}>
          <FilterSelect testId="rfid-inc-filter" ariaLabel="Saring status alarm" value={statusFilter} onChange={setStatusFilter}
            options={[...Object.entries(STATUS).map(([key, [, label]]) => ({ key, label })), { key: "", label: "Semua alarm" }]} />
        </ListToolbar>
        <ListLimitNote meta={incMeta} noun="alarm" hint="tindak lanjuti yang terbaru dulu." testId="rfid-incidents-limit" />
        <ResponsiveTable testId="rfid-incident" rows={incidents} rowKey="id" rowTestId={(x) => `rfid-incident-${x.id}`} what="alarm" loading={listSt.loading && !incidents.length} error={listSt.error} onRetry={load}
          filtered={!!statusFilter} onReset={() => setStatusFilter("")} empty="Tidak ada alarm." columns={[
            { key: "roll_no", header: "Roll", render: (x) => <b>{x.roll_no || x.epc}</b> },
            { key: "product_name", header: "Barang", mobile: "subtitle", lebar: 230, render: (x) => x.product_name || "Tag tidak dikenal" },
            { key: "reason", header: "Sebab", wrap: true, mobileWrap: true, lebar: 280 },
            { key: "device_name", header: "Gerbang" },
            { key: "last_at", header: "Terakhir", render: (x) => <>{fmtTime(x.last_at)}{x.hits > 1 && <span className="block text-fs-12 text-kn-text-2">{x.hits} kali</span>}</> },
            { key: "status", header: "Keadaan", mobile: "badge", render: (x) => {
              const [c, l] = STATUS[x.status] || ["gray", x.status];
              const oleh = x.resolved_by || x.ack_by;
              return <><Pill color={c}>{l}</Pill>{x.severity === "high" && x.status !== "resolved" && <span className="block text-fs-12 text-kn-danger-text">Penting</span>}{oleh && <span className="block text-fs-12 text-kn-text-2">{oleh}</span>}</>;
            } },
          ]} actions={(x) => (x.status !== "resolved"
            ? <Button kecil testId={`rfid-inc-act-${x.id}`} disabled={busy} onClick={() => { setNoteFor(x); setNote(""); setError(""); }}>Tindak lanjuti</Button> : null)} />
      </section>

      <section className="space-y-2">
        <h3 className="text-fs-14 font-bold">Per gudang, 30 hari terakhir</h3>
        <ResponsiveTable testId="rfid-shrinkage-table" rows={shrink?.per_warehouse || []} rowKey={(r) => r.warehouse_id || "-"} what="ringkasan" loading={!shrink && listSt.loading} error={listSt.error} onRetry={load} empty="Belum ada data." columns={[
          { key: "warehouse_name", header: "Gudang", render: (r) => <b>{r.warehouse_name}</b> },
          { key: "red_reads", header: "Bacaan ditolak", align: "right" },
          { key: "incidents_open", header: "Alarm belum selesai", align: "right" },
          { key: "gate_exception_rolls", header: "Roll bermasalah", align: "right" },
        ]} />
      </section>

      <section className="space-y-2">
        <h3 className="text-fs-14 font-bold">Alat RFID{health?.stale_count ? `, ${health.stale_count} tidak melapor` : ""}</h3>
        <ResponsiveTable testId="rfid-device-health" rows={health?.devices || []} rowKey="id" what="alat" loading={!health && listSt.loading} error={listSt.error} onRetry={load}
          empty="Belum ada alat RFID. Daftarkan di Pengaturan, bagian Perangkat RFID." columns={[
            { key: "name", header: "Alat", render: (d) => <b>{d.name}</b> },
            { key: "code", header: "Kode", mobile: "subtitle" },
            { key: "heartbeat_age_sec", header: "Terakhir melapor", render: (d) => umur(d.heartbeat_age_sec) },
            { key: "status", header: "Keadaan", mobile: "badge", render: (d) => <Pill color={(HEALTH[d.effective_status] || ["gray"])[0]}>{(HEALTH[d.effective_status] || [])[1] || d.effective_status}</Pill> },
          ]} />
      </section>

      {noteFor && (
        <FormModal open size="sm" onClose={() => setNoteFor(null)} title={`Tindak lanjut ${noteFor.roll_no || noteFor.epc || ""}`} subtitle={noteFor.reason || ""} testId="rfid-inc-actions" busy={busy} error={error}
          footer={({ tutup }) => (
            <>
              <Button onClick={tutup} disabled={busy}>Batal</Button>
              {noteFor.status === "open" && <Button testId={`rfid-inc-ack-${noteFor.id}`} disabled={busy} onClick={() => act(noteFor, "acknowledge")}>Sedang ditindak</Button>}
              <Button jenis="utama" testId={`rfid-inc-resolve-${noteFor.id}`} sibuk={busy} onClick={() => act(noteFor, "resolve")}>Selesaikan</Button>
            </>
          )}>
          <label className="block"><span className="field-label">Catatan</span>
            <textarea data-testid={`rfid-inc-note-${noteFor.id}`} className="field w-full" rows={3} value={note} onChange={(e) => setNote(e.target.value)} />
          </label>
        </FormModal>
      )}
    </div>
  );
}
