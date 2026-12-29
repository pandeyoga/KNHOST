/**
 * LoadingCheckPanel (FASE R4) — cek muat: isi muatan yang dipindai dicocokkan dengan roll pesanan sebelum naik mobil.
 * Hasil yang belum cocok menahan pengiriman di server. `onStatus(status)` meneruskan jawaban server ke layar kirim.
 */
import { useEffect, useRef, useState } from "react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import { Bagian } from "../../components/Kotak";
import ErrorNotice from "../../components/ErrorNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { apiErrorText } from "../../utils/apiError";
import { formatDateTime } from "../../utils/formatters";   // FIX-8 (G-OUT-01) — waktu WIB
import { canCurrent } from "../../config/roles";
import { useLive, useLoadTurn } from "../../hooks/useLiveList";   // DS-T9 — data seketika
import { LIVE_TOPICS_WMS } from "./liveWmsTopics";
import MintaIzin from "./muat/MintaIzin";
import { batalkanCekMuat, cekRollMuat, izinkanMuat, lingkupMuat } from "./muat/muatTruk";
import RollDitolak from "./RollDitolak";   // G3-C — roll yang ditolak MD Quality/QC sesudah disiapkan
import LoadingCheckRadio, { excludedCount, rejectedCount } from "./LoadingCheckRadio";   // DS-T21 — jangkauan & bacaan dikeluarkan

