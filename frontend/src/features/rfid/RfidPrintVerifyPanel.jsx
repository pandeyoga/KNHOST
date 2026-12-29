/**
 * RfidPrintVerifyPanel (FASE R1) — cetak tag RFID massal + sesi verifikasi handheld.
 * Alur: pilih roll belum-ber-tag → Print Job (ZPL utk printer Chainway) → tandai
 * tercetak → verifikasi (expected vs scanned) → routing SIMPAN / CROSS-DOCK.
 * Paket A/B (20 Des 2026): "Cetak label RFID (N)" membuka dialog KONFIRMASI (`PrintRfidDialog`, urutan pilihan dipakai
 * sebagai urutan cetak) lalu panel progres; daftar memuat juga roll ber-tag yang label RFID-nya belum dicetak;
 * "Tandai Tercetak" = konfirmasi + alasan, job tag RFID hanya tanpa printer aktif & dengan izin persetujuan.
 * ADAPTASI P5 (spec mode adaptasi §6.6): daftar dicari (nomor roll / produk / lot / dokumen), disaring (produk, lot,
 * dokumen asal), dikelompokkan per dokumen asal (`source_label` server) dengan "Pilih semua di dokumen ini"; "Pilih
 * semua" = hasil saring; ringkasan "N roll · X yd"; urutan stabil per nomor roll. Kata carinya disaring server di semua roll;
 * saringan barang, lot, dan dokumen atas daftar yang sudah dimuat. Urutan pilihan tetap = urutan cetak.
 * KODE Task 8 (pemilik 22 Des) — aksi massal "Ganti tag (EPC baru)" untuk roll terpilih (izin `wms.approve`): dialog
 * konfirmasi gaya Paket A (`PrintRfidDialog mode="retag"`) → SATU job untuk semua roll (satu tugas cek di C5). Roll "kode
 * berubah" yang ikut "Cetak label RFID" juga diganti tagnya (bukan label teks — R-T8a).
 * KODE perbaikan (persiapan ganti kode, butir i) — roll berlabel QR saja (tanpa tag RFID) yang kodenya berubah tampil
 * bertanda "kode berubah · QR" dan dicetak ulang lewat "Cetak ulang label QR (N)" (job `qr_label`, tanpa chip). Roll yang
 * ada di dua daftar (tanpa tag & kode berubah) tampil sekali.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowRight, CheckCircle2, Download, PackageCheck, Printer, ScanLine, Tag } from "lucide-react";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import ExportMenu from "../../components/ExportMenu";   // FIX-4: tombol baku Unduh (Excel/CSV, Pusat Export)
import FilterSelect from "../../components/FilterSelect";
import ListToolbar from "../../components/ListToolbar";
import ResponsiveTable from "../../components/ResponsiveTable";
import RowMenu from "../../components/RowMenu";
import SearchInput from "../../components/SearchInput";
import SaringanPt from "../../components/SaringanPt";
import { canCurrent } from "../../config/roles";
import { LIVE_HEAVY_MIN_MS } from "../../hooks/useLive";
import { liveLimit, useLoadTurn } from "../../hooks/useLiveList";
import axios, { API } from "../../services/apiClient";
import { askReason } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";   // review I-4: galat berbentuk objek (409 PRINTER_ACTIVE) jadi teks
import { queuedLabelText } from "../../utils/labelQueue";   // KODE perbaikan (i): pesan antrean label QR
import ListLimitNote from "../wms/ListLimitNote";   // FIX-7 (B3b LST-01)
import JobProgressHeader from "./JobProgressHeader";
import { KirimLabelQrModal } from "./KirimLabelQr";
import PrintRfidDialog from "./PrintRfidDialog";   // Paket A: konfirmasi sebelum cetakan dibuat
import { docTitles, filterActive, filterOptions, filterRows, groupRows, printSource, selectionSummary, toggleAll,
  SCREEN_SOURCE } from "./printCandidateList";
// PREP-F: status cetakan dan tiap label dipakai bersama dengan Antrean Printer (cetak sebagian, tidak pasti, gagal).
import { ITEM_STATUS, JOB_STATUS, KIND_LABEL, jobProgress } from "./printerLabels";
import { useTunda } from "../mobile/bersama/bagian";
import { fmtTime, Pill, q } from "./rfidShared";
import { RFID_TOPICS, useRfidLive } from "./useRfidLive";   // DS-T17: data seketika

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
  // Kata carinya disaring server di semua roll, jadi roll yang belum dimuat pun ditemukan. `cariMuat` = kata cari daftar yang sedang tampil.
  const cari = useTunda(filter.text.trim());
  const [cariMuat, setCariMuat] = useState("");
  const saringMuat = () => ({ ...(whId ? { warehouse_id: whId } : {}), ...(cari ? { q: cari } : {}) });
  const kenal = useRef(new Map());      // roll yang pernah dimuat: yang sudah dipilih tetap terhitung walau daftarnya sudah berganti
  const load = async (opts) => {
    const turn = loadTurn(opts);
    if (!turn.quiet) { setListSt((x) => ({ ...x, loading: true })); setError(""); }
    try {
      const params = whId ? { warehouse_id: whId } : {};
      const [u, j, t] = await Promise.all([
        axios.get(`${API}/rfid/untagged-rolls`, { params: { ...saringMuat(), ...(turn.quiet ? liveLimit(candidates.length, 500, 2000) : {}) } }),
        axios.get(`${API}/rfid/print-jobs`, { params: { ...params, ...(turn.quiet ? liveLimit(jobs.length, 100, 500) : {}) } }),
        axios.get(`${API}/rfid/print-candidates`, { params: saringMuat() }).catch(() => ({ data: { rolls: [] } })),
      ]);
      if (!turn.current()) return;
      setCariMuat(cari);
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
        const u = await axios.get(`${API}/rfid/untagged-rolls`, { params: { ...saringMuat(), skip: candidates.length } });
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
  useEffect(() => { load(); setSelected([]); kenal.current.clear(); setFilter(NO_FILTER); setActiveJob(null); setSession(null); }, [whId, selectedEntity]); // eslint-disable-line
  const cariLalu = useRef(cari);
  useEffect(() => { if (cariLalu.current !== cari) { cariLalu.current = cari; load(); } }, [cari]); // eslint-disable-line react-hooks/exhaustive-deps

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
    const semua = [...candidates.filter((r) => !ada.has(r.id)).map((r) => ({ ...r, tanpa_tag: true })), ...tagged];
    semua.forEach((r) => kenal.current.set(r.id, r));
    return semua;
  }, [candidates, tagged]);
  const terpilih = selected.map((id) => kenal.current.get(id)).filter(Boolean);
  const canMark = (j) => !!j?.manual_mark?.allowed && canCurrent("wms", j.manual_mark.permission || "scan");
  const toggleSel = (id) =>
    setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));
  // ADAPTASI P5 — saring → kelompok per dokumen asal → urutan layar. "Pilih semua" (baris tampil) dan "Pilih semua di
  // dokumen ini" (baris tampil kelompok itu) menambah di belakang pilihan dalam urutan layar.
  const titles = useMemo(() => docTitles(allCand), [allCand]);   // judul per kunci dokumen (berlabel sama → akhiran)
  const opts = useMemo(() => filterOptions(allCand, titles), [allCand, titles]);
  const groups = useMemo(() => groupRows(filterRows(allCand, { ...filter, text: filter.text.trim() === cariMuat ? "" : filter.text }), titles), [allCand, filter, titles, cariMuat]);
  const visibleIds = groups.flatMap((g) => g.rows.map((r) => r.id));
  const filtering = filterActive(filter);
  const selPos = new Map(selected.map((id, i) => [id, i + 1]));   // nomor urut cetak per roll terpilih
  const allVisibleSel = visibleIds.length > 0 && visibleIds.every((id) => selPos.has(id));
  const visSet = new Set(visibleIds);
  // pilihan yang tersembunyi saringan TETAP ikut dicetak — disebut agar tidak tercetak tanpa terlihat
  const hiddenSel = filtering ? terpilih.filter((r) => !visSet.has(r.id)).length : 0;
  const setF = (k) => (v) => setFilter((f) => ({ ...f, [k]: v || "" }));
  const listTruncated = !!(candMeta?.truncated || taggedMeta?.truncated);

  // Paket A — tidak langsung membuat job: dialog konfirmasi (simulasi server) → "Cetak N label RFID" → panel progres.
  // ADAPTASI P5 — semua roll terpilih dari satu dokumen → `source` = kunci dokumen itu (job, Antrean Printer & C5
  // berlabel nomor dokumen; `roll_ids` tetap pilihan berurutan); selain itu "rfid_screen".
  const createJob = () => { setError(""); setConfirmSource(printSource(selected, terpilih)); setConfirmOpen(true); };
  // KODE Task 8 — ganti tag massal: alasan bawaan "kode produk diganti" bila semua roll terpilih berlabel kode lama
  const canRetag = canCurrent("wms", "approve");
  const byId = kenal.current;
  const retagReason = selected.length && selected.every((id) => byId.get(id)?.print_state === "kode_berubah")
    ? "kode_berubah" : "damaged";
  // Tinjauan Task 8 — roll TANPA tag tidak "diganti tagnya": mereka dicetak lewat "Cetak label RFID" (EPC baru biasa)
  const untaggedSel = terpilih.filter((r) => r.tanpa_tag).length;
  // KODE perbaikan (i) — roll "kode berubah" berlabel QR saja: label QR kode baru lewat antrean printer (tanpa chip)
  const qrKodeIds = new Set([...tagged, ...terpilih].filter((r) => r.print_state === "kode_berubah" && r.label_jenis === "qr").map((r) => r.id));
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
    const ganti = job.retag_job ? ` Ditambah cetakan ganti tag ${job.retag_job.job_number}: ${job.retag_job.item_count} label, label lamanya dicabut.` : "";
    flash(`Cetakan ${job.job_number} dibuat, ${job.item_count} label RFID menunggu printer.${ganti}`);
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
    } catch (e) { fail(e, "Gagal memuat cetakan"); }
  };

  // Paket A — "Tandai Tercetak": konfirmasi + alasan; job tag RFID hanya tanpa printer RFID aktif (server `manual_mark`).
  const markPrinted = async () => {
    const rfidJob = (activeJob.kind || "rfid_tag") === "rfid_tag";
    const reason = await askReason({ title: `Tandai ${activeJob.job_number} tercetak tanpa printer?`, danger: true,
      message: rfidJob ? "Semua label ditandai tercetak tanpa bukti chip. Tag baru aktif sesudah terbaca C5. Printer tidak akan mencetaknya lagi."
        : "Semua label ditandai tercetak. Printer tidak akan mencetaknya lagi.",
      reasonLabel: "Alasan (mis. dicetak di printer lain)", reasonRequired: rfidJob });
    if (reason === null) return;
    setBusy(true);
    try { await axios.post(`${API}/rfid/print-jobs/${activeJob.id}/mark-printed`, { reason }); flash(rfidJob
      ? "Sudah ditandai tercetak. Tempel tag ke roll, lalu verifikasi: tag baru aktif sesudah terbaca alat."
      : "Sudah ditandai tercetak. Tempel labelnya ke roll."); await openJob(activeJob.id); await load(); }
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
      a.href = url; a.download = `${activeJob.job_number || "cetakan"}${isRfidJob ? "-tanpa-chip" : ""}.zpl`;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      if (isRfidJob) flash("Berkas label diunduh tanpa perintah tulis chip, hanya untuk uji tata letak.");
    } catch (e) { fail(e, "Gagal mengunduh berkas label"); } finally { setBusy(false); }
  };

  const sendScan = async (epcs, source = "manual") => {
    setBusy(true);
    try { const r = await axios.post(`${API}/rfid/verify-sessions/${session.id}/scan`, { epcs, source }); setSession(r.data); setScanInput(""); }
    catch (e) { fail(e, "Gagal mengirim kode"); } finally { setBusy(false); }
  };

  const completeVerify = async () => {
    setBusy(true);
    try {
      const r = await axios.post(`${API}/rfid/verify-sessions/${session.id}/complete`);
      flash(r.data.result === "clean" ? "Verifikasi selesai, semua tag cocok."
        : r.data.result === "simulated" ? "Verifikasi simulasi tidak dihitung sebagai bukti. Status label dan roll tidak berubah."
          : r.data.result === "checked" ? "Pemeriksaan selesai. Putuskan labelnya di Antrean Printer, tombol Tinjau."
            : (r.data.manual_only || []).length ? `${r.data.manual_only.length} label hanya ditempel kodenya, belum dibaca alat. Ulangi dengan C5.`
              : "Ada tag yang tidak cocok. Periksa daftarnya, lalu ulangi verifikasi.");
      await openJob(activeJob.id, true); await load(); onChanged && onChanged();
      setSession(r.data);
    } catch (e) { fail(e, "Gagal selesaikan verifikasi"); } finally { setBusy(false); }
  };

  const setRouting = async (routing) => {
    setBusy(true);
    try {
      const ids = (activeJob.items || []).map((i) => i.roll_id);
      await axios.post(`${API}/rfid/rolls/set-routing`, { roll_ids: ids, routing });
      flash(routing === "cross_dock" ? "Roll ditandai langsung dikirim, tidak disimpan ke rak." : "Roll ditandai disimpan ke rak dan masuk antrean simpan.");
      onChanged && onChanged();
    } catch (e) { fail(e, "Gagal menyimpan arah roll"); } finally { setBusy(false); }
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
      ? { live: true, low: left <= 60, text: `Dikerjakan ${who}, sisa ${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}` }
      : { live: false, text: `${who} berhenti, bisa diambil printer lain` };
  };
  const leaseCls = (li) => (li.low || !li.live ? "text-kn-warning-text" : "text-kn-action");
  const tutupJob = () => { setActiveJob(null); setSession(null); };
  const leaseAktif = activeJob && leaseInfo(jobs.find((j) => j.id === activeJob.id) || activeJob);
  const tandaKode = (r) => {
    if (r.print_state === "tag_belum_chip") return { teks: "tag belum dicetak", id: `rfid-print-cand-tagged-${r.id}`, title: "Roll sudah bertag, tetapi label RFID-nya belum pernah dicetak." };
    if (r.print_state !== "kode_berubah") return null;
    return r.label_jenis === "qr"
      ? { teks: "kode berubah, label QR", id: `rfid-print-cand-kode-${r.id}`, title: `Label QR yang tertempel masih memakai kode lama ${r.kode_lama || ""}. Cetak ulang label QR, lalu tempel menimpa label lama.` }
      : { teks: "kode berubah", id: `rfid-print-cand-kode-${r.id}`, title: `Label yang tertempel masih memakai kode lama ${r.kode_lama || ""}. Dicetak ulang dengan ganti tag, lalu label lama dicabut.` };
  };

  return (
    <div className="space-y-4" data-testid="rfid-print-panel">
      <ErrorNotice message={activeJob ? "" : error} onDismiss={() => setError("")} testId="rfid-print-error" />
      {msg && <div data-testid="rfid-print-msg" role="status" className="text-fs-13 font-semibold text-kn-success-text">{msg}</div>}

      <section className="space-y-2" data-testid="rfid-print-candidates">
            <ListToolbar judul={`Roll siap cetak tag (${allCand.length})`} testId="rfid-print-toolbar" actions={(<>
          {visibleIds.length > 0 && <Button testId="rfid-print-selectall" onClick={() => setSelected((x) => toggleAll(x, visibleIds))}>{allVisibleSel ? "Batal pilih semua" : filtering ? `Pilih semua hasil (${visibleIds.length})` : "Pilih semua"}</Button>}
          {canRetag && (
            <Button icon={Tag} testId="rfid-print-retag" disabled={busy || selected.length === 0 || untaggedSel > 0} onClick={() => { setError(""); setRetagOpen(true); }}
              title={untaggedSel > 0 ? `${untaggedSel} roll terpilih belum bertag. Pakai tombol "Cetak label RFID".` : "Tag baru untuk semua roll terpilih; tag lama berlaku sampai label barunya tercetak."}>Ganti tag ({selected.length})</Button>)}
          {qrKodeIds.size > 0 && (
            <Button icon={Printer} testId="rfid-print-qr-kode" disabled={busy || qrKodeSel.length === 0} onClick={() => { setError(""); setKirimQr(true); }}
              title="Untuk roll berlabel QR yang kode produknya berubah.">Cetak ulang label QR ({qrKodeSel.length})</Button>)}
          <Button jenis="utama" icon={Printer} testId="rfid-print-create" disabled={busy || selected.length === 0} onClick={createJob}>Cetak label RFID ({selected.length})</Button>
            </>)} count={filtering ? `${visibleIds.length} dari ${allCand.length} roll` : `${allCand.length} roll`}>
              {(allCand.length > 0 || filtering) && (<>
              <SearchInput value={filter.text} onChange={setF("text")} testId="rfid-print-search" placeholder="Cari nomor roll, produk, lot, atau dokumen" />
              <SaringanPt />
              <FilterSelect testId="rfid-print-f-product" ariaLabel="Saring produk" clearable allLabel="Semua produk" value={filter.product} onChange={setF("product")} options={opts.products} />
              <FilterSelect testId="rfid-print-f-lot" ariaLabel="Saring lot" clearable allLabel="Semua lot" value={filter.lot} onChange={setF("lot")} options={opts.lots} />
              <FilterSelect testId="rfid-print-f-source" ariaLabel="Saring dokumen asal" clearable allLabel="Semua dokumen" value={filter.source} onChange={setF("source")} options={opts.sources} />
            <p className="flex basis-full flex-wrap items-center gap-x-3 text-fs-13 text-kn-text-2">
              <span data-testid="rfid-print-summary" className={selected.length ? "font-semibold text-kn-text" : undefined}>{selectionSummary(selected, terpilih)}</span>
              {hiddenSel > 0 && <span data-testid="rfid-print-summary-hidden" className="text-kn-warning-text">{hiddenSel} di luar saringan ikut dicetak</span>}
              {canRetag && untaggedSel > 0 && <span data-testid="rfid-print-retag-untagged">Ganti tag hanya untuk roll bertag ({untaggedSel} belum bertag)</span>}
              {selected.length > 0 && <Button jenis="teks" kecil testId="rfid-print-clear-selection" onClick={() => setSelected([])}>Kosongkan pilihan</Button>}
            </p>
            {(filter.product || filter.lot || filter.source) && listTruncated && <p className="text-fs-12 text-kn-warning-text" data-testid="rfid-print-filter-limit">Saringan barang, lot, dan dokumen hanya atas {allCand.length} roll yang sudah dimuat. Kotak cari mencakup semua roll.</p>}
              </>)}
            </ListToolbar>
        {allCand.length === 0 && !filtering ? (
          <EmptyState kind={listSt.error ? "error" : listSt.loading ? "loading" : "empty"} error={listSt.error} onRetry={load} what="roll tanpa tag" title={!listSt.error && !listSt.loading ? "Tidak ada roll tanpa tag di gudang ini." : undefined} compact />
        ) : visibleIds.length === 0 ? (
          <div data-testid="rfid-print-filter-empty" className="py-6 text-center text-fs-13 text-kn-text-2">Tidak ada roll yang cocok.{" "}
            <Button jenis="teks" kecil testId="rfid-print-filter-clear" onClick={() => setFilter(NO_FILTER)}>Hapus saringan</Button></div>
        ) : (
          <div className="section-card max-h-[420px] !overflow-y-auto">
            {groups.map((g, gi) => {
              const ids = g.rows.map((r) => r.id);
              const allSel = ids.every((id) => selPos.has(id));
              return (
                <div key={g.key || "__tanpa_dokumen__"} data-testid={`rfid-print-group-${gi}`} data-source-label={g.label} data-source-key={g.key}>
                  <div className="sticky top-0 z-[1] flex items-center gap-2 bg-kn-neutral-soft px-2 py-1 text-fs-13">
                    <b className="min-w-0 truncate" data-testid={`rfid-print-group-title-${gi}`}>{g.label}</b>
                    <span className="whitespace-nowrap text-kn-text-2" data-testid={`rfid-print-group-count-${gi}`}>{ids.length} roll</span>
                    <Button jenis="teks" kecil className="ml-auto whitespace-nowrap" testId={`rfid-print-group-selectall-${gi}`} onClick={() => setSelected((x) => toggleAll(x, ids))}
                      aria-label={`${allSel ? "Batal pilih" : "Pilih semua"} roll ${g.label}`}>{allSel ? "Batal pilih dokumen ini" : "Pilih semua di dokumen ini"}</Button>
                  </div>
                  {g.rows.map((r) => {
                    const t = tandaKode(r);
                    return (
                      <label key={r.id} data-testid={`rfid-print-cand-${r.id}`} className="grid min-h-[40px] cursor-pointer grid-cols-[20px_1fr_auto] items-center gap-x-3 border-t border-kn-divider px-2 py-1.5 text-fs-13 sm:grid-cols-[20px_150px_1fr_90px_auto]">
                        <input type="checkbox" checked={selPos.has(r.id)} onChange={() => toggleSel(r.id)} aria-label={`Pilih roll ${r.roll_no}`} />
                        <span className="min-w-0"><b>{r.roll_no}</b>{selPos.has(r.id) && <span className="ml-1 text-kn-action">#{selPos.get(r.id)}</span>}
                          <span className="block truncate text-kn-text-2 sm:hidden">{r.product_name}{r.lot ? `, lot ${r.lot}` : ""}</span></span>
                        <span className="hidden min-w-0 truncate sm:block" title={r.sku}>{r.product_name}{r.lot ? <span className="text-kn-text-2">, lot {r.lot}</span> : ""}</span>
                        <span className="text-right tabular-nums">{q(r.length_remaining)} {r.unit}</span>
                        <span className="col-span-3 text-fs-12 text-kn-warning-text sm:col-span-1">{t && <span data-testid={t.id} title={t.title}>{t.teks}</span>}</span>
                      </label>
                    );
                  })}
                </div>
              );
            })}
          </div>
        )}
        {taggedMeta?.truncated && <p className="text-fs-12 text-kn-warning-text" data-testid="rfid-print-tagged-limit">Daftar "tag belum dicetak" dibatasi {taggedMeta.count} roll pertama. Sisanya tampil sesudah cetakan ini dibuat.</p>}
        <ListLimitNote meta={candMeta} noun="roll" onMore={() => loadMore("cand")} loading={moreBusy === "cand"} testId="rfid-print-cand-limit" />
      </section>

      <section className="space-y-2" data-testid="rfid-print-jobs">
        <ListToolbar testId="rfid-jobs-toolbar" count={`${jobs.length} cetakan`} actions={(
          <ExportMenu dataset="rfid_print_jobs" label="cetakan-label" testId="rfid-jobs-export" filters={[whId && ["warehouse_id", "eq", whId]]} sort={[{ key: "created_at", dir: "desc" }]} />
        )}><h3 className="text-fs-14 font-bold">Riwayat cetakan</h3></ListToolbar>
        <ResponsiveTable testId="rfid-jobs" rows={jobs} rowKey="id" rowTestId={(j) => `rfid-job-${j.id}`} what="cetakan" loading={listSt.loading} error={listSt.error} onRetry={load} empty="Belum ada cetakan."
          activeKey={activeJob?.id} onRowClick={(j) => openJob(j.id)} columns={[
            { key: "job_number", header: "Cetakan", render: (j) => <b>{j.job_number}</b> },
            { key: "kind", header: "Jenis", render: (j) => <span data-testid={`rfid-job-kind-${j.id}`}>{KIND_LABEL[j.kind || "rfid_tag"] || j.kind}</span> },
            { key: "item_count", header: "Label", align: "right" },
            { key: "status", header: "Status", mobile: "badge", render: (j) => <Pill color={(JOB_STATUS[j.status] || ["gray"])[0]}>{(JOB_STATUS[j.status] || [])[1] || j.status}</Pill> },
            { key: "hasil", header: "Hasil", wrap: true, lebar: 260, render: (j) => {
              const li = leaseInfo(j);
              return (
                <>
                  {li && <span data-testid={`rfid-job-lease-${j.id}`} data-low={li.low ? "1" : "0"} className={leaseCls(li)}>{li.text}</span>}
                  {j.counts && j.status !== "queued" && <span data-testid={`rfid-job-progress-${j.id}`}>{jobProgress(j)}</span>}
                  {j.status === "queued" && (j.print_attempts || 0) > 2 && <span data-testid={`rfid-job-retry-${j.id}`} className="block text-fs-12 text-kn-danger-text">Diulang {j.print_attempts} kali, cek printernya</span>}
                  {!j.lease && j.status === "printed" && j.printed_via === "device" && <span data-testid={`rfid-job-printedby-${j.id}`} className="block text-fs-12 text-kn-text-2">Dicetak {j.printed_by_device}</span>}
                </>
              );
            } },
            { key: "warehouse_name", header: "Gudang" },
            { key: "created_at", header: "Dibuat", mobile: "subtitle", render: (j) => <>{fmtTime(j.created_at)}<span className="block text-fs-12 text-kn-text-2">{j.created_by}</span></> },
          ]} />
        <ListLimitNote meta={jobMeta} noun="cetakan" onMore={() => loadMore("jobs")} loading={moreBusy === "jobs"} testId="rfid-jobs-limit" />
      </section>

      {confirmOpen && <PrintRfidDialog rollIds={selected} source={confirmSource} onClose={() => setConfirmOpen(false)}
        onCreated={onJobCreated} />}
      {retagOpen && <PrintRfidDialog mode="retag" rollIds={selected} title="Ganti tag" defaultReason={retagReason}
        onClose={() => setRetagOpen(false)} onCreated={onJobCreated} />}

      {kirimQr && <KirimLabelQrModal rolls={qrKodeSel.map((id) => byId.get(id))} source={printSource(qrKodeSel, allCand)} onClose={() => setKirimQr(false)} onSent={labelQrTerkirim} />}

      {/* Rincian cetakan + verifikasi = jendela (INV-UI-08), bukan saudara di bawah daftar. */}
      {activeJob && (
        <DetailPopup open onClose={tutupJob} error={error} onDismissError={() => setError("")} title={`Cetakan ${activeJob.job_number}`} subtitle={`${activeJob.item_count} ${activeJob.kind === "qr_label" ? "label QR, tanpa tag RFID" : "tag RFID"}`}
          maxWidth="max-w-5xl" testId="rfid-job-detail-modal"
          footer={(
            <div className="flex flex-wrap justify-end gap-2">
              <RowMenu teks="Lainnya" testId="rfid-job-menu" items={[
                { key: "zpl", label: isRfidJob ? "Unduh berkas label (tanpa chip)" : "Unduh berkas label", icon: Download, disabled: busy, testId: "rfid-job-zpl", onClick: downloadZpl,
                  title: isRfidJob ? "Hanya untuk uji tata letak. Label sungguhan dicetak printer." : "" },
                activeJob.status === "queued" && canMark(activeJob) && { key: "tandai", label: "Tandai tercetak", icon: Printer, disabled: busy, testId: "rfid-job-printed", onClick: markPrinted },
              ]} />
              {activeJob.status.startsWith("verified") && (
                <>
                  <Button icon={ArrowRight} testId="rfid-routing-crossdock" disabled={busy} onClick={() => setRouting("cross_dock")}>Langsung dikirim</Button>
                  <Button icon={PackageCheck} testId="rfid-routing-store" disabled={busy} onClick={() => setRouting("store")}>Simpan ke rak</Button>
                </>
              )}
              {canVerify && <Button jenis="utama" icon={ScanLine} testId="rfid-job-verify" disabled={busy} onClick={startVerify}>{activeJob.status === "printed" && !session ? "Mulai verifikasi" : "Ulangi verifikasi"}</Button>}
            </div>
          )}>
          <JobProgressHeader job={activeJob} testId="rfid-job-progress" />
          {activeJob.status === "queued" && !canMark(activeJob) && activeJob.manual_mark?.reason && <p className="mb-2 text-fs-13 text-kn-text-2" data-testid="rfid-job-printed-hint">{activeJob.manual_mark.reason}</p>}
          {leaseAktif && (
            <p data-testid="rfid-job-detail-lease" className={`mb-2 text-fs-13 ${leaseCls(leaseAktif)}`}>{leaseAktif.text}. Percobaan ke-{activeJob.print_attempts || 1}.
              {(activeJob.print_attempts || 0) > 2 && <span className="text-kn-danger-text"> Sudah diulang {activeJob.print_attempts} kali, cek printernya.</span>}</p>)}

          {session && session.status === "open" && (
            <section className="mb-3 space-y-2 border-y border-kn-divider py-3" data-testid="rfid-verify-session">
              <h4 className="text-fs-14 font-bold">Verifikasi: {session.matched_count ?? 0} dari {session.expected_count ?? session.expected?.length} cocok</h4>
              <p className="text-fs-13 text-kn-text-2" data-testid="rfid-verify-proof-note">Di C5 buka Verifikasi cetak, lalu pindai labelnya. Kode yang ditempel di sini hanya catatan, bukan bukti.</p>
              {(session.check_count || 0) > 0 && <p className="text-fs-13 text-kn-warning-text" data-testid="rfid-verify-check-note">{session.check_count} label perlu diperiksa, {(session.check_read || []).length} sudah terbaca alat. Putuskan di Antrean Printer, tombol Tinjau.</p>}
              <label className="block"><span className="field-label">Kode tag</span>
                <textarea data-testid="rfid-verify-input" className="field h-16 w-full font-mono" placeholder="E2XX-XXXX-…" value={scanInput} onChange={(e) => setScanInput(e.target.value)} />
              </label>
              <div className="flex flex-wrap gap-2">
                <Button testId="rfid-verify-send" disabled={busy || !scanInput.trim()} onClick={() => sendScan(scanInput.split(/[\s,;]+/).filter(Boolean))}>Catat kode (bukan bukti)</Button>
                <Button testId="rfid-verify-simulate" disabled={busy} onClick={() => sendScan((session.expected || []).map((e) => e.epc), "simulated")}>Simulasi</Button>
                <Button jenis="utama" className="ml-auto" testId="rfid-verify-complete" disabled={busy} onClick={completeVerify}>Selesaikan verifikasi</Button>
              </div>
            </section>
          )}
          {session && session.status === "completed" && (
            <section className="mb-3 space-y-1 border-y border-kn-divider py-3 text-fs-13" data-testid="rfid-verify-result">
              <p className={`font-bold ${session.result === "clean" ? "text-kn-success-text" : "text-kn-warning-text"}`} data-testid="rfid-verify-result-label">{session.result === "clean" ? "Semua tag cocok"
                : session.result === "simulated" ? "Hanya simulasi, bukan bukti"
                  : session.result === "checked" ? "Pemeriksaan selesai. Putuskan labelnya di Antrean Printer, tombol Tinjau." : "Selesai, ada yang tidak cocok"}</p>
              {session.manual_only?.length > 0 && <p data-testid="rfid-verify-result-manual">{session.manual_only.length} label hanya ditempel kodenya, tagnya belum aktif.</p>}
              {session.missing?.length > 0 && <p>Tidak terbaca ({session.missing.length}): <span className="font-mono">{session.missing.join(", ")}</span></p>}
              {session.extra?.length > 0 && <p>Bukan dari cetakan ini ({session.extra.length}): <span className="font-mono">{session.extra.join(", ")}</span></p>}
            </section>
          )}

          <ResponsiveTable testId="rfid-job-items" rows={activeJob.items || []} rowKey="roll_id" what="label" columns={[
            { key: "seq", header: "No", align: "right", mobile: "hidden" },
            { key: "roll_no", header: "Roll", render: (i) => <b>{i.roll_no}</b> },
            { key: "product_name", header: "Barang", mobile: "subtitle", render: (i) => i.product_name || i.sku },
            { key: "epc", header: "Kode tag", lebar: 230, render: (i) => <span className="font-mono">{i.epc}</span> },
            { key: "status", header: "Label", mobile: "badge", render: (i) => (
              <>{i.status && <Pill color={(ITEM_STATUS[i.status] || ["gray"])[0]}>{(ITEM_STATUS[i.status] || [null, i.status])[1]}</Pill>}
                {checkSet.has(i.epc) && <span className="block text-fs-12 text-kn-warning-text" data-testid={`rfid-verify-check-${i.item_id}`}>perlu diperiksa</span>}</>) },
            session && { key: "baca", header: "Terbaca", render: (i) => ((checkSet.has(i.epc) ? checkReadSet.has(i.epc) : scannedSet.has(i.epc))
              ? <CheckCircle2 size={16} className="text-kn-success-text" aria-label="Terbaca alat" />
              : manualSet.has(i.epc) ? <span className="text-kn-warning-text" data-testid={`rfid-verify-manual-${i.item_id}`}>ditempel (bukan bukti)</span> : <span className="text-kn-text-2">belum</span>) },
          ].filter(Boolean)} />
        </DetailPopup>
      )}
    </div>
  );
}
