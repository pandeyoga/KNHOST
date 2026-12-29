/**
 * GateLiveVerdict (UX-01 / P09) — verdict gate dari SERVER per passage (red-dominant, alarm terkunci
 * sampai diakui). Data basi / gagal ambil / heartbeat lama → TIDAK TERHUBUNG — TAHAN, bukan hijau lama.
 * PREP-D2 — reader V2: status dari `/rfid/v2/ops/devices/{id}/kiosk`; KUNING = perlu diperiksa, barang jalan,
 * gate tidak terkunci (K-RFID-09). Membuka kunci merah V2 butuh izin persetujuan gudang.
 */
import { useEffect, useRef, useState } from "react";
import { Radio, WifiOff } from "lucide-react";
import Button from "../../components/Button";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";
import { canCurrent } from "../../config/roles";
import { fmtTime } from "./rfidShared";
import usePolling from "./usePolling";
import { RFID_TOPICS, useRfidLive } from "./useRfidLive";   // DS-T17 — data seketika

const FETCH_STALE_S = 15;
const HEARTBEAT_STALE_S = 120;

export function gateStatusUrl(gateId, protocol) {
  return protocol === "v2" ? `${API}/rfid/v2/ops/devices/${encodeURIComponent(gateId)}/kiosk` : `${API}/rfid/gate/${gateId}/status`;
}

export function useGateStatus(gateId, enabled, onNewRed, protocol) {
  const [data, setData] = useState(null);
  const [lastOk, setLastOk] = useState(0);
  const [fetchError, setFetchError] = useState("");
  const [now, setNow] = useState(Date.now());
  const seen = useRef(null);
  // Fix ronde 1 — polling & sinyal bisa berjalan bersamaan: hanya jawaban permintaan TERBARU yang dipakai, supaya jawaban
  // lama yang lambat tidak menurunkan MERAH ke keadaan sebelumnya. Mengembalikan true untuk jawaban basi (yang terbaru
  // memegang `lastOk`/galat).
  const reqSeq = useRef(0);
  const fetchOnce = async () => {
    if (!gateId) return true;
    const n = ++reqSeq.current;
    try {
      const r = await axios.get(gateStatusUrl(gateId, protocol));
      if (n !== reqSeq.current) return true;
      setData(r.data); setLastOk(Date.now()); setFetchError("");
      const p = r.data.passage;
      if (p && p.verdict === "red" && seen.current !== null && seen.current !== p.id + p.red_count) onNewRed?.();
      seen.current = p ? p.id + p.red_count : "";
      return true;
    } catch (e) {
      if (n !== reqSeq.current) return true;
      setFetchError(apiErrorText(e, "Gagal mengambil status gate")); return false;
    }
  };
  const load = async () => { await fetchOnce(); };
  useEffect(() => {
    seen.current = null; setData(null); setLastOk(0);
    if (!enabled || !gateId) return undefined;
    const c = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(c);
  }, [gateId, enabled, protocol]);
  // PREP-H — 4 dtk saat terlihat; berhenti saat tab tersembunyi; galat → mundur s.d. 30 dtk (status tetap
  // "TIDAK TERHUBUNG — TAHAN" bila data lebih tua dari FETCH_STALE_S, jadi mundur tidak pernah memberi hijau basi).
  usePolling(async () => { if (!(await fetchOnce())) throw new Error("gate status"); },
    { intervalMs: 4000, maxMs: 30000, enabled: !!(enabled && gateId) }, [gateId, protocol]);
  // DS-T17 — sinyal `rfid` (lintasan dibuka, putusan final, latch dilepas) mempercepat lampu; polling TETAP (liveness:
  // umur data menentukan "TIDAK TERHUBUNG").
  useRfidLive(RFID_TOPICS.gate, () => fetchOnce(), { enabled: !!(enabled && gateId) });
  const fetchAge = lastOk ? Math.round((now - lastOk) / 1000) : null;
  const hb = data?.device?.heartbeat_age_s;
  const offline = !lastOk || fetchAge > FETCH_STALE_S;
  const deviceStale = data && (data.device.status !== "online" || !data.device.enabled || hb == null || hb > HEARTBEAT_STALE_S);
  const p = data?.passage;
  let state = "waiting";
  // UAT 24 Okt (audit UI tahap 2) — tanpa gerbang polling tak pernah jalan → dulu jatuh ke "unknown" (alarm
  // TIDAK TERHUBUNG — TAHAN). Tanpa gerbang = keadaan netral, bukan alarm.
  if (!gateId) state = "no_gate";
  else if (offline) state = "unknown";
  else if (deviceStale) state = data.device.terpasang === false ? "belum_dipasang" : "device_offline";
  else if (p && data.latched) state = "red";
  else if (p && !p.expired) state = p.verdict;
  return { data, state, fetchAge, fetchError, reload: load };
}

const LOOK = {
  red: ["#C0341D", "✕ MERAH, TAHAN"], green: ["#1B7F4B", "✓ HIJAU, LOLOS"], info: ["#0058CC", "INFO"],
  yellow: ["#B25E00", "! KUNING, PERIKSA"],
  unknown: ["#5B5B66", "TIDAK TERHUBUNG, TAHAN"], device_offline: ["#8C4A00", "GERBANG MATI, TAHAN"],
  waiting: ["#101418", "Menunggu barang lewat…"],
  no_gate: ["#8E8E93", "BELUM ADA GERBANG"], belum_dipasang: ["var(--kn-text-2)", "ALATNYA BELUM DIPASANG"],
};