export const LoadingCheckPanel = ({ orderId, soNumber, warehouseId, rencanaId = "", perjalananId = "", versi = 0, naik = null, onStatus }) => {
  const [session, setSession] = useState(null);
  const [lastResult, setLastResult] = useState(null);
  const [kode, setKode] = useState("");      // nomor roll atau kode tag yang diketik atau dipindai
  const [kabar, setKabar] = useState(null);   // { baik, teks } roll terakhir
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
  const [qc, setQc] = useState(null);   // GQ-1 — QC yang diminta sales; belum lulus = cek muat ikut menunggu
  const [gateOut, setGateOut] = useState(false);   // PREP-D2 — gedung bergate: cek muat handheld = cadangan
  const [cancelReason, setCancelReason] = useState("");
  const [simMsg, setSimMsg] = useState("");
  const [exOpen, setExOpen] = useState(false);   // DS-FR3 (I2) — rincian bacaan yang dikeluarkan operator C5
  const [rjOpen, setRjOpen] = useState(false);   // DS-FR4 — rincian pengecualian yang ditolak ERP
  const [rolls, setRolls] = useState([]);           // P1-B — roll yang naik truk sekarang (sudah diambil, belum berangkat)
  const [susulan, setSusulan] = useState([]);       // yang diambil sesudah cek muat atau izin terakhir
  const [st, setSt] = useState(null);               // jawaban server terakhir; truk dan daftar rollnya (PP-03)
  const lingkup = lingkupMuat(warehouseId, rencanaId, perjalananId);
  const whParams = { params: lingkup };

  // DS-T9 — giliran muat: jawaban status lama (mis. muat ulang seketika yang berangkat sebelum aksi) tidak menimpa sesi.
  const loadTurn = useLoadTurn();
  const loadStatus = async () => {
    const turn = loadTurn();
    try {
      const r = await axios.get(`${API}/outbound/so/${orderId}/loading-check`, whParams);
      if (!turn.current()) return;
      onStatus?.(r.data);   // layar kirim mematikan tombolnya bila server pasti menolak
      setSt(r.data);
      setSession(r.data.open_session);
      setLastResult(r.data.last_result);
      setLastLog(r.data.last_scan_log || []);
      setByWarehouse(r.data.by_warehouse || []);
      setSimMode(!!r.data.rfid_simulation);
      setUntaggedNow(r.data.untagged_rolls || []);
      setDitolak(r.data.ditolak || []);
      setQc(r.data.qc || null);
      setRolls(r.data.rolls || []);
      setSusulan(r.data.roll_susulan || []);
      setGateOut(!!r.data.gate_out_primary);
    } catch { /* noop */ } finally { turn.end(); }
  };
  const simulateTags = () => run(async () => {
    const r = await axios.post(`${API}/outbound/so/${orderId}/loading-check/simulate-tags`, { warehouse_id: warehouseId || null });
    setSimMsg(`${r.data.count} tag percobaan dibuat (${(r.data.created || []).map((c) => c.roll_no).join(", ")}). Roll siap dikirim.`);
    await loadStatus();
  });
  useEffect(() => { if (orderId) loadStatus(); }, [orderId, warehouseId, rencanaId, perjalananId, versi]); // eslint-disable-line

  const run = async (fn) => {
    loadTurn();   // DS-T9 — status yang sedang dimuat ulang seketika sudah basi begitu aksi berangkat
    setBusy(true); setError("");
    try { await fn(); } catch (e) { setError(apiErrorText(e, "Belum tercatat. Coba lagi.")); } finally { setBusy(false); }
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
  const simulasi = () => run(async () => {
    const r = await axios.post(`${API}/outbound/loading-check/${session.id}/scan`, { epcs: (session.expected || []).map((e) => e.epc), source: "simulated" });
    setSession(r.data);
  });
  // Diketik atau dipindai di komputer dihitung sama dengan HP dan alat RFID. Yang bukan isi surat jalan ini ditolak beserta sebabnya.
  const cekRoll = async (e) => {
    e?.preventDefault();
    if (!kode.trim() || busy) return;
    loadTurn(); setBusy(true); setError("");
    try {
      const r = await cekRollMuat(session.id, kode.trim(), "ketik");
      setSession(r.session); setKabar({ baik: true, teks: r.sudah ? `${r.roll_no} sudah dicek.` : `${r.roll_no} dicek.` }); setKode("");
    } catch (x) { setKabar({ baik: false, teks: apiErrorText(x, "Belum tercatat. Coba lagi.") }); }
    setBusy(false);
  };
  const complete = () => run(async () => {
    await axios.post(`${API}/outbound/loading-check/${session.id}/complete`);
    setSession(null); setLastResult(null); await loadStatus();
  });
  // FIX-3b (FLW-OUT-6) — sesi yang salah mulai / muatan berubah bisa dibatalkan (alasan ≥ 5 huruf).
  const cancelSession = () => run(async () => {
    await batalkanCekMuat(session.id, cancelReason);
    setSession(null); setCancelReason(""); await loadStatus();
  });
  const scanLabel = () => run(async () => {
    const r = await axios.post(`${API}/outbound/loading-check/${session.id}/scan-label`, { code: labelInput, reason: labelReason });
    setSession(r.data); setLabelInput(""); setLabelReason("");
  });
  const override = () => run(async () => {
    if (overrideReason.trim().length < 5) throw new Error("Alasan izin minimal 5 huruf.");
    await izinkanMuat(orderId, lingkup, diminta, overrideReason);
    setOverrideReason(""); await loadStatus();
  });
  const diminta = naik?.length ? naik : rolls;      // izin tanpa cek muat hanya untuk roll yang tercentang di layar Kirim
  const untagged = session?.untagged || [];
  const resolved = new Set(session?.untagged_resolved || []);
  const terbaca = new Set(session?.scanned_epcs || []);
  const belumDicek = (session?.expected || []).filter((e) => !terbaca.has(e.epc)).map((e) => e.roll_no || e.epc);
  // DS-FR3 (ulasan akhir I2) — "cocok" karena petugas mengeluarkan bacaan merah harus terbaca beda dari cocok murni.
  const exLast = lastResult ? excludedCount(lastResult) : 0;
  const exWh = byWarehouse.reduce((n, w) => n + (Number(w.excluded_count) || 0), 0);
  const exBtn = exLast > 0 && (
    <Button jenis="teks" kecil testId="lc-last-excluded" aria-expanded={exOpen} onClick={() => setExOpen((v) => !v)}>{exLast} bacaan dikeluarkan petugas</Button>);
  // DS-FR4 (K-RFID-12) — pengecualian yang ditolak server tidak punya alasan sah, jadi dihitung roll asing (belum cocok).
  const rjLast = lastResult ? rejectedCount(lastResult) : 0;
  const rjWh = byWarehouse.reduce((n, w) => n + (Number(w.rejected_exclusion_count) || 0), 0);
  const rjBtn = (rjLast > 0 || lastResult?.rejected_exclusions_overflow) && (
    <Button jenis="teks" kecil testId="lc-last-rejected" aria-expanded={rjOpen} onClick={() => setRjOpen((v) => !v)}>
      {rjLast > 0 ? `${rjLast} ` : ""}pengecualian tidak diterima{lastResult?.rejected_exclusions_overflow ? ", lebih dari yang tampil" : ""}</Button>);

  if (!orderId) return null;
  const tanpaMuatan = !session && st?.pilih_truk;      // beberapa truk: tidak ada yang bisa dicek sebelum truknya dipilih
  if (tanpaMuatan) return null;
  const terbuka = Boolean(session?.terbuka);      // truknya belum punya daftar roll: yang terbaca itulah isinya
  const lolos = byWarehouse.filter((w) => ["clean", "override", ...(simMode ? ["simulated"] : [])].includes(w.result)).length;   // B5 — sama dengan gerbang kirim di server
  const beda = lastResult ? `kurang ${lastResult.missing?.length || 0}, lebih ${lastResult.extra?.length || 0}, tanpa tag ${lastResult.untagged_unresolved?.length || 0}` : "";
  const lengkap = lastResult && !(lastResult.missing?.length || lastResult.extra?.length || lastResult.untagged_unresolved?.length);
  const hasil = !lastResult ? null
    : susulan.length && ["clean", "override", "simulated"].includes(lastResult.result) ? ["warning", "Ada roll baru", `${susulan.length} roll diambil sesudah cek muat dan izinnya: ${susulan.slice(0, 5).join(", ")}${susulan.length > 5 ? " dan lainnya" : ""}. Cek muat lagi, atau minta izin baru.`]
    : lastResult.result === "clean" ? ["success", "Cocok", `${lastResult.matched} dari ${lastResult.expected} roll. Boleh dikirim selama rollnya tidak berubah.`]
      : lastResult.result === "override" ? ["warning", "Diizinkan", `Oleh ${lastResult.by}: ${lastResult.reason}. Berlaku untuk ${lastResult.manifest?.length || 0} roll saat ini.`]
        : lastResult.result === "manual_unverified" ? ["danger", "Belum terbukti", "Kode tagnya hanya ditempel, belum dicek per roll. Cek rollnya satu per satu, atau minta izin."]
          : lastResult.result === "simulated" ? (simMode && lengkap
            ? ["success", "Cocok, percobaan", `${lastResult.matched} dari ${lastResult.expected} roll. Dianggap sah selama mode percobaan menyala.`]
            : ["danger", "Hanya percobaan", "Belum membuktikan barangnya. Pindai dengan alat, atau minta izin."])
            : ["danger", "Belum cocok", `${beda}. Barang belum boleh dikirim; perbaiki muatannya lalu ulangi.`];
  return (
    <Bagian judul={`Cek muat${soNumber ? ` ${soNumber}` : ""}`} testId="loading-check-panel"><div className="grid gap-3 text-fs-14">
      {byWarehouse.length > 1 && (
        <p data-testid="lc-by-warehouse" className="text-fs-13 text-kn-text-2">
          {lolos} dari {byWarehouse.length} gudang sudah cocok{exWh > 0 ? `, ${exWh} bacaan dikeluarkan petugas` : ""}{rjWh > 0 ? `, ${rjWh} pengecualian tidak diterima` : ""}.
        </p>
      )}
      {hasil?.[0] !== "success" && st?.kalimat_cek && <p data-testid={gateOut ? "lc-gate-primary" : "lc-kalimat"} className={`text-fs-13 ${st.wajib_cek ? "text-kn-warning-text" : "text-kn-text-2"}`}>{st.kalimat_cek}</p>}
      <RollDitolak rolls={ditolak} orderId={orderId} onBerubah={loadStatus} testId="lc-ditolak" />
      <ErrorNotice message={error} onDismiss={() => setError("")} testId="lc-error" />
      {simMode && (
        <div data-testid="lc-sim-mode" className="flex flex-wrap items-center gap-2 text-fs-13">
          <StatusBadge tone="warning" icon="info">Mode percobaan RFID</StatusBadge>
          {untaggedNow.length > 0 ? (
            <>
              <span data-testid="lc-sim-untagged">{untaggedNow.length} roll belum bertag: {untaggedNow.slice(0, 6).join(", ")}{untaggedNow.length > 6 ? " dan lainnya" : ""}</span>
              <Button kecil testId="lc-sim-tags" disabled={busy} onClick={simulateTags}>Buat tag percobaan</Button>
            </>
          ) : <span data-testid="lc-sim-all-tagged">Semua roll pesanan ini sudah bertag.</span>}
          {simMsg && <p data-testid="lc-sim-msg" className="w-full text-kn-success-text">{simMsg}</p>}
        </div>
      )}
      {hasil && !session && (
        <div data-testid="lc-last-result" className="flex flex-wrap items-center gap-2">
          <StatusBadge tone={hasil[0]} icon={hasil[0] === "success" ? "check" : "alert"}>{hasil[1]}</StatusBadge>
          <span>{hasil[2]}</span>{rjBtn}{exBtn}
        </div>
      )}
      <LoadingCheckRadio data={session || lastResult} {...(!session && lastResult ? { open: exOpen, onToggle: () => setExOpen((v) => !v),
        rjOpen, onRjToggle: () => setRjOpen((v) => !v) } : {})} />
      <ScanHistory log={session ? session.scan_log || [] : lastLog} />

      {!session ? (
        <div className="flex flex-wrap items-center gap-2">
          <Button testId="lc-start" sibuk={busy} disabled={Boolean(qc?.sebab && qc.tahan_muat)} title={qc?.tahan_muat ? qc.sebab || undefined : undefined} onClick={start}>{lastResult ? "Ulangi cek muat" : "Mulai cek muat"}</Button>
          {/* A1 — izin tanpa cek = `wms.approve` di server; hanya akun berizin yang melihat isiannya. */}
          {canCurrent("wms", "approve") ? diminta.length > 0 && (<>
            <input data-testid="lc-override-reason" value={overrideReason} onChange={(e) => setOverrideReason(e.target.value)}
              placeholder="Alasan mengirim tanpa cek muat" aria-label="Alasan mengirim tanpa cek muat" className="field min-w-[200px] flex-1" />
            <Button testId="lc-override" disabled={busy || overrideReason.trim().length < 5} onClick={override}>Izinkan kirim {diminta.length} roll</Button>
            <p data-testid="lc-override-rolls" className="w-full text-fs-13 text-kn-text-2">Izin hanya untuk {diminta.slice(0, 8).map((r) => r.roll_no).join(", ")}{diminta.length > 8 ? `, dan ${diminta.length - 8} lagi` : ""}. Roll yang diambil sesudahnya perlu izin baru.</p>
          </>) : (
            <MintaIzin st={st} orderId={orderId} lingkup={lingkup} rolls={diminta} onBerubah={loadStatus} testId="lc-minta-izin" />
          )}
        </div>
      ) : (
        <div className="grid gap-3">
          <p data-testid="lc-progress">
            {terbuka ? "Terbaca" : "Cocok"} <b>{session.matched_count ?? 0} dari {session.expected_count ?? session.expected?.length} roll</b>
            {terbuka && <span data-testid="lc-terbuka"> yang sudah diambil. Hanya yang terbaca yang menjadi isi truk ini</span>}
            {session.simulated && <span className="text-kn-danger-text" data-testid="lc-simulated-warn">, berisi pindai percobaan ({simMode ? "sah selama mode percobaan" : "hasilnya tidak sah"})</span>}
            {untagged.length > 0 && <span className="text-kn-danger-text" data-testid="lc-untagged-count">, {resolved.size} dari {untagged.length} roll tanpa tag sudah dikecualikan</span>}.
            {session.not_committed_count > 0 && <span className="block text-kn-danger-text" data-testid="lc-not-committed-warn">{session.not_committed_count} roll baru disisihkan, belum disahkan untuk dikirim. Cek bisa cocok, tetapi barangnya belum bisa dikirim.</span>}
          </p>
          {untagged.length > 0 && (
            <div data-testid="lc-untagged" className="grid gap-2">
              <div className="flex flex-wrap gap-1">
                {untagged.map((u) => (
                  <span key={u.roll_id} data-testid={`lc-untagged-${u.roll_id}`} title={u.reason}><StatusBadge tone={resolved.has(u.roll_id) ? "success" : "danger"}>{u.roll_no}</StatusBadge></span>))}
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <input data-testid="lc-label-input" value={labelInput} onChange={(e) => setLabelInput(e.target.value)} placeholder="No. roll tanpa tag" aria-label="No. roll tanpa tag" className="field !w-44" />
                <input data-testid="lc-label-reason" value={labelReason} onChange={(e) => setLabelReason(e.target.value)} placeholder="Alasan dikecualikan" aria-label="Alasan dikecualikan" className="field min-w-[180px] flex-1" />
                <Button testId="lc-label-scan" disabled={busy || !labelInput.trim() || labelReason.trim().length < 5} onClick={scanLabel}
                  title="Setiap roll wajib bertag. Pengecualian hanya untuk akun yang diberi izin.">Kecualikan</Button>
              </div>
            </div>
          )}
          <form className="flex flex-wrap items-center gap-2" onSubmit={cekRoll}>
            <input data-testid="lc-input" className="field min-w-[200px] flex-1" aria-label="Nomor roll yang naik truk" autoComplete="off" placeholder="Ketik atau pindai nomor roll" value={kode} onChange={(e) => setKode(e.target.value)} />
            <Button type="submit" testId="lc-scan" sibuk={busy} disabled={!kode.trim()}>Cek roll</Button>
          </form>
          {kabar && <p role="status" data-testid="lc-kabar" className={kabar.baik ? "text-kn-success-text" : "text-kn-danger-text"}>{kabar.teks}</p>}
          {belumDicek.length > 0 && <p data-testid="lc-belum" className="text-fs-13 text-kn-text-2">Belum dicek: {belumDicek.slice(0, 12).join(", ")}{belumDicek.length > 12 ? `, dan ${belumDicek.length - 12} lagi` : ""}</p>}
          <div className="flex flex-wrap gap-2">
            <Button testId="lc-simulate" disabled={busy} onClick={simulasi}
              title={simMode ? "Mode percobaan menyala, pindai percobaan yang lengkap dianggap sah" : "Pindai percobaan tidak membuka pengiriman"}>Pindai percobaan</Button>
            <Button testId="lc-complete" sibuk={busy} onClick={complete}>Selesai cek muat</Button>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <input data-testid="lc-cancel-reason" value={cancelReason} onChange={(e) => setCancelReason(e.target.value)} placeholder="Alasan membatalkan cek muat" aria-label="Alasan membatalkan cek muat" className="field min-w-[180px] flex-1" />
            <Button jenis="bahaya" testId="lc-cancel" disabled={busy || cancelReason.replace(/[^A-Za-zÀ-ÿ]/g, "").length < 5} onClick={cancelSession}>Batalkan cek muat</Button>
          </div>
        </div>
      )}
    </div></Bagian>
  );
};

const SUMBER = { device: ["Alat pindai", "success"], ketik: ["Nomor diketik", "success"], qr: ["Label dipindai", "success"], manual: ["Kode tag ditempel", "info"], simulated: ["Percobaan", "danger"] };

const ScanHistory = ({ log }) => {
  const [open, setOpen] = useState(false);
  if (!log.length) return null;
  return (
    <div data-testid="lc-scan-history">
      <Button kecil testId="lc-scan-history-toggle" onClick={() => setOpen(true)}>Riwayat pindai ({log.length})</Button>
      {open && (
        <DetailPopup open onClose={() => setOpen(false)} title="Riwayat pindai cek muat" testId="lc-riwayat" maxWidth="max-w-2xl">
          <ResponsiveTable testId="lc-riwayat-tabel" rows={[...log].reverse()} rowKey={(e, i) => `${e.at}-${i}`} rowTestId={(_, i) => `lc-scan-log-${i}`} columns={[
            { key: "at", header: "Waktu", mobile: "subtitle", render: (e) => formatDateTime(e.at) },
            { key: "by", header: "Oleh", mobile: "title", render: (e) => e.by || "Tidak tercatat" },
            { key: "device_name", header: "Alat", render: (e) => (e.device_name !== e.by ? e.device_name : "") },
            { key: "count", header: "Tag terbaca", align: "right", mobile: "amount" },
            { key: "source", header: "Sumber", mobile: "badge", render: (e) => <StatusBadge tone={SUMBER[e.source]?.[1] || "neutral"}>{SUMBER[e.source]?.[0] || "Lainnya"}</StatusBadge> },
          ]} />
        </DetailPopup>
      )}
    </div>
  );
};

export default LoadingCheckPanel;
