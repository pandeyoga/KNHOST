import { useEffect, useState } from "react";
import { AlertTriangle } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { rememberDocEntities } from "../../services/docEntityRegistry";
import ErrorNotice from "../../components/ErrorNotice";
import { apiErrorText } from "../../utils/apiError";
import { notifySuccess } from "../../utils/feedback";
import FormModal from "../../components/FormModal";
import GRCatchWeightModal from "./inbound/GRCatchWeightModal";
import InboundTaskPanel, { TaskBadge } from "./inbound/InboundTaskPanel";
import { hasRolls, rollsText } from "../../components/QtyDual";
import useReceivingUom from "../../hooks/useReceivingUom";
import useIntentKey from "../../hooks/useIntentKey";
import { formatDateShort, formatQty } from "../../utils/formatters";
import RollLabelActions from "../../components/RollLabelActions";
import { PrintRfidButton } from "../rfid/PrintRfidDialog";   // Paket B — cetak label RFID hasil penerimaan
import { CetakUlangButton } from "../rfid/CetakUlangDialog";   // G1-B — centang roll lalu cetak ulang
import { kgPerBaseUnit } from "../../utils/uom";
import { parseDecimal } from "../../utils/decimalInput";
import ScanLabelStatsCard from "./inbound/ScanLabelStatsCard";
import { askReason, askText } from "../../services/confirmService";
import { batalkanTerima, selesaiDihitung } from "../../services/hitungLantai";
import useReceivingMode from "../../hooks/useReceivingMode";
import { can } from "../../config/roles";
import ExportMenu from "../../components/ExportMenu";   // FIX-4 — tombol baku Unduh (Excel/CSV, Pusat Export)
import SaringanKerja, { useSaringanKerja } from "./SaringanKerja";
import ListLimitNote, { metaFromHeaders } from "./ListLimitNote";   // FIX-7 (B3b LST-01)
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import FilterSelect from "../../components/FilterSelect";
import SaringanGudang from "../../components/SaringanGudang";
import ListToolbar from "../../components/ListToolbar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import SaringanPt from "../../components/SaringanPt";
import usePagedRows from "../../hooks/usePagedRows";
import { warehouseOptions } from "./warehouseOptions";
import { useBarangDikenal } from "../../hooks/useKatalog";
import { useTunda } from "../mobile/bersama/bagian";

const EMPTY_SCAN = { doc_uom: "", doc_qty: "", batch: "", lot: "", dye_lot: "",
                     grade: "A", roll_id: "", bin_id: "" };

