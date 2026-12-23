/**
 * Integrasi reader U300 (gate V2, patch Kubus + PREP-D1) — dibuka dari kartu perangkat di layar Perangkat RFID
 * (pop-up rincian). Isi: profil & protokol, kesehatan reader (AUD-MW-17), kunci gate tunggal (K-RFID-09: merah
 * terkunci hanya pelanggaran, kuning tanpa kunci), dokumen gate & sesi bertahap (K-RFID-10), riwayat lintasan dengan
 * daftar alasan, parameter gate (titik awal kalibrasi), dan simulator lintasan (admin). PREP-D2: antrean periksa
 * lengkap (bukti per roll + tindakan) di Monitor Gerbang › Antrean periksa; membuka kunci gate butuh izin approve.
 * RFID-D: seksi "Radio & antena" (nilai diterbitkan vs nilai aktual dari alat) + form "Pengaturan reader" (ubah →
 * pratinjau → terbit), riwayat versi + pulihkan; unggah JSON teknisi lewat pratinjau yang sama.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { Activity, Lock, RadioTower, RefreshCw } from "lucide-react";
import KNSelect from "../../components/KNSelect";
import ErrorNotice from "../../components/ErrorNotice";
import axios, { API } from "../../services/apiClient";
import { askConfirm } from "../../services/confirmService";
import { canCurrent } from "../../config/roles";
import { Pill, SectionCard, fmtTime } from "./rfidShared";
import U300ConfigHistory from "./U300ConfigHistory";
import U300DocSession from "./U300DocSession";
import U300PassageList from "./U300PassageList";
import U300RadioForm from "./U300RadioForm";
import U300RadioStatus from "./U300RadioStatus";
import usePolling from "./usePolling";
import { LIVE_HEAVY_MIN_MS } from "../../hooks/useLive";
import { RFID_TOPICS, useRfidLive } from "./useRfidLive";   // DS-T17 — data seketika
import { HEALTH, PARAM_LABEL, PROTOCOL, SCENARIOS, VERDICT, errorText, reasonText } from "./u300Labels";

function LatchPanel({ latch, busy, onAck }) {
  const [note, setNote] = useState("");
  const approver = canCurrent("wms", "approve");
  if (!latch) {
    return <p className="text-[12px] text-[#1B7E3B]" data-testid="u300-latch-none">Gate tidak terkunci.</p>;
  }
  return (
    <div className="rounded-lg border border-[#F3C5BD] bg-[#FBE9E7] p-2 space-y-1" data-testid="u300-latch">
      <p className="text-[12px] font-semibold text-[#C0341D]"><Lock size={12} className="inline" /> Gate TERKUNCI sejak {fmtTime(latch.since)} · {(latch.passages || []).length} lintasan merah</p>
      <ul className="text-[11px] text-[#3C3C43] list-disc pl-4">
        {(latch.reason_codes || []).slice(0, 6).map((c) => <li key={c}>{reasonText(c)}</li>)}
      </ul>
      {!approver && <p className="text-[11px] text-[#6B6B73]">Membuka kunci gate butuh izin persetujuan gudang (Admin Gudang / Manajer).</p>}
      {approver && <div className="flex flex-wrap gap-2">
        <input aria-label="Catatan pemeriksaan kunci gate" placeholder="Hasil pemeriksaan fisik & dokumen" value={note}
          onChange={(e) => setNote(e.target.value)} className="field !py-1 text-[12px] w-72" />
        <button type="button" className="primary-button !py-1 text-[12px]" data-testid="u300-latch-ack"
          disabled={busy || note.trim().length < 5} onClick={() => onAck(latch, note).then((ok) => ok && setNote(""))}>
          Catat pemeriksaan &amp; buka kunci</button>
      </div>}
      <p className="text-[10px] text-[#6B6B73]">Membuka kunci tidak mengubah hasil lintasan menjadi hijau dan tidak mengubah stok.</p>
    </div>
  );
}

function Health({ rules }) {
  const active = (rules || []).filter((r) => r.active);
  if (!rules?.length) return null;
  return (
    <div className="flex flex-wrap gap-1" data-testid="u300-health">
      {active.length === 0 ? <Pill color="green">Reader sehat</Pill>
        : active.map((r) => <Pill key={r.rule} color="orange" testId={`u300-health-${r.rule}`}>{HEALTH[r.rule] || r.rule}</Pill>)}
      {active.map((r) => <span key={`m-${r.rule}`} className="text-[11px] text-[#8A5A00]">{r.message}</span>)}
    </div>
  );
}

function Params({ params }) {
  if (!params) return null;
  return (
    <div data-testid="u300-params">
      <p className="text-[11px] text-[#6B6B73]">
        {params.calibration_status === "calibrated" ? "Parameter sudah terkalibrasi." : "Parameter = titik awal kalibrasi (belum diuji di lokasi)."}
        {" "}Ubah dengan menerbitkan versi profil baru.</p>
      <dl className="grid grid-cols-2 md:grid-cols-4 gap-x-3 gap-y-0.5 text-[11px]">
        {Object.entries(PARAM_LABEL).map(([k, label]) => (
          <div key={k} className="flex justify-between gap-2 border-b border-[#F2F2F7]">
            <dt className="text-[#6B6B73]">{label}</dt>
            <dd className="font-semibold">{typeof params[k] === "boolean" ? (params[k] ? "ya" : "tidak") : String(params[k] ?? "—")}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

export default function U300Operations({ device, isAdmin }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");   // galat MUAT (polling/sinyal/Perbarui): dihapus muat yang berhasil
  // Ulasan akhir I3 — galat AKSI (akui kunci, unggah profil, simulasi, dokumen gate): tetap tampil sampai ditutup atau
  // aksi berikutnya; muat diam per sinyal & polling 10 dtk tidak menghapusnya.
  const [aksiError, setAksiError] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [cursor, setCursor] = useState(null);
  const [previous, setPrevious] = useState([]);
  const [scenario, setScenario] = useState("full_load");
  // RFID-D — sumber form pengaturan reader: {mode: form|config|restore, …}; null = tertutup. Versi dasar dibekukan saat
  // dibuka (polling 10 dtk tidak menggeser pembanding; versi aktif berubah → server 409 CONFIG_CHANGED).
  const [radioSource, setRadioSource] = useState(null);
  const [historyOpen, setHistoryOpen] = useState(false);
  const seq = useRef(0);
  const base = `${API}/rfid/v2/ops/devices/${encodeURIComponent(device.id)}`;
  const load = useCallback(async (opts) => {
    const n = ++seq.current;
    try {
      const r = await axios.get(base, { params: { cursor: cursor || undefined, limit: 50 } });
      if (n === seq.current) { setData(r.data); setError(""); }
      return true;
    } catch (e) { if (n === seq.current && !(opts && opts.quiet === true)) setError(errorText(e)); return false; }
  }, [base, cursor]);
  // PREP-H — 10 dtk saat terlihat; berhenti saat tab tersembunyi; galat → mundur bertahap s.d. 60 dtk.
  usePolling(async () => { if (!(await load())) throw new Error("u300"); }, { intervalMs: 10000, maxMs: 60000 }, [load]);
  useEffect(() => () => { seq.current += 1; }, [load]);
  // DS-T17 — sinyal `rfid` (lintasan, kasus, latch, transisi kesehatan): muat ulang diam; polling 10 dtk tetap.
  // Ulasan akhir M5 — GET ini menjalankan `health.check_device` (menulis `checked_at`): jarak minimum 5 dtk.
  useRfidLive(RFID_TOPICS.gate, load, { minIntervalMs: LIVE_HEAVY_MIN_MS });
  const act = async (fn, done) => {
    setBusy(true); setAksiError("");
    try { await fn(); if (done) setMsg(done); await load(); return true; }
    catch (e) { setAksiError(errorText(e)); return false; }
    finally { setBusy(false); }
  };
  const gate = data?.config?.logical_gates?.[0];
  const ackLatch = (latch, note) => act(() => axios.post(`${base}/gate-latch/acknowledge`, {
    device_id: device.id, logical_gate_id: gate?.logical_gate_id, latch_id: latch.latch_id, note,
  }), "Kunci gate dibuka — pemeriksaan tercatat.");
  const ackPassage = (p, note) => act(() => axios.post(`${API}/rfid/v2/passages/${encodeURIComponent(p.local_passage_id)}/acknowledge`, {
    device_id: device.id, note, decision_id: p.decision?.decision_id,
  }), "Pemeriksaan lintasan tercatat.");
  const evidence = (p) => act(async () => {
    const r = await axios.get(`${base}/passages/${encodeURIComponent(p.local_passage_id)}/evidence`, { responseType: "blob" });
    const url = URL.createObjectURL(r.data);
    const link = document.createElement("a");
    link.href = url; link.download = `bukti-lintasan-${p.local_passage_id.replace(/[^a-zA-Z0-9_-]/g, "_")}.json`;
    document.body.appendChild(link); link.click(); link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  // RFID-D — unggah JSON teknisi TIDAK langsung terbit: dibaca di sini, lalu pratinjau perbedaan + peringatan radio di
  // form yang sama sebelum "Terbitkan versi baru" (server memberi nama versi baru).
  const upload = async (event) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setAksiError(""); setMsg("");
    if (file.size > 1000000) { setAksiError("Profil maksimal 1 MB."); return; }
    let config;
    try { config = JSON.parse(await file.text()); } catch { setAksiError("Berkas profil bukan JSON yang valid."); return; }
    if (!config || typeof config !== "object" || Array.isArray(config)) { setAksiError("Berkas profil wajib objek JSON."); return; }
    setRadioSource({ mode: "config", config, base: data?.config_version || null });
  };
  const openRadio = (source) => { setAksiError(""); setMsg(""); setRadioSource({ ...source, base: data?.config_version || null }); };
  const published = async (res) => {
    setMsg(`Versi ${res.config_version} diterbitkan${res.restored_from ? ` (isi dari ${res.restored_from})` : ""} — menunggu alat mengambil profil; periksa nilai aktual dari alat di seksi Radio & antena.`);
    await load();
  };
  const simulate = async () => {
    const label = SCENARIOS.find((s) => s.value === scenario)?.label || scenario;
    if (!(await askConfirm({
      title: "Jalankan simulasi lintasan?", confirmLabel: "Jalankan",
      message: `${label}. Lintasan & klaim ditandai SIMULASI, tetapi memakai dokumen aktif gudang ini (roll yang disimulasikan lewat tercatat sudah lewat).`,
    }))) return;
    let res;
    const ok = await act(async () => { res = (await axios.post(`${base}/simulate`, { scenario })).data; });
    if (ok && res) {
      const verdicts = res.passages.map((p) => VERDICT[p.decision.verdict]?.short || p.decision.verdict).join(", ");
      setMsg(`Simulasi selesai: ${verdicts}${res.as_expected ? " (sesuai harapan)" : " — TIDAK sesuai harapan, periksa alasan"}.`);
    }
  };
  const page = {
    canPrev: previous.length > 0, canNext: !!data?.next_cursor,
    prev: () => { setCursor(previous[previous.length - 1]); setPrevious(previous.slice(0, -1)); },
    next: () => { setPrevious([...previous, cursor]); setCursor(data.next_cursor); },
    reset: () => { setCursor(null); setPrevious([]); },
  };
  return (
    <section className="space-y-3" aria-label={`Integrasi reader U300 ${device.name}`} data-testid="u300-ops">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-[15px] font-semibold">Integrasi reader U300 — {device.name}</h2>
          <p className="text-[11px] text-[#6B6B73]">
            Profil {data?.config_version || "belum diterbitkan"} · kontrak {data?.contract_version || "—"} · sinyal terakhir {fmtTime(data?.last_heartbeat)}</p>
        </div>
        <span className="flex items-center gap-2">
          <Pill color={data?.protocol === "v2" ? "purple" : "gray"} testId="u300-protocol">{PROTOCOL[data?.protocol] || "—"}</Pill>
          <button type="button" className="secondary-button !py-1 text-[12px]" disabled={busy} onClick={load}>
            <RefreshCw size={12} /> Perbarui</button>
        </span>
      </div>
      {error && <ErrorNotice message={error} onRetry={load} />}
      {aksiError && <ErrorNotice message={aksiError} onDismiss={() => setAksiError("")} testId="u300-action-error" />}
      {msg && <div className="rounded-lg bg-[#E7F7EC] px-3 py-2 text-[12px] font-semibold text-[#1B7E3B]" data-testid="u300-msg">{msg}</div>}
      {data && (
        <SectionCard title="Radio & antena" right={<RadioTower size={14} className="text-kn-text-2" />} testId="u300-radio-card">
          <U300RadioStatus radio={data.radio} isAdmin={isAdmin} busy={busy} onUpload={upload}
            onEdit={() => openRadio({ mode: "form" })} onHistory={() => setHistoryOpen(true)} />
        </SectionCard>
      )}
      <SectionCard title="Kesehatan reader" right={<Activity size={14} className="text-[#6B6B73]" />}>
        <Health rules={data?.health} />
        <p className="mt-1 text-[11px] text-[#6B6B73]">Antrean reader: {data?.telemetry?.pending_event_count ?? "belum ada laporan"} · radio {data?.telemetry?.radio_state || "—"} · laporan {fmtTime(data?.telemetry_at)}</p>
      </SectionCard>
      {radioSource && (
        <U300RadioForm device={device} radio={data?.radio} baseVersion={radioSource.base} source={radioSource}
          open={!!radioSource} onClose={() => setRadioSource(null)} onPublished={published} />
      )}
      <U300ConfigHistory device={device} open={historyOpen} onClose={() => setHistoryOpen(false)} isAdmin={isAdmin}
        onRestore={(version) => { setHistoryOpen(false); openRadio({ mode: "restore", version }); }} />

      {gate ? (
        <>
          <SectionCard title="Kunci gate"><LatchPanel latch={data?.gate_latch} busy={busy} onAck={ackLatch} /></SectionCard>
          <SectionCard title="Dokumen gate">
            <U300DocSession device={device} gate={gate} data={data} params={data?.gate_parameters} busy={busy} act={act} />
          </SectionCard>
          <SectionCard title="Parameter lintasan gate"><Params params={data?.gate_parameters} /></SectionCard>
          {isAdmin && (
            <SectionCard title="Simulator lintasan (tanpa perangkat)">
              <div className="flex flex-wrap items-center gap-2">
                <KNSelect data-testid="u300-scenario" value={scenario} onValueChange={setScenario} options={SCENARIOS}
                  className="field !py-1 !px-2 text-[12px] w-auto" />
                <button type="button" className="secondary-button !py-1 text-[12px]" disabled={busy} onClick={simulate}
                  data-testid="u300-simulate">Jalankan simulasi</button>
              </div>
            </SectionCard>
          )}
        </>
      ) : (
        <p className="text-[12px] text-[#6B6B73]" data-testid="u300-no-profile">Profil V2 belum diterbitkan — reader belum bisa dipakai sebagai gate V2.</p>
      )}
      <SectionCard title="Riwayat lintasan">
        <U300PassageList passages={data?.passages} busy={busy} onAcknowledge={ackPassage} onEvidence={evidence} page={page} />
        <p className="mt-2 text-[11px] text-[#6B6B73]">Merah = pelanggaran (gate terkunci) · Kuning = perlu diperiksa, barang jalan · Batal = lintasan kosong/mundur. Tindak lanjut per roll ada di Monitor Gerbang › Antrean periksa. Riwayat hanya menampilkan dokumen dalam cakupan akses Anda.</p>
      </SectionCard>
    </section>
  );
}