export default function GateLiveVerdict({ gate, status, big = false, onAcked }) {
  const { data, state, fetchAge, fetchError, reload } = status;
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [bg, label] = LOOK[state] || LOOK.waiting;
  const p = data?.passage;
  const v2 = data?.protocol === "v2";
  const canAck = !v2 || canCurrent("wms", "approve");
  const ack = async () => {
    setBusy(true); setErr("");
    try {
      if (v2) {
        await axios.post(`${API}/rfid/v2/ops/devices/${encodeURIComponent(data.device.id)}/gate-latch/acknowledge`, {
          device_id: data.device.id, logical_gate_id: data.gate_id, latch_id: data.latch_id, note });
      } else {
        await axios.post(`${API}/rfid/passages/${p.id}/acknowledge`, { note });
      }
      setNote(""); await reload(); onAcked?.();
    } catch (e) { setErr(apiErrorText(e, "Gagal mengakui alarm")); } finally { setBusy(false); }
  };
  const showPassage = p && ["red", "green", "info", "yellow"].includes(state);
  return (
    <div data-testid={big ? "rfid-kiosk-full-panel" : "rfid-gate-kiosk"} data-state={state}
      className={`${big ? "flex h-full flex-col items-center justify-center" : "rounded-2xl p-6"} text-center text-white transition-colors ${state === "red" ? "kn-kiosk-blink" : ""}`}
      style={{ background: bg }}>
      <p className={`${big ? "absolute left-6 top-6 text-fs-14" : "mb-2 text-fs-12"} flex items-center gap-2 font-semibold opacity-85`} data-testid="rfid-gate-health">
        {state === "unknown" ? <WifiOff size={14} /> : <Radio size={14} className="animate-pulse" />}
        {gate ? gate.code : "Gerbang"}{data?.device?.heartbeat_age_s != null && state !== "belum_dipasang" ? `, alat melapor ${data.device.heartbeat_age_s} detik lalu` : ""}{fetchAge != null ? `, data ${fetchAge} detik lalu` : ""}
        {fetchError && <span className="rounded bg-black/25 px-1.5">{fetchError}</span>}
      </p>
      <p data-testid={big ? "rfid-kiosk-full-verdict" : "rfid-kiosk-verdict"}
        className={`${big ? "text-7xl sm:text-8xl" : "text-4xl sm:text-5xl"} font-black `}>{label}</p>
      {showPassage && (
        <div className={big ? "mt-6 max-w-4xl" : "mt-2"}>
          <p className={`${big ? "text-2xl" : "text-fs-14"} font-bold`} data-testid="rfid-passage-summary">
            {fmtTime(p.started_at)}: {p.reads?.length || 0} roll, merah {p.red_count}
            {v2 && `, kuning ${p.yellow_count || 0}`}, hijau {p.green_count}
            {data.latched && ". ALARM TERKUNCI"}
          </p>
          {state === "yellow" && (
            <p className={`${big ? "text-xl" : "text-fs-13"} font-semibold`} data-testid="rfid-kiosk-yellow-note">
              Barang boleh jalan. Lintasan ini masuk antrean periksa admin gudang (gate tidak terkunci).</p>
          )}
          <div className={`mt-2 space-y-0.5 ${big ? "text-lg" : "text-fs-12"} opacity-95`}>
            {(p.reads || []).slice(0, 8).map((r) => (
              <p key={r.id} data-testid={`rfid-passage-read-${r.id}`}>
                {r.result === "red" ? "✕" : r.result === "green" ? "✓" : r.result === "yellow" ? "!" : "•"} {r.roll_no || r.epc || "tag tak dikenal"}:{" "}
                <b data-testid={`rfid-passage-action-${r.id}`}>{r.action || r.reason}</b>
                {r.action && <span className="opacity-75"> ({r.reason})</span>}
              </p>))}
          </div>
          {data.latched && !canAck && (
            <p className="mt-3 text-fs-12 font-semibold" data-testid="rfid-passage-ack-approver">
              Kunci gerbang dibuka lewat Antrean periksa oleh yang berizin menyetujui.</p>
          )}
          {data.latched && canAck && (
            <div className="mx-auto mt-3 flex max-w-xl gap-1.5" data-testid="rfid-passage-ack-box">
              <input data-testid="rfid-passage-ack-note" value={note} onChange={(e) => setNote(e.target.value)}
                placeholder="Tindak lanjut, minimal 5 huruf" aria-label="Tindak lanjut" className="field min-w-0 flex-1" />
              <Button testId="rfid-passage-ack" disabled={busy || note.trim().length < 5} onClick={ack}>Akui alarm</Button>
            </div>)}
          {err && <p className="mt-1 text-fs-12 font-semibold">{err}</p>}
        </div>
      )}
      {state === "unknown" && <p className="mt-2 text-fs-13 opacity-90">Sambungan ke server terputus. Jangan loloskan barang sampai tersambung lagi.</p>}
      {state === "device_offline" && <p className="mt-2 text-fs-13 opacity-90">Alat gerbang tidak melapor. Periksa alatnya.</p>}
      {state === "belum_dipasang" && <p className="mt-2 text-fs-13 opacity-90">Gerbang ini sudah didaftarkan, tetapi belum ada alat yang pernah melapor. Barang yang lewat belum diperiksa alat.</p>}
    </div>
  );
}
