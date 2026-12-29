/** Monitor Gerbang: kegiatan nyata di atas (hasil langsung, bacaan, rombongan yang lewat); simulasi di paling bawah. */
import { useEffect, useRef, useState } from "react";
import { Maximize2, Radio, ScanLine, Volume2, VolumeX, X } from "lucide-react";
import Button from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import KNSelect from "../../components/KNSelect";
import ListToolbar from "../../components/ListToolbar";
import MetricRow from "../../components/MetricRow";
import PageTabs from "../../components/PageTabs";
import ResponsiveTable from "../../components/ResponsiveTable";
import RowMenu from "../../components/RowMenu";
import StatusBadge from "../../components/StatusBadge";
import SearchInput from "../../components/SearchInput";
import SaringanGudang from "../../components/SaringanGudang";
import SaringanPt from "../../components/SaringanPt";
import useListSearch from "../../hooks/useListSearch";
import axios, { API } from "../../services/apiClient";
import { useEscapeClose } from "../../utils/escapeLayers";
import { useZLapis } from "../../utils/lapisan";
import { formatQty } from "../../utils/formatters";
import { isSirenMuted, playSiren, setSirenMuted } from "../../utils/sirenAlarm";
import GateLiveVerdict, { useGateStatus } from "./GateLiveVerdict";
import GatePassageHistory, { barisDokumen } from "./GatePassageHistory";
import GateReviewQueue from "./GateReviewQueue";
import RfidSecurityPanel from "./RfidSecurityPanel";
import { fmtTime, NADA_HASIL, RfidHeader, useWarehouses } from "./rfidShared";
import U300Operations from "./U300Operations";
import usePolling from "./usePolling";
import { RFID_TOPICS, useRfidLive } from "./useRfidLive";   // DS-T17: data seketika

const HASIL = { green: "Lolos", red: "Ditahan", yellow: "Perlu diperiksa" };
// I6 (review sisi ERP 10 Des 2026) — reader gate V2 boleh terdaftar sebagai `gate` ATAU `fixed_reader` (server menerima
// keduanya untuk jalur U300); dulu hanya `gate` yang tampil sehingga U300 `fixed_reader` hilang dari monitor/kios/antrean.
// `fixed_reader` protokol lama = pembaca ZONA/area (bukan gerbang) → tetap disembunyikan; `protocol: "v2"` hanya
// terpasang lewat terbit profil V2 (gate/fixed_reader saja), jadi U300 tampil begitu profil pertamanya terbit.
export const isGateDevice = (d) => d?.type === "gate" || d?.protocol === "v2";
const directionLabel = (d) => (d.direction === "in" ? "masuk" : d.direction === "out" ? "keluar" : "arah sesuai profil");

