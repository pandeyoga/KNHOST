import { useEffect, useRef, useState } from "react";
import { Cpu, RefreshCw, ScanLine, ShieldCheck, ShieldAlert, ArrowLeftRight, Radio, Volume2, VolumeX, Maximize2, X } from "lucide-react";
import KNSelect from "../../components/KNSelect";
import ErrorNotice from "../../components/ErrorNotice";
import useListSearch from "@/hooks/useListSearch";
import { useEscapeClose } from "../../utils/escapeLayers";
import axios, { API } from "../../services/apiClient";
import { playSiren, isSirenMuted, setSirenMuted } from "../../utils/sirenAlarm";
import { Stat, EmptyBox, Pill, SectionCard, RfidHeader, fmtTime, resultColor, useWarehouses } from "./rfidShared";
import PageTabs from "../../components/PageTabs";
import RfidSecurityPanel from "./RfidSecurityPanel";
import GateLiveVerdict, { useGateStatus } from "./GateLiveVerdict";
import GatePassageHistory from "./GatePassageHistory";
import GateReviewQueue from "./GateReviewQueue";
import U300Operations from "./U300Operations";
import usePolling from "./usePolling";
import { RFID_TOPICS, useRfidLive } from "./useRfidLive";   // DS-T17 — data seketika

// I6 (review sisi ERP 10 Des 2026) — reader gate V2 boleh terdaftar sebagai `gate` ATAU `fixed_reader` (server menerima
// keduanya untuk jalur U300); dulu hanya `gate` yang tampil sehingga U300 `fixed_reader` hilang dari monitor/kios/antrean.
// `fixed_reader` protokol lama = pembaca ZONA/area (bukan gerbang) → tetap disembunyikan; `protocol: "v2"` hanya
// terpasang lewat terbit profil V2 (gate/fixed_reader saja), jadi U300 tampil begitu profil pertamanya terbit.
export const isGateDevice = (d) => d?.type === "gate" || d?.protocol === "v2";
const directionLabel = (d) => (d.direction === "in" ? "MASUK" : d.direction === "out" ? "KELUAR" : "ARAH SESUAI PROFIL");

