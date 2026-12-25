/**
 * InboundTaskPanel — isi jendela satu tugas Terima per PO (dibungkus DetailPopup di `InboundScanInterface`).
 *
 * Dipisah dari `InboundScanInterface.jsx` (FASE F-1) agar file utama tetap di bawah
 * batas guardrail setelah penambahan input **satuan supplier**. State tetap dikelola
 * parent lewat props — komponen ini murni presentasi + delegasi aksi.
 */
import { AlertTriangle, Camera, CameraOff, CheckCircle } from "lucide-react";
import { useState } from "react";
import Button from "../../../components/Button";
import MetricRow from "../../../components/MetricRow";
import PageTabs from "../../../components/PageTabs";
import { askReason } from "../../../services/confirmService";
import InboundScanForm from "../InboundScanForm";
import ReceiveTrailHistory from "./ReceiveTrailHistory";
import ScanLabelPanel from "./ScanLabelPanel";
import InspectionRequestToggle from "./InspectionRequestToggle";
import DocRefsPanel from "../../documents/trace/DocRefsPanel";
import { formatQty } from "../../../utils/formatters";
import { hasRolls, rollsText } from "../../../components/QtyDual";      // FASE U — dua satuan
import StatusBadge from "../../../components/StatusBadge";
import { DOMAIN_LABELS } from "../../../utils/statusVocab";

// UAT 24 Okt (audit UI tahap 2) — dulu "Waiting/Put Away/Escalated" Inggris & kode tak terpetakan ("cancelled")
// tampil mentah huruf kecil. FIX-8 — peta label dipindah ke kosakata tunggal `utils/statusVocab.js` (ranah "task_in",
// istilah sama persis); `STATUS_MAP` tetap diekspor ({label}) untuk pemakai lama.
export const STATUS_MAP = Object.fromEntries(Object.entries(DOMAIN_LABELS.task_in).map(([k, label]) => [k, { label }]));
// Tugas yang sudah final — tidak menawarkan scan/eskalasi lagi (UAT 24 Okt: tugas "cancelled" dulu masih
// menampilkan Scan Label Supplier / Input Manual / Eskalasi).
const FINAL_STATUSES = ["completed", "escalated", "cancelled", "closed"];

export function TaskBadge({ status }) {
  return <StatusBadge status={status} domain="task_in" testId={`inbound-status-badge-${status}`} />;
}

