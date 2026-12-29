/** Lokasi RFID: tempat terakhir tiap tag terbaca, dibandingkan dengan rak yang tercatat. */
import { useEffect, useMemo, useState } from "react";
import { MapPin } from "lucide-react";
import ExportMenu from "../../components/ExportMenu";   // FIX-4: tombol baku Unduh (Excel/CSV, Pusat Export)
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import ListToolbar from "../../components/ListToolbar";
import MetricRow from "../../components/MetricRow";
import ResponsiveTable from "../../components/ResponsiveTable";
import RowMenu from "../../components/RowMenu";
import SearchInput from "../../components/SearchInput";
import SaringanGudang from "../../components/SaringanGudang";
import SaringanPt from "../../components/SaringanPt";
import { useAppNav } from "../../context/AppNavContext";
import usePagedRows from "../../hooks/usePagedRows";
import { LIVE_HEAVY_MIN_MS } from "../../hooks/useLive";
import { liveLimit, useLoadTurn } from "../../hooks/useLiveList";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";
import { notifySuccess } from "../../utils/feedback";
import { formatQty } from "../../utils/formatters";
import ListLimitNote from "../wms/ListLimitNote";   // FIX-7 (B3b LST-01)
import { useTunda } from "../mobile/bersama/bagian";
import { fmtTime, Pill, RfidHeader, useWarehouses } from "./rfidShared";
import { RFID_TOPICS, useRfidLive } from "./useRfidLive";   // DS-T17: data seketika

const KEADAAN = { tracked: ["green", "Terlacak"], unseen: ["gray", "Belum terbaca"], drift: ["red", "Beda gudang"] };

