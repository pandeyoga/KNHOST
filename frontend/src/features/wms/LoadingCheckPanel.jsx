/**
 * LoadingCheckPanel (FASE R4) — Final Loading Check: sweep handheld vs manifest SO
 * sebelum barang naik mobil. Hasil tidak bersih = dispatch DIBLOKIR backend.
 */
import { useEffect, useRef, useState } from "react";
import { ScanLine, Zap, CheckCircle, AlertTriangle } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";
import { formatDateTime } from "../../utils/formatters";   // FIX-8 (G-OUT-01) — waktu WIB
import { canCurrent } from "../../config/roles";
import { useLive, useLoadTurn } from "../../hooks/useLiveList";   // DS-T9 — data seketika
import { LIVE_TOPICS_WMS } from "./liveWmsTopics";
import RollDitolak from "./RollDitolak";   // G3-C — roll yang ditolak MD Quality/QC sesudah disiapkan
import LoadingCheckRadio, { excludedCount, rejectedCount } from "./LoadingCheckRadio";   // DS-T21 — jangkauan & bacaan dikeluarkan

export const LoadingCheckPanel = ({ orderId, soNumber, warehouseId }) => {
  const [session, setSession] = useState(null);
  const [lastResult, setLastResult] = useState(null);
  const [epcInput, setEpcInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [labelInput, setLabelInput] = useState("");
  const [labelReason, setLabelReason] = useState("");
  const [overrideReason, setOverrideReason] = useState("");
  const [lastLog, setLastLog] = useState([]);
  const [byWarehouse, setByWarehouse] = useState([]);
  // UAT v3 — mode simulasi RFID (Pusat Pengaturan `wms.rfid_simulation`): tag & scan simulasi sah tanpa perangkat.
  const [simMode, setSimMode] = useState(false);
  const [untaggedNow, setUntaggedNow] = useState([]);
  const [ditolak, setDitolak] = useState([]);
  const [gateOut, setGateOut] = useState(false);   // PREP-D2 — gedung bergate: cek muat handheld = cadangan
  const [gateReason, setGateReason] = useState("");   // FIX-3b (RFID-12) — reader OUT tidak sehat → cek muat wajib
  const [cancelReason, setCancelReason] = useState("");
  const [simMsg, setSimMsg] = useState("");
  const [exOpen, setExOpen] = useState(false);   // DS-FR3 (I2) — rincian bacaan yang dikeluarkan operator C5
  const [rjOpen, setRjOpen] = useState(false);   // DS-FR4 — rincian pengecualian yang ditolak ERP
  const whParams = warehouseId ? { params: { warehouse_id: warehouseId } } : {};

  // DS-T9 — giliran muat: jawaban status lama (mis. muat ulang seketika yang berangkat sebelum aksi) tidak menimpa sesi.
  const loadTurn = useLoadTurn();
  const loadStatus = async () => {
    const turn = loadTurn();
    try {
      const r = await axios.get(`${API}/outbound/so/${orderId}/loading-check`, whParams);
      if (!turn.current()) return;
      setSession(r.data.open_session);
      setLastResult(r.data.last_result);
      setLastLog(r.data.last_scan_log || []);
      setByWarehouse(r.data.by_warehouse || []);
      setSimMode(!!r.data.rfid_simulation);
      setUntaggedNow(r.data.untagged_rolls || []);
      setDitolak(r.data.ditolak || []);
      setGateOut(!!r.data.gate_out_primary);
      setGateReason(r.data.gate_out_reason || "");
    } catch { /* noop */ } finally { turn.end(); }
  };
  const simulateTags = () => run(async () => {
    const r = await axios.post(`${API}/outbound/so/${orderId}/loading-check/simulate-tags`, { warehouse_id: warehouseId || null });
    setSimMsg(`${r.data.count} tag simulasi dibuat (${(r.data.created || []).map((c) => c.roll_no).join(", ")}) — roll siap dikirim.`);
    await loadStatus();
  });
  useEffect(() => { if (orderId) loadStatus(); }, [orderId, warehouseId]); // eslint-disable-line

  const run = async (fn) => {
    loadTurn();   // DS-T9 — status yang sedang dimuat ulang seketika sudah basi begitu aksi berangkat
    setBusy(true); setError("");
    try { await fn(); } catch (e) { setError(apiErrorText(e, "Gagal")); } finally { setBusy(false); }
  };
  // DS-T9 — sinyal seketika (scan handheld, cek muat gudang lain) → status dimuat ulang diam (tanpa spinner; isian EPC,
  // label & alasan tidak disentuh). Selama aksi berjalan sinyal ditahan; satu muat ulang menyusul begitu aksi selesai.
  const tertahan = useRef(false);
  useLive(LIVE_TOPICS_WMS.loadingCheck, () => {
    if (busy) { tertahan.current = true; return undefined; }
    return loadStatus();
  }, { enabled: Boolean(orderId), anyEntity: true });
  useEffect(() => {
    if (busy || !tertahan.current || !orderId) return;
    tertahan.current = false;
    loadStatus();
  }, [busy]); // eslint-disable-line react-hooks/exhaustive-deps
  const start = () => run(async () => {
    const r = await axios.post(`${API}/outbound/so/${orderId}/loading-check/start`, null, whParams);
    setSession(r.data);
  });
  const scan = (epcs, source = "manual") => run(async () => {
    const r = await axios.post(`${API}/outbound/loading-check/${session.id}/scan`, { epcs, source });
    setSession(r.data); setEpcInput("");
  });
  const complete = () => run(async () => {
    await axios.post(`${API}/outbound/loading-check/${session.id}/complete`);
    setSession(null); setLastResult(null); await loadStatus();
  });
  // FIX-3b (FLW-OUT-6) — sesi yang salah mulai / muatan berubah bisa dibatalkan (alasan ≥ 5 huruf).
  const cancelSession = () => run(async () => {
    await axios.post(`${API}/outbound/loading-check/${session.id}/cancel`, { reason: cancelReason });
    setSession(null); setCancelReason(""); await loadStatus();
  });
  const scanLabel = () => run(async () => {
    const r = await axios.post(`${API}/outbound/loading-check/${session.id}/scan-label`, { code: labelInput, reason: labelReason });
    setSession(r.data); setLabelInput(""); setLabelReason("");
  });
  const override = () => run(async () => {
    if (overrideReason.trim().length < 5) throw new Error("Alasan override minimal 5 karakter.");
    await axios.post(`${API}/outbound/so/${orderId}/loading-check/override`, { reason: overrideReason, warehouse_id: warehouseId || null });
    setOverrideReason(""); await loadStatus();
  });
  const untagged = session?.untagged || [];
  const resolved = new Set(session?.untagged_resolved || []);
  // DS-FR3 (ulasan akhir I2) — "bersih" karena operator mengeluarkan bacaan merah terbaca beda dari bersih murni.
  const exLast = lastResult ? excludedCount(lastResult) : 0;
  const exWh = byWarehouse.reduce((n, w) => n + (Number(w.excluded_count) || 0), 0);
  const exBtn = exLast > 0 && (
    <button type="button" data-testid="lc-last-excluded" aria-expanded={exOpen} onClick={() => setExOpen((v) => !v)}
      className="link-button">· {exLast} dikeluarkan operator</button>);
  // DS-FR4 (K-RFID-12) — pengecualian yang ditolak ERP tidak punya alasan sah → dihitung roll asing (TIDAK BERSIH).
  const rjLast = lastResult ? rejectedCount(lastResult) : 0;
  const rjWh = byWarehouse.reduce((n, w) => n + (Number(w.rejected_exclusion_count) || 0), 0);
  const rjBtn = (rjLast > 0 || lastResult?.rejected_exclusions_overflow) && (
    <button type="button" data-testid="lc-last-rejected" aria-expanded={rjOpen} onClick={() => setRjOpen((v) => !v)}
      className="link-button">· {rjLast > 0 ? `${rjLast} ` : ""}pengecualian ditolak ERP{lastResult?.rejected_exclusions_overflow ? " (melebihi daftar)" : ""}</button>);

  if (!orderId) return null;
  return (
    <div data-testid="loading-check-panel" className="rounded-lg border border-[#D9D2F0] bg-[#F7F5FF] p-2.5 space-y-2">
      <p className="flex items-center gap-1.5 text-[11.5px] font-bold text-[#4B3B9E]">
        <ScanLine size={13} /> Pemeriksaan Muat Akhir (handheld vs SO {soNumber || ""}{warehouseId ? " · pengiriman gudang ini" : ""})
      </p>
      {byWarehouse.length > 1 && (
        <p data-testid="lc-by-warehouse" className="text-[10.5px] text-[#6B6B73]">
          {/* Trial 22 Okt (B5) — hasil simulasi sah selama mode simulasi aktif (sama dengan gerbang kirim di server). */}
          Progres per pengiriman: {byWarehouse.filter((w) => ["clean", "override", ...(simMode ? ["simulated"] : [])].includes(w.result)).length}/{byWarehouse.length} gudang lolos check
          {exWh > 0 ? ` · ${exWh} dikeluarkan operator` : ""}
          {rjWh > 0 ? ` · ${rjWh} pengecualian ditolak ERP` : ""}
        </p>
      )}
      {gateOut && (
        <p data-testid="lc-gate-primary" className="text-[10.5px] text-[#4B3B9E]">
          Gedung bergate: gate OUT memvalidasi muatan per trip sesudah Surat Jalan terbit — cek muat handheld ini opsional
          (cadangan untuk tag yang tidak terbaca). Bila dijalankan, hasilnya tetap mengikat.
        </p>
      )}
      {!gateOut && gateReason && (
        <p data-testid="lc-gate-unhealthy" className="rounded bg-[#FFF4E5] px-2 py-1 text-[10.5px] font-semibold text-[#8C4A00]">{gateReason}</p>
      )}
      <RollDitolak rolls={ditolak} orderId={orderId} onBerubah={loadStatus} testId="lc-ditolak" />
      {error && <p data-testid="lc-error" className="rounded bg-[#FBE9E7] px-2 py-1 text-[11px] font-semibold text-[#C0341D]">{error}</p>}
      {simMode && (
        <div data-testid="lc-sim-mode" className="rounded border border-dashed border-[#E0A800] bg-[#FFF9E6] px-2 py-1.5 text-[10.5px] text-[#7A5600]">
          <b>Mode simulasi RFID aktif</b> (UAT / pelatihan) — tag &amp; scan simulasi dianggap sah.
          {untaggedNow.length > 0 ? (
            <div className="mt-1 flex flex-wrap items-center gap-1.5">
              <span data-testid="lc-sim-untagged">{untaggedNow.length} roll belum bertag: {untaggedNow.slice(0, 6).join(", ")}{untaggedNow.length > 6 ? "…" : ""}</span>
              <button data-testid="lc-sim-tags" disabled={busy} onClick={simulateTags}
                className="rounded bg-[#B07A00] px-2.5 py-1 font-semibold text-white disabled:opacity-40">Buat tag simulasi</button>
            </div>
          ) : <span data-testid="lc-sim-all-tagged"> Semua roll pesanan ini sudah bertag.</span>}
          {simMsg && <p data-testid="lc-sim-msg" className="mt-1 font-semibold text-[#1B7F4B]">{simMsg}</p>}
        </div>
      )}

      {lastResult && !session && (
        <div data-testid="lc-last-result" className={`flex items-center gap-1.5 rounded px-2 py-1.5 text-[11px] font-semibold ${
          lastResult.result === "clean" ? "bg-[#E6F6EC] text-[#1B7F4B]"
            : lastResult.result === "override" ? "bg-[#FFF4E5] text-[#8C4A00]" : "bg-[#FBE9E7] text-[#C0341D]"}`}>
          {["clean", "override"].includes(lastResult.result) ? <CheckCircle size={12} /> : <AlertTriangle size={12} />}
          {lastResult.result === "clean"
            ? <span>BERSIH {exBtn}{exBtn ? " " : ""}— {lastResult.matched}/{lastResult.expected} cocok. Dispatch dibuka selama roll tidak berubah.</span>
            : lastResult.result === "override"
              ? `OVERRIDE oleh ${lastResult.by}: ${lastResult.reason} — berlaku untuk ${lastResult.manifest?.length || 0} roll saat ini.`
              : lastResult.result === "manual_unverified"
                ? "EPC hanya DITEMPEL/diketik manual — bukan bukti fisik. Pindai dengan handheld (perangkat) atau minta override berizin."
              : lastResult.result === "simulated"
                ? (simMode && !(lastResult.missing?.length || lastResult.extra?.length || lastResult.untagged_unresolved?.length)
                  ? `SIMULASI (mode UAT) — ${lastResult.matched}/${lastResult.expected} cocok; dianggap sah, dispatch dibuka.`
                  : "SIMULASI — bukan bukti fisik, dispatch DIBLOKIR. Ulangi dengan scan nyata atau override berizin.")
                : rjBtn
                  ? <span>TIDAK BERSIH {rjBtn} (missing {lastResult.missing?.length || 0}, extra {lastResult.extra?.length || 0}, tanpa tag {lastResult.untagged_unresolved?.length || 0}) {exBtn}{exBtn ? " " : ""}— dispatch DIBLOKIR: alasan pengecualiannya tidak tercatat di ERP, roll itu dihitung roll asing. Ulangi check (keluarkan dengan alasan yang sah).</span>
                : <span>ADA SELISIH (missing {lastResult.missing?.length || 0}, extra {lastResult.extra?.length || 0}, tanpa tag {lastResult.untagged_unresolved?.length || 0}) {exBtn}{exBtn ? " " : ""}— dispatch DIBLOKIR, ulangi check.</span>}
        </div>
      )}

      <LoadingCheckRadio data={session || lastResult} {...(!session && lastResult ? { open: exOpen, onToggle: () => setExOpen((v) => !v),
        rjOpen, onRjToggle: () => setRjOpen((v) => !v) } : {})} />

      <ScanHistory log={session ? session.scan_log || [] : lastLog} />

      {!session ? (
        <div className="flex flex-wrap items-center gap-1.5">
          <button data-testid="lc-start" disabled={busy} onClick={start}
            className="rounded-lg bg-[#4B3B9E] px-3 py-1.5 text-[11px] font-semibold text-white disabled:opacity-40">
            {lastResult ? "Ulangi Loading Check" : "Mulai Loading Check"}
          </button>
          {/* Pelatihan 18 Nov (A1): override = izin `wms.approve` di server. Dulu Gudang melihat isian & tombolnya lalu
              ditolak 403; kini hanya akun berizin (Kepala Gudang/Manajer) yang melihatnya. */}
          {canCurrent("wms", "approve") ? (<>
            <input data-testid="lc-override-reason" value={overrideReason} onChange={(e) => setOverrideReason(e.target.value)}
              placeholder="Alasan override (izin supervisor)" className="min-w-[180px] flex-1 rounded border border-[#D9D2F0] px-2 py-1 text-[10.5px]" />
            <button data-testid="lc-override" disabled={busy || overrideReason.trim().length < 5} onClick={override}
              className="rounded border border-[#B23B14] px-2.5 py-1 text-[10.5px] font-semibold text-[#B23B14] disabled:opacity-40">Override</button>
          </>) : (
            <span data-testid="lc-override-hint" className="text-[10.5px] text-[#6B6B73]">
              Tidak bisa dipindai? Minta override ke Kepala Gudang / Manajer.
            </span>
          )}
        </div>
      ) : (
        <div className="space-y-1.5">
          <p className="text-[11px] text-[#6B6B73]" data-testid="lc-progress">
            Cocok {session.matched_count ?? 0}/{session.expected_count ?? session.expected?.length} EPC
            {session.simulated && <span className="font-semibold text-[#B23B14]" data-testid="lc-simulated-warn"> · berisi scan SIMULASI ({simMode ? "sah di mode simulasi UAT" : "hasil tidak sah"})</span>}
            {untagged.length > 0 && <span className="text-[#B23B14]" data-testid="lc-untagged-count"> · roll tanpa tag {resolved.size}/{untagged.length} terverifikasi label</span>}
            {session.not_committed_count > 0 && <span className="block font-semibold text-[#B23B14]" data-testid="lc-not-committed-warn">⚠ {session.not_committed_count} roll masih reserved (belum commit) — check bisa bersih tapi dispatch akan tertahan sampai roll di-commit</span>}
          </p>
          {untagged.length > 0 && (
            <div data-testid="lc-untagged" className="rounded border border-dashed border-[#D9D2F0] bg-white p-1.5 text-[10.5px]">
              <div className="flex flex-wrap gap-1">
                {untagged.map((u) => (
                  <span key={u.roll_id} data-testid={`lc-untagged-${u.roll_id}`}
                    className={`rounded px-1.5 py-0.5 font-semibold ${resolved.has(u.roll_id) ? "bg-[#E6F6EC] text-[#1B7F4B]" : "bg-[#FBE9E7] text-[#C0341D]"}`}>
                    {u.roll_no} · {u.reason}</span>))}
              </div>
              <div className="mt-1 flex gap-1">
                <input data-testid="lc-label-input" value={labelInput} onChange={(e) => setLabelInput(e.target.value)}
                  placeholder="No. roll tanpa tag" className="w-32 rounded border border-[#D9D2F0] px-2 py-1 font-mono" />
                <input data-testid="lc-label-reason" value={labelReason} onChange={(e) => setLabelReason(e.target.value)}
                  placeholder="Alasan pengecualian (izin khusus)" className="flex-1 rounded border border-[#D9D2F0] px-2 py-1" />
                <button data-testid="lc-label-scan" disabled={busy || !labelInput.trim() || labelReason.trim().length < 5} onClick={scanLabel}
                  title="Roll wajib bertag RFID — pengecualian hanya untuk peran ber-izin wms.untagged_override"
                  className="rounded bg-[#4B3B9E] px-2.5 py-1 font-semibold text-white disabled:opacity-40">Kecualikan</button>
              </div>
            </div>
          )}
          <textarea data-testid="lc-input" className="h-12 w-full rounded border border-[#D9D2F0] px-2 py-1 font-mono text-[10.5px]"
            placeholder="Catatan EPC (ketik/tempel) — tercatat manual, BUKAN bukti; bukti sah = pindai handheld" value={epcInput} onChange={(e) => setEpcInput(e.target.value)} />
          <div className="flex flex-wrap gap-1.5">
            <button data-testid="lc-scan" disabled={busy || !epcInput.trim()}
              onClick={() => scan(epcInput.split(/[\s,;]+/).filter(Boolean))}
              title="EPC yang diketik/ditempel dicatat sebagai MANUAL dan tidak membuka kirim"
              className="rounded bg-[#4B3B9E] px-2.5 py-1 text-[10.5px] font-semibold text-white disabled:opacity-40">Catat EPC (manual)</button>
            <button data-testid="lc-simulate" disabled={busy}
              onClick={() => scan((session.expected || []).map((e) => e.epc), "simulated")}
              title={simMode ? "Mode simulasi RFID aktif — scan simulasi lengkap dianggap sah" : "Simulasi tidak membuka dispatch"}
              className="flex items-center gap-1 rounded border border-[#4B3B9E] px-2.5 py-1 text-[10.5px] font-semibold text-[#4B3B9E] disabled:opacity-40">
              <Zap size={11} /> {simMode ? "Simulasi scan semua (mode UAT)" : "Simulasi (tidak sah)"}</button>
            <button data-testid="lc-complete" disabled={busy} onClick={complete}
              className="ml-auto rounded bg-[#1B7F4B] px-2.5 py-1 text-[10.5px] font-semibold text-white disabled:opacity-40">Selesaikan</button>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <input data-testid="lc-cancel-reason" value={cancelReason} onChange={(e) => setCancelReason(e.target.value)}
              placeholder="Alasan batal sesi (min. 5 huruf)" className="min-w-[160px] flex-1 rounded border border-[#D9D2F0] px-2 py-1 text-[10.5px]" />
            <button data-testid="lc-cancel" disabled={busy || cancelReason.replace(/[^A-Za-zÀ-ÿ]/g, "").length < 5} onClick={cancelSession}
              className="rounded border border-[#B23B14] px-2.5 py-1 text-[10.5px] font-semibold text-[#B23B14] disabled:opacity-40">Batalkan sesi</button>
          </div>
        </div>
      )}
    </div>
  );
};

const SRC = { device: ["Perangkat", "bg-[#E6F6EC] text-[#1B7F4B]"], manual: ["Manual", "bg-[#EAF2FF] text-[#0058CC]"],
  simulated: ["Simulasi", "bg-[#FBE9E7] text-[#C0341D]"] };

const ScanHistory = ({ log }) => {
  const [open, setOpen] = useState(false);
  if (!log.length) return null;
  return (
    <div data-testid="lc-scan-history" className="rounded border border-[#D9D2F0] bg-white text-[10.5px]">
      <button data-testid="lc-scan-history-toggle" onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center justify-between px-2 py-1 font-semibold text-[#4B3B9E]">
        Riwayat scan ({log.length}) <span>{open ? "Sembunyikan" : "Lihat"}</span>
      </button>
      {open && (
        <div className="max-h-40 divide-y divide-[#F0EEF8] overflow-y-auto">
          {[...log].reverse().map((e, i) => {
            const [label, cls] = SRC[e.source] || [e.source, "bg-[#F5F5F7] text-[#6B6B73]"];
            return (
              <div key={`${e.at}-${i}`} data-testid={`lc-scan-log-${i}`} className="flex items-center gap-1.5 px-2 py-1">
                <span className={`rounded px-1 font-semibold ${cls}`}>{label}</span>
                <span className="font-semibold">{e.by || "—"}</span>
                {e.device_name && e.device_name !== e.by && <span className="text-[#6B6B73]">· {e.device_name}</span>}
                <span className="text-[#6B6B73]">· {e.count} EPC</span>
                <span className="ml-auto text-[#8E8E93]">{formatDateTime(e.at)}</span>
              </div>);
          })}
        </div>)}
    </div>
  );
};

export default LoadingCheckPanel;