export default function InboundTaskPanel({
  task, scanData, setScanData, uom,
  cameraActive, canOverride, onStartCamera, onStopCamera,
  onScanReceive, onComplete, onEscalate, submitting, onTaskUpdated, onOpenDocument,
}) {
  // FASE SL — mode default = scan label supplier; input manual (lama) tetap tersedia.
  const [mode, setMode] = useState((task.qty_rolls_scanned || 0) > 0 || !(task.scan_log || []).some((s) => s.scan_type === "receive") ? "label" : "manual");
  const blocked = uom?.preview?.level === "block";
  const canSubmit = !submitting && Number(scanData.doc_qty) > 0 && !blocked;
  const canComplete = (task.received_qty || 0) >= task.expected_qty || task.status === "qc_check";
  // GRN Fase 0.6 — pratinjau `block` + pengguna berhak → alasan override dikirim & tercatat di audit.
  const overrideReceive = async () => {
    const reason = await askReason({ title: "Terima melebihi batas?", message: uom?.preview?.message || "Penerimaan ini melewati sisa PO dan toleransinya.",
      reasonLabel: "Alasan (tercatat bersama nama Anda)", confirmLabel: "Terima dengan alasan" });
    if (reason) onScanReceive(reason);
  };
  const rencana = hasRolls(task.expected_rolls);
  const selisihRoll = rencana && hasRolls(task.qty_rolls) ? Number(task.qty_rolls) - Number(task.expected_rolls) : 0;
  const grnId = task.grn_active_id || task.grn_ids?.[task.grn_ids.length - 1];
  const contohScan = !FINAL_STATUSES.includes(task.status) && !task.grn_active_id;
  return (
    <div className="grid gap-4 text-fs-14">
      <MetricRow testId="inbound-angka" items={[
        { label: "Dipesan", value: `${formatQty(task.expected_qty)} ${task.unit || ""}` },
        { label: "Sudah diterima", value: `${formatQty(task.received_qty || 0)} ${task.unit || ""}`, testId: "inbound-progress" },
        // Petugas mencocokkan surat jalan per gulungan: jumlah roll nyata dan rencananya tampil bersama.
        (hasRolls(task.qty_rolls) || rencana) && { label: "Roll", testId: "inbound-task-plan-rolls", value: hasRolls(task.qty_rolls) ? rollsText(task.qty_rolls) : "Belum ada",
          hint: rencana ? `Rencana ${rollsText(task.expected_rolls)}${selisihRoll ? `, selisih ${selisihRoll > 0 ? "+" : "-"}${rollsText(Math.abs(selisihRoll))}` : ""}` : "" },
      ]} />
      {/* FASE E — nama & kode barang versi pemasok, supaya tidak salah barang saat mencocokkan surat jalan. */}
      {(task.supplier_sku || task.supplier_item_name) && (
        <p data-testid="inbound-supplier-naming">Di surat jalan pemasok: <b>{[task.supplier_sku, task.supplier_item_name].filter(Boolean).join(", ")}</b>{task.expected_grade ? `, grade yang dijanjikan ${task.expected_grade}` : ""}.</p>
      )}
      {/* GRN Fase 3 — tugas yang dikelola Kedatangan menjadi baca-saja di sini. */}
      {grnId && (
        <p data-testid="inbound-grn-banner">
          {task.grn_active_id ? <>Sedang dihitung di kedatangan <b>{task.grn_active_number}</b>, jadi di sini hanya bisa dilihat.</>
            : <>Diterima lewat kedatangan{(task.supplier_dn_numbers || []).length ? `, surat jalan ${task.supplier_dn_numbers.join(", ")}` : ""}.</>}{" "}
          <a data-testid="inbound-grn-open" className="font-semibold text-kn-action underline"
            href={`?view=goods-receipts&grn=${grnId}${task.entity_id ? `&entity=${task.entity_id}` : ""}`}>Buka kedatangan</a>
        </p>
      )}
      {/* Keputusan pemilik 10 Nov — penanda "minta inspeksi" saat penerimaan (API FIX-6). */}
      <InspectionRequestToggle task={task} onTaskUpdated={onTaskUpdated} />
      {task.status === "escalated" && task.escalation && (
        <div className="text-kn-danger-text">
          <p>Kendala dari {task.escalation.escalated_by}: {task.escalation.reason}</p>
          {task.escalation.status === "resolved" && <p>Keputusan {task.escalation.resolved_by}: {task.escalation.resolution_notes}</p>}
        </div>
      )}
      {["cancelled", "closed"].includes(task.status) && (
        <p data-testid="inbound-task-final" className="text-kn-text-2">Tugas ini {STATUS_MAP[task.status].label.toLowerCase()}. Tidak ada barang yang bisa diterima lagi.</p>
      )}

      {contohScan && (
        <section className="grid gap-3">
          <PageTabs testId="inbound-mode" ariaLabel="Cara terima" value={mode} onChange={setMode}
            tabs={[{ key: "label", label: "Pindai label pemasok" }, { key: "manual", label: "Ketik jumlah" }]} />
          {mode === "label" && <ScanLabelPanel task={task} onTaskUpdated={onTaskUpdated} onEscalate={onEscalate} />}
          {mode === "manual" && (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <Button icon={cameraActive ? CameraOff : Camera} onClick={cameraActive ? onStopCamera : onStartCamera}>{cameraActive ? "Tutup kamera" : "Kamera"}</Button>
                {scanData.roll_id && <span data-testid="inbound-camera-roll-id">Roll {scanData.roll_id}</span>}
              </div>
              <video id="inbound-video-compact" className={`max-h-40 w-full rounded-lg border border-kn-divider ${cameraActive ? "block" : "hidden"}`} />
              <InboundScanForm scanData={scanData} setScanData={setScanData} uom={uom} warehouseId={task.warehouse_id} />
            </>
          )}
          <div className="flex flex-wrap gap-2">
            {mode === "manual" && <Button jenis={canComplete ? "biasa" : "utama"} icon={CheckCircle} sibuk={submitting} disabled={!canSubmit} testId={`scan-task-${task.id}`} onClick={() => onScanReceive()}>Catat yang diterima</Button>}
            {mode === "manual" && blocked && canOverride && (
              <Button jenis="bahaya" disabled={submitting || !(Number(scanData.doc_qty) > 0)} testId={`scan-task-override-${task.id}`} onClick={overrideReceive}
                title="Melewati batas. Akun yang berizin boleh melanjutkan dengan alasan.">Lanjutkan dengan alasan</Button>
            )}
            {canComplete && <Button jenis="utama" disabled={submitting} testId={`complete-task-${task.id}`} onClick={onComplete}>Selesaikan penerimaan</Button>}
            <Button icon={AlertTriangle} testId="inbound-escalate-open" onClick={onEscalate}>Laporkan kendala</Button>
          </div>
          {/* FASE F-1 — jejak konversi penerimaan sebelumnya (D-07) */}
          {mode === "manual" && (task.scan_log || []).length > 0 && <ReceiveTrailHistory task={task} />}
        </section>
      )}
      {task.status === "completed" && (
        <section className="grid gap-2">
          <p><b className="text-kn-success-text">Penerimaan selesai.</b> {formatQty(task.received_qty)} {task.unit} diterima.</p>
          <ReceiveTrailHistory task={task} tone="success" />
        </section>
      )}
      {/* FASE G-4 — penerimaan ini lahir dari PO mana? (referensi tersimpan dua arah) */}
      <DocRefsPanel docType="grn" docId={task.id} onOpenDocument={onOpenDocument} />
    </div>
  );
}
