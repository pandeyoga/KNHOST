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
import { Lock } from "lucide-react";
import Button from "../../components/Button";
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
    return <p className="text-fs-12 text-kn-success-text" data-testid="u300-latch-none">Gate tidak terkunci.</p>;
  }
  return (
    <div className="rounded-lg border border-kn-divider bg-kn-danger-soft p-2 space-y-1" data-testid="u300-latch">
      <p className="text-fs-12 font-semibold text-kn-danger-text"><Lock size={12} className="inline" /> Gate TERKUNCI sejak {fmtTime(latch.since)}, {(latch.passages || []).length} lintasan merah</p>
      <ul className="text-fs-12 text-kn-neutral list-disc pl-4">
        {(latch.reason_codes || []).slice(0, 6).map((c) => <li key={c}>{reasonText(c)}</li>)}
      </ul>
      {!approver && <p className="text-fs-12 text-kn-text-2">Membuka kunci gate butuh izin persetujuan gudang (Admin Gudang / Manajer).</p>}
      {approver && <div className="flex flex-wrap gap-2">
        <input aria-label="Catatan pemeriksaan kunci gate" placeholder="Hasil pemeriksaan fisik & dokumen" value={note}
          onChange={(e) => setNote(e.target.value)} className="field w-full sm:w-80" />
        <Button jenis="utama" testId="u300-latch-ack" disabled={busy || note.trim().length < 5}
          onClick={() => onAck(latch, note).then((ok) => ok && setNote(""))}>Catat pemeriksaan dan buka kunci</Button>
      </div>}
      <p className="text-fs-12 text-kn-text-2">Membuka kunci tidak mengubah hasil lintasan menjadi hijau dan tidak mengubah stok.</p>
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
      {active.map((r) => <span key={`m-${r.rule}`} className="text-fs-12 text-kn-warning-text">{r.message}</span>)}
    </div>
  );
}