export default function RfidGateMonitorView({ currentUser, selectedEntity }) {
  const { whId, setWhId, whOpts } = useWarehouses();
  const [devices, setDevices] = useState([]);
  const [gateId, setGateId] = useState("");
  const [tags, setTags] = useState([]);
  const [rollId, setRollId] = useState("");
  const [reads, setReads] = useState([]);
  const srch = useListSearch(reads, null, { testId: "rfid-reads" });
  const [summary, setSummary] = useState(null);
  const [lastResult, setLastResult] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [tab, setTab] = useState("monitor");
  const [live, setLive] = useState(false);
  // Sirine gate MERAH — baseline per gudang supaya ganti gudang tidak ikut meraung.
  const [sirenMuted, setSirenMutedState] = useState(isSirenMuted());
  const seenRed = useRef(null);
  useEffect(() => { seenRed.current = null; }, [whId]);
  useEffect(() => {
    if (loading) return; // tunggu muatan pertama — baca MERAH historis bukan alarm baru
    const redIds = reads.filter((r) => r.result === "red").map((r) => r.id);
    if (seenRed.current === null) { seenRed.current = new Set(redIds); return; }
    const fresh = redIds.filter((id) => !seenRed.current.has(id));
    fresh.forEach((id) => seenRed.current.add(id));
    if (fresh.length) playSiren();
  }, [reads, loading]);
  const toggleSiren = () => {
    const next = !sirenMuted;
    setSirenMuted(next);
    setSirenMutedState(next);
    if (!next) playSiren(1); // umpan balik singkat saat menyalakan
  };

  // Kiosk layar penuh — dipasang di layar dekat gate; MERAH berkedip + sirine.
  const [kiosk, setKiosk] = useState(false);
  const openKiosk = () => {
    setKiosk(true);
    setLive(true); // kiosk tanpa polling = layar mati rasa
    try { document.documentElement.requestFullscreen?.(); } catch { /* opsional */ }
  };
  const closeKiosk = () => {
    setKiosk(false);
    try { if (document.fullscreenElement) document.exitFullscreen?.(); } catch { /* opsional */ }
  };
  // Esc menutup kiosk lewat tumpukan lapisan (INV-UI-10): pemilih gudang di dalam
  // kiosk menutup dirinya saja, kiosk tetap terbuka.
  useEscapeClose(kiosk, closeKiosk);
  const zKiosk = useZLapis(kiosk);
  useEffect(() => {
    if (!kiosk) return;
    // Esc pada mode fullscreen ditelan browser → sinkron lewat fullscreenchange.
    const onFs = () => { if (!document.fullscreenElement) setKiosk(false); };
    document.addEventListener("fullscreenchange", onFs);
    return () => document.removeEventListener("fullscreenchange", onFs);
  }, [kiosk]);

  const loadReads = async () => {   // polling senyap: galat dilempar ke usePolling (mundur bertahap), tanpa banner
    const params = whId ? { warehouse_id: whId } : {};
    const [r, s] = await Promise.all([
      axios.get(`${API}/rfid/reads`, { params: { ...params, read_type: "gate", ...(gateId ? { device_id: gateId } : {}), limit: 25 } }),
      axios.get(`${API}/rfid/summary`, { params }),
    ]);
    setReads(r.data.reads || []);
    setSummary(s.data);
  };

  // PREP-H — berhenti saat tab tersembunyi, mundur bertahap (s.d. 60 dtk) saat galat; langsung segar saat terlihat.
  usePolling(loadReads, { intervalMs: 4000, maxMs: 60000, enabled: live, immediate: false }, [whId, gateId]);

  // DS-T17 — sinyal `rfid`: HANYA pemuat ringan (bacaan + ringkasan), bukan muat penuh (`/rfid/tags` berat); polling 4 dtk
  // tetap jaring pengaman. Galat dibuang (daftar lama tetap).
  useRfidLive(RFID_TOPICS.gate, () => loadReads().catch(() => {}), { enabled: !loading });

  const load = async () => {
    setLoading(true); setError(null);
    try {
      const params = whId ? { warehouse_id: whId } : {};
      const [d, t, r, s] = await Promise.all([
        axios.get(`${API}/rfid/devices`, { params }),
        axios.get(`${API}/rfid/tags`, { params: { ...params, status: "active" } }),
        axios.get(`${API}/rfid/reads`, { params: { ...params, read_type: "gate", limit: 25 } }),
        axios.get(`${API}/rfid/summary`, { params }),
      ]);
      const gates = (d.data.devices || []).filter(isGateDevice);
      setDevices(gates); setTags(t.data.tags || []); setSummary(s.data);
      setReads(r.data.reads || []);
      if (gates.length && !gates.find((g) => g.id === gateId)) setGateId(gates[0].id);
      if (!gates.length) { setGateId(""); setLive(false); }   // gudang tanpa gerbang: jangan tinggalkan gerbang gudang lain
    } catch (e) { setError(e); }
    finally { setLoading(false); }
  };
  useEffect(() => { load(); }, [whId, selectedEntity]); // eslint-disable-line

  const simulate = async () => {
    if (!gateId || !rollId) { setError("Pilih gerbang dan roll dulu."); return; }
    setBusy(true); setError(null); setLastResult(null);
    try {
      const r = await axios.post(`${API}/rfid/gate/simulate`, { device_id: gateId, roll_id: rollId });
      setLastResult(r.data);
      await load(); gateStatus.reload();
    } catch (e) { setError(e); } finally { setBusy(false); }
  };

  const gateOpts = devices.map((d) => ({ value: d.id, label: `${d.name || d.code}, ${directionLabel(d)}${d.warehouse_name ? `, ${d.warehouse_name}` : ""}` }));
  const rollOpts = tags.map((t) => ({ value: t.roll_id, label: [t.roll_no, t.product_name || t.sku].filter(Boolean).join(", ") }));
  const gate = devices.find((d) => d.id === gateId);
  const noGate = devices.length === 0;
  const NO_GATE_REASON = "Belum ada gerbang di gudang ini. Daftarkan di Pengaturan, bagian Perangkat RFID.";
  const gateStatus = useGateStatus(gateId, live || kiosk, undefined, gate?.protocol);

  return (
    <div data-testid="rfid-gate-view" className="space-y-4">
      {kiosk && (
        <div data-testid="rfid-gate-kiosk-full" className="fixed inset-0" style={{ zIndex: zKiosk }}>
          <button data-testid="rfid-kiosk-close" onClick={closeKiosk} aria-label="Keluar layar penuh"
            className="absolute right-5 top-5 z-10 rounded-full bg-black/25 p-2.5 text-white hover:bg-black/40">
            <X size={22} />
          </button>
          <GateLiveVerdict gate={gate} status={gateStatus} big />
          <p className="absolute bottom-5 w-full text-center text-fs-13 text-white opacity-80">Tekan Esc untuk keluar. Sirene {sirenMuted ? "mati" : "menyala"}.</p>
        </div>
      )}
      <RfidHeader testId="rfid-gate-header" title="Monitor Gerbang" subtitle="Hijau berarti sah, kuning perlu diperiksa tetapi barang boleh jalan, merah ditahan.">
        <SaringanGudang testId="rfid-gate-wh" value={whId} onChange={setWhId} options={whOpts} />
        {devices.length > 0 && <KNSelect data-testid="rfid-gate-select" value={gateId} onValueChange={setGateId} options={gateOpts} className="field !w-[260px] max-sm:!w-[calc(100vw-2rem)]" placeholder="Pilih gerbang" aria-label="Gerbang" />}
        <Button icon={Radio} testId="rfid-gate-live" jenis={live ? "bahaya" : "biasa"} aria-pressed={live} onClick={() => setLive((v) => !v)} disabled={!loading && noGate} title={!loading && noGate ? NO_GATE_REASON : undefined}>
          {live ? "Berhenti memantau" : "Pantau langsung"}</Button>
        <RowMenu teks="Lainnya" testId="rfid-gate-menu" items={[
          { key: "penuh", label: "Layar penuh di dekat gerbang", icon: Maximize2, testId: "rfid-gate-kiosk-btn", disabled: !loading && noGate, title: !loading && noGate ? NO_GATE_REASON : "", onClick: openKiosk },
          { key: "sirene", label: sirenMuted ? "Nyalakan sirene" : "Matikan sirene", icon: sirenMuted ? Volume2 : VolumeX, testId: "rfid-siren-toggle", onClick: toggleSiren },
        ]} />
      </RfidHeader>

      {error && <ErrorNotice message={error} onRetry={load} />}

      {/* Fase 4 · R3 (L-01/L-02): tab baku; testid `gate-tab-*` tetap. */}
      <PageTabs value={tab} onChange={setTab} testId="gate-tab" ariaLabel="Monitor gerbang"
        tabs={[{ key: "monitor", label: "Kegiatan" }, { key: "review", label: "Antrean periksa" }, { key: "security", label: "Alarm" }, { key: "ops", label: "Kesehatan & dokumen" }]} />

      {tab === "review" && <GateReviewQueue whId={whId} devices={devices} />}
      {/* FIX-1 (K-B1-07): operasional gerbang untuk Admin Gudang dan manajer; aksinya tetap dijaga izin server. */}
      {tab === "ops" && (
        <div className="space-y-3" data-testid="gate-ops">
          {gate ? <U300Operations device={gate} isAdmin={currentUser?.role === "admin"} />
            : <EmptyState kind={loading ? "loading" : "empty"} what="gerbang" title={loading ? undefined : NO_GATE_REASON} testId="gate-ops-none" compact />}
        </div>
      )}
      {tab === "security" && <RfidSecurityPanel whId={whId} selectedEntity={selectedEntity} />}
      {tab === "monitor" && (
        <>
          {!loading && noGate && <EmptyState kind="empty" what="gerbang" title={NO_GATE_REASON} testId="rfid-gate-none" compact />}
          {live && gateId && <GateLiveVerdict gate={gate} status={gateStatus} />}
          <MetricRow testId="rfid-gate-kpi" items={[
            { label: "Gerbang hidup", value: loading ? "…" : `${devices.filter((d) => d.status === "online").length} dari ${devices.length}` },
            { label: "Bacaan hari ini", value: loading ? "…" : formatQty(summary?.reads_today ?? 0) },
            { label: "Ditahan hari ini", value: loading ? "…" : formatQty(summary?.alerts_today ?? 0), tone: "var(--kn-danger-text)", onClick: () => setTab("security"), testId: "rfid-gate-alerts" },
            { label: "Tag aktif", value: loading ? "…" : formatQty(summary?.tags_active ?? 0) },
          ]} />

          <section className="space-y-2">
            <ListToolbar testId="rfid-reads-toolbar" count={loading ? "" : `${srch.shown.length} bacaan terakhir`}>
              <h3 className="text-fs-14 font-bold">Bacaan terbaru</h3>
              <SearchInput value={srch.q} onChange={srch.setQ} placeholder="Cari roll, barang, atau gerbang" testId="rfid-reads-search" />
              <SaringanPt />
            </ListToolbar>
            <ResponsiveTable testId="rfid-reads" rows={srch.pageRows} rowKey="id" rowTestId={(r) => `rfid-read-${r.id}`} footer={srch.pager} what="bacaan" loading={loading} filtered={!!srch.q} onReset={() => srch.setQ("")}
              empty="Belum ada barang yang lewat gerbang." columns={[
                { key: "timestamp", header: "Waktu", render: (r) => fmtTime(r.timestamp) },
                { key: "result", header: "Hasil", mobile: "badge", render: (r) => <StatusBadge tone={NADA_HASIL[r.result] || "info"} label={HASIL[r.result] || "Info"} /> },
                { key: "roll_no", header: "Roll", mobile: "title", render: (r) => <b>{r.roll_no || "Tag tidak dikenal"}</b> },
                { key: "product_name", header: "Barang", mobile: "subtitle", lebar: 170 },
                { key: "dokumen", header: "Dokumen", wrap: true, mobileWrap: true, lebar: 190, render: (r) => barisDokumen(r.movement?.dokumen || r.movement?.number) },
                { key: "device_name", header: "Gerbang", lebar: 150, tetap: true },
                { key: "action", header: "Tindakan", wrap: true, mobileWrap: true, lebar: 260, render: (r) => (r.action ? <span className={`block sm:min-w-[170px] ${r.result === "red" ? "text-kn-danger-text" : ""}`.trim()}>{r.action}</span> : null) },
              ]} />
          </section>

          <GatePassageHistory gateId={gateId} whId={whId} refreshKey={`${lastResult?.id || ""}-${gateStatus.data?.passage?.acknowledged_at || ""}-${gateStatus.data?.passage?.red_count || 0}`} />

          {devices.length > 0 && (
            <section className="space-y-3 border-t border-kn-divider pt-4" data-testid="rfid-gate-sim">
              <h3 className="text-fs-14 font-bold">Simulasi pembacaan</h3>
              <div className="flex flex-wrap items-end gap-3">
                <label className="block w-full max-w-md"><span className="field-label">Roll yang lewat {gate ? gate.code : "gerbang"}</span>
                  <KNSelect data-testid="rfid-gate-roll" value={rollId} onValueChange={setRollId} options={rollOpts} className="field w-full" placeholder="Pilih roll bertag" searchable /></label>
                <Button icon={ScanLine} testId="rfid-gate-simulate" disabled={!gateId || !rollId} sibuk={busy} onClick={simulate}>Coba baca</Button>
              </div>
              {gate && gate.status !== "online" && <p className="text-fs-13 text-kn-danger-text">Gerbang ini sedang mati. Nyalakan di Pengaturan, bagian Perangkat RFID.</p>}
              {lastResult && (
                <div data-testid="rfid-gate-result" className="space-y-1 text-fs-13">
                  <p className="flex flex-wrap items-center gap-2"><StatusBadge tone={NADA_HASIL[lastResult.result] || "info"} label={HASIL[lastResult.result] || "Info"} />
                    <b>{lastResult.roll_no}</b> {lastResult.product_name}, {fmtTime(lastResult.timestamp)}</p>
                  {lastResult.action && <p data-testid="rfid-gate-result-action"><b>Tindakan:</b> {lastResult.action}</p>}
                  <p className="text-kn-text-2">{lastResult.reason}{lastResult.code && <span className="ml-1 font-mono text-fs-12" data-testid="rfid-gate-result-code">[{lastResult.code}]</span>}{lastResult.duplicate && " Pembacaan berulang, bukan kejadian baru."}</p>
                </div>
              )}
            </section>
          )}
        </>
      )}
    </div>
  );
}
