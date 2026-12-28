/**
 * MakloonOrderDetailPanel — jendela rincian satu order makloon dan tindakannya: kirim bahan, terima hasil, catat jasa, teruskan ke
 * mitra berikutnya, cocokkan faktur, batalkan.
 */
import { useCallback, useEffect, useState } from "react";
import { ArrowRight, PackageCheck, Send, Wrench } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { can } from "../../config/roles";
import { askReason } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";   // GRG-T6 — `detail` galat kirim bisa objek {code, message}
import { formatCurrency, formatDate, formatDateTime, formatQty, isMasked } from "../../utils/formatters";
import useProcessTypes from "../../hooks/useProcessTypes";
import useReceivingMode from "../../hooks/useReceivingMode";
import { MATERIAL_FLOW_BADGE } from "../../constants/makloonVocab";
import { AskKnButton } from "../../components/AskKnButton";
import Button from "../../components/Button";
import { Timeline } from "../../components/DetailParts";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import { JournalStatusBar, hasJournalBadge } from "../../components/JournalStatusBadge";   // PK-18 — jurnal langkah
import MakloonSelect from "../../components/MakloonSelect";   // MP-T2 — isi mitra langkah draf
import OrderBriefPanel from "../../components/OrderBrief";   // G1-A
import QtyDual from "../../components/QtyDual";      // FASE U — dua satuan
import StatusBadge from "../../components/StatusBadge";
import DocumentActionsBar from "../documents/DocumentActionsBar";
import MakloonClaimPanel from "./makloon/MakloonClaimPanel";
import MakloonLossList from "./makloon/MakloonLossList";
import MakloonMaterialLedger from "./makloon/MakloonMaterialLedger";
import MakloonPartialReceipts from "./makloon/MakloonPartialReceipts";
import MakloonReturnMaterial, { MakloonReturnHistory } from "./makloon/MakloonReturnMaterial";
import { recordService } from "./makloon/makloonApi";
import MkoDaftarKirimSlot from "./makloon/MkoDaftarKirimSlot";   // GRG-T6 — daftar kirim roll utuh + cek muat C5
import ForwardModal from "./makloon/MkoForwardModal";   // MP-T4a — teruskan kain mitra → mitra
import InvoiceMatchModal from "./makloon/MkoInvoiceMatchModal";   // MP-T4b (K-78) — faktur mitra → hutang
import SelisihFakturPutus from "./makloon/MkoSelisihFakturPutus";   // G6-B (O9-2) — selisih faktur di atas toleransi
import MkoStepDeadline from "./makloon/MkoStepDeadline";   // G2-F — tenggat · janji kirim · progres
import MkoPoBahan from "./makloon/MkoPoBahan";   // T-26 — PO bahan yang belum jadi
import MkoPersetujuan, { bolehDiulang } from "./makloon/MkoPersetujuan";   // G1-H — order di atas batas persetujuan
import { IssueModal, ReceiveModal, RecordServiceModal } from "./makloon/MkoStepModals";   // Fase 4 · R3 (L-03)
import { Bagian, DaftarNilai } from "./daftarBagian";
import { parseDecimal } from "../../utils/decimalInput";

const STEP_STATUS = {
  pending: ["Bahan belum dikirim", "neutral"], issued: ["Dikerjakan mitra", "info"], received: ["Diterima", "success"],
  cancelled: ["Dibatalkan", "neutral"], returned: ["Bahan dikembalikan", "neutral"],
};
/** FASE T — langkah jasa murni tidak pernah "di mitra": kainnya tidak keluar gudang. */
const statusLangkah = (s) => {
  if (s.status === "issued" && s.awaiting_return) return ["Menunggu bahan kembali", "warning"];
  if (s.material_flow === "service_only" && s.status === "pending") return ["Jasa belum dicatat", "neutral"];
  return STEP_STATUS[s.status] || STEP_STATUS.pending;
};
// UAT 24 Okt (audit UI tahap 2) — jam riwayat ber-WIB baku; teks riwayat lama memuat kode mode mentah.
const MODE_TEXT = { process_only: "Proses saja", buy_process: "Beli bahan lalu proses" };
const timelineText = (s) => String(s || "").replace(/\((process_only|buy_process)\)/g, (m, k) => `(${MODE_TEXT[k]})`);

