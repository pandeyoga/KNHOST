/**
 * Barang Keluar — daftar tugas ambil dan kirim (tabel berhalaman: pelanggan, barang, tanggal kirim, sudah diambil), dan
 * jendela kerjanya (`outbound/PanelAmbilKirim`). Ambil melebihi pesanan ditandai jingga.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { rememberDocEntities } from "../../services/docEntityRegistry";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import SaringanGudang from "../../components/SaringanGudang";
import ResponsiveTable from "../../components/ResponsiveTable";
import { apiErrorText } from "../../utils/apiError";
import { parseDecimal } from "../../utils/decimalInput";
import { notifySuccess } from "../../utils/feedback";
import { askConfirm } from "../../services/confirmService";
import FormModal from "../../components/FormModal";
import { formatDateShort, formatQty } from "../../utils/formatters";
import { QcTugas } from "../../components/QcStatusBadge";
import { Badge, HeldMark } from "./OutboundScanBadges";
import PanelAmbilKirim from "./outbound/PanelAmbilKirim";
import { PitaBelumTurun } from "./outbound/TahanKirim";   // C5 — barang yang tugasnya menunggu syarat bayar
import { useLocationScope } from "./LocationScopeBadge";
import ExportMenu from "../../components/ExportMenu";   // FIX-4 — tombol baku Unduh (Excel/CSV, Pusat Export)
import HelpTip from "../../components/HelpTip";
import DocNumber, { docEntityId } from "../../components/DocNumber";   // FIX-8 (UI-58) — nomor dokumen satu skema tampilan
import StatusBadge from "../../components/StatusBadge";   // FIX-8 — lencana baku
import ListToolbar from "../../components/ListToolbar";
import SearchInput from "../../components/SearchInput";
import SaringanPt from "../../components/SaringanPt";
import { warehouseOptions } from "./warehouseOptions";
import SavedViewsMenu from "../../components/SavedViewsMenu";   // FIX-8 (K-B4-12) — tampilan tersimpan
import usePagedRows from "../../hooks/usePagedRows";
import useSavedViews from "../../hooks/useSavedViews";
import { ROLE_OPTIONS } from "../../config/roles";
import ListLimitNote, { metaFromHeaders } from "./ListLimitNote";   // FIX-7 (B3b LST-01)
import { freshClass, liveLimit, useFreshIds, useLive, useLoadTurn } from "../../hooks/useLiveList";   // DS-T9
import { LIVE_TOPICS_WMS } from "./liveWmsTopics";
import SaringanKerja, { kirimanTugas, ringkasKirim, useSaringanKerja } from "./SaringanKerja";   // G3-A — tanggal kirim, kota, pengantar

const HELP = "Klik satu tugas, pindai roll yang disebut, lalu kirim. Surat jalan terbit sendiri. Potong contoh dan potong roll ada di tab "
  + "Cutting; contoh muncul di sini sesudah diterima Admin Cutting.";

const BASE_OUT_VIEW = { filters: {}, sort: null, columns: [], mode: "" };

export default function OutboundScanInterface({ user, focusTaskId = "", onFocusConsumed }) {
  const locScope = useLocationScope();   // FIX-3b (B3b K-B3b-08) — "Ambil alih tugas" untuk supervisor lokasi
  const [tasks, setTasks] = useState([]);
  const [listMeta, setListMeta] = useState(null);     // FIX-7 — jumlah sungguhan dari server (header X-Total-Count)
  const [moreBusy, setMoreBusy] = useState(false);
  const [loading, setLoading] = useState(false);
  const [fetched, setFetched] = useState(false);
  const [error, setError] = useState("");
  const [selectedTask, setSelectedTask] = useState(null);
  const [filterStatus, setFilterStatus] = useState("all");
  // Trial 22 Okt (F2) — pencarian & filter (dulu hanya chip status): no. pesanan, pelanggan, produk/SKU, gudang, jenis.
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("all");
  const [whFilter, setWhFilter] = useState("");
  const [loadErr, setLoadErr] = useState(null);   // FIX-8 (UI-49) — galat muat (403 ≠ "tidak ada tugas")
  const kerja = useSaringanKerja("keluar");
  // FIX-8 (K-B4-12) — tampilan tersimpan daftar tugas keluar: status, gudang, jenis (SO/Sample). Cakupan tidak ikut.
  const outViewHook = useSavedViews("wms.outbound_tasks", {
    state: { filters: { status: filterStatus, warehouse_id: whFilter, kind, ...kerja.nilai }, sort: null, columns: [], mode: "" },
    base: BASE_OUT_VIEW,
    apply: (st) => { setFilterStatus(st.filters.status || "all"); setWhFilter(st.filters.warehouse_id || ""); setKind(st.filters.kind || "all");
      kerja.ubah(Object.fromEntries(Object.keys(kerja.nilai).map((k) => [k, st.filters[k] || ""]))); },
  });

  const [cameraActive, setCameraActive] = useState(false);
  const [scanData, setScanData] = useState({ actual_qty: 0, batch: "", lot: "", roll_id: "", bin_id: "" });
  const [rollCode, setRollCode] = useState("");
  const [rollInfo, setRollInfo] = useState(null);

  /** Cari roll fisik dari kode scan/ketik → jumlah/lot/batch/bin diturunkan dari master roll (tidak diketik).
   *  Roll yang benar untuk tugas ini adalah roll yang DICADANGKAN untuk pesanannya (status reserved/
   *  committed/…), jadi pencarian tidak dibatasi status "available"; kelayakan dicek sama seperti server. */
  const SHIPPABLE = ["committed", "packed", "picked", "reserved"];
  // Uji alur A1 (pelatihan 18 Nov) — klik [Kirim Pengambilan] juga memicu onBlur kotak kode roll → pencarian roll kedua
  // yang jawabannya tiba SESUDAH pengambilan tercatat, lalu kotak hijau "Roll …" + data scan muncul lagi (klik ulang =
  // ditolak server). Nomor urut pencarian: jawaban yang sudah usang (ada pencarian/pengambilan lebih baru) diabaikan.
  const resolveSeq = useRef(0);
  const resolveRoll = async (code) => {
    const q = String(code || "").trim();
    if (!q) return;
    const seq = ++resolveSeq.current;
    try {
      const res = await axios.get(`${API}/inventory/rolls`, { params: { q, limit: 20, ...(selectedTask?.product_id ? { product_id: selectedTask.product_id } : {}) } });
      if (seq !== resolveSeq.current) return;
      const list = Array.isArray(res.data) ? res.data : (res.data?.items || []);
      const roll = list.find(r => String(r.roll_no || "").toLowerCase() === q.toLowerCase() || r.id === q);
      if (!roll) { setRollInfo(null); setError(`Roll "${q}" tidak ditemukan untuk ${selectedTask?.product_name || selectedTask?.sku || "barang tugas ini"}.`); return; }
      const problems = [];
      if (selectedTask?.warehouse_id && roll.warehouse_id !== selectedTask.warehouse_id) problems.push(`ada di gudang ${roll.warehouse_name || "lain"}, bukan ${selectedTask.warehouse_name || "gudang tugas"}`);
      if (selectedTask?.entity_id && roll.owner_entity_id && roll.owner_entity_id !== selectedTask.entity_id) problems.push(`milik ${roll.owner_entity_name || "PT lain"}`);
      if ((roll.reserved_ref || {}).id !== selectedTask?.order_id || !SHIPPABLE.includes(roll.status)) problems.push(`belum disisihkan untuk pesanan ini`);
      if (problems.length) { setRollInfo(null); setError(`Roll ${roll.roll_no || q} tidak bisa diambil: ${problems.join("; ")}.`); return; }
      setRollInfo(roll);
      setScanData({ actual_qty: Number(roll.length_remaining) || 0, batch: roll.batch || "", lot: roll.lot || "", roll_id: roll.id, bin_id: roll.bin_id || roll.location_code || "" });
      setError("");
    } catch (e) { setError(apiErrorText(e, "Gagal mencari roll.")); }
  };

  const [showEscalateModal, setShowEscalateModal] = useState(false);
  const [escalationReason, setEscalationReason] = useState("");
  // FASE P5 — galat eskalasi tampil DI DALAM pop-upnya. Kalau dikirim ke bilah halaman,
  // ia tertutup pop-up itu sendiri dan operator hanya melihat tombol yang "tidak jalan".
  const [escalateError, setEscalateError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [shipQty, setShipQty] = useState("");          // Sub-fase 1.8 — qty kirim parsial
  const [lastShipment, setLastShipment] = useState(null);

  useEffect(() => { fetchTasks(); }, [filterStatus, kerja.param]);   // eslint-disable-line react-hooks/exhaustive-deps

  // Deep-link dari Meja Admin Gudang ("Buka WMS") — sorot & buka tugas yang diklik.
  useEffect(() => {
    if (!focusTaskId || loading || !fetched) return;
    const t = tasks.find((x) => x.id === focusTaskId);
    if (t) {
      setSelectedTask(t);
    } else if (filterStatus !== "scheduled") {
      // Cek UI UAT v3 — tugas "Ambil di Gudang" yang masih ditahan tidak ada di daftar "Semua": dulu [Kerjakan]
      // dari Meja Saya membuka layar tanpa tugas terpilih. Kini pindah ke filter Terjadwal lalu memilihnya.
      axios.get(`${API}/outbound/tasks`, { params: { status: "scheduled" } })
        .then((r) => { if ((r.data || []).some((x) => x.id === focusTaskId)) setFilterStatus("scheduled"); else onFocusConsumed?.(); })
        .catch(() => onFocusConsumed?.());
      return;
    }
    onFocusConsumed?.();
  }, [focusTaskId, tasks, loading, fetched]); // eslint-disable-line

  // Cek UI UAT v3 (S2) — respons aksi (scan-pick/rilis/kirim/potong) = tugas mentah tanpa pengayaan daftar
  // (nama pelanggan, status bayar CBD/DP). Dulu menggantikan tugas terpilih → "Customer:" kosong & panel
  // "Tertahan bayar" hilang tepat saat barang siap dikirim. Kini digabung ke data yang sudah diperkaya.
  const withEnrichment = (prev, next) => (next && prev && prev.id === next.id ? { ...prev, ...next } : next);

  // DS-T9 — `{quiet}` (sinyal seketika): tanpa spinner, "Muat berikutnya" tetap (limit), gagal diam, tugas baru disorot.
  // Sesudah hasil aksi digabung lokal (ambil/potong sampel/gerbang bayar) → `loadTurn.dropQuiet()`: muat ulang diam yang
  // mungkin membaca SEBELUM aksi dibuang (tinjauan: picked_qty mundur); sinyal tulisan aksi itu memuat ulang sesudahnya.
  const loadTurn = useLoadTurn(); const { freshIds, markFrom } = useFreshIds();
  const fetchTasks = async (opts) => {
    const turn = loadTurn(opts);
    if (!turn.quiet) setLoading(true);
    try {
      const lim = turn.quiet ? liveLimit(tasks.length, 200).limit : 0;
      const params = [filterStatus !== "all" && `status=${filterStatus}`, lim && `limit=${lim}`,
        kerja.aktif && new URLSearchParams(kerja.param).toString()].filter(Boolean).join("&");
      const res = await axios.get(`${API}/outbound/tasks${params ? `?${params}` : ""}`);
      if (!turn.current()) return;
      if (turn.quiet) markFrom(tasks, res.data);
      // FIX-1 (K-B1-02) — antrean lintas PT di gedung lokasi kerja: aksi tugas dikirim atas nama PT tugasnya.
      setTasks(rememberDocEntities(res.data));
      setListMeta(metaFromHeaders(res, (res.data || []).length));
      setSelectedTask((cur) => (cur ? res.data.find((t) => t.id === cur.id) || cur : cur));
      if (!turn.quiet) setError("");   // diam: galat aksi (ambil/kirim/cari roll) yang sedang dibaca tidak dihapus
      setLoadErr(null);
    } catch (e) { if (turn.current() && !turn.quiet) { setLoadErr(e); } }
    finally { if (turn.end()) { setLoading(false); setFetched(true); } }
  };
  useLive(LIVE_TOPICS_WMS.outbound, (o) => fetchTasks(o), { anyEntity: true });   // daftar lintas PT

  // FIX-7 (B3b LST-01) — dulu 200 tugas terbaru tanpa tanda; kini "Muat berikutnya" dari server (skip = sudah dimuat).
  const loadMoreTasks = async () => {
    setMoreBusy(true);
    try {
      const res = await axios.get(`${API}/outbound/tasks`, {
        params: { ...(filterStatus !== "all" ? { status: filterStatus } : {}), ...kerja.param, skip: tasks.length } });
      const seen = new Set(tasks.map((t) => t.id));
      const next = [...tasks, ...rememberDocEntities(res.data || []).filter((t) => !seen.has(t.id))];
      setTasks(next);
      const m = metaFromHeaders(res, next.length);
      setListMeta(m ? { ...m, shown: next.length, skip: 0 } : null);
    } catch (e) { setError(apiErrorText(e, "Gagal memuat tugas berikutnya.")); } finally { setMoreBusy(false); }
  };

  const startCamera = async () => {
    try {
      const { BrowserMultiFormatReader } = await import("@zxing/browser");
      const reader = new BrowserMultiFormatReader();
      const el = document.getElementById("outbound-video-compact");
      if (!el) return;
      await reader.decodeFromVideoDevice(null, el, (result) => {
        if (result) { setRollCode(result.getText()); resolveRoll(result.getText()); stopCamera(); }
      });
      setCameraActive(true);
    } catch { setError("Gagal membuka kamera. Beri izin kamera pada peramban, atau ketik kode roll secara manual."); }
  };

  const stopCamera = () => {
    const el = document.getElementById("outbound-video-compact");
    if (el?.srcObject) { el.srcObject.getTracks().forEach(t => t.stop()); el.srcObject = null; }
    setCameraActive(false);
  };

  const handleScanPick = async () => {
    if (!selectedTask || !scanData.roll_id || scanData.actual_qty <= 0) {
      setError("Pindai rollnya dulu. Jumlahnya mengikuti panjang roll, tidak diketik.");
      return;
    }
    setSubmitting(true);
    try {
      const res = await axios.post(`${API}/outbound/tasks/${selectedTask.id}/scan-pick`, null, { params: scanData });
      resolveSeq.current += 1;   // pencarian roll yang masih berjalan (onBlur) tidak boleh mengisi ulang form
      setTasks(prev => prev.map(t => t.id === selectedTask.id ? withEnrichment(t, res.data) : t));
      setSelectedTask((cur) => withEnrichment(cur, res.data)); loadTurn.dropQuiet();   // DS-T9 — lihat fetchTasks
      setScanData({ actual_qty: 0, batch: "", lot: "", roll_id: "", bin_id: "" });
      setRollCode(""); setRollInfo(null);
      setError("");
      notifySuccess("Pengambilan tercatat",
        `Terkumpul ${formatQty(res.data?.picked_qty || 0)} dari ${formatQty(res.data?.quantity || 0)} ${res.data?.unit || ""}.`);
    } catch (e) { setError(apiErrorText(e, "Gagal mencatat pengambilan.")); }
    finally { setSubmitting(false); }
  };

  const handleDispatch = async (partial = false) => {
    if (!selectedTask) return;
    const picked = Number(selectedTask.picked_qty || 0);
    const shipped = Number(selectedTask.shipped_qty || 0);
    const maxShip = Math.round((Math.min(picked, selectedTask.quantity) - shipped) * 100) / 100;
    if (maxShip <= 0) {
      setError("Belum ada barang yang sudah diambil. Catat pengambilannya dulu sebelum mengirim.");
      return;
    }
    let qty = maxShip;
    if (partial) {
      qty = parseDecimal(shipQty);
      if (!qty || qty <= 0 || qty > maxShip + 0.01) {
        setError(`Jumlah kirim harus antara 1 dan ${formatQty(maxShip)} ${selectedTask.unit || ""}.`);
        return;
      }
    }
    const ok = await askConfirm({
      title: `Kirim ${formatQty(qty)} ${selectedTask.unit || ""}?`,
      message: `Surat jalan diterbitkan dan stok keluar dari ${selectedTask.warehouse_name || "gudang"}`
        + `${qty < maxShip - 0.001 ? ". Sisanya bisa dikirim menyusul" : ""}.`,
      confirmLabel: "Kirim sekarang",
      testId: "outbound-dispatch-confirm",
    });
    if (!ok) return;
    setSubmitting(true);
    try {
      const res = await axios.post(`${API}/outbound/tasks/${selectedTask.id}/dispatch`, null,
        qty < maxShip - 0.001 ? { params: { ship_qty: qty } } : {});
      const sj = res.data?.shipment?.shipment_no;
      setShipQty("");
      setLastShipment(res.data?.shipment || null);
      await fetchTasks();
      setSelectedTask((cur) => withEnrichment(cur, res.data?.task || null));
      setError("");
      notifySuccess("Barang terkirim", sj ? `Surat jalan ${sj}` : "Surat jalan sudah diterbitkan.");
    } catch (e) { setError(apiErrorText(e, "Gagal mengirim barang.")); }
    finally { setSubmitting(false); }
  };

  // Trial 22 Okt (F1) — potong sample/catalogue dikerjakan di tab Cutting; paket sample baru tampil di sini setelah
  // hasil potong DITERIMA Admin Cutting (siap kirim). Dulu tugas potong bercampur dengan tugas ambil SO.
  const readyToShip = (t) => Math.round((Math.min(Number(t.picked_qty || 0), Number(t.quantity || 0)) - Number(t.shipped_qty || 0)) * 100) / 100 > 0;
  const visibleTasks = useMemo(() => {
    const term = q.toLowerCase().trim();
    return (tasks || []).filter((t) => {
      const smp = t.task_subtype === "sample_cut";
      if (smp && !(Number(t.picked_qty || 0) > 0 && t.cutting_handoff?.received_at)) return false;
      if (kind === "so" && smp) return false;
      if (kind === "sample" && !smp) return false;
      if (whFilter && t.warehouse_id !== whFilter) return false;
      if (!term) return true;
      return [t.order_number, t.customer_name, t.product_name, t.sku, t.warehouse_name].filter(Boolean).join(" ").toLowerCase().includes(term);
    });
  }, [tasks, q, kind, whFilter]);
  const warehousesInList = useMemo(() => warehouseOptions(tasks, whFilter), [tasks, whFilter]);
  // Trial 22 Okt (A2) — semua tugas kiriman ini di gudang ini yang siap kirim → SATU Surat Jalan.
  // G1-E (SJ-2, keputusan O13-1) — itulah SATU MUATAN: semua barang yang dipindai untuk truk ini → satu nomor SJ.
  const siblingsReady = selectedTask ? (tasks || []).filter((t) => t.order_id === selectedTask.order_id
    && t.warehouse_id === selectedTask.warehouse_id && kirimanTugas(t) === kirimanTugas(selectedTask) && !["dispatched", "cancelled", "escalated"].includes(t.status) && readyToShip(t)) : [];
  const handleDispatchBatch = async () => {
    const ok = await askConfirm({
      title: `Kirim satu muatan ${selectedTask.order_number}?`,
      message: `${siblingsReady.length} barang yang sudah dipindai di ${selectedTask.warehouse_name || "gudang ini"} naik satu kendaraan`
        + " dengan satu nomor surat jalan. Daftar rollnya menjadi lampiran.",
      confirmLabel: "Kirim sekarang", testId: "outbound-dispatch-batch-confirm",
    });
    if (!ok) return;
    setSubmitting(true);
    try {
      const { data } = await axios.post(`${API}/outbound/so/${selectedTask.order_id}/dispatch-batch`, null, { params: {
        warehouse_id: selectedTask.warehouse_id, ...(kirimanTugas(selectedTask) ? { rencana_id: kirimanTugas(selectedTask) } : {}) } });
      setLastShipment((data.shipments || [])[0] || null);
      await fetchTasks();
      setError("");
      notifySuccess("Barang terkirim", `Surat jalan ${data.shipment_no}, ${data.lines} barang, ${formatQty(data.qty)} ${data.unit || ""}`);
    } catch (e) { setError(apiErrorText(e, "Gagal mengirim barang.")); }
    finally { setSubmitting(false); }
  };

  const handleRelease = async () => {
    if (!selectedTask) return;
    const ok = await askConfirm({
      title: "Siapkan barangnya sekarang?",
      message: "Tugas masuk antrean sekarang, sebelum tanggal ambilnya, sehingga petugas gudang bisa mulai mengambil barang.",
      confirmLabel: "Siapkan sekarang",
      testId: "outbound-release-confirm",
    });
    if (!ok) return;
    setSubmitting(true);
    try {
      const res = await axios.post(`${API}/outbound/tasks/${selectedTask.id}/release`);
      await fetchTasks();
      setSelectedTask((cur) => withEnrichment(cur, res.data));
      setError("");
      notifySuccess("Tugas masuk antrean", "Petugas gudang bisa mulai mengambil barangnya.");
    } catch (e) { setError(apiErrorText(e, "Tugas belum masuk antrean.")); }
    finally { setSubmitting(false); }
  };

  const handleEscalate = async () => {
    if (!escalationReason.trim()) {
      setEscalateError("Tulis dulu kendalanya. Manajer memutuskan dari catatan ini.");
      return;
    }
    setEscalateError("");
    setSubmitting(true);
    try {
      await axios.post(`${API}/outbound/tasks/${selectedTask.id}/escalate`, null, {
        params: { reason: escalationReason }
      });
      setShowEscalateModal(false);
      setEscalationReason("");
      fetchTasks();
      setSelectedTask(null);
      notifySuccess("Kendala dilaporkan", "Tugas menunggu keputusan manajer.");
    } catch (e) { setEscalateError(apiErrorText(e, "Kendala belum terkirim.")); }
    finally { setSubmitting(false); }
  };

  const FILTERS = { "": "Semua status", scheduled: "Terjadwal diambil", created: "Siap diambil", picking: "Sedang diambil", packing: "Dikemas", staging: "Siap muat",
    partially_shipped: "Terkirim sebagian", escalated: "Ada kendala" };
  const filtered = kerja.aktif || filterStatus !== "all" || kind !== "all" || Boolean(whFilter) || Boolean(q.trim());
  const kosongkan = () => { setFilterStatus("all"); setKind("all"); setWhFilter(""); setQ(""); kerja.kosongkan(); };
  const { pageRows, pager, setPage } = usePagedRows(visibleTasks, { testId: "outbound-pager" });
  useEffect(() => { setPage(1); }, [q, kind, whFilter, filterStatus, kerja.param]);   // eslint-disable-line react-hooks/exhaustive-deps
  const tutup = () => { stopCamera(); setSelectedTask(null); };
  const lebih = (t) => Number(t.picked_qty || 0) > Number(t.quantity || 0) + 0.001;
  const pesan = <ErrorNotice message={error} onRetry={selectedTask ? undefined : fetchTasks} onDismiss={() => setError("")} testId="outbound-scan-error" />;

  return (
    <div data-testid="outbound-scan-panel">
      <ListToolbar testId="outbound-filters" count={fetched ? `${formatQty(visibleTasks.length)} tugas` : "Memuat…"} actions={(
        <>
          <HelpTip testId="outbound-bantuan" text={HELP} />
          <SavedViewsMenu sv={outViewHook} testId="outbound-views" shareRoles={ROLE_OPTIONS} />
          <ExportMenu dataset="wms_tasks" label="tugas-barang-keluar" scope="work" testId="outbound-export" search={q}
            unsupported={kerja.aktif ? "Saringan tanggal kirim, kota, dan pengantar belum diikuti berkas Excel. Kosongkan dulu saringan itu." : ""}
            filters={[["flow_type", "eq", "outbound"], filterStatus !== "all" && ["status", "eq", filterStatus],
              whFilter && ["warehouse_id", "eq", whFilter],
              kind === "so" ? ["task_subtype", "ne", "sample_cut"]
                : { op: "or", items: [kind !== "sample" && ["task_subtype", "ne", "sample_cut"],
                  { op: "and", items: [["task_subtype", "eq", "sample_cut"], ["picked_qty", "gt", 0], ["cutting_received_at", "not_empty"]] }] }]}
            sort={[{ key: "created_at", dir: "desc" }]} />
        </>
      )}>
        <SearchInput testId="outbound-search" value={q} onChange={setQ} placeholder="Cari pesanan, pelanggan, atau barang" />
        <SaringanPt />
        <FilterSelect testId="outbound-status" ariaLabel="Status" value={filterStatus === "all" ? "" : filterStatus} onChange={(v) => setFilterStatus(v || "all")}
          options={Object.entries(FILTERS).map(([key, label]) => ({ key, label }))} />
        <FilterSelect testId="outbound-kind" ariaLabel="Jenis" value={kind === "all" ? "" : kind} onChange={(v) => setKind(v || "all")}
          options={[{ key: "", label: "Semua jenis" }, { key: "so", label: "Pesanan" }, { key: "sample", label: "Contoh" }]} />
        <SaringanGudang testId="outbound-wh" value={whFilter} onChange={setWhFilter} options={warehousesInList} />
        <SaringanKerja kerja={kerja} testId="outbound-kerja" />
      </ListToolbar>
      {!selectedTask && pesan}
      <PitaBelumTurun warehouseId={whFilter} cari={q} />

      <ResponsiveTable testId="outbound-task-list" rows={pageRows} rowKey="id" rowTestId={(t) => `outbound-task-${t.id}`} rowClassName={(t) => freshClass(freshIds, t.id)}
        loading={loading || !fetched} error={loadErr} onRetry={fetchTasks} what="tugas barang keluar" empty="Tidak ada tugas barang keluar." filtered={filtered} onReset={kosongkan}
        onRowClick={(t) => { setSelectedTask(t); setError(""); stopCamera(); }} activeKey={selectedTask?.id}
        footer={<>{pager}<ListLimitNote meta={listMeta} noun="tugas" onMore={loadMoreTasks} loading={moreBusy}
          hint="cari dan saringan hanya atas tugas yang sudah dimuat." testId="outbound-limit" /></>}
        columns={[
          { key: "order_number", header: "Pesanan", mobile: "subtitle", wrap: true, render: (t) => (
            <span className="inline-flex flex-wrap items-center gap-1.5">
              <DocNumber number={t.order_number} entityId={docEntityId(t)} />
              {t.task_subtype === "sample_cut" && <StatusBadge tone="special" icon="tag" testId={`outbound-task-sample-${t.id}`}>Contoh</StatusBadge>}
            </span>) },
          { key: "customer_name", header: "Pelanggan", lebar: 150 },
          { key: "product_name", header: "Barang", mobile: "title", wrap: true, lebar: 160, render: (t) => <span title={t.sku}>{t.product_name || t.sku}</span> },
          { key: "tanggal_kirim", header: "Kirim", lebar: 140, priority: 1, render: (t) => (
            <span title={ringkasKirim(t)} className={t.terlambat ? "font-semibold text-kn-danger-text" : undefined} data-testid={`kerja-ket-${t.id}`}>
              {[t.tanggal_kirim ? formatDateShort(t.tanggal_kirim) : "Belum ditentukan", t.terlambat ? "terlambat" : ""].filter(Boolean).join(", ")}
              <span className="block truncate text-fs-12 font-normal text-kn-text-2">{t.cara_kirim === "ambil" ? "ambil sendiri" : (t.kiriman_ke && t.alamat_tujuan) || t.kota_tujuan}</span>
            </span>) },
          { key: "warehouse_name", header: "Gudang", lebar: 110, priority: 5 },
          { key: "picked_qty", header: "Diambil", align: "right", mobile: "amount", render: (t) => (
            <span className={lebih(t) ? "font-bold text-kn-warning-text" : undefined} title={lebih(t) ? "Diambil melebihi pesanan" : undefined} data-testid={lebih(t) ? `outbound-lebih-${t.id}` : undefined}>
              {formatQty(t.picked_qty || 0)}/{formatQty(t.quantity)} {t.unit}{lebih(t) ? ", lebih" : ""}
            </span>) },
          { key: "status", header: "Status", mobile: "badge", wrap: true, lebar: 170, render: (t) => (
            <span className="inline-flex flex-wrap items-center gap-1">
              {t.held_reason ? <HeldMark task={t} />
                : t.payment_hold?.blocked ? <StatusBadge tone="danger" icon="lock" testId={`outbound-task-payment-hold-${t.id}`}>Belum dibayar</StatusBadge>
                  : <Badge status={t.status} />}
              {!["dispatched", "cancelled", "completed"].includes(t.status) && <QcTugas task={t} />}
              {Number(t.so_backorder_qty || 0) > 0 && (
                <span title={`Pesanan masih kurang ${formatQty(t.so_backorder_qty)} ${t.unit}, menunggu barang masuk`} data-testid={`outbound-task-backorder-${t.id}`}>
                  <StatusBadge tone="info" icon="clock">Kurang {formatQty(t.so_backorder_qty)}</StatusBadge>
                </span>
              )}
            </span>) },
        ]} />

      {selectedTask && !showEscalateModal && (
        <DetailPopup open onClose={tutup} testId="outbound-panel" maxWidth="max-w-3xl" title={selectedTask.order_number} badges={<Badge status={selectedTask.status} />}
          subtitle={[selectedTask.customer_name, selectedTask.warehouse_name].filter(Boolean).join(" · ")}>
          <div data-testid="outbound-task-panel" className="grid gap-4 text-fs-14">
            {pesan}
            <PanelAmbilKirim task={selectedTask} user={user} locScope={locScope} submitting={submitting} siblingsReady={siblingsReady} lastShipment={lastShipment}
              scan={{ code: rollCode, setCode: setRollCode, info: rollInfo, resolve: resolveRoll, camera: cameraActive, startCamera, stopCamera }}
              shipQty={shipQty} setShipQty={setShipQty}
              onReload={fetchTasks} onPick={handleScanPick} onDispatch={handleDispatch} onDispatchBatch={handleDispatchBatch} onRelease={handleRelease}
              onEscalate={() => { stopCamera(); setEscalateError(""); setShowEscalateModal(true); }}
              onSampleCut={(t) => { setTasks((prev) => prev.map((x) => (x.id === t.id ? withEnrichment(x, t) : x))); setSelectedTask((cur) => withEnrichment(cur, t)); loadTurn.dropQuiet(); }}
              onGate={(g) => {
                // C5 — izin baru: tanda "belum dibayar" padam sekarang; sebab lain (menunggak) dibaca lagi dari server
                const jadi = (x) => ({ ...x, payment_hold: g, ...(!g?.blocked && x.tahan_kirim?.bayar ? { tahan_kirim: null, held_reason: null } : {}) });
                setTasks((prev) => prev.map((x) => (x.order_id === selectedTask.order_id ? jadi(x) : x))); setSelectedTask(jadi); loadTurn.dropQuiet(); }} />
          </div>
        </DetailPopup>
      )}

      <FormModal open={showEscalateModal} onClose={() => setShowEscalateModal(false)} size="sm" icon={AlertTriangle}
        title="Laporkan kendala ke manajer" testId="outbound-escalate-modal" onSubmit={handleEscalate} busy={submitting}
        error={escalateError} submitTestId="outbound-escalate-submit" submitLabel="Laporkan">
        <textarea value={escalationReason} onChange={(e) => setEscalationReason(e.target.value)}
          data-testid="outbound-escalate-reason" className="field w-full" rows="3"
          placeholder="Contoh: kain di rak hanya 40 meter, di layar 50 meter" />
      </FormModal>
    </div>
  );
}
