/**
 * RfidPrintVerifyPanel (FASE R1) — cetak tag RFID massal + sesi verifikasi handheld.
 * Alur: pilih roll belum-ber-tag → Print Job (ZPL utk printer Chainway) → tandai
 * tercetak → verifikasi (expected vs scanned) → routing SIMPAN / CROSS-DOCK.
 * Paket A/B (20 Des 2026): "Cetak label RFID (N)" membuka dialog KONFIRMASI (`PrintRfidDialog`, urutan pilihan dipakai
 * sebagai urutan cetak) lalu panel progres; daftar memuat juga roll ber-tag yang label RFID-nya belum dicetak;
 * "Tandai Tercetak" = konfirmasi + alasan, job tag RFID hanya tanpa printer aktif & dengan izin persetujuan.
 * ADAPTASI P5 (spec mode adaptasi §6.6): daftar dicari (nomor roll / produk / lot / dokumen), disaring (produk, lot,
 * dokumen asal), dikelompokkan per dokumen asal (`source_label` server) dengan "Pilih semua di dokumen ini"; "Pilih
 * semua" = hasil saring; ringkasan "N roll · X yd"; urutan stabil per nomor roll. Disaring di klien atas daftar yang sudah
 * dimuat — batas daftar tetap ditandai. Urutan pilihan tetap = urutan cetak.
 * KODE Task 8 (pemilik 22 Des) — aksi massal "Ganti tag (EPC baru)" untuk roll terpilih (izin `wms.approve`): dialog
 * konfirmasi gaya Paket A (`PrintRfidDialog mode="retag"`) → SATU job untuk semua roll (satu tugas cek di C5). Roll "kode
 * berubah" yang ikut "Cetak label RFID" juga diganti tagnya (bukan label teks — R-T8a).
 * KODE perbaikan (persiapan ganti kode, butir i) — roll berlabel QR saja (tanpa tag RFID) yang kodenya berubah tampil
 * bertanda "kode berubah · QR" dan dicetak ulang lewat "Cetak ulang label QR (N)" (job `qr_label`, tanpa chip). Roll yang
 * ada di dua daftar (tanpa tag & kode berubah) tampil sekali.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { Printer, CheckCircle2, Download, ScanLine, PackageCheck, Zap, ArrowRight, X, Tag } from "lucide-react";
import DetailModal from "../../components/DetailModal";
import axios, { API } from "../../services/apiClient";
import { q, fmtTime, Pill, EmptyBox, SectionCard } from "./rfidShared";
// PREP-F — status job & per label dipakai bersama dengan Antrean Printer (cetak sebagian, tidak pasti, gagal).
import { ITEM_STATUS, JOB_STATUS, jobProgress } from "./printerLabels";
import ExportMenu from "../../components/ExportMenu";   // FIX-4 — tombol baku Unduh (Excel/CSV, Pusat Export)
import ListLimitNote from "../wms/ListLimitNote";   // FIX-7 (B3b LST-01)
import { liveLimit, useLoadTurn } from "../../hooks/useLiveList";
import { LIVE_HEAVY_MIN_MS } from "../../hooks/useLive";
import { RFID_TOPICS, useRfidLive } from "./useRfidLive";   // DS-T17 — data seketika
import PrintRfidDialog from "./PrintRfidDialog";   // Paket A — konfirmasi sebelum job dibuat
import { KirimLabelQrModal } from "./KirimLabelQr";
import JobProgressHeader from "./JobProgressHeader";
import { askReason } from "../../services/confirmService";
import { canCurrent } from "../../config/roles";
import { apiErrorText } from "../../utils/apiError";   // review I-4 — galat berbentuk objek (409 PRINTER_ACTIVE) jadi teks
import { queuedLabelText } from "../../utils/labelQueue";   // KODE perbaikan (i) — pesan antrean label QR
import { ListToolbar, SearchInput } from "../../components/ListPageParts";
import FilterSelect from "../../components/FilterSelect";
import { docTitles, filterActive, filterOptions, filterRows, groupRows, printSource, selectionSummary, toggleAll,
  SCREEN_SOURCE } from "./printCandidateList";

const NO_FILTER = { text: "", product: "", lot: "", source: "" };

export default function RfidPrintVerifyPanel({ whId, selectedEntity, onChanged }) {
  const [candidates, setCandidates] = useState([]);
  const [tagged, setTagged] = useState([]);   // Paket B — roll ber-tag yang label RFID-nya belum dicetak
  const [taggedMeta, setTaggedMeta] = useState(null);   // review M-11 — batas daftar "tag belum dicetak"
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [confirmSource, setConfirmSource] = useState(SCREEN_SOURCE);   // ADAPTASI P5 — asal job, dikunci saat dialog dibuka
  const [retagOpen, setRetagOpen] = useState(false);   // KODE Task 8 — dialog "Ganti tag (EPC baru)" massal
  const [selected, setSelected] = useState([]);
  const [filter, setFilter] = useState(NO_FILTER);   // ADAPTASI P5 — cari & saring daftar kandidat (klien)
  const [jobs, setJobs] = useState([]);
  const [candMeta, setCandMeta] = useState(null);   // FIX-7 — jumlah sungguhan (badan respons server)
  const [jobMeta, setJobMeta] = useState(null);
  const [moreBusy, setMoreBusy] = useState("");
  const [activeJob, setActiveJob] = useState(null);
  const [session, setSession] = useState(null);
  const [scanInput, setScanInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");

  // FIX-8 (B1b UI-49/UI-50) — keadaan muat daftar kandidat & job: memuat ≠ kosong; galat/403 tidak tampil kosong.
  const [listSt, setListSt] = useState({ loading: true, error: null });
  // DS-T17 — sinyal seketika (`rfid`/`handheld`/`inventory`): muat ulang diam (tanpa spinner/galat, daftar yang sudah
  // diperpanjang "Muat berikutnya" tetap sepanjang itu); rincian job yang terbuka ikut diperbarui bila id-nya ada di sinyal.
  const loadTurn = useLoadTurn();
  const load = async (opts) => {
    const turn = loadTurn(opts);
    if (!turn.quiet) { setListSt((x) => ({ ...x, loading: true })); setError(""); }
    try {
      const params = whId ? { warehouse_id: whId } : {};
      const [u, j, t] = await Promise.all([
        axios.get(`${API}/rfid/untagged-rolls`, { params: { ...params, ...(turn.quiet ? liveLimit(candidates.length, 500, 2000) : {}) } }),
        axios.get(`${API}/rfid/print-jobs`, { params: { ...params, ...(turn.quiet ? liveLimit(jobs.length, 100, 500) : {}) } }),
        axios.get(`${API}/rfid/print-candidates`, { params }).catch(() => ({ data: { rolls: [] } })),
      ]);
      if (!turn.current()) return;
      setCandidates(u.data.rolls || []);
      setTagged(t.data.rolls || []);
      setTaggedMeta({ truncated: !!t.data.truncated, limit: t.data.limit, count: (t.data.rolls || []).length });
      setJobs(j.data.jobs || []);
      setCandMeta(metaOf(u.data, (u.data.rolls || []).length));   // FIX-7 — jumlah sungguhan
      setJobMeta(metaOf(j.data, (j.data.jobs || []).length));
      setListSt({ loading: false, error: null });   // FIX-8 — keadaan daftar
    } catch (e) {
      if (!turn.current() || turn.quiet) return;
      setError(apiErrorText(e, "Gagal memuat daftar cetak")); setListSt({ loading: false, error: e });
    } finally { turn.end(); }
  };
  const busyRef = useRef(false);
  busyRef.current = busy;
  const muatJobAktif = async () => {
    if (!activeJob || busy) return;
    const id = activeJob.id;
    try {
      const { data } = await axios.get(`${API}/rfid/print-jobs/${id}`);
      // Fix ronde 1 — hanya bila job itu masih yang terbuka (dialog ditutup/ganti gudang/job lain tidak dibuka ulang/ditimpa).
      if (busyRef.current) return;
      setActiveJob((cur) => (cur && cur.id === id ? data : cur));
    } catch { /* biarkan rincian lama */ }
  };
  // Ulasan akhir I1 — daftar (≤ 2.000 roll + job) = pemuat berat: jarak minimum 5 dtk. Rincian job aktif (1 GET ringan)
  // berlangganan sendiri tanpa jarak: hanya bila id job ada di sinyal (atau sinyal tanpa ids).
  useRfidLive(RFID_TOPICS.tags, load, { minIntervalMs: LIVE_HEAVY_MIN_MS });
  useRfidLive(RFID_TOPICS.tags, muatJobAktif, { ids: activeJob ? [activeJob.id] : [], enabled: !!activeJob });
  const metaOf = (d, shown) => (d && d.total !== undefined ? { total: d.total, truncated: shown < d.total, shown, skip: 0 } : null);
  // FIX-7 (B3b LST-01) — dulu 500 roll / 100 job tanpa tanda; kini "Muat berikutnya" dari server.
  const loadMore = async (kind) => {
    setMoreBusy(kind);
    try {
      const base = whId ? { warehouse_id: whId } : {};
      if (kind === "cand") {
        const u = await axios.get(`${API}/rfid/untagged-rolls`, { params: { ...base, skip: candidates.length } });
        const seen = new Set(candidates.map((r) => r.id));
        const next = [...candidates, ...(u.data.rolls || []).filter((r) => !seen.has(r.id))];
        setCandidates(next); setCandMeta(metaOf(u.data, next.length));
      } else {
        const j = await axios.get(`${API}/rfid/print-jobs`, { params: { ...base, skip: jobs.length } });
        const seen = new Set(jobs.map((x) => x.id));
        const next = [...jobs, ...(j.data.jobs || []).filter((x) => !seen.has(x.id))];
        setJobs(next); setJobMeta(metaOf(j.data, next.length));
      }
    } catch (e) { setError(apiErrorText(e, "Gagal memuat berikutnya")); } finally { setMoreBusy(""); }
  };
  useEffect(() => { load(); setSelected([]); setFilter(NO_FILTER); setActiveJob(null); setSession(null); }, [whId, selectedEntity]); // eslint-disable-line

  const flashT = useRef(null);
  const flash = (m) => {
    setMsg(m);
    if (flashT.current) clearTimeout(flashT.current);
    flashT.current = setTimeout(() => setMsg(""), 3000);
  };
  const fail = (e, f) => setError(apiErrorText(e, f));

  // KODE perbaikan (i) — roll berlabel QR saja yang kodenya berubah ada di daftar "tanpa tag" DAN "kode berubah": sekali
  // (baris "kode berubah" yang menang, membawa tandanya)
  const allCand = useMemo(() => {
    const ada = new Set(tagged.map((r) => r.id));
    return [...candidates.filter((r) => !ada.has(r.id)), ...tagged];
  }, [candidates, tagged]);
  const canMark = (j) => !!j?.manual_mark?.allowed && canCurrent("wms", j.manual_mark.permission || "scan");
  const toggleSel = (id) =>
    setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));
  // ADAPTASI P5 — saring → kelompok per dokumen asal → urutan layar. "Pilih semua" (baris tampil) dan "Pilih semua di
  // dokumen ini" (baris tampil kelompok itu) menambah di belakang pilihan dalam urutan layar.
  const titles = useMemo(() => docTitles(allCand), [allCand]);   // judul per kunci dokumen (berlabel sama → akhiran)
  const opts = useMemo(() => filterOptions(allCand, titles), [allCand, titles]);
  const groups = useMemo(() => groupRows(filterRows(allCand, filter), titles), [allCand, filter, titles]);
  const visibleIds = groups.flatMap((g) => g.rows.map((r) => r.id));
  const filtering = filterActive(filter);
  const selPos = new Map(selected.map((id, i) => [id, i + 1]));   // nomor urut cetak per roll terpilih
  const allVisibleSel = visibleIds.length > 0 && visibleIds.every((id) => selPos.has(id));
  const visSet = new Set(visibleIds);
  const loadedIds = new Set(allCand.map((r) => r.id));
  // pilihan yang tersembunyi saringan TETAP ikut dicetak — disebut agar tidak tercetak tanpa terlihat
  const hiddenSel = filtering ? selected.filter((id) => loadedIds.has(id) && !visSet.has(id)).length : 0;
  const setF = (k) => (v) => setFilter((f) => ({ ...f, [k]: v || "" }));
  const listTruncated = !!(candMeta?.truncated || taggedMeta?.truncated);

  // Paket A — tidak langsung membuat job: dialog konfirmasi (simulasi server) → "Cetak N label RFID" → panel progres.
  // ADAPTASI P5 — semua roll terpilih dari satu dokumen → `source` = kunci dokumen itu (job, Antrean Printer & C5
  // berlabel nomor dokumen; `roll_ids` tetap pilihan berurutan); selain itu "rfid_screen".
  const createJob = () => { setError(""); setConfirmSource(printSource(selected, allCand)); setConfirmOpen(true); };
  // KODE Task 8 — ganti tag massal: alasan bawaan "kode produk diganti" bila semua roll terpilih berlabel kode lama
  const canRetag = canCurrent("wms", "approve");
  const byId = new Map(allCand.map((r) => [r.id, r]));
  const retagReason = selected.length && selected.every((id) => byId.get(id)?.print_state === "kode_berubah")
    ? "kode_berubah" : "damaged";
  // Tinjauan Task 8 — roll TANPA tag tidak "diganti tagnya": mereka dicetak lewat "Cetak label RFID" (EPC baru biasa)
  const untaggedIds = new Set(candidates.map((r) => r.id));
  const untaggedSel = selected.filter((id) => untaggedIds.has(id)).length;
  // KODE perbaikan (i) — roll "kode berubah" berlabel QR saja: label QR kode baru lewat antrean printer (tanpa chip)
  const qrKodeIds = new Set(tagged.filter((r) => r.print_state === "kode_berubah" && r.label_jenis === "qr").map((r) => r.id));
  const qrKodeSel = selected.filter((id) => qrKodeIds.has(id));
  const [kirimQr, setKirimQr] = useState(false);   // G3-B — printer tujuannya dipilih dulu, sama dengan label RFID
  const labelQrTerkirim = async (data) => {
    setKirimQr(false);
    flash(queuedLabelText(data, " label QR kode baru menunggu printer. Tempel menimpa label lama."));
    setSelected((s) => s.filter((id) => !qrKodeIds.has(id))); await load();
    onChanged && onChanged();
  };
  const onJobCreated = async (job) => {
    // KODE Task 8 — roll "kode berubah" ikut dicetak: job "Ganti tag" (EPC baru) terpisah disebut juga
    const ganti = job.retag_job ? ` + job Ganti tag ${job.retag_job.job_number} (${job.retag_job.item_count} label EPC baru — cabut label lama).` : "";
    flash(`Job ${job.job_number} dibuat — ${job.item_count} label RFID menunggu printer.${ganti}`);
    setSelected([]); await load();
    onChanged && onChanged();
  };

  const openJob = async (jobId, keepSession = false) => {
    if (!keepSession) setSession(null);
    setError("");
    try {
      const r = await axios.get(`${API}/rfid/print-jobs/${jobId}`);
      setActiveJob(r.data);
      const s = await axios.get(`${API}/rfid/print-jobs`, { params: whId ? { warehouse_id: whId } : {} });
      setJobs(s.data.jobs || []);
      setJobMeta(metaOf(s.data, (s.data.jobs || []).length));
    } catch (e) { fail(e, "Gagal memuat job"); }
  };

  // Paket A — "Tandai Tercetak": konfirmasi + alasan; job tag RFID hanya tanpa printer RFID aktif (server `manual_mark`).
  const markPrinted = async () => {
    const rfidJob = (activeJob.kind || "rfid_tag") === "rfid_tag";
    const reason = await askReason({ title: `Tandai ${activeJob.job_number} tercetak tanpa printer?`, danger: true,
      message: rfidJob ? "Semua label ditandai tercetak TANPA bukti chip; tag baru aktif sesudah EPC-nya terbaca C5. Printer tidak akan mencetak job ini lagi."
        : "Semua label ditandai tercetak; printer tidak akan mencetak job ini lagi.",
      reasonLabel: "Alasan (mis. dicetak di printer lain)", reasonRequired: rfidJob });
    if (reason === null) return;
    setBusy(true);
    try { await axios.post(`${API}/rfid/print-jobs/${activeJob.id}/mark-printed`, { reason }); flash(rfidJob
      ? "Job ditandai tercetak — tempel tag ke roll, lalu jalankan Verifikasi: tag RFID baru aktif setelah EPC-nya terbaca (bukti chip)."
      : "Job ditandai tercetak — tempel label ke roll fisik."); await openJob(activeJob.id); await load(); }
    catch (e) { fail(e, "Gagal tandai tercetak"); } finally { setBusy(false); }
  };

  const startVerify = async () => {
    setBusy(true);
    try { const r = await axios.post(`${API}/rfid/print-jobs/${activeJob.id}/verify/start`); setSession(r.data); }
    catch (e) { fail(e, "Gagal mulai verifikasi"); } finally { setBusy(false); }
  };

  // UX-02 — unduh lewat apiClient (membawa X-Entity-Id terpilih), bukan href mentah
  // PRN-ERP P6 — job tag RFID diunduh TANPA perintah tulis/baca chip: mengirimnya manual di samping connector dulu
  // menghasilkan dua chip ber-EPC sama. Berkasnya hanya untuk uji tata letak.
  const isRfidJob = (activeJob?.kind || "rfid_tag") === "rfid_tag";
  const downloadZpl = async () => {
    setBusy(true);
    try {
      const r = await axios.get(`${API}/rfid/print-jobs/${activeJob.id}/zpl`, { responseType: "blob" });
      const url = URL.createObjectURL(r.data);
      const a = document.createElement("a");
      a.href = url; a.download = `${activeJob.job_number || "job-cetak"}${isRfidJob ? "-tanpa-chip" : ""}.zpl`;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      if (isRfidJob) flash("ZPL diunduh TANPA perintah tulis chip — hanya untuk uji tata letak. Label sungguhan dicetak connector.");
    } catch (e) { fail(e, "Gagal mengunduh ZPL"); } finally { setBusy(false); }
  };

  const sendScan = async (epcs, source = "manual") => {
    setBusy(true);
    try { const r = await axios.post(`${API}/rfid/verify-sessions/${session.id}/scan`, { epcs, source }); setSession(r.data); setScanInput(""); }
    catch (e) { fail(e, "Gagal kirim scan"); } finally { setBusy(false); }
  };

  const completeVerify = async () => {
    setBusy(true);
    try {
      const r = await axios.post(`${API}/rfid/verify-sessions/${session.id}/complete`);
      flash(r.data.result === "clean" ? "Verifikasi BERSIH — semua tag cocok."
        : r.data.result === "simulated" ? "Verifikasi SIMULASI — tidak dihitung sebagai bukti; status job & roll tidak berubah."
          : r.data.result === "checked" ? "Pemeriksaan selesai — putuskan label 'periksa' di Antrean Printer → Tinjau."
            : (r.data.manual_only || []).length ? `Verifikasi BERMASALAH — ${r.data.manual_only.length} label hanya ditempel, bukan dibaca perangkat. Ulangi dengan C5.`
              : "Verifikasi selesai DENGAN MASALAH — cek missing/extra lalu ulangi verifikasi.");
      await openJob(activeJob.id, true); await load(); onChanged && onChanged();
      setSession(r.data);
    } catch (e) { fail(e, "Gagal selesaikan verifikasi"); } finally { setBusy(false); }
  };

  const setRouting = async (routing) => {
    setBusy(true);
    try {
      const ids = (activeJob.items || []).map((i) => i.roll_id);
      await axios.post(`${API}/rfid/rolls/set-routing`, { roll_ids: ids, routing });
      flash(routing === "cross_dock" ? "Roll ditandai CROSS-DOCK (langsung kirim, tidak di-putaway)." : "Roll ditandai SIMPAN (masuk antrean putaway).");
      onChanged && onChanged();
    } catch (e) { fail(e, "Gagal set routing"); } finally { setBusy(false); }
  };

  // PRN-ERP I2 — hanya bacaan PERANGKAT (C5/reader) yang mencocokkan label; EPC tempel = catatan (`manual_only`).
  const scannedSet = new Set(session?.proof_epcs || []);
  const manualSet = new Set(session?.manual_epcs || []);
  // PRN-ERP K-E — label tindak lanjut ikut sesi sebagai "periksa": bukti hanya baca PERANGKAT (C5/reader).
  const checkSet = new Set((session?.expected || []).filter((e) => e.check).map((e) => e.epc));
  const checkReadSet = new Set(session?.check_read || []);
  const canVerify = activeJob && (activeJob.kind || "rfid_tag") === "rfid_tag" && session?.status !== "open"
    && (["printed", "partial", "needs_review", "verified_with_issues"].includes(activeJob.status)
      || (activeJob.status === "printing" && !activeJob.lease_live && (activeJob.stale_items || 0) > 0));
  // Klaim printer (RF-15) — printer mana yang sedang mengerjakan job + sisa waktu klaim
  const [nowTs, setNowTs] = useState(Date.now());
  const anyLease = jobs.some((j) => j.lease && j.status === "queued");
  useEffect(() => {
    if (!anyLease) return undefined;
    const t = setInterval(() => setNowTs(Date.now()), 1000);
    return () => clearInterval(t);
  }, [anyLease]);
  const leaseInfo = (j) => {
    if (!j?.lease || j.status !== "queued") return null;
    const left = Math.round((new Date(j.lease.expires_at).getTime() - nowTs) / 1000);
    const who = j.lease.device_name || "perangkat tanpa nama";
    return left > 0
      ? { live: true, low: left <= 60, text: `Dikerjakan ${who} · sisa klaim ${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}${left <= 60 ? " — HAMPIR HABIS" : ""}` }
      : { live: false, text: `Klaim ${who} kedaluwarsa — bisa diambil printer lain` };
  };
  const leaseCls = (li) => (li.low || !li.live ? "bg-[#FFF4E5] text-[#8C4A00]" : "bg-[#EAF2FF] text-[#0058CC]");
  const RetryBadge = ({ j }) => ((j.print_attempts || 0) > 2 ? (
    <span data-testid={`rfid-job-retry-${j.id}`} title="Job ditarik printer berkali-kali tanpa konfirmasi cetak — cek printer/media"
      className="mt-0.5 ml-1 inline-block rounded bg-[#FBE9E7] px-1.5 text-[10px] font-bold text-[#C0341D]">
      Diulang {j.print_attempts}× — cek printer</span>) : null);

  return (
    <div className="space-y-3" data-testid="rfid-print-panel">
      {error && <div data-testid="rfid-print-error" className="rounded-lg bg-[#FBE9E7] px-3 py-2 text-[12px] font-semibold text-[#C0341D]">{error}</div>}
      {msg && <div data-testid="rfid-print-msg" className="rounded-lg bg-[#E7F7EC] px-3 py-2 text-[12px] font-semibold text-[#1B7E3B]">{msg}</div>}

      <div className="grid gap-3 lg:grid-cols-2">
        {/* Kandidat cetak */}
        <SectionCard title={`Roll Siap Cetak Tag (${allCand.length})`} right={
          <div className="flex gap-1.5">
            <button data-testid="rfid-print-selectall" className="secondary-button text-[11px]" disabled={!visibleIds.length}
              onClick={() => setSelected((s) => toggleAll(s, visibleIds))}>
              {allVisibleSel ? "Batal pilih semua" : filtering ? `Pilih semua hasil (${visibleIds.length})` : "Pilih semua"}
            </button>
            {canRetag && (
              <button data-testid="rfid-print-retag" disabled={busy || selected.length === 0 || untaggedSel > 0}
                onClick={() => { setError(""); setRetagOpen(true); }} className="secondary-button text-[11px]"
                title={untaggedSel > 0
                  ? `${untaggedSel} roll terpilih belum bertag — roll tanpa tag dicetak lewat "Cetak label RFID", bukan Ganti tag`
                  : "EPC baru ditulis ke chip untuk semua roll terpilih dalam SATU job; tag lama berlaku sampai label barunya tercetak"}>
                <span className="flex items-center gap-1"><Tag size={12} /> Ganti tag (EPC baru) ({selected.length})</span>
              </button>)}
            {qrKodeIds.size > 0 && (
              <button data-testid="rfid-print-qr-kode" disabled={busy || qrKodeSel.length === 0} onClick={() => { setError(""); setKirimQr(true); }}
                className="secondary-button text-[11px]"
                title="Roll berlabel QR saja yang kode produknya berubah: label QR berkode baru (tanpa chip) lewat antrean printer">
                <span className="flex items-center gap-1"><Printer size={12} /> Cetak ulang label QR ({qrKodeSel.length})</span>
              </button>)}
            <button data-testid="rfid-print-create" disabled={busy || selected.length === 0} onClick={createJob}
              className="flex items-center gap-1 rounded-lg bg-[#0058CC] px-3 py-1.5 text-[12px] font-semibold text-white disabled:opacity-40">
              <Printer size={13} /> Cetak label RFID ({selected.length})
            </button>
          </div>}>
          {allCand.length > 0 && (
            <>
              <ListToolbar testId="rfid-print-toolbar"
                count={filtering ? `${visibleIds.length} dari ${allCand.length} roll` : `${allCand.length} roll`}>
                <SearchInput value={filter.text} onChange={setF("text")} testId="rfid-print-search"
                  placeholder="Cari nomor roll, produk, lot, atau dokumen" className="min-w-[200px] flex-1" />
                <FilterSelect testId="rfid-print-f-product" ariaLabel="Saring produk" clearable allLabel="Semua produk"
                  value={filter.product} onChange={setF("product")} options={opts.products} />
                <FilterSelect testId="rfid-print-f-lot" ariaLabel="Saring lot" clearable allLabel="Semua lot"
                  value={filter.lot} onChange={setF("lot")} options={opts.lots} />
                <FilterSelect testId="rfid-print-f-source" ariaLabel="Saring dokumen asal" clearable allLabel="Semua dokumen"
                  value={filter.source} onChange={setF("source")} options={opts.sources} />
              </ListToolbar>
              <p className="mb-2 flex flex-wrap items-center gap-x-2 text-fs-12 text-kn-text-2">
                <span data-testid="rfid-print-summary" className={selected.length ? "font-semibold text-kn-text" : undefined}>
                  {selectionSummary(selected, allCand)}</span>
                {hiddenSel > 0 && <span data-testid="rfid-print-summary-hidden" className="text-kn-warning-text">
                  · {hiddenSel} di luar saringan ikut dicetak</span>}
                {canRetag && untaggedSel > 0 && <span data-testid="rfid-print-retag-untagged" className="text-kn-text-2">
                  · Ganti tag hanya untuk roll bertag ({untaggedSel} belum bertag → Cetak label RFID)</span>}
                {selected.length > 0 && <button type="button" className="link-button" data-testid="rfid-print-clear-selection"
                  onClick={() => setSelected([])}>Kosongkan pilihan</button>}
              </p>
              {filtering && listTruncated && (
                <p className="mb-2 text-fs-12 text-kn-warning-text" data-testid="rfid-print-filter-limit">
                  Pencarian & saringan hanya mencakup {allCand.length} roll yang sudah dimuat — roll lain belum tampil
                  (lihat catatan batas daftar di bawah).</p>)}
            </>
          )}
          {allCand.length === 0 ? <EmptyBox icon={PackageCheck} loading={listSt.loading} error={listSt.error} onRetry={load} what="roll tanpa tag" text="Tidak ada roll tanpa tag di gudang ini." />
            : visibleIds.length === 0 ? (
              <div data-testid="rfid-print-filter-empty" className="rounded-lg bg-[#FAFAFB] px-3 py-4 text-center text-fs-12 text-kn-text-2">
                Tidak ada roll yang cocok dengan pencarian atau saringan.{" "}
                <button type="button" className="link-button" data-testid="rfid-print-filter-clear"
                  onClick={() => setFilter(NO_FILTER)}>Hapus pencarian & saringan</button>
              </div>
            ) : (
            <div className="max-h-72 space-y-2 overflow-y-auto">
              {groups.map((g, gi) => {
                const ids = g.rows.map((r) => r.id);
                const allSel = ids.every((id) => selPos.has(id));
                return (
                  <div key={g.key || "__tanpa_dokumen__"} data-testid={`rfid-print-group-${gi}`} data-source-label={g.label}
                    data-source-key={g.key}>
                    <div className="sticky top-0 z-[1] flex items-center gap-2 bg-white px-1 py-1">
                      <span className="min-w-0 truncate text-fs-12 font-bold" data-testid={`rfid-print-group-title-${gi}`}>{g.label}</span>
                      <span className="whitespace-nowrap text-fs-12 text-kn-text-2" data-testid={`rfid-print-group-count-${gi}`}>{ids.length} roll</span>
                      <button type="button" className="link-button ml-auto whitespace-nowrap text-fs-12"
                        data-testid={`rfid-print-group-selectall-${gi}`} onClick={() => setSelected((s) => toggleAll(s, ids))}
                        aria-label={`${allSel ? "Batal pilih" : "Pilih semua"} roll ${g.label}`}>
                        {allSel ? "Batal pilih dokumen ini" : "Pilih semua di dokumen ini"}</button>
                    </div>
                    <div className="space-y-1">
                      {g.rows.map((r) => (
                        <label key={r.id} data-testid={`rfid-print-cand-${r.id}`}
                          className="flex cursor-pointer items-center gap-2 rounded-lg bg-[#FAFAFB] px-2 py-1.5 hover:bg-[#F0F4FA]">
                          <input type="checkbox" checked={selPos.has(r.id)} onChange={() => toggleSel(r.id)} />
                          <span className="min-w-0 flex-1">
                            <span className="block text-[12px] font-semibold">{r.roll_no} · {r.sku || "—"}
                              {r.print_state === "tag_belum_chip" && <span className="ml-1 rounded bg-[#FFF4E5] px-1 text-[9.5px] font-bold text-[#8C4A00]"
                                data-testid={`rfid-print-cand-tagged-${r.id}`} title="Roll sudah ber-tag tetapi label RFID-nya belum pernah dicetak — EPC yang ada ditulis ke chip">tag belum dicetak</span>}
                              {r.print_state === "kode_berubah" && r.label_jenis !== "qr" && <span className="ml-1 rounded bg-[#E8F0FE] px-1 text-[9.5px] font-bold text-[#0B4BA8]"
                                data-testid={`rfid-print-cand-kode-${r.id}`} title={`Kode produk diganti — label tertempel masih mencetak kode lama ${r.kode_lama || ""}. Dicetak ulang dengan ganti tag: EPC baru ditulis ke chip, tag lama dipensiunkan, label lama dicabut.`}>kode berubah</span>}
                              {r.print_state === "kode_berubah" && r.label_jenis === "qr" && <span className="ml-1 rounded bg-[#E8F0FE] px-1 text-[9.5px] font-bold text-[#0B4BA8]"
                                data-testid={`rfid-print-cand-kode-${r.id}`} title={`Kode produk diganti — label QR tertempel masih mencetak kode lama ${r.kode_lama || ""}. Cetak ulang label QR berkode baru (tanpa chip) lalu tempel menimpa label lama.`}>kode berubah · QR</span>}
                              {selPos.has(r.id) && <span className="ml-1 text-[10px] font-normal text-[#0058CC]">#{selPos.get(r.id)}</span>}</span>
                            <span className="block truncate text-[11px] text-[#6B6B73]">{r.product_name} — {q(r.length_remaining)} {r.unit} · Lot {r.lot || "—"}</span>
                          </span>
                        </label>
                      ))}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
          {taggedMeta?.truncated && (
            <p className="mt-1 text-[11px] text-[#8C4A00]" data-testid="rfid-print-tagged-limit">
              Daftar "tag belum dicetak" dibatasi {taggedMeta.count} roll pertama — cetak bertahap; sisanya tampil sesudah
              job ini dibuat (atau cetak dari dokumennya).</p>)}
          <ListLimitNote meta={candMeta} noun="roll" onMore={() => loadMore("cand")} loading={moreBusy === "cand"}
            testId="rfid-print-cand-limit" />
        </SectionCard>

        {/* Daftar job */}
        <SectionCard title={`Print Jobs (${jobs.length})`} right={
          <ExportMenu dataset="rfid_print_jobs" label="job-cetak-label" testId="rfid-jobs-export"
            filters={[whId && ["warehouse_id", "eq", whId]]} sort={[{ key: "created_at", dir: "desc" }]} />}>
          {jobs.length === 0 ? <EmptyBox icon={Printer} loading={listSt.loading} error={listSt.error} onRetry={load} what="job cetak" text="Belum ada print job." /> : (
            <div className="max-h-72 space-y-1 overflow-y-auto">
              {jobs.map((j) => {
                const [color, label] = JOB_STATUS[j.status] || ["gray", j.status];
                return (
                  <button key={j.id} data-testid={`rfid-job-${j.id}`} onClick={() => openJob(j.id)}
                    className={`flex w-full items-center gap-2 rounded-lg border px-2 py-1.5 text-left ${
                      activeJob?.id === j.id ? "border-[#0058CC] bg-[#EAF2FF]" : "border-[#F0F0F2] bg-white hover:bg-[#FAFAFB]"}`}>
                    <span className="min-w-0 flex-1">
                      <span className="block text-[12px] font-bold">{j.job_number} <span className="font-normal text-[#6B6B73]">· {j.item_count} {j.kind === "qr_label" ? "label QR" : "tag"}</span>
                        {j.kind === "qr_label" && <span className="ml-1 rounded bg-[#EAF2FF] px-1 text-[9.5px] font-bold text-[#0058CC]" data-testid={`rfid-job-kind-${j.id}`}>QR</span>}</span>
                      <span className="block text-[10.5px] text-[#8E8E93]">{j.warehouse_name} · {fmtTime(j.created_at)} · {j.created_by}</span>
                      {leaseInfo(j) && (
                        <span data-testid={`rfid-job-lease-${j.id}`} data-low={leaseInfo(j).low ? "1" : "0"}
                          className={`mt-0.5 inline-block rounded px-1.5 text-[10px] font-semibold ${leaseCls(leaseInfo(j))}`}>
                          <Printer size={9} className="mr-0.5 inline" />{leaseInfo(j).text}</span>)}
                      {j.status === "queued" && <RetryBadge j={j} />}
                      {j.counts && j.status !== "queued" && <span className="block text-[10px] text-[#6B6B73]" data-testid={`rfid-job-progress-${j.id}`}>{jobProgress(j)}</span>}
                      {!j.lease && j.status === "printed" && j.printed_via === "device" && (
                        <span data-testid={`rfid-job-printedby-${j.id}`} className="mt-0.5 block text-[10px] text-[#1B7F4B]">Dicetak printer {j.printed_by_device}</span>)}
                    </span>
                    <Pill color={color}>{label}</Pill>
                  </button>
                );
              })}
            </div>
          )}
          <ListLimitNote meta={jobMeta} noun="job" onMore={() => loadMore("jobs")} loading={moreBusy === "jobs"}
            testId="rfid-jobs-limit" />
        </SectionCard>
      </div>

      {confirmOpen && <PrintRfidDialog rollIds={selected} source={confirmSource} onClose={() => setConfirmOpen(false)}
        onCreated={onJobCreated} />}
      {retagOpen && <PrintRfidDialog mode="retag" rollIds={selected} title="Ganti tag (EPC baru)" defaultReason={retagReason}
        onClose={() => setRetagOpen(false)} onCreated={onJobCreated} />}

      {kirimQr && <KirimLabelQrModal rolls={qrKodeSel.map((id) => byId.get(id))} source={printSource(qrKodeSel, allCand)} onClose={() => setKirimQr(false)} onSent={labelQrTerkirim} />}

      {/* Detail job aktif + verifikasi — pop-up (INV-UI-08), bukan saudara di bawah daftar. */}
      {activeJob && (
        <DetailModal onClose={() => { setActiveJob(null); setSession(null); }} size="lg"
          label={`Rincian job cetak ${activeJob.job_number}`} testId="rfid-job-detail-modal">
        <SectionCard title={`${activeJob.job_number} — ${activeJob.item_count} ${activeJob.kind === "qr_label" ? "label QR (tanpa encode RFID)" : "tag"}`} right={
          <div className="flex flex-wrap gap-1.5">
            <button data-testid="rfid-job-close" onClick={() => { setActiveJob(null); setSession(null); }}
              className="secondary-button text-[11px]"><X size={12} /> Tutup</button>
            <button data-testid="rfid-job-zpl" disabled={busy} onClick={downloadZpl}
              title={isRfidJob ? "ZPL tanpa perintah tulis chip — hanya untuk uji tata letak; label sungguhan dicetak connector" : undefined}
              className="secondary-button text-[11px]"><Download size={12} /> {isRfidJob ? "Unduh ZPL (tanpa chip)" : "Unduh ZPL"}</button>
            {activeJob.status === "queued" && canMark(activeJob) && (
              <button data-testid="rfid-job-printed" disabled={busy} onClick={markPrinted}
                className="flex items-center gap-1 rounded-lg bg-[#FF9500] px-3 py-1.5 text-[11px] font-semibold text-white disabled:opacity-40">
                <Printer size={12} /> Tandai Tercetak
              </button>
            )}
            {canVerify && (
              <button data-testid="rfid-job-verify" disabled={busy} onClick={startVerify}
                className="flex items-center gap-1 rounded-lg bg-[#0058CC] px-3 py-1.5 text-[11px] font-semibold text-white disabled:opacity-40">
                <ScanLine size={12} /> {activeJob.status === "printed" && !session ? "Mulai Verifikasi" : "Ulangi Verifikasi"}
              </button>
            )}
            {activeJob.status.startsWith("verified") && (
              <>
                <button data-testid="rfid-routing-store" disabled={busy} onClick={() => setRouting("store")}
                  className="flex items-center gap-1 rounded-lg bg-[#1B7F4B] px-3 py-1.5 text-[11px] font-semibold text-white disabled:opacity-40">
                  <PackageCheck size={12} /> SIMPAN KE RAK
                </button>
                <button data-testid="rfid-routing-crossdock" disabled={busy} onClick={() => setRouting("cross_dock")}
                  className="flex items-center gap-1 rounded-lg bg-[#6B219A] px-3 py-1.5 text-[11px] font-semibold text-white disabled:opacity-40">
                  <ArrowRight size={12} /> CROSS-DOCK
                </button>
              </>
            )}
          </div>}>
          <JobProgressHeader job={activeJob} testId="rfid-job-progress" />
          {activeJob.status === "queued" && !canMark(activeJob) && activeJob.manual_mark?.reason && (
            <p className="mb-2 text-[11px] text-[#6B6B73]" data-testid="rfid-job-printed-hint">{activeJob.manual_mark.reason}</p>)}
          {(() => { const li = leaseInfo(jobs.find((j) => j.id === activeJob.id) || activeJob); return li && (
            <p data-testid="rfid-job-detail-lease" className={`mb-2 rounded-lg px-3 py-1.5 text-[11.5px] font-semibold ${leaseCls(li)}`}>
              <Printer size={12} className="mr-1 inline" />{li.text} · percobaan ke-{activeJob.print_attempts || 1}
              {(activeJob.print_attempts || 0) > 2 && <span className="ml-1 text-[#C0341D]">· sudah diulang {activeJob.print_attempts}× — cek printer/media label</span>}</p>); })()}
          <div className="overflow-x-auto">
            <table className="w-full text-[12px]">
              <thead><tr className="border-b border-[#EFF0F2] text-left text-[10.5px] text-[#8E8E93]">
                <th className="py-1.5 pr-2">#</th><th className="pr-2">EPC</th><th className="pr-2">Roll</th><th className="pr-2">Produk</th><th className="pr-2">Label</th>
                {session && <th className="pr-2 text-center">Scan</th>}
              </tr></thead>
              <tbody>
                {(activeJob.items || []).map((i) => (
                  <tr key={i.roll_id} className="border-b border-[#F5F5F7]">
                    <td className="py-1.5 pr-2 tabular-nums text-[#6B6B73]">{i.seq || ""}</td>
                    <td className="pr-2 font-mono text-[11px] font-semibold">{i.epc}</td>
                    <td className="pr-2">{i.roll_no}</td>
                    <td className="pr-2 text-[#6B6B73]">{i.sku} · {i.product_name}</td>
                    <td className="pr-2">{i.status ? <Pill color={(ITEM_STATUS[i.status] || ["gray"])[0]}>{(ITEM_STATUS[i.status] || [null, i.status])[1]}</Pill> : "—"}
                      {checkSet.has(i.epc) && <span className="ml-1 rounded bg-[#FFF4E5] px-1 text-[9.5px] font-bold text-[#8C4A00]" data-testid={`rfid-verify-check-${i.item_id}`}>periksa</span>}</td>
                    {session && (
                      <td className="pr-2 text-center">
                        {(checkSet.has(i.epc) ? checkReadSet.has(i.epc) : scannedSet.has(i.epc))
                          ? <CheckCircle2 size={14} className="mx-auto text-[#1B7F4B]" />
                          : manualSet.has(i.epc)
                            ? <span className="text-[10px] font-semibold text-[#8C4A00]" data-testid={`rfid-verify-manual-${i.item_id}`}>ditempel (bukan bukti)</span>
                            : <span className="text-[10px] text-[#8E8E93]">belum</span>}
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {session && session.status === "open" && (
            <div className="mt-3 rounded-lg border border-[#DCE6F5] bg-[#F7FAFF] p-3" data-testid="rfid-verify-session">
              <p className="text-[12px] font-bold">Sesi Verifikasi Handheld — {session.matched_count ?? 0}/{session.expected_count ?? session.expected?.length} cocok</p>
              <p className="mb-2 text-[11px] text-[#8C4A00]" data-testid="rfid-verify-proof-note">Bukti chip hanya dari pindaian
                perangkat: buka C5 → "Verifikasi cetak" lalu pindai labelnya. EPC yang ditempel di sini hanya CATATAN — tidak
                mengaktifkan tag dan tidak membuat verifikasi bersih.</p>
              {(session.check_count || 0) > 0 && (
                <p className="mb-2 rounded bg-[#FFF4E5] px-2 py-1 text-[11px] text-[#8C4A00]" data-testid="rfid-verify-check-note">
                  {session.check_count} label perlu diperiksa (hasil cetak tidak pasti) · terbaca perangkat {(session.check_read || []).length}.
                  Untuk label periksa hanya bacaan C5/reader yang dihitung — EPC yang ditempel di sini tidak. Keputusannya di Antrean Printer → Tinjau.</p>)}
              <textarea data-testid="rfid-verify-input" className="field h-16 w-full font-mono text-[11px]"
                placeholder="E2XX-XXXX-…" value={scanInput} onChange={(e) => setScanInput(e.target.value)} />
              <div className="mt-2 flex flex-wrap gap-1.5">
                <button data-testid="rfid-verify-send" disabled={busy || !scanInput.trim()}
                  onClick={() => sendScan(scanInput.split(/[\s,;]+/).filter(Boolean))}
                  className="rounded-lg bg-[#0058CC] px-3 py-1.5 text-[11px] font-semibold text-white disabled:opacity-40">
                  Catat EPC (bukan bukti)
                </button>
                <button data-testid="rfid-verify-simulate" disabled={busy}
                  onClick={() => sendScan((session.expected || []).map((e) => e.epc), "simulated")}
                  className="flex items-center gap-1 rounded-lg border border-[#0058CC] px-3 py-1.5 text-[11px] font-semibold text-[#0058CC] disabled:opacity-40">
                  <Zap size={12} /> Simulasi (tidak sah)
                </button>
                <button data-testid="rfid-verify-complete" disabled={busy} onClick={completeVerify}
                  className="ml-auto rounded-lg bg-[#1B7F4B] px-3 py-1.5 text-[11px] font-semibold text-white disabled:opacity-40">
                  Selesaikan Verifikasi
                </button>
              </div>
            </div>
          )}
          {session && session.status === "completed" && (
            <div className={`mt-3 rounded-lg p-3 text-[12px] ${session.result === "clean" ? "bg-[#E6F6EC] text-[#1B7F4B]" : "bg-[#FFF4E5] text-[#8C4A00]"}`}
              data-testid="rfid-verify-result">
              <p className="font-bold" data-testid="rfid-verify-result-label">{session.result === "clean" ? "✓ BERSIH — semua tag cocok dengan job"
                : session.result === "simulated" ? "⚠ SIMULASI — bukan bukti fisik, job & roll tidak berubah"
                  : session.result === "checked" ? "Pemeriksaan selesai — putuskan label di Antrean Printer → Tinjau" : "⚠ Selesai dengan masalah"}</p>
              {session.manual_only?.length > 0 && <p className="mt-1" data-testid="rfid-verify-result-manual">Hanya ditempel, belum dibaca perangkat ({session.manual_only.length}) — tag tidak diaktifkan.</p>}
              {session.missing?.length > 0 && <p className="mt-1">Missing ({session.missing.length}): <span className="font-mono text-[11px]">{session.missing.join(", ")}</span></p>}
              {session.extra?.length > 0 && <p className="mt-1">Extra ({session.extra.length}): <span className="font-mono text-[11px]">{session.extra.join(", ")}</span></p>}
            </div>
          )}
        </SectionCard>
        </DetailModal>
      )}
    </div>
  );
}