export default function RfidGateMonitorView({ currentUser, selectedEntity }) {
  const { whId, setWhId, whOpts } = useWarehouses();
  const [devices, setDevices] = useState([]);
  const [gateId, setGateId] = useState("");
  const [tags, setTags] = useState([]);
  const [rollId, setRollId] = useState("");
  const [reads, setReads] = useState([]);
  const srch = useListSearch(reads, null, { testId: "rfid-reads", placeholder: "Cari EPC / roll / gate / hasil…" });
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
    } catch (e) { setError(e.response?.data?.detail || e.message || "Gagal memuat gate monitor"); }
    finally { setLoading(false); }
  };
  useEffect(() => { load(); }, [whId, selectedEntity]); // eslint-disable-line

  const simulate = async () => {
    if (!gateId || !rollId) { setError("Pilih gate & roll dulu"); return; }
    setBusy(true); setError(null); setLastResult(null);
    try {
      const r = await axios.post(`${API}/rfid/gate/simulate`, { device_id: gateId, roll_id: rollId });
      setLastResult(r.data);
      await load(); gateStatus.reload();
    } catch (e) { setError(e.response?.data?.detail || "Gagal simulasi gate"); } finally { setBusy(false); }
  };

  const gateOpts = devices.map((d) => ({ value: d.id, label: `${d.code} · ${directionLabel(d)} · ${d.warehouse_name || ""}` }));
  const rollOpts = tags.map((t) => ({ value: t.roll_id, label: `${t.roll_no} · ${t.sku || "—"} · ${t.epc}` }));
  const gate = devices.find((d) => d.id === gateId);
  const noGate = devices.length === 0;
  const NO_GATE_REASON = "Belum ada gerbang di gudang ini — daftarkan di Pengaturan › Sistem › Perangkat RFID.";
  const gateStatus = useGateStatus(gateId, live || kiosk, undefined, gate?.protocol);

  return (
    <div data-testid="rfid-gate-view" className="space-y-4">
      {kiosk && (
        <div data-testid="rfid-gate-kiosk-full" className="fixed inset-0 z-[100]">
          <button data-testid="rfid-kiosk-close" onClick={closeKiosk} aria-label="Keluar kiosk"
            className="absolute right-5 top-5 z-10 rounded-full bg-black/25 p-2.5 text-white hover:bg-black/40">
            <X size={22} />
          </button>
          <GateLiveVerdict gate={gate} status={gateStatus} big />
          <p className="absolute bottom-5 w-full text-center text-[13px] text-white opacity-60">Tekan Esc atau ✕ untuk keluar · sirene {sirenMuted ? "mati" : "nyala"}</p>
        </div>
      )}
      <RfidHeader icon={Cpu} testId="rfid-gate-header" title="Monitor Gerbang" subtitle="Simulasikan pembacaan tag di gerbang. Sistem memvalidasi HIJAU (sah) / KUNING (perlu diperiksa, barang jalan) / MERAH (tak sah).">
        <KNSelect data-testid="rfid-gate-wh" value={whId} onValueChange={setWhId} options={whOpts}
          className="field !py-1 !px-2 text-[12px] w-auto" placeholder="Gudang" />
        <button data-testid="rfid-siren-toggle" onClick={toggleSiren}
          title={sirenMuted ? "Sirene dimatikan — klik untuk menyalakan" : "Sirene berbunyi saat gerbang MERAH — klik untuk mematikan"}
          className={`flex items-center gap-1 rounded-lg px-3 py-1.5 text-[12px] font-semibold ${
            sirenMuted ? "border border-[#EFF0F2] bg-white text-[#6B6B73] hover:bg-[#F5F5F7]" : "border border-[#BDE5CC] bg-[#E6F6EC] text-[#1B7F4B]"}`}>
          {sirenMuted ? <VolumeX size={14} /> : <Volume2 size={14} />} Sirene {sirenMuted ? "mati" : "nyala"}
        </button>
        {/* UAT 24 Okt (audit UI tahap 2) — tanpa gerbang, Pantau langsung & Layar penuh dulu menyala dan menampilkan
            alarm "TIDAK TERHUBUNG — TAHAN". Kini nonaktif dengan alasan. */}
        <button data-testid="rfid-gate-live" onClick={() => setLive((v) => !v)} disabled={!loading && noGate}
          title={!loading && noGate ? NO_GATE_REASON : undefined}
          className={`flex items-center gap-1 rounded-lg px-3 py-1.5 text-[12px] font-semibold disabled:opacity-40 ${
            live ? "bg-[#C0341D] text-white" : "border border-[#EFF0F2] bg-white hover:bg-[#F5F5F7]"}`}>
          <Radio size={14} className={live ? "animate-pulse" : ""} /> {live ? "LANGSUNG ●" : "Pantau langsung"}
        </button>
        <button type="button" data-testid="rfid-gate-kiosk-btn" onClick={openKiosk} disabled={!loading && noGate}
          title={!loading && noGate ? NO_GATE_REASON : "Layar penuh untuk dipasang dekat gerbang — MERAH berkedip bersama sirene"}
          className="secondary-button disabled:opacity-40">
          <Maximize2 size={14} /> Layar penuh
        </button>
        <button type="button" data-testid="rfid-gate-refresh" onClick={load} className="secondary-button">
          <RefreshCw size={14} className={loading ? "animate-spin" : ""} /> Muat ulang
        </button>
      </RfidHeader>

      {error && <ErrorNotice message={error} onRetry={load} />}

      {/* Fase 4 · R3 (L-01/L-02) — tab buatan sendiri (TabBtn) → PageTabs baku; testid `gate-tab-*` tetap. */}
      <PageTabs value={tab} onChange={setTab} testId="gate-tab" ariaLabel="Monitor gerbang"
        tabs={[{ key: "monitor", label: "Monitor Gate" }, { key: "review", label: "Antrean periksa" },
          { key: "security", label: "Alarm & Keamanan" }, { key: "ops", label: "Operasional Gate" }]} />

      {tab === "review" && <GateReviewQueue whId={whId} devices={devices} />}
      {/* FIX-1 (K-B1-07 diputuskan, audit B1 UI-21 / B1b UI-57) — operasional gate (kesehatan reader, kunci & buka
          kunci, sesi dokumen, riwayat lintasan) kini terjangkau dari RFID › Monitor Gerbang untuk Admin Gudang &
          manajer; Pengaturan › Sistem › Perangkat RFID tinggal konfigurasi. Aksi tetap dijaga izin server (simulator/konfigurasi = admin). */}
      {tab === "ops" && (
        <div className="space-y-3" data-testid="gate-ops">
          {devices.length === 0 ? <EmptyBox icon={Cpu} loading={loading} what="gerbang" text="Belum ada gerbang di lokasi ini." /> : (
            <div className="max-w-md"><label className="text-[11px] text-[#6B6B73]">Gate</label>
              <KNSelect data-testid="gate-ops-select" value={gateId} onValueChange={setGateId} options={gateOpts} className="field mt-1 text-[12px]" placeholder="Pilih gate" /></div>
          )}
          {gate ? <U300Operations device={gate} isAdmin={currentUser?.role === "admin"} />
            : devices.length > 0 && <p className="text-[12px] text-[#6B6B73]" data-testid="gate-ops-pick">Pilih gate untuk membuka operasionalnya.</p>}
        </div>
      )}
      {tab === "ops" ? null : tab === "security" ? (
        <RfidSecurityPanel whId={whId} selectedEntity={selectedEntity} />
      ) : tab === "review" ? null : (
      <>
      {live && (gateId ? <GateLiveVerdict gate={gate} status={gateStatus} />
        : <p className="rounded-2xl bg-[#F5F5F7] p-6 text-center text-[14px] font-semibold text-[#6B6B73]">{noGate ? NO_GATE_REASON : "Pilih gerbang di Simulasi Pembacaan untuk melihat hasil langsung."}</p>)}

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <Stat icon={ArrowLeftRight} label="Gerbang Aktif" value={devices.filter((d) => d.status === "online").length} color="#0058CC" loading={loading} />
        <Stat icon={ScanLine} label="Baca Hari Ini" value={summary?.reads_today ?? 0} color="#5856D6" loading={loading} />
        <Stat icon={ShieldAlert} label="Alert (Merah) Hari Ini" value={summary?.alerts_today ?? 0} color="#C0341D" loading={loading} testId="rfid-gate-alerts" />
        <Stat icon={ShieldCheck} label="Tag Aktif" value={summary?.tags_active ?? 0} color="#34C759" loading={loading} />
      </div>

      <SectionCard title="Simulasi Pembacaan Gate">
        {devices.length === 0 ? (
          // FIX-8 (B1b UI-50) — selama memuat: "Memuat gerbang…", bukan "Belum ada gerbang di gudang ini".
          <EmptyBox icon={Cpu} loading={loading} what="gerbang" testId="rfid-gate-none"
            text="Belum ada gerbang di gudang ini. Buat dulu di Pengaturan › Sistem › Perangkat RFID." />
        ) : (
          <div className="space-y-3">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <div><label className="text-[11px] text-[#6B6B73]">Gate</label>
                <KNSelect data-testid="rfid-gate-select" value={gateId} onValueChange={setGateId} options={gateOpts} className="field mt-1 text-[12px]" placeholder="Pilih gate" /></div>
              <div><label className="text-[11px] text-[#6B6B73]">Roll (tag) yang lewat</label>
                <KNSelect data-testid="rfid-gate-roll" value={rollId} onValueChange={setRollId} options={rollOpts} className="field mt-1 text-[12px]" placeholder="Pilih roll ber-tag" searchable /></div>
            </div>
            {gate && gate.status !== "online" && <p className="text-[11px] text-[#C0341D]">Gerbang ini MATI — nyalakan di Pengaturan › Sistem › Perangkat RFID.</p>}
            <button data-testid="rfid-gate-simulate" disabled={busy || !gateId || !rollId} onClick={simulate}
              className="primary-button disabled:opacity-40">
              <ScanLine size={16} /> Baca di Gate
            </button>

            {lastResult && (
              <div data-testid="rfid-gate-result" className="rounded-xl p-4 flex items-center gap-3"
                style={{ background: lastResult.result === "green" ? "#E7F7EC" : lastResult.result === "red" ? "#FBE9E7" : "#EAF2FF" }}>
                {lastResult.result === "green" ? <ShieldCheck size={28} className="text-[#1B7E3B]" />
                  : lastResult.result === "red" ? <ShieldAlert size={28} className="text-[#C0341D]" />
                    : <ScanLine size={28} className="text-[#0058CC]" />}
                <div>
                  <p className="text-[15px] font-bold" style={{ color: lastResult.result === "green" ? "#1B7E3B" : lastResult.result === "red" ? "#C0341D" : "#0058CC" }}>
                    {lastResult.result === "green" ? "HIJAU — LOLOS" : lastResult.result === "red" ? "MERAH — DITAHAN" : "INFO"}
                  </p>
                  {lastResult.action && <p data-testid="rfid-gate-result-action" className="text-[13px] font-bold">Tindakan: {lastResult.action}</p>}
                  <p className="text-[12px] text-[#3A3A3C]">{lastResult.reason}{lastResult.code && <span className="ml-1 font-mono text-[10px]" data-testid="rfid-gate-result-code">[{lastResult.code}]</span>}{lastResult.duplicate && <span className="ml-1 text-[10px] text-[#8C4A00]">(pembacaan berulang — bukan event baru)</span>}</p>
                  <p className="text-[10px] text-[#6B6B73] mt-0.5">{lastResult.roll_no} · {lastResult.product_name} · {fmtTime(lastResult.timestamp)}</p>
                </div>
              </div>
            )}
          </div>
        )}
      </SectionCard>

      <GatePassageHistory gateId={gateId} whId={whId} refreshKey={`${lastResult?.id || ""}-${gateStatus.data?.passage?.acknowledged_at || ""}-${gateStatus.data?.passage?.red_count || 0}`} />

      <SectionCard title="Aktivitas Gate Terbaru">
        {srch.toolbar}
        {loading ? <div className="h-16 bg-[#F5F5F7] rounded animate-pulse" />
          : srch.shown.length === 0 ? <EmptyBox icon={ScanLine} text="Belum ada aktivitas gate. Lakukan simulasi di atas." />
            : (
              <div className="space-y-1.5">
                {srch.pageRows.map((r) => (
                  <div key={r.id} data-testid={`rfid-read-${r.id}`} className="flex items-center gap-2 rounded-lg bg-[#FAFAFB] px-3 py-2">
                    <Pill color={resultColor(r.result)}>{r.result === "green" ? "LOLOS" : r.result === "red" ? "DITAHAN" : "INFO"}</Pill>
                    <span className="text-[12px] font-semibold">{r.roll_no || "—"}</span>
                    <span className="text-[11px] text-[#6B6B73]">{r.product_name} · {r.read_type} @ {r.device_name}</span>
                    {r.result === "red" && r.action && <span className="text-[11px] font-semibold text-[#C0341D]">{r.action}</span>}
                    <span className="ml-auto text-[10px] text-[#8E8E93]">{fmtTime(r.timestamp)}</span>
                  </div>
                ))}
              </div>
            )}
      </SectionCard>
      </>
      )}
    </div>
  );
}
