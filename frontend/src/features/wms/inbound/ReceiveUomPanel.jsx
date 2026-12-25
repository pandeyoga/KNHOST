/**
 * ReceiveUomPanel (FASE F-1 · F1-01/F1-02/F1-05/F1-06) — blok input **Qty & Satuan**
 * pada layar penerimaan barang.
 *
 * Masalah yang dijawab: surat jalan supplier memakai satuan supplier (cone/roll/lembar),
 * stok KN memakai kg/yard. Sebelum ini operator mengalikan sendiri — rawan salah dan
 * tidak ada jejak. Sekarang operator memilih satuan, mengetik qty **apa adanya**, dan
 * melihat hasil konversi + sumber faktor + sisa PO dalam dua satuan SEBELUM submit.
 *
 * Semua angka berasal dari server (`preview-uom`) — komponen ini tidak menghitung faktor.
 */
import { AlertTriangle, ArrowRight, Info, Scale } from "lucide-react";
import KNSelect from "../../../components/KNSelect";
import DecimalInput from "../../../components/DecimalInput";
import { RECEIVE_SOURCE_LABEL } from "../../../hooks/useReceivingUom";
import { formatQty } from "../../../utils/formatters";

export default function ReceiveUomPanel({
  uom,                    // hasil useReceivingUom()
  docUom, docQty,
  onUomChange, onQtyChange,
  disabled = false,
}) {
  const opt = uom?.options;
  const taskUom = opt?.task_uom || "";
  const list = opt?.options || [];
  const supplierMode = Boolean(docUom && taskUom && docUom !== taskUom);
  const chosen = list.find((o) => o.value === docUom);
  const pv = uom?.preview;
  const trail = pv?.trail;
  const blocked = pv?.level === "block";

  const remainingLabel = () => {
    if (!opt) return "";
    const base = `${formatQty(opt.remaining_qty)} ${taskUom}`;
    if (supplierMode && chosen?.remaining !== null && chosen?.remaining !== undefined) {
      return `${base} ≈ ${formatQty(chosen.remaining)} ${docUom}`;
    }
    return base;
  };

  return (
    <div data-testid="receive-uom-panel" className="rounded-lg border border-kn-divider bg-kn-action-soft p-2">
      <div className="mb-1.5 flex flex-wrap items-center justify-between gap-1">
        <span className="inline-flex items-center gap-1 text-fs-12 font-bold text-kn-action">
          <Scale size={11} /> Qty diterima — boleh pakai satuan supplier
        </span>
        {opt && (
          <span data-testid="receive-uom-remaining"
            className="text-fs-12 font-semibold text-kn-neutral tabular-nums">
            Sisa PO: {remainingLabel()}
          </span>
        )}
      </div>

      <div className="grid grid-cols-[1fr_178px] gap-1.5">
        {/* FIX-3a (B3b INP-10) — koma desimal Indonesia ("12,5") diterima; teks dikirim apa adanya, server mengurai. */}
        <DecimalInput
          data-testid="receive-doc-qty-input"
          value={docQty ?? ""}
          disabled={disabled || !opt}
          onChange={(v) => onQtyChange(v)}
          min={0}
          placeholder={opt ? `Qty dalam ${docUom || taskUom}` : "Memuat…"}
          className="field w-full" />
        <KNSelect
          data-testid="receive-doc-uom-select"
          className="field w-full"
          value={docUom || ""}
          disabled={disabled || !opt || list.length <= 1}
          placeholder="Satuan"
          options={list.map((o) => ({ value: o.value, label: o.label }))}
          onValueChange={(v) => onUomChange(v)} />
      </div>

      {/* hint faktor satuan terpilih */}
      {chosen?.hint && (
        <p data-testid="receive-uom-hint" className="mt-1 text-fs-12 text-kn-text-2">
          {chosen.hint}
        </p>
      )}

      {/* pratinjau konversi dari server */}
      {uom?.previewing && !trail && (
        <p className="mt-1 inline-flex items-center gap-1 text-fs-12 text-kn-text-2">
          <Info size={11} /> Menghitung konversi…
        </p>
      )}
      {trail && supplierMode && (
        <p data-testid="receive-uom-preview"
          className="mt-1 flex flex-wrap items-center gap-1 text-fs-12 text-kn-neutral">
          <span className="font-semibold tabular-nums">{formatQty(trail.doc_qty)} {trail.doc_uom}</span>
          <ArrowRight size={10} className="text-kn-text-2" />
          <span data-testid="receive-uom-preview-task"
            className="font-bold tabular-nums text-kn-action">
            {formatQty(trail.task_qty)} {trail.task_uom}
          </span>
          <span className="text-kn-text-2">
            (faktor {Number(trail.factor).toLocaleString("id-ID", { maximumFractionDigits: 6 })}
            {" · "}{RECEIVE_SOURCE_LABEL[trail.source] || trail.source})
          </span>
        </p>
      )}
      {trail && !supplierMode && (
        <p data-testid="receive-uom-preview" className="mt-1 text-fs-12 text-kn-text-2">
          Qty dicatat apa adanya dalam satuan PO ({trail.task_uom}).
        </p>
      )}

      {/* peringatan melebihi sisa — pesan server menyebut kedua satuan */}
      {pv?.message && (
        <p data-testid="receive-uom-warning"
          className={`mt-1 flex items-start gap-1 text-fs-12 font-semibold ${
            blocked ? "text-kn-danger-text" : "text-kn-warning-text"}`}>
          <AlertTriangle size={11} className="mt-0.5 shrink-0" /> {pv.message}
        </p>
      )}
      {uom?.previewError && (
        <p data-testid="receive-uom-error"
          className="mt-1 flex items-start gap-1 text-fs-12 font-semibold text-kn-danger-text">
          <AlertTriangle size={11} className="mt-0.5 shrink-0" /> {uom.previewError}
        </p>
      )}
      {uom?.error && !opt && (
        <p data-testid="receive-uom-options-error"
          className="mt-1 text-fs-12 font-semibold text-kn-danger-text">{uom.error}</p>
      )}

      {/* konteks barang supplier (kode + satuan) agar cocok dgn surat jalan */}
      {opt?.supplier_item && (
        <p data-testid="receive-uom-supplier-item"
          className="mt-1.5 rounded-md border border-kn-divider bg-white px-2 py-1 text-fs-12 text-kn-action">
          Katalog supplier: <b>{opt.supplier_item.supplier_sku}</b>
          {opt.supplier_item.supplier_item_name ? ` — ${opt.supplier_item.supplier_item_name}` : ""}
          {opt.supplier_item.supplier_uom
            ? ` · 1 ${opt.supplier_item.supplier_uom} = ${formatQty(opt.supplier_item.conv_factor)} ${opt.base_uom}`
            : ""}
        </p>
      )}
      {opt && !opt.supplier_item && opt.mode !== "off" && (
        <p data-testid="receive-uom-no-supplier-item" className="mt-1.5 text-fs-12 text-kn-text-2">
          Barang ini belum punya katalog supplier — daftarkan di <b>Pembelian → Master
          Pembelian → Barang Pemasok</b> agar qty bisa diketik dalam satuan supplier.
        </p>
      )}
    </div>
  );
}