function Params({ params }) {
  if (!params) return null;
  return (
    <div data-testid="u300-params">
      <p className="text-fs-12 text-kn-text-2">
        {params.calibration_status === "calibrated" ? "Parameter sudah terkalibrasi." : "Parameter = titik awal kalibrasi (belum diuji di lokasi)."}
        {" "}Ubah dengan menerbitkan versi profil baru.</p>
      <dl className="grid grid-cols-2 md:grid-cols-4 gap-x-3 gap-y-0.5 text-fs-12">
        {Object.entries(PARAM_LABEL).map(([k, label]) => (
          <div key={k} className="flex justify-between gap-2 border-b border-kn-divider">
            <dt className="text-kn-text-2">{label}</dt>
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
  }), "Kunci gerbang dibuka dan pemeriksaannya dicatat.");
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
    setMsg(`Versi ${res.config_version} diterbitkan${res.restored_from ? ` (isi dari ${res.restored_from})` : ""}. Tunggu alat mengambil profilnya, lalu periksa nilainya di bagian Radio dan antena.`);
    await load();
  };
  const simulate = async () => {
    const label = SCENARIOS.find((s) => s.value === scenario)?.label || scenario;
    if (!(await askConfirm({
      title: "Jalankan simulasi lintasan?", confirmLabel: "Jalankan",
      message: `${label}. Lintasannya ditandai simulasi, tetapi memakai dokumen aktif gudang ini: roll yang disimulasikan lewat tercatat sudah lewat.`,
    }))) return;
    let res;
    const ok = await act(async () => { res = (await axios.post(`${base}/simulate`, { scenario })).data; });
    if (ok && res) {
      const verdicts = res.passages.map((p) => VERDICT[p.decision.verdict]?.short || p.decision.verdict).join(", ");
      setMsg(`Simulasi selesai: ${verdicts}${res.as_expected ? " (sesuai harapan)" : ". Hasilnya tidak sesuai harapan, periksa alasannya"}.`);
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
          <h2 className="text-fs-16 font-semibold">{device.name}</h2>
          <p className="text-fs-13 text-kn-text-2">
            {data?.config_version ? `Profil ${data.config_version}` : "Profil belum diterbitkan"}{data?.last_heartbeat ? `, terakhir melapor ${fmtTime(data.last_heartbeat)}` : ", belum pernah melapor"}</p>
        </div>
        <Pill color={data?.protocol === "v2" ? "purple" : "gray"} testId="u300-protocol">{PROTOCOL[data?.protocol] || "Belum diketahui"}</Pill>
      </div>
      {error && <ErrorNotice message={error} onRetry={load} />}
      {aksiError && <ErrorNotice message={aksiError} onDismiss={() => setAksiError("")} testId="u300-action-error" />}
      {msg && <div className="rounded-lg bg-kn-success-soft px-3 py-2 text-fs-12 font-semibold text-kn-success-text" data-testid="u300-msg">{msg}</div>}
      {data && (
        <SectionCard title="Radio dan antena" testId="u300-radio-card">
          <U300RadioStatus radio={data.radio} isAdmin={isAdmin} busy={busy} onUpload={upload}
            onEdit={() => openRadio({ mode: "form" })} onHistory={() => setHistoryOpen(true)} />
        </SectionCard>
      )}
      <SectionCard title="Kesehatan pembaca">
        <Health rules={data?.health} />
        <p className="mt-1 text-fs-13 text-kn-text-2">{data?.telemetry_at
          ? `${data.telemetry?.pending_event_count ?? 0} bacaan belum terkirim, radio ${data.telemetry?.radio_state || "belum melapor"}, laporan ${fmtTime(data.telemetry_at)}.`
          : "Belum ada laporan dari alat."}</p>
      </SectionCard>
      {radioSource && (
        <U300RadioForm device={device} radio={data?.radio} baseVersion={radioSource.base} source={radioSource}
          open={!!radioSource} onClose={() => setRadioSource(null)} onPublished={published} />
      )}
      <U300ConfigHistory device={device} open={historyOpen} onClose={() => setHistoryOpen(false)} isAdmin={isAdmin}
        onRestore={(version) => { setHistoryOpen(false); openRadio({ mode: "restore", version }); }} />

      {gate ? (
        <>
          <SectionCard title="Kunci gerbang"><LatchPanel latch={data?.gate_latch} busy={busy} onAck={ackLatch} /></SectionCard>
          <SectionCard title="Dokumen yang sedang lewat">
            <U300DocSession device={device} gate={gate} data={data} params={data?.gate_parameters} busy={busy} act={act} />
          </SectionCard>
          <SectionCard title="Batas penilaian lintasan"><Params params={data?.gate_parameters} /></SectionCard>
          {isAdmin && (
            <SectionCard title="Simulasi lintasan">
              <div className="flex flex-wrap items-center gap-2">
                <KNSelect data-testid="u300-scenario" value={scenario} onValueChange={setScenario} options={SCENARIOS}
                  className="field w-full sm:w-auto" aria-label="Contoh lintasan" />
                <Button testId="u300-simulate" disabled={busy} onClick={simulate}>Jalankan simulasi</Button>
              </div>
            </SectionCard>
          )}
        </>
      ) : (
        <p className="text-fs-12 text-kn-text-2" data-testid="u300-no-profile">Profilnya belum diterbitkan, jadi pembaca ini belum bisa menilai barang yang lewat.</p>
      )}
      <SectionCard title="Riwayat lintasan">
        <U300PassageList passages={data?.passages} busy={busy} onAcknowledge={ackPassage} onEvidence={evidence} page={page} />
        <p className="mt-2 text-fs-12 text-kn-text-2">Merah: gerbang terkunci. Kuning: perlu diperiksa, barang boleh jalan. Batal: lintasan kosong atau mundur. Keputusan per roll ada di tab Antrean periksa.</p>
      </SectionCard>
    </section>
  );
}