export default function MakloonOrderDetailPanel({ mkoId, currentUser, onBack, onChanged }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [warehouses, setWarehouses] = useState([]);
  const [busy, setBusy] = useState(false);
  const [issueStep, setIssueStep] = useState(null);
  const [adaDaftar, setAdaDaftar] = useState({});      // {langkah: true} — PP-03 (A23): selama ada daftar kirim, bahan hanya keluar menurut daftar itu
  const [receiveStep, setReceiveStep] = useState(null);
  const { isGrn } = useReceivingMode();
  const [serviceStep, setServiceStep] = useState(null);   // FASE T — Catat Jasa
  const [galat, setGalat] = useState("");
  const [kabar, setKabar] = useState("");
  const onError = setGalat;
  const { labelOf: processLabel } = useProcessTypes();

  // Sisir gerbang peran (2026-10-20): kirim bahan = makloon_order.issue, terima/catat jasa = makloon_order.receive,
  // batal = makloon_order.cancel (sama dengan endpoint).
  // UAT 24 Okt (audit UI tahap 2) — G4-15: order DIBATALKAN tidak lagi menawarkan Issue/Terima/Catat Jasa.
  const orderLive = data?.status !== "cancelled";
  const canSetPartner = can(currentUser?.permissions, "makloon_order", "create") && orderLive;   // MP-T2 (K-61)
  const canForward = can(currentUser?.permissions, "makloon_order", "forward") && orderLive;   // MP-T4a (K-66)
  const canMatchInvoice = can(currentUser?.permissions, "vendor_bill", "create");   // MP-T4b (K-78)
  const canDecideVariance = can(currentUser?.permissions, "vendor_bill", "approve");   // G6-B (O9-2)
  const [fwdStep, setFwdStep] = useState(null);
  const [invoiceBill, setInvoiceBill] = useState(null);   // MP-T4b (K-78)
  const [shipments, setShipments] = useState([]);   // MP-T5a — surat jalan kirim bahan per langkah
  useEffect(() => {
    if (!mkoId) return;
    axios.get(`${API}/makloon-orders/${mkoId}/shipments`).then((r) => setShipments(r.data?.items || []))
      .catch((e) => onError(e.response?.data?.detail || "Surat jalan kirim bahan gagal dimuat."));
  }, [mkoId, data?.updated_at]); // eslint-disable-line
  const canIssue = can(currentUser?.permissions, "makloon_order", "issue") && orderLive;
  const canReceive = can(currentUser?.permissions, "makloon_order", "receive") && orderLive;
  const canManage = can(currentUser?.permissions, "makloon_order", "cancel");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const r = await axios.get(`${API}/makloon-orders/${mkoId}`);
      setData(r.data);
    } catch (e) { onError(apiErrorText(e, "Order makloon tidak bisa dimuat.")); }
    finally { setLoading(false); }
  }, [mkoId]); // eslint-disable-line
  useEffect(() => { load(); }, [load]);
  // Sesudah satu tindakan: rincian dimuat ulang dan daftarnya ikut disegarkan.
  const segar = async () => { await load(); onChanged?.(); };
  useEffect(() => { axios.get(`${API}/warehouses`).then((r) => setWarehouses(Array.isArray(r.data) ? r.data : [])).catch(() => {}); }, []);

  async function setPartner(step, m) {
    setBusy(true);
    try {
      await axios.post(`${API}/makloon-orders/${mkoId}/steps/${step.seq}/partner`, { makloon_id: m.id });
      await segar();
    } catch (e) { onError(apiErrorText(e, "Mitra gagal disimpan.")); }
    finally { setBusy(false); }
  }

  async function doIssue(step, whId, docUom, docQty, rollIds, reason) {
    setBusy(true);
    try {
      const body = { step_seq: step.seq, from_warehouse_id: whId, ...(reason ? { deviation_reason: reason } : {}) };
      if (docUom && parseDecimal(docQty) > 0) { body.doc_uom = docUom; body.doc_qty = parseDecimal(docQty); }
      if (rollIds?.length) body.roll_ids = rollIds;   // issue per roll (pilih/pindai)
      await axios.post(`${API}/makloon-orders/${mkoId}/issue`, body);
      setIssueStep(null); await segar();
    } catch (e) { segar(); throw new Error(apiErrorText(e, "Bahan tidak bisa dikirim ke mitra.")); }   // 23 Okt — tampil di modal
    finally { setBusy(false); }
  }
  async function doReceive(step, body) {
    setBusy(true);
    try {
      await axios.post(`${API}/makloon-orders/${mkoId}/receive`, { step_seq: step.seq, ...body });
      setReceiveStep(null); await segar();
    } catch (e) { segar(); throw new Error(apiErrorText(e, "Hasil makloon tidak bisa diterima.")); }   // 23 Okt — tampil di modal
    finally { setBusy(false); }
  }
  /**
   * FASE T — selesaikan langkah JASA MURNI (mis. pembuatan kasa/screen).
   * Tidak ada roll yang lahir dan qty kain tidak berubah; yang lahir hanya tagihan
   * mitra + jurnal WIP. Sengaja aksi TERPISAH dari "Terima Hasil": memakai satu tombol
   * untuk dua arti akan mengundang petugas mengisi "hasil" untuk pekerjaan yang tidak
   * menghasilkan kain.
   */
  async function doRecordService(step, body) {
    setBusy(true);
    try {
      await recordService(mkoId, { step_seq: step.seq, ...body });
      setServiceStep(null); await segar();
    }   // galat diteruskan ke modal jasa (ditampilkan di dalamnya)
    finally { setBusy(false); }
  }
  async function batalkan() {
    const reason = await askReason({ title: `Batalkan ${data.mko_number}?`,
      message: "Cadangan bahan yang belum dikirim dilepas. Bahan yang sudah dikirim tetap tercatat di mitra sampai pengembaliannya dicatat.",
      reasonLabel: "Alasan pembatalan", confirmLabel: "Batalkan order", danger: true });
    if (reason === null) return;
    setBusy(true);
    try { await axios.post(`${API}/makloon-orders/${mkoId}/cancel`, { reason }); await segar(); }
    catch (e) { onError(apiErrorText(e, "Order tidak bisa dibatalkan.")); }
    finally { setBusy(false); }
  }

  const c = data?.costing || {};
  const langkah = data?.steps || [];
  const bisaBatal = !!data && canManage && !["completed", "cancelled"].includes(data.status) && !langkah.some((s) => s.status === "received");
  const hppLangkah = Object.fromEntries((c.steps || []).map((x) => [x.seq, x]));
  const satuanHasil = langkah[langkah.length - 1]?.output_unit || "";

  return (
    <DetailPopup open onClose={onBack} testId="mko-detail-panel" maxWidth="max-w-5xl" title={data?.mko_number || "Order makloon"}
      subtitle={data ? `${data.material_name || "—"} menjadi ${data.final_output_name || "—"}` : ""}
      badges={data && <StatusBadge domain="makloon_order" status={data.status} testId="mko-detail-status" />}
      actions={data && <AskKnButton type="makloon_order" id={data.id} label={data.mko_number} />}
      footer={bisaBatal ? <Button testId="mko-cancel-button" disabled={busy} onClick={batalkan}>Batalkan order</Button> : null}>
      {kabar && <p className="notice-bar success mb-3" role="status" data-testid="mko-kabar"><span>{kabar}</span></p>}
      <ErrorNotice message={galat} onRetry={data ? undefined : load} onDismiss={() => setGalat("")} testId="mko-detail-error" />
      {!data && !galat && <p className="py-10 text-center text-fs-14 text-kn-text-2" data-testid="mko-detail-loading">{loading ? "Memuat…" : ""}</p>}
      {data && (
      <div className="space-y-4">
        {!orderLive && <p className="notice-bar" data-testid="mko-cancelled-note"><span>Order ini dibatalkan{data.cancel_reason ? `: ${data.cancel_reason}` : ""}. SPK tidak bisa ditandatangani atau dikirim.</span></p>}
        <MkoPersetujuan order={data} onError={setGalat} onDone={(teks) => { setGalat(""); setKabar(teks); segar(); }} />
        <MkoPoBahan order={data} boleh={canSetPartner} onDone={(o) => { setGalat(""); setKabar(`PO bahan ${o.po_number} ${o.ditautkan ? "ditautkan" : "dibuat"}.`); segar(); }} />
        {/* T7 — hasil kurang dari perkiraan: SPK belum selesai sampai klaim selisihnya diputus. */}
        {data.completion_hold?.message && <p className="notice-bar danger" data-testid="mko-completion-hold"><span><b>SPK belum bisa selesai.</b> {data.completion_hold.message}</span></p>}
        {/* FASE T (3b) & KODE M-8 — peringatan yang tidak memblokir tetap terlihat oleh yang mengerjakan SPK. */}
        {(data.warnings || []).length > 0 && (
          <div className="notice-bar warning" data-testid="mko-detail-warnings"><span>{data.warnings.map((w, i) => <span key={`ow${i}`} className="block" data-testid={`mko-detail-warning-${i}`}>{w}</span>)}</span></div>
        )}
        {(data.peringatan || []).length > 0 && (
          <div className="notice-bar warning" data-testid="mko-detail-peringatan-pemasok"><span><b>Periksa pemasok kode barang hasil.</b>
            {data.peringatan.map((w, i) => <span key={`pp${i}`} className="block" data-testid={`mko-detail-peringatan-${i}`} data-kode={w.kode}>{w.pesan}</span>)}</span></div>
        )}
        <DaftarNilai testId="mko-costing" isi={[
          ["Bahan", `${formatQty(data.material_qty)} ${data.material_unit || ""}`],
          ["Perkiraan hasil", `${formatQty(data.forecast?.expected_finished_qty || 0)} ${satuanHasil}`],
          ["Cara", MODE_TEXT[data.mode] || data.mode], data.po_number && !data.po_bahan_belum && ["PO bahan", data.po_number],
          ["Biaya bahan", formatCurrency(c.material_cost || 0)], ["Ongkos jasa", formatCurrency(c.service_cost || 0)],
          ["Bahan pembantu", formatCurrency(c.aux_cost || 0)], ["Nilai hasil", formatCurrency(c.hpp_output || 0)],
          ["Nilai per satuan", Number(c.hpp_per_unit) > 0 ? `${formatCurrency(c.hpp_per_unit)}${satuanHasil ? ` / ${satuanHasil}` : ""}` : ""],
          ["Dibuat", formatDate(data.created_at)],
        ]} />
        {/* Kirim WA disembunyikan lewat kelas pada order batal: DocumentActionsBar belum punya pilihan untuk itu. */}
        <DocumentActionsBar docType="makloon_spk" sourceId={data.id} entityId={data.entity_id} number={data.mko_number} label="SPK Makloon"
          esignable={orderLive} currentUser={currentUser} onChanged={load} className={orderLive ? "" : "[&_[data-testid=doc-act-wa]]:hidden"} />
        <OrderBriefPanel briefs={data.order_briefs} testId="mko-order-brief" fileUrl={(id) => `${API}/makloon-orders/${data.id}/order-references/${id}`} />

        <Bagian judul={`Langkah (${langkah.length})`}>
          <div className="divide-y divide-kn-row border-y border-kn-row">{langkah.map(barisLangkah)}</div>
        </Bagian>
        <MakloonMaterialLedger mkoId={data.id} version={data.updated_at} />
        {(data.service_bills || []).length > 0 && (
          <Bagian judul="Tagihan jasa mitra" testId="mko-service-bills">
            <div className="divide-y divide-kn-row border-y border-kn-row">{data.service_bills.map(barisTagihan)}</div>
          </Bagian>
        )}
        <Bagian judul="Riwayat">
          <Timeline testId="mko-timeline" items={(data.timeline || []).slice().reverse().map((t) => ({ title: timelineText(t.note || t.event), meta: formatDateTime(t.at) }))} />
        </Bagian>
      </div>
      )}

      {invoiceBill && <InvoiceMatchModal mkoId={mkoId} bill={invoiceBill} onClose={() => setInvoiceBill(null)}
        onDone={() => { setInvoiceBill(null); segar(); }} />}
      {fwdStep && <ForwardModal mkoId={mkoId} step={fwdStep.step} next={fwdStep.next} onClose={() => setFwdStep(null)}
        onDone={async () => { setFwdStep(null); await segar(); }} />}
      {issueStep && <IssueModal step={issueStep} warehouses={warehouses} defaultWh={data.from_warehouse_id} busy={busy} mkoId={mkoId}
        canApproveDeviation={can(currentUser?.permissions, "makloon_order", "approve_issue_deviation")}
        onClose={() => setIssueStep(null)} onConfirm={(...arg) => doIssue(issueStep, ...arg)} />}
      {receiveStep && <ReceiveModal step={receiveStep} warehouses={warehouses} defaultWh={data.target_warehouse_id || data.from_warehouse_id}
        mkoNumber={data.mko_number} busy={busy} onClose={() => setReceiveStep(null)} onConfirm={(body) => doReceive(receiveStep, body)} />}
      {serviceStep && <RecordServiceModal step={serviceStep} mkoNumber={data.mko_number} busy={busy}
        onClose={() => setServiceStep(null)} onConfirm={(body) => doRecordService(serviceStep, body)} />}
    </DetailPopup>
  );

  function barisTagihan(b) {
    const menunggu = b.status === "awaiting_invoice"; const beda = Number(b.invoice_variance?.amount || 0);
    return (
      <div key={b.id} className="py-2 text-fs-14">
        <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
          <span className="min-w-0"><b>{b.bill_number}</b><span className="ml-2 text-fs-12 text-kn-text-2">{b.supplier_name}, langkah {b.step_seq}{b.kiriman_ke ? `, kiriman ke-${b.kiriman_ke}` : ""}</span></span>
          <span className="flex items-center gap-2">
            {menunggu && b.invoice_variance_request?.status !== "menunggu" && <>
              <StatusBadge status="awaiting_invoice" testId={`mko-bill-awaiting-${b.id}`} />
              {canMatchInvoice && <Button kecil testId={`mko-bill-match-${b.id}`} onClick={() => setInvoiceBill(b)}>Cocokkan faktur</Button>}
            </>}
            <b className="tabular-nums">{formatCurrency((menunggu ? b.net_amount : b.grand_total) || 0)}</b>
          </span>
        </div>
        {menunggu && <SelisihFakturPutus mkoId={mkoId} bill={b} entityId={data.entity_id} canDecide={canDecideVariance} onDone={segar} />}
        {Math.abs(beda) > 0 && (
          <p className="text-fs-12 text-kn-text-2" data-testid={`mko-bill-selisih-${b.id}`}>Selisih faktur {beda > 0 ? "+" : "−"}{formatCurrency(Math.abs(beda))}{" "}
            ({b.invoice_variance.path === "disetujui" ? `disetujui ${b.invoice_variance.disetujui_oleh || ""}` : "dalam toleransi"}), ikut ke nilai kain hasil</p>
        )}
      </div>
    );
  }

  function barisLangkah(s, idx) {
    const [label, nada] = statusLangkah(s);
    const siap = idx === 0 || langkah[idx - 1]?.status === "received";   // langkah sebelumnya sudah diterima
    // FASE T — jasa murni diselesaikan lewat "Catat jasa" (kain tidak keluar gudang), sisanya lewat kirim → terima.
    const jasaSaja = s.material_flow === "service_only";
    const ditahan = !!data.approval && !bolehDiulang(data, s.seq);   // G1-H — menunggu persetujuan: sebabnya di atas
    const diterima = s.status === "received";
    const hasil = diterima ? s.actual_output_qty : s.expected_output_qty;
    const hpp = hppLangkah[s.seq];
    const berikut = langkah.find((x) => x.seq === s.seq + 1);
    // MP-T4a (K-62/K-66) — kain langsung dari mitra ini ke mitra langkah berikut, tanpa singgah di gudang.
    const bisaTeruskan = canForward && !ditahan && s.status === "issued" && berikut?.status === "pending" && berikut.material_flow !== "service_only";
    const rumus = [...(s.estimate?.explain || []), ...((s.tariff_actual || s.tariff_plan)?.explain || [])];
    // G3-A — nilai yang disembunyikan ditampilkan apa adanya, bukan dihitung jadi angka.
    const diMitra = isMasked(s.material_value) ? s.material_value : Number(s.material_value || 0) - (s.material_returns || []).reduce((t, r) => t + Number(r.value || 0), 0)
      - (s.material_losses || []).filter((x) => x.status === "posted").reduce((t, x) => t + Number(x.value || 0), 0);
    return (
      <div key={s.seq} data-testid={`mko-step-${s.seq}`} className="space-y-2 py-3 text-fs-14">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0">
            <p className="font-semibold">{s.seq}. {s.stage_label || processLabel(s.process_type)}, {s.makloon_name || "mitra belum diisi"}</p>
            <p className="flex flex-wrap items-center gap-1 text-fs-14 text-kn-text-2" data-testid={`mko-step-stage-${s.seq}`}>{s.input_name || s.input_sku}
              {s.changes_stage === false ? <span data-testid={`mko-step-transform-${s.seq}`}>(kain tidak berubah)</span> : <><ArrowRight size={12} aria-hidden="true" /> {s.output_name || s.output_sku || "—"}</>}
              {s.material_flow && <span data-testid={`mko-step-flow-${s.seq}`}>· {MATERIAL_FLOW_BADGE[s.material_flow] || s.material_flow}</span>}</p>
          </div>
          <StatusBadge tone={nada} label={label} testId={`mko-step-status-${s.seq}`} />
        </div>
        <DaftarNilai testId={`mko-step-basis-${s.seq}`} isi={[
          ["Bahan masuk", <QtyDual key="m" rolls={s.qty_rolls} measure={s.input_qty} unit={s.input_unit || ""} compact />],
          [diterima ? "Hasil diterima" : "Perkiraan hasil", <QtyDual key="h" rolls={diterima ? s.qty_rolls_out : null} measure={hasil} unit={s.output_unit || ""} compact />],
          [diterima ? "Sisa bahan" : "Perkiraan sisa", `${formatQty((diterima ? s.actual_byproduct_qty : s.expected_byproduct_qty) || 0)} ${s.input_unit || ""}`
            + (diterima && s.actual_byproduct_qty > 0 ? ` (${formatCurrency(s.byproduct_value || 0)})` : "")],
          ["Susut", `${formatQty(s.shrinkage_pct ?? s.waste_pct ?? 0)}%, toleransi ${formatQty(s.tolerance_pct ?? 0)}%`],
          s.contract_number && ["Kontrak", s.contract_number],
          s.tariff_basis && ["Dasar ongkos", String(s.tariff_basis).replace(/_/g, " ")],
          // Tinjauan akhir G6 M-2 — `tariff_total` (server) memuat jasa kiriman per kiriman.
          (s.tariff_total ?? s.tariff) > 0 && ["Ongkos", formatCurrency(s.tariff_total ?? s.tariff), `mko-step-ongkos-${s.seq}`],
          Number(hpp?.hpp_per_unit) > 0 && ["Nilai per satuan", `${formatCurrency(hpp.hpp_per_unit)} / ${hpp.output_unit || s.output_unit || ""}`, `mko-costing-hpp-${s.seq}`],
          s.status === "issued" && ["Ada di mitra", `${formatQty(s.subcon_qty)} ${s.input_unit}, senilai ${formatCurrency(diMitra)}`],
          diterima && ["Nilai hasil", formatCurrency(s.output_value)],
          diterima && ["Roll", (s.lots || []).map((l) => `${l.lot} (${formatQty(l.length)})`).join(", ")],
          s.receive_uom_trail && ["Dokumen mitra", `${formatQty(s.receive_uom_trail.doc_qty)} ${s.receive_uom_trail.doc_uom} = ${formatQty(s.receive_uom_trail.base_qty)} ${s.receive_uom_trail.base_uom}`],
        ]} />
        {hasJournalBadge(s.gl_status) && <JournalStatusBar doc={s} testId={`mko-step-journal-${s.seq}`} />}
        {s.receipt_qc?.required && (
          <p data-testid={`mko-step-qc-${s.seq}`} className="notice-bar warning"><span>{(s.receipt_qc.tasks || []).some((t) => t.status === "qc_pending")
            ? <>Hasilnya masih ditahan pemeriksaan mutu. Bisa dipakai sesudah {(s.receipt_qc.inspections || []).map((i) => i.inspection?.number).filter(Boolean).join(", ") || "SPK inspeksinya"} diputus.</>
            : <>Pemeriksaan mutu hasil makloon sudah diputus.</>}</span></p>
        )}
        <MkoStepDeadline step={s} mkoId={data.id} mkoNumber={data.mko_number} />
        <MakloonPartialReceipts step={s} mkoId={data.id} onChanged={segar} canClose={canReceive} />
        {rumus.length > 0 && (
          <details data-testid={`mko-step-explain-${s.seq}`}><summary className="cursor-pointer text-fs-14 text-kn-action">Lihat cara hitungnya</summary>
            <ul className="mt-1 list-disc space-y-0.5 pl-5 text-fs-14 text-kn-text-2">{rumus.map((l, i) => <li key={i}>{l}</li>)}</ul></details>
        )}
        {diterima && <MakloonClaimPanel mkoId={mkoId} step={s} currentUser={currentUser} onDone={segar} onError={onError} />}
        {/* MP-T2 (K-61) — SPK draf boleh tanpa mitra; bahan baru bisa dikirim sesudah mitra diisi. */}
        {s.status === "pending" && !s.makloon_id && (
          <div className="notice-bar warning" data-testid={`step-partner-missing-${s.seq}`}><span>Mitra langkah ini belum diisi, jadi bahan belum bisa dikirim.</span>
            {canSetPartner && <MakloonSelect processType={s.process_type} triggerTestId={`step-partner-pick-${s.seq}`} label="Pilih mitra" allowCreate={false} onSelect={(m) => setPartner(s, m)} />}</div>
        )}
        {shipments.filter((x) => x.step_seq === s.seq).map((sj) => (
          <div key={sj.id} data-testid={`step-sj-${s.seq}`}>
            <p className="text-fs-14 text-kn-text-2">Surat jalan {sj.number}: {sj.total_rolls} roll, {formatQty(sj.total_qty)} {sj.unit}{sj.kind === "teruskan" ? `, dari ${sj.from?.name || "mitra"}` : ""}</p>
            <DocumentActionsBar docType="makloon_sj" sourceId={sj.id} entityId={sj.entity_id} number={sj.number} label="Surat Jalan" currentUser={currentUser} compact />
          </div>
        ))}
        {s.forwarded_to && <p className="text-fs-14 text-kn-text-2" data-testid={`forwarded-note-${s.seq}`}>Diteruskan langsung ke {s.forwarded_to.partner || `langkah ${s.forwarded_to.seq}`}, {formatQty(s.forwarded_to.qty)} {s.output_unit || ""}, oleh {s.forwarded_to.by}</p>}
        {orderLive && !ditahan && siap && !!s.makloon_id && <MkoDaftarKirimSlot mkoId={mkoId} step={s} warehouses={warehouses} defaultWh={data.from_warehouse_id} perms={currentUser?.permissions} onChanged={segar} onAktif={(seq, ada) => setAdaDaftar((x) => (Boolean(x[seq]) === ada ? x : { ...x, [seq]: ada }))} />}
        {s.status === "issued" && s.awaiting_return && (
          <MakloonReturnMaterial mkoId={data.id} step={s} canAct={can(currentUser?.permissions, "makloon_order", "cancel")}
            canLoss={can(currentUser?.permissions, "makloon_order", "record_loss")} canTol={can(currentUser?.permissions, "supplier_contract", "update")} onDone={segar} onError={onError} />
        )}
        {s.status === "returned" && <p className="text-fs-14 text-kn-text-2" data-testid={`mko-step-returned-${s.seq}`}>Bahan {formatQty(s.returned_qty)} {s.input_unit} dikembalikan {formatDateTime(s.returned_at)}. Alasan: {s.return_reason}</p>}
        {(s.material_losses || []).length > 0 && <MakloonLossList mkoId={data.id} step={s} currentUser={currentUser} onDone={segar} onError={onError} />}
        {s.status === "returned" && <MakloonReturnHistory step={s} />}
        {(canIssue || canReceive) && s.status === "pending" && !siap && <p className="text-fs-14 text-kn-text-2">Menunggu hasil langkah sebelumnya diterima.</p>}
        <div className="flex flex-wrap items-center gap-2 empty:hidden">
          {canIssue && !ditahan && s.status === "pending" && siap && !jasaSaja && !!s.makloon_id && !adaDaftar[s.seq] && (
            <Button jenis="utama" kecil icon={Send} testId={`issue-step-${s.seq}`} onClick={() => setIssueStep(s)}>Kirim bahan ke mitra</Button>)}
          {canReceive && !ditahan && s.status === "pending" && siap && jasaSaja && <>
            <Button jenis="utama" kecil icon={Wrench} testId={`record-service-step-${s.seq}`} onClick={() => setServiceStep(s)}>Catat jasa</Button>
            <span className="text-fs-12 text-kn-text-2">Kain tetap di gudang, yang dicatat hanya ongkos mitra.</span>
          </>}
          {bisaTeruskan && <Button kecil icon={Send} testId={`forward-step-${s.seq}`} onClick={() => setFwdStep({ step: s, next: berikut })}>Teruskan ke {berikut.makloon_name || `mitra langkah ${berikut.seq}`}</Button>}
          {canReceive && !ditahan && s.status === "issued" && !s.awaiting_return && <>
            {!isGrn(data.entity_id) && <Button jenis="utama" kecil icon={PackageCheck} testId={`receive-step-${s.seq}`} onClick={() => setReceiveStep(s)}>Terima hasil</Button>}
            <a data-testid={`receive-step-grn-${s.seq}`} className="secondary-button btn-sm"
              href={`?view=goods-receipts&mko=${data.id}&makloon=${s.makloon_id || ""}&wh=${s.from_warehouse_id || data.target_warehouse_id || ""}&entity=${data.entity_id || ""}`}>
              <PackageCheck size={14} aria-hidden="true" /> Terima lewat Kedatangan Barang</a>
          </>}
        </div>
      </div>
    );
  }
}