export default function RfidLocationsView({ currentUser, selectedEntity }) {
  const { whId, setWhId, whOpts } = useWarehouses();
  const nav = useAppNav();
  const [items, setItems] = useState([]);
  const [locMeta, setLocMeta] = useState(null);   // FIX-7 — jumlah sungguhan tag aktif di cakupan
  const [moreBusy, setMoreBusy] = useState(false);
  const [keadaan, setKeadaan] = useState("");   // saringan keadaan lokasi; "" = semua
  const [simBuka, setSimBuka] = useState(false);
  const tampil = useMemo(() => (keadaan ? items.filter((i) => i.state === keadaan) : items), [items, keadaan]);
  const [q, setQ] = useState("");
  const cari = useTunda(q.trim());      // disaring server di semua tag, bukan di yang kebetulan sudah dimuat
  const hal = usePagedRows(tampil, { pageSize: 25, testId: "rfid-loc-pager" });
  const [readers, setReaders] = useState([]);
  const [simMode, setSimMode] = useState(false);
  const [readerId, setReaderId] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [simError, setSimError] = useState("");

  // DS-T17 — `{quiet}` (sinyal `rfid`): tanpa spinner/banner galat; daftar yang sudah diperpanjang "Muat berikutnya"
  // dimuat ulang sepanjang itu (maks. 2.000); pilihan pembaca tidak diubah.
  const loadTurn = useLoadTurn();
  const load = async (opts) => {
    const turn = loadTurn(opts);
    if (!turn.quiet) { setLoading(true); setError(null); }
    try {
      const params = whId ? { warehouse_id: whId } : {};
      const [l, d] = await Promise.all([
        axios.get(`${API}/rfid/locations`, { params: { ...params, ...(cari ? { q: cari } : {}), ...(turn.quiet ? liveLimit(items.length, 1000, 2000) : {}) } }),
        axios.get(`${API}/rfid/devices`, { params }),
      ]);
      if (!turn.current()) return;
      setItems(l.data.items || []);
      setLocMeta(l.data.total !== undefined ? { total: l.data.total, truncated: !!l.data.truncated,
        shown: (l.data.items || []).length, skip: 0 } : null);
      setSimMode(!!d.data.rfid_simulation);   // FIX-3a (FRM-13) — simulasi pindai area hanya di mode simulasi RFID
      const rdrs = (d.data.devices || []).filter((x) => x.type !== "gate");
      setReaders(rdrs);
      if (rdrs.length && !rdrs.find((r) => r.id === readerId)) setReaderId(rdrs[0].id);
    } catch (e) {
      if (!turn.current() || turn.quiet) return;
      setError(e);
    } finally { if (turn.end()) setLoading(false); }
  };
  useEffect(() => { hal.setPage(1); load(); }, [whId, selectedEntity, cari]); // eslint-disable-line
  useRfidLive(RFID_TOPICS.locations, load, { minIntervalMs: LIVE_HEAVY_MIN_MS });   // ulasan akhir I1 — ≤ 2.000 baris

  const loadMore = async () => {   // FIX-7 (B3b LST-01) — dulu 1.000 tag tanpa tanda
    setMoreBusy(true);
    try {
      const l = await axios.get(`${API}/rfid/locations`, { params: { ...(whId ? { warehouse_id: whId } : {}), ...(cari ? { q: cari } : {}), skip: items.length } });
      const seen = new Set(items.map((i) => i.tag_id));
      const next = [...items, ...(l.data.items || []).filter((i) => !seen.has(i.tag_id))];
      setItems(next);
      setLocMeta({ total: l.data.total, truncated: next.length < l.data.total, shown: next.length, skip: 0 });
    } catch (e) { setError(e); } finally { setMoreBusy(false); }
  };

  const sweep = async () => {
    setBusy(true); setSimError("");
    try {
      const r = await axios.post(`${API}/rfid/reader/scan`, { device_id: readerId });
      notifySuccess("Pindai selesai", `${r.data.scanned} tag terbaca.`);
      setSimBuka(false); await load();
    } catch (e) { setSimError(apiErrorText(e, "Gagal memindai area")); } finally { setBusy(false); }
  };

  const counts = useMemo(() => ({
    tracked: items.filter((i) => i.state === "tracked").length,
    unseen: items.filter((i) => i.state === "unseen").length,
    drift: items.filter((i) => i.state === "drift").length,
  }), [items]);
  const readerOpts = readers.map((r) => ({ value: r.id, label: [r.code, r.location, r.warehouse_name].filter(Boolean).join(", ") }));
  const pilih = (k) => () => setKeadaan((v) => (v === k ? "" : k));
  const termuat = locMeta?.truncated ? `Dari ${formatQty(items.length)} tag yang dimuat` : "";

  return (
    <div data-testid="rfid-locations-view" className="space-y-3">
      <RfidHeader icon={MapPin} title="Lokasi RFID" subtitle="Tempat terakhir tiap tag terbaca, dibandingkan dengan rak yang tercatat." />

      <MetricRow testId="rfid-loc-kpi" items={[
        { label: "Semua tag", value: loading ? "…" : formatQty(locMeta?.total ?? items.length), active: !keadaan, onClick: () => setKeadaan(""), testId: "rfid-loc-total" },
        { label: "Terlacak", value: loading ? "…" : formatQty(counts.tracked), hint: termuat, active: keadaan === "tracked", onClick: pilih("tracked"), testId: "rfid-loc-tracked" },
        { label: "Belum terbaca", value: loading ? "…" : formatQty(counts.unseen), hint: termuat, active: keadaan === "unseen", onClick: pilih("unseen"), testId: "rfid-loc-unseen" },
        { label: "Beda gudang", value: loading ? "…" : formatQty(counts.drift), hint: termuat, tone: counts.drift ? "var(--kn-danger-text)" : undefined, active: keadaan === "drift", onClick: pilih("drift"), testId: "rfid-loc-drift" },
      ]} />

      <ListToolbar testId="rfid-loc-toolbar" count={loading ? "" : `${formatQty(keadaan ? tampil.length : locMeta?.total ?? items.length)} tag`} actions={(
        <>
          <ExportMenu dataset="rfid_tags" label="lokasi-tag-rfid" testId="rfid-loc-export" search={q}
            filters={[whId && ["warehouse_id", "eq", whId]]} sort={[{ key: "last_seen_at", dir: "desc" }]} />
          <RowMenu teks="Lainnya" testId="rfid-loc-menu" items={[
            { key: "opname", label: "Opname dengan sapu RFID", testId: "rfid-loc-opname-link",
              onClick: () => nav.go("operations", { tab: "cycle", preset: { tab: "cycle", method: "rfid", warehouse: whId } }) },
            nav.canOpen("settings-devices") && { key: "alat", label: "Atur perangkat RFID", testId: "rfid-loc-devices-link", onClick: () => nav.go("settings-devices", { preset: { tab: "rfid" } }) },
            // FIX-3a (FRM-13): simulasi hanya ada saat mode simulasi RFID aktif
            simMode && { key: "sim", label: "Simulasikan pindai area", testId: "rfid-loc-sim-open", disabled: !readers.length,
              title: readers.length ? "" : "Belum ada pembaca tetap di gudang ini.", onClick: () => { setSimError(""); setSimBuka(true); } },
          ]} />
        </>
      )}>
        <SaringanGudang testId="rfid-loc-wh" value={whId} onChange={setWhId} options={whOpts} />
        <SearchInput value={q} onChange={setQ} placeholder="Cari kode tag, barang, roll, atau rak" testId="rfid-loc-search" />
        <SaringanPt />
      </ListToolbar>
      <ListLimitNote meta={locMeta} noun="tag" onMore={loadMore} loading={moreBusy} hint={keadaan ? "keadaannya disaring dari tag yang sudah dimuat." : ""} testId="rfid-loc-limit" />
      <ResponsiveTable testId="rfid-loc-table" rows={hal.pageRows} rowKey="tag_id" rowTestId={(i) => `rfid-loc-row-${i.tag_id}`} what="lokasi tag" loading={loading} error={error} onRetry={load}
        filtered={!!(cari || keadaan)} onReset={() => { setQ(""); setKeadaan(""); }} footer={tampil.length > 25 ? hal.pager : null}
        empty="Belum ada tag. Pasang tag ke roll di menu Tag RFID dulu." columns={[
          { key: "roll_no", header: "Roll", render: (i) => <b>{i.roll_no || "Tanpa roll"}</b> },
          { key: "product_name", header: "Barang", mobile: "subtitle", lebar: 260, render: (i) => i.product_name || i.sku },
          { key: "bin", header: "Bin tercatat", render: (i) => i.assigned_bin_code || <span className="text-kn-text-2">Belum ditempatkan</span> },
          { key: "where", header: "Terakhir terbaca di", render: (i) => (i.last_seen_at ? i.last_seen_location || "Tempat tidak diketahui" : null) },
          { key: "last_seen_at", header: "Waktu", render: (i) => (i.last_seen_at ? fmtTime(i.last_seen_at) : null) },
          { key: "epc", header: "Kode tag", priority: 9, lebar: 230, render: (i) => <span className="font-mono">{i.epc}</span> },
          { key: "state", header: "Keadaan", mobile: "badge", render: (i) => <Pill color={(KEADAAN[i.state] || ["gray"])[0]}>{(KEADAAN[i.state] || [])[1] || i.state_label}</Pill> },
        ]} />

      {simBuka && (
        <FormModal open onClose={() => setSimBuka(false)} size="sm" testId="rfid-loc-sim" title="Simulasikan pindai area" subtitle="Hanya ada saat mode simulasi RFID aktif."
          onSubmit={sweep} submitLabel="Pindai" submitTestId="rfid-loc-sweep" submitDisabled={!readerId} busy={busy} error={simError}>
          <label className="block"><span className="field-label">Pembaca</span>
            <KNSelect data-testid="rfid-loc-reader" value={readerId} onValueChange={setReaderId} options={readerOpts} className="field w-full" placeholder="Pilih pembaca" />
          </label>
        </FormModal>
      )}
    </div>
  );
}