export default function InboundScanInterface({ user, focusPoId = "", onFocusConsumed, onOpenPO, onOpenDocument }) {
  const { isGrn, data: modeData } = useReceivingMode();
  const grnEntities = (modeData?.entities || []).filter((e) => e.mode === "grn");
  const [tasks, setTasks] = useState([]);
  const shownTasks = tasks.filter((t) => !isGrn(t.entity_id) || t.legacy_in_flight);   // GRN Fase 7
  const canOverride = can(user?.permissions, "wms", "approve");
  const [loading, setLoading] = useState(false);
  const [fetched, setFetched] = useState(false);
  const [error, setError] = useState("");
  const [selectedTask, setSelectedTask] = useState(null);
  const [filterStatus, setFilterStatus] = useState("all");
  // Kata cari disaring server di semua tugas; saringan gudang di layar.
  const [q, setQ] = useState("");
  const cari = useTunda(q.trim());
  const [whFilter, setWhFilter] = useState("");
  const [loadErr, setLoadErr] = useState(null);   // galat muat daftar (403 ≠ "tidak ada tugas")
  const term = q.toLowerCase().trim();
  const visibleTasks = shownTasks.filter((t) => (!whFilter || t.warehouse_id === whFilter) && (!term || term === cari.toLowerCase()
    || [t.po_number, t.supplier_name, t.product_name, t.sku, t.warehouse_name].filter(Boolean).join(" ").toLowerCase().includes(term)));
  const whOptions = warehouseOptions(shownTasks, whFilter);

  const kerja = useSaringanKerja("masuk");   // G3-A — tanggal datang & pemasok, disaring server
  const [cameraActive, setCameraActive] = useState(false);
  const [scanData, setScanData] = useState(EMPTY_SCAN);

  const [showStats, setShowStats] = useState(false);
  const [showEscalateModal, setShowEscalateModal] = useState(false);
  const [escalationReason, setEscalationReason] = useState("");
  // FASE P5 — galat eskalasi tampil DI DALAM pop-upnya supaya terbaca.
  const [escalateError, setEscalateError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  // Fase 8 (Catch-weight) — entri roll saat Goods Receipt (panjang m + berat kg per roll).
  const [showGRModal, setShowGRModal] = useState(false);
  const [grRolls, setGrRolls] = useState([]);
  // FASE C (D-10/D-27) — identitas lot batch penerimaan + kebijakan penegakan
  const [lotFields, setLotFields] = useState({ supplier_lot: "", lot_number: "", shade_ref: "", supplier_dn: "" });
  const [lotSettings, setLotSettings] = useState(null);
  const [lotResult, setLotResult] = useState(null);   // {lots:[], warnings:[]}
  const round2 = (n) => Math.round((Number(n) + Number.EPSILON) * 100) / 100;
  // FASE B/C — berat per BASE UNIT produk (yard ≠ meter) → prefill GR sama dgn server.
  const kgPerMeter = (p) => kgPerBaseUnit(p);

  // FASE F-1 — opsi satuan (termasuk satuan supplier) + pratinjau konversi dari server
  const uom = useReceivingUom(selectedTask?.id);

  // G5-D — hanya barang tugas yang dibuka (berat per satuan, warna); dulu 500 barang pertama sehingga sisanya tanpa berat.
  const [barangTugas] = useBarangDikenal([selectedTask?.product_id]);
  const products = Object.fromEntries(barangTugas.map((p) => [p.id, p]));

  useEffect(() => { fetchTasks(); }, [filterStatus, kerja.param, cari]);   // eslint-disable-line react-hooks/exhaustive-deps

  // Jembatan PO → Gudang ("Terima Barang" di detail PO): pilih tugas penerimaan PO itu
  // yang masih terbuka (bila semua selesai, tugas terbaru) lalu buka jendelanya.
  useEffect(() => {
    if (!focusPoId || loading || !fetched) return;
    const mine = shownTasks.filter((x) => x.po_id === focusPoId);
    const t = mine.find((x) => !["completed", "put_away"].includes(x.status)) || mine[0];
    if (t) {
      selectTask(t);
    } else if (shownTasks.length) {
      setError("Belum ada tugas terima untuk PO ini. PO mungkin belum disetujui.");
    }
    onFocusConsumed?.();
  }, [focusPoId, tasks, loading, fetched]); // eslint-disable-line

  // FASE C — kebijakan penegakan lot (warn/block) ditarik sekali untuk form GR
  useEffect(() => {
    axios.get(`${API}/lots/settings`).then((r) => setLotSettings(r.data))
      .catch(() => setLotSettings({ enforcement_mode: "warn", require_supplier_lot: true,
                                    require_dye_lot: true }));
  }, []);

  // FASE F-1 — satuan default mengikuti kebijakan server (`prefer` → satuan supplier)
  useEffect(() => {
    const def = uom.options?.default_uom;
    if (def) setScanData((prev) => (prev.doc_uom ? prev : { ...prev, doc_uom: def }));
  }, [uom.options]);

  // pratinjau live setiap qty/satuan berubah (debounce di hook)
  useEffect(() => {
    if (!selectedTask) return;
    uom.runPreview(scanData.doc_uom, scanData.doc_qty);
  }, [scanData.doc_uom, scanData.doc_qty, selectedTask?.id]);   // eslint-disable-line react-hooks/exhaustive-deps

  const [listMeta, setListMeta] = useState(null);   // FIX-7 — jumlah sungguhan (header server)
  const [moreBusy, setMoreBusy] = useState(false);
  const loadMoreTasks = async () => {   // FIX-7 (B3b LST-01) — dulu 200 tugas terbaru tanpa tanda
    setMoreBusy(true);
    try {
      const res = await axios.get(`${API}/inbound/tasks`, {
        params: { ...(filterStatus !== "all" ? { status: filterStatus } : {}), ...kerja.param, ...(cari ? { cari } : {}), skip: tasks.length } });
      const seen = new Set(tasks.map((t) => t.id));
      const next = [...tasks, ...rememberDocEntities(res.data || []).filter((t) => !seen.has(t.id))];
      setTasks(next);
      const m = metaFromHeaders(res, next.length);
      setListMeta(m ? { ...m, shown: next.length, skip: 0 } : null);
    } catch (e) { setError(apiErrorText(e, "Gagal memuat tugas berikutnya.")); } finally { setMoreBusy(false); }
  };
  const fetchTasks = async () => {
    setLoading(true);
    try {
      const params = [filterStatus !== "all" && `status=${filterStatus}`, kerja.aktif && new URLSearchParams(kerja.param).toString(), cari && `cari=${encodeURIComponent(cari)}`]
        .filter(Boolean).join("&");
      const res = await axios.get(`${API}/inbound/tasks${params ? `?${params}` : ""}`);
      setTasks(rememberDocEntities(res.data));   // FIX-1 — tugas lintas PT: aksi atas nama PT tugas
      setListMeta(metaFromHeaders(res, (res.data || []).length));
      setError("");
      setLoadErr(null);
    } catch (e) { setLoadErr(e); }
    finally { setLoading(false); setFetched(true); }
  };

  const selectTask = (task) => {
    stopCamera();
    setSelectedTask(task);
    setScanData({ ...EMPTY_SCAN, doc_uom: "" });
  };

  const startCamera = async () => {
    try {
      const { BrowserMultiFormatReader } = await import("@zxing/browser");
      const reader = new BrowserMultiFormatReader();
      const el = document.getElementById("inbound-video-compact");
      if (!el) return;
      await reader.decodeFromVideoDevice(null, el, (result) => {
        // GRN Fase 0.9 — hasil kamera masuk ke kolom Roll ID (dulu disimpan di state yang tak pernah dikirim).
        if (result) { setScanData((prev) => ({ ...prev, roll_id: result.getText() })); stopCamera(); }
      });
      setCameraActive(true);
    } catch { setError("Gagal membuka kamera. Beri izin kamera pada peramban, atau ketik kode roll secara manual."); }
  };

  const stopCamera = () => {
    const el = document.getElementById("inbound-video-compact");
    if (el?.srcObject) { el.srcObject.getTracks().forEach(t => t.stop()); el.srcObject = null; }
    setCameraActive(false);
  };

  const niatTerima = useIntentKey("terima");
  const handleScanReceive = async (overrideReason = "") => {
    if (!selectedTask) return;
    const qty = parseDecimal(scanData.doc_qty);   // FIX-3a (INP-10) — koma desimal Indonesia
    if (!Number.isFinite(qty) || qty <= 0) {
      setError("Masukkan jumlah yang diterima (lebih besar dari 0) sebelum menyimpan penerimaan.");
      return;
    }
    const docUom = scanData.doc_uom || uom.options?.task_uom || "";
    setSubmitting(true);
    try {
      // FASE F-1 — server yang mengonversi ke satuan PO & menyimpan jejaknya (D-07).
      // G7-T (UANG-03) — jawaban yang hilang lalu ditekan lagi = penerimaan yang sama, bukan jumlah dua kali.
      const isi = {
        product_id: selectedTask.product_id,
        doc_uom: docUom, doc_qty: qty,
        batch: scanData.batch, lot: scanData.lot, dye_lot: scanData.dye_lot,
        grade: scanData.grade, roll_id: scanData.roll_id, bin_id: scanData.bin_id,
        ...(overrideReason ? { variance_override_reason: overrideReason } : {}),
      };
      const res = await niatTerima.send({ tugas: selectedTask.id, ...isi }, (kunci) => axios.post(
        `${API}/inbound/tasks/${selectedTask.id}/scan-receive`, isi, { headers: { "Idempotency-Key": kunci } }));
      setTasks(prev => prev.map(t => t.id === selectedTask.id ? res.data : t));
      setSelectedTask(res.data);
      setScanData({ ...EMPTY_SCAN, doc_uom: docUom });
      uom.clearPreview();
      uom.reload();
      setError("");
      notifySuccess("Penerimaan tercatat",
        `Diterima ${formatQty(res.data?.received_qty || 0)} dari ${formatQty(res.data?.expected_qty || 0)} ${res.data?.unit || ""}.`);
    } catch (e) { setError(apiErrorText(e, "Gagal mencatat penerimaan.")); }
    finally { setSubmitting(false); }
  };

  // Fase 8 — buka modal entri roll catch-weight; prefilled 1 roll dari qty diterima.
  // FASE SL — bila roll sudah lahir dari SCAN LABEL, tidak ada yang perlu diketik ulang:
  // GR ditutup langsung dan server memfinalkan roll hasil scan (SSOT).
  const openComplete = () => {
    if (!selectedTask) return;
    if ((selectedTask.qty_rolls_scanned || 0) > 0) { submitCompleteScanned(); return; }
    if ((selectedTask.received_qty || 0) < selectedTask.expected_qty && selectedTask.status !== "qc_check") {
      setError(`Jumlah diterima (${formatQty(selectedTask.received_qty || 0)} ${selectedTask.unit || ""}) `
        + `masih di bawah pesanan (${formatQty(selectedTask.expected_qty)} ${selectedTask.unit || ""}). `
        + `Terima sisanya, atau laporkan ke manajer bila barangnya memang kurang.`);
      return;
    }
    const isKg = (selectedTask.unit || "").toLowerCase() === "kg";
    const kgm = kgPerMeter(products[selectedTask.product_id]);
    const recv = Number(selectedTask.received_qty) || 0;
    setGrRolls([{
      length: isKg ? (kgm > 0 ? round2(recv / kgm) : 0) : recv,
      weight: isKg ? recv : (kgm > 0 ? round2(recv * kgm) : 0),
      dye_lot: selectedTask.dye_lot || "",
      grade: "A",
    }]);
    setShowGRModal(true);
  };

  const submitCompleteScanned = async () => {
    // LN-014 — roll hasil scan: tanyakan SJ supplier bila belum tercatat (mode warn/block).
    const sjMode = uom.options?.supplier_dn_mode || "warn";
    let supplierDn = "";
    if (selectedTask.po_id && sjMode !== "off" && !(uom.options?.supplier_dn_known || []).length) {
      const v = await askText({ title: "Nomor surat jalan pemasok", reasonLabel: "Nomor surat jalan",
        message: sjMode === "block" ? "Wajib diisi sebelum penerimaan diselesaikan."
          : "Sebaiknya diisi supaya asal lot baru bisa dilacak. Kosongkan bila memang tidak ada.",
        reasonRequired: sjMode === "block", confirmLabel: "Selesaikan penerimaan" });
      if (v === null) return;
      supplierDn = v.trim();
    }
    setSubmitting(true);
    try {
      const res = await selesaiDihitung((isi) => axios.post(`${API}/inbound/tasks/${selectedTask.id}/complete`, { ...(supplierDn ? { supplier_dn: supplierDn } : {}), ...isi }), batalkanTerima);
      setLotResult({ lots: res.data?.lots || [], warnings: res.data?.lot_warnings || [], rolls: res.data?.created_rolls || [],
        task: selectedTask, variance: res.data?.receipt_variance || null });
      fetchTasks();
      setSelectedTask(null);
      setError("");
      notifySuccess("Penerimaan selesai", `${(res.data?.created_rolls || []).length} roll hasil scan masuk ${res.data?.status === "qc_pending" ? "karantina QC" : "stok"}.`);
    } catch (e) { setError(apiErrorText(e, "Gagal menyelesaikan penerimaan.")); }
    finally { setSubmitting(false); }
  };

  const onTaskUpdated = (t) => {
    if (!t) return;
    setSelectedTask(t);
    setTasks((prev) => prev.map((x) => (x.id === t.id ? { ...x, ...t } : x)));
  };

  const submitComplete = async (overrideReason = "") => {
    if (!selectedTask) return;
    setSubmitting(true);
    try {
      const rolls = grRolls.map((r) => ({
        length: Number(r.length) || 0,
        weight: Number(r.weight) || 0,
        dye_lot: r.dye_lot || "",
        grade: r.grade || "A",
      }));
      // FASE C — identitas lot batch dikirim bersama rincian roll
      const res = await selesaiDihitung((isi) => axios.post(`${API}/inbound/tasks/${selectedTask.id}/complete`, {
        rolls,
        supplier_lot: lotFields.supplier_lot || "",
        lot_number: lotFields.lot_number || "",
        shade_ref: lotFields.shade_ref || "",
        supplier_dn: lotFields.supplier_dn || "",
        ...(overrideReason ? { variance_override_reason: overrideReason } : {}), ...isi,
      }), batalkanTerima);
      setLotResult({ lots: res.data?.lots || [], warnings: res.data?.lot_warnings || [], rolls: res.data?.created_rolls || [], task: selectedTask });
      setShowGRModal(false);
      setGrRolls([]);
      setLotFields({ supplier_lot: "", lot_number: "", shade_ref: "", supplier_dn: "" });
      fetchTasks();
      setSelectedTask(null);
      setError("");
      notifySuccess("Barang masuk gudang",
        `${(res.data?.lots || []).length || 1} lot terbentuk dari ${rolls.length} roll.`);
    } catch (e) {
      const msg = apiErrorText(e, "Gagal menyelesaikan penerimaan.");
      // GRN Fase 0.6 — selisih konversi memblokir: pemegang wms.approve boleh lanjut dengan alasan.
      if (!overrideReason && canOverride && e.response?.status === 400 && /alasan override/i.test(msg)) {
        setSubmitting(false);
        const reason = await askReason({ title: "Lanjutkan walau selisih di luar batas?", message: msg,
          reasonLabel: "Alasan (tercatat bersama nama Anda)", confirmLabel: "Lanjutkan" });
        if (reason) submitComplete(reason);
        return;
      }
      setError(msg);
    }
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
      await axios.post(`${API}/inbound/tasks/${selectedTask.id}/escalate`, null, {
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

  const FILTERS = { "": "Semua status", waiting_goods: "Menunggu barang", receiving: "Sedang diterima", qc_check: "Cek QC", escalated: "Ada kendala" };
  const { pageRows, pager } = usePagedRows(visibleTasks, { testId: "inbound-pager" });
  const pesan = <ErrorNotice message={error} onRetry={selectedTask ? undefined : fetchTasks} onDismiss={() => setError("")} testId="inbound-scan-error" />;

  return (
    <div data-testid="inbound-scan-panel">
      {!selectedTask && pesan}
      {/* FASE C — hasil pembentukan lot setelah penerimaan + peringatan kelengkapan */}
      {lotResult && (
        <DetailPopup open onClose={() => setLotResult(null)} testId="gr-lot-result" maxWidth="max-w-xl" title="Penerimaan selesai"
          subtitle={(lotResult.lots || []).length ? `Lot ${(lotResult.lots || []).map((l) => l.lot_number).join(", ")}` : ""}>
          <div className="grid gap-3 text-fs-14">
            {(lotResult.warnings || []).map((w) => <p key={w} className="text-kn-warning-text">{w}</p>)}
            {lotResult.variance?.note && <p data-testid="gr-receipt-variance" className="text-kn-warning-text">Catatan selisih ke pembelian: {lotResult.variance.note}</p>}
            {!lotResult.warnings.length && <p>Identitas lot lengkap, asalnya bisa dilacak.</p>}
            {(lotResult.rolls || []).length > 0 && (
              <div className="flex flex-wrap items-center gap-2">
                <RollLabelActions rolls={lotResult.rolls} ctx={{ product_name: lotResult.task?.product_name, po_number: lotResult.task?.po_number, warehouse_id: lotResult.task?.warehouse_id }}
                  source={`inbound:${lotResult.task?.id || ""}`} testPrefix="gr-labels" />
                <PrintRfidButton source={`grn:${lotResult.task?.id || ""}`} rollIds={lotResult.rolls.map((r) => r.id)}
                  testId="gr-print-rfid" title="Cetak label RFID hasil penerimaan" />
                {lotResult.task?.id && <CetakUlangButton source={`grn:${lotResult.task.id}`} testId="gr-cetak-ulang" />}
              </div>
            )}
          </div>
        </DetailPopup>
      )}
      {grnEntities.length > 0 && (
        <p data-testid="inbound-grn-mode-banner" className="mb-3 text-fs-13 text-kn-text-2">
          <b>{grnEntities.map((e) => e.entity_name).join(", ")}</b> menerima barang lewat tab <a data-testid="inbound-grn-open" href="?view=goods-receipts" className="font-semibold text-kn-action underline">Kedatangan</a>. Di sini hanya tugas lama yang sudah berjalan.
        </p>
      )}
      <ListToolbar testId="inbound-filters" count={fetched ? `${formatQty(visibleTasks.length)} tugas` : "Memuat…"} actions={(
        <>
          <Button testId="inbound-label-stats" onClick={() => setShowStats(true)}>Mutu label pemasok</Button>
          <ExportMenu dataset="wms_tasks" label="tugas-barang-masuk" scope="work" testId="inbound-export" search={q}
            unsupported={kerja.aktif ? "Saringan tanggal datang dan pemasok belum diikuti berkas Excel. Kosongkan dulu saringan itu." : ""}
            filters={[["flow_type", "eq", "inbound"], ["source_type", "eq", "purchase_order"],
              filterStatus !== "all" && ["status", "eq", filterStatus], whFilter && ["warehouse_id", "eq", whFilter]]}
            sort={[{ key: "created_at", dir: "desc" }]} />
        </>
      )}>
        <SearchInput testId="inbound-search" value={q} onChange={setQ} placeholder="Cari PO, pemasok, atau barang" />
        <SaringanPt />
        <FilterSelect testId="inbound-status" ariaLabel="Status" value={filterStatus === "all" ? "" : filterStatus} onChange={(v) => setFilterStatus(v || "all")}
          options={Object.entries(FILTERS).map(([key, label]) => ({ key, label }))} />
        <SaringanGudang testId="inbound-wh" value={whFilter} onChange={setWhFilter} options={whOptions} />
        <SaringanKerja kerja={kerja} testId="inbound-kerja" />
      </ListToolbar>

      <ResponsiveTable testId="inbound-list" rows={pageRows} rowKey="id" rowTestId={(t) => `inbound-task-${t.id}`} onRowClick={selectTask} activeKey={selectedTask?.id}
        loading={loading || !fetched} error={loadErr} onRetry={fetchTasks} what="tugas barang masuk" empty="Tidak ada tugas barang masuk."
        filtered={kerja.aktif || filterStatus !== "all" || Boolean(whFilter) || Boolean(q.trim())}
        onReset={() => { setFilterStatus("all"); setWhFilter(""); setQ(""); kerja.kosongkan(); }}
        footer={<>{pager}<ListLimitNote meta={listMeta} noun="tugas" onMore={loadMoreTasks} loading={moreBusy}
          hint={whFilter ? "saringan gudang hanya atas tugas yang sudah dimuat." : undefined} testId="inbound-limit" /></>}
        columns={[
          { key: "po_number", header: "PO", mobile: "subtitle", render: (t) => <b>{t.po_number}</b> },
          { key: "supplier_name", header: "Pemasok", lebar: 190 },
          { key: "product_name", header: "Barang", mobile: "title", lebar: 200, render: (t) => (
            <span title={[t.sku, t.supplier_sku ? `di surat jalan ${t.supplier_sku}` : "", t.supplier_uom && t.supplier_uom !== t.unit ? `per ${t.supplier_uom}` : ""].filter(Boolean).join(", ")}
              data-testid={t.supplier_uom && t.supplier_uom !== t.unit ? `inbound-task-supplier-uom-${t.id}` : undefined}>{t.product_name || t.sku}</span>) },
          { key: "tanggal_datang", header: "Datang", render: (t) => (
            <span className={t.terlambat ? "font-semibold text-kn-danger-text" : undefined}>{t.tanggal_datang ? `${formatDateShort(t.tanggal_datang)}${t.terlambat ? ", terlambat" : ""}` : "Belum ada tanggal"}</span>) },
          { key: "warehouse_name", header: "Gudang", lebar: 150, priority: 5 },
          { key: "received_qty", header: "Diterima", align: "right", mobile: "amount", render: (t) => `${formatQty(t.received_qty || 0)}/${formatQty(t.expected_qty)} ${t.unit || ""}` },
          { key: "rolls", header: "Roll", align: "right", render: (t) => (hasRolls(t.qty_rolls) ? rollsText(t.qty_rolls) : hasRolls(t.expected_rolls) ? `rencana ${rollsText(t.expected_rolls)}` : "") },
          { key: "status", header: "Status", mobile: "badge", render: (t) => <TaskBadge status={t.status} /> },
        ]} />

      {selectedTask && !showEscalateModal && !showGRModal && (
        <DetailPopup open onClose={() => { stopCamera(); setSelectedTask(null); }} testId="inbound-panel" maxWidth="max-w-3xl" title={selectedTask.product_name || selectedTask.sku}
          subtitle={[selectedTask.po_number, selectedTask.supplier_name, selectedTask.warehouse_name].filter(Boolean).join(" · ")} badges={<TaskBadge status={selectedTask.status} />}
          actions={onOpenPO && selectedTask.po_id ? <Button kecil testId={`inbound-back-to-po-${selectedTask.id}`} onClick={() => onOpenPO(selectedTask.po_id)}>Buka PO</Button> : null}>
          {pesan}
          <InboundTaskPanel
            task={selectedTask}
            scanData={scanData}
            setScanData={setScanData}
            uom={uom}
            cameraActive={cameraActive}
            canOverride={canOverride}
            onStartCamera={startCamera}
            onStopCamera={stopCamera}
            onScanReceive={handleScanReceive}
            onComplete={openComplete}
            onEscalate={() => { stopCamera(); setEscalateError(""); setShowEscalateModal(true); }}
            submitting={submitting}
            onTaskUpdated={onTaskUpdated}
            onOpenDocument={onOpenDocument}
          />
        </DetailPopup>
      )}

      <FormModal open={showEscalateModal} onClose={() => setShowEscalateModal(false)} size="sm" icon={AlertTriangle}
        title="Laporkan kendala ke manajer" testId="inbound-escalate-modal" onSubmit={handleEscalate} busy={submitting}
        error={escalateError} submitTestId="inbound-escalate-submit" submitLabel="Laporkan">
        <textarea value={escalationReason} onChange={(e) => setEscalationReason(e.target.value)}
          data-testid="inbound-escalate-reason" className="field w-full" rows="3"
          placeholder="Contoh: barang kurang 10 meter dari PO" />
      </FormModal>

      {/* FASE SL P2 — laporan kualitas label per pemasok */}
      {showStats && <ScanLabelStatsCard onClose={() => setShowStats(false)} />}


      {/* Fase 8 — Goods Receipt: entri roll catch-weight (panjang m + berat kg) */}
      {showGRModal && selectedTask && (
        <GRCatchWeightModal
          task={selectedTask}
          product={products[selectedTask.product_id]}
          rolls={grRolls}
          setRolls={setGrRolls}
          onSubmit={() => submitComplete()}
          tolPct={uom.options?.line_qty_tolerance_pct ?? 2}
          onClose={() => setShowGRModal(false)}
          submitting={submitting}
          error={error}
          lotFields={lotFields}
          setLotFields={setLotFields}
          lotSettings={lotSettings}
          sjMode={uom.options?.supplier_dn_mode || "warn"}
          sjKnown={uom.options?.supplier_dn_known || []}
        />
      )}
    </div>
  );
}
