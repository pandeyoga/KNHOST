import { AskKnButton } from "../../../components/AskKnButton";
import StatusBadge from "../../../components/StatusBadge";   // FIX-6 × FIX-8 — penanda baris PO
import { DualName } from "../../../components/DualName";
import { useState } from "react";
import { FileText, CheckCircle, XCircle, AlertCircle, Receipt, Ban, FileEdit, PackageCheck, Printer, ListOrdered } from "lucide-react";
import { formatCurrency, formatDate } from "../../../utils/formatters";
import { taxBreakdownRows } from "../../../utils/taxBreakdown";
import { queuedLabelText } from "../../../utils/labelQueue";
import { can, roleLabel } from "../../../config/roles";
import { useCanDecideMap } from "../../../hooks/useCanDecide";
import { ownBlocked, poDecideParams } from "./poDecide";
import { getStatusBadge, lateState } from "./poUtils";
import POTimeline from "./POTimeline";
import { POVarianceTasksPanel } from "./POVarianceTasksPanel";
import { POCloseSettlementPanel } from "./POCloseSettlementPanel";
import POVersionHistory from "./POVersionHistory";
import PODeviationBanner from "./PODeviationBanner";
import POReceiptVariancePanel from "./POReceiptVariancePanel";
import DocRefsPanel from "../../documents/trace/DocRefsPanel";
import DocumentActionsBar from "../../documents/DocumentActionsBar";
import RelatedDocsPanel from "../../documents/RelatedDocsPanel";
import OrderBriefPanel from "../../../components/OrderBrief";   // G1-A
import QtyDual from "../../../components/QtyDual";      // FASE U — dua satuan
import axios, { API } from "../../../services/apiClient";
import useReceivingMode from "../../../hooks/useReceivingMode";
import { SupplierCardLink } from "../../finance/cards/partyCards";
import { printRollLabelsBulk } from "../../../utils/rollLabels";
import { PrintRfidButton } from "../../rfid/PrintRfidDialog";   // Paket B — cetak label RFID dari dokumen

/** Cetak massal label QR semua roll yang lahir dari PO ini (popup) atau kirim ke antrean printer gudang. */
function PrintPoLabelsButton({ po, tp }) {
  const [busy, setBusy] = useState(false);
  const [info, setInfo] = useState("");
  const [rolls, setRolls] = useState(null);
  const fetchRolls = async () => {
    const { data } = await axios.get(`${API}/rfid/labels`, { params: { po_id: po.id } });
    return data;
  };
  const go = async () => {
    setBusy(true); setInfo("");
    try {
      const data = await fetchRolls();
      if (!data.count) { setInfo("Belum ada roll yang diterima dari PO ini."); return; }
      await printRollLabelsBulk(data.rolls, { po_number: data.po_number || po.po_number });
      setInfo(`${data.count} label dikirim ke printer.`);
    } catch (e) { setInfo(e.response?.data?.detail?.message || "Gagal memuat roll PO."); } finally { setBusy(false); }
  };
  const queue = async () => {
    setBusy(true); setInfo("");
    try {
      const data = rolls || await fetchRolls();
      setRolls(data);
      if (!data.count) { setInfo("Belum ada roll yang diterima dari PO ini."); return; }
      const r = await axios.post(`${API}/rfid/print-jobs`, { roll_ids: data.rolls.map((x) => x.id), kind: "qr_label", source: `po:${po.id}` });
      setInfo(queuedLabelText(r.data));   // PRN-ERP M14
    } catch (e) { const d = e.response?.data?.detail; setInfo((d && (d.message || d)) || "Gagal mengantrekan label."); } finally { setBusy(false); }
  };
  return (
    <>
      <button data-testid={`${tp}print-roll-labels`} disabled={busy} onClick={go} className="secondary-button justify-center">
        <Printer size={13} /> {busy ? "Menyiapkan…" : "Cetak Label Semua Roll"}
      </button>
      <button data-testid={`${tp}queue-roll-labels`} disabled={busy} onClick={queue} className="secondary-button justify-center">
        <ListOrdered size={13} /> Kirim ke Antrean Printer
      </button>
      {/* Paket B — label RFID 70 × 22 (tulis chip) roll PO ini, urut nomor roll; dialog konfirmasi dulu */}
      <PrintRfidButton source={`po:${po.id}`} testId={`${tp}print-rfid`} className="secondary-button justify-center"
        title={`Cetak label RFID — PO ${po.po_number || ""}`.trim()} />
      {info && <p className="text-[11px] text-[#6B6B73]" data-testid={`${tp}print-roll-labels-info`}>{info}</p>}
    </>
  );
}

/**
 * PODetailPanel — panel kanan detail PO (progress terima, status penagihan, retur).
 *
 * P0-B (SSOT AP): PO BUKAN lagi jalur hutang/pembayaran. Hutang & pembayaran
 * supplier dikelola SATU PINTU di menu "Tagihan Supplier" (Vendor Bill). Panel
 * ini hanya menampilkan STATUS PENAGIHAN informasional + ajakan buat Vendor Bill.
 *
 * Props: po, currentUser, onClose, onApprove, onCancel, onCloseShort, onAmend
 */
export default function PODetailPanel({ po, currentUser, onClose, onApprove, onCancel, onCloseShort, onAmend, onOpenDocument, embedded = false, inModal = false }) {
  // Fase 3 · P5 — D-18: `inModal` = isi lengkap di SATU pop-up rincian bersama POCompactPanel (kepala + aksi).
  const lifecycle = !inModal;
  const { isGrn } = useReceivingMode();
  // G2-C1 Fase 0 (audit 06 P7) — boleh menyetujui = jawaban server, bukan peringkat nama peran (`roleSatisfies`).
  const dec = useCanDecideMap(po && lifecycle ? [po] : [], poDecideParams)[po?.id];
  if (!po) {
    return (
      <div className="section-card flex items-center justify-center min-h-[200px] border-dashed">
        <div className="text-center p-6">
          <FileText size={28} className="mx-auto mb-2 text-gray-300" />
          <p className="text-[12px] text-[#6B6B73]">Pilih PO untuk lihat detail</p>
        </div>
      </div>
    );
  }

  // Revisi/tutup/batal = purchase_order.update (POST /purchase-orders/{id}/amend|close|cancel).
  const canApprove = !!dec?.allowed && !ownBlocked(po, currentUser, dec);
  const canManage = can(currentUser?.permissions, "purchase_order", "update");
  // Jembatan PO → Gudang: siapa pun yang boleh melihat WMS bisa lompat ke penerimaan PO ini.
  const canReceive = can(currentUser?.permissions, "wms", "view") && ["pending", "receiving", "partial"].includes(po.status);
  // Testid unik saat panel dirender DI DALAM pop-up (kompak + pop-up bisa tampil bersamaan).
  const tp = embedded ? "popup-" : "";
  const goodsReceived = ["receiving", "partial", "completed", "closed_short"].includes(po.status);
  const amendable = ["waiting_approval", "pending", "receiving", "partial"].includes(po.status);
  const version = Number(po.version || 1);

  // Ringkasan penagihan (di-maintain Vendor Bill via sync_po_billing).
  const grand = Number(po.grand_total ?? po.total_amount ?? 0);
  const billed = Number(po.billed_total ?? 0);
  const unbilled = Number(po.unbilled_total ?? Math.max(grand - billed, 0));
  const billCount = Number(po.bill_count ?? 0);
  const billState = billed <= 0.01 ? { label: "Belum Ditagih", cls: "bg-red-50 text-red-600 border border-red-200" }
    : unbilled <= 0.01 ? { label: "Tertagih Penuh", cls: "bg-green-50 text-green-700 border border-green-200" }
    : { label: "Tertagih Sebagian", cls: "bg-amber-50 text-amber-700 border border-amber-200" };

  return (
    <div className={embedded ? "" : "section-card self-start"} data-testid="po-detail-panel">
      {!embedded && (
      <div className="section-head">
        <div className="min-w-0">
          <p className="text-[10px] font-bold uppercase text-[#0058CC]">{po.po_number}</p>
          <div className="mt-0.5 flex items-center gap-1">
            {getStatusBadge(po.status)}
            {version > 1 && (
              <span data-testid="po-version-badge" className="rounded bg-[#F3E8FF] px-1.5 py-0.5 text-[10px] font-semibold text-[#6B219A]">v{version}</span>
            )}
            {goodsReceived && (
              <span data-testid="po-billing-badge" className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${billState.cls}`}>{billState.label}</span>
            )}
          </div>
        </div>
        <div className="flex items-center gap-1.5">
          <AskKnButton type="purchase_order" id={po.id} label={po.po_number} />
          <button className="icon-button" onClick={onClose} aria-label="Tutup"><XCircle size={14} /></button>
        </div>
      </div>
      )}
      {embedded && !inModal && (
        <div className="mb-2 flex items-center gap-1.5">
          {getStatusBadge(po.status)}
          {version > 1 && (
            <span data-testid="po-version-badge" className="rounded bg-[#F3E8FF] px-1.5 py-0.5 text-[10px] font-semibold text-[#6B219A]">v{version}</span>
          )}
          {goodsReceived && (
            <span data-testid="po-billing-badge" className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${billState.cls}`}>{billState.label}</span>
          )}
        </div>
      )}

      <div className="section-body space-y-3">
        <DocumentActionsBar docType="purchase_order" sourceId={po.id} entityId={po.entity_id}
          number={po.po_number} label="Pesanan Pembelian" esignable currentUser={currentUser}
          className="rounded-lg border border-[#EDEEF1] bg-[#FAFBFC] px-2.5 py-2" />
        {/* Dokumen penerimaan gudang (gap docs) — muncul setelah barang mulai diterima */}
        {goodsReceived && (
          <RelatedDocsPanel
            title="Cetak Dokumen · Penerimaan Gudang"
            docs={[
              { docType: "po_receipt", label: "Bukti Terima per PO" },
              { docType: "put_away", label: "Daftar Put-Away" },
            ]}
            sourceId={po.id}
            entityId={po.entity_id}
            number={po.po_number}
            currentUser={currentUser}
          />
        )}
        {/* Supplier + Gudang */}
        <div className="grid grid-cols-2 gap-2 text-[11.5px]">
          <div className="rounded-md border border-[#EFF0F2] bg-[#FAFBFC] p-2">
            <p className="text-[10px] text-[#6B6B73] uppercase font-semibold mb-0.5">Supplier</p>
            {/* MN-T3 — nama pemasok membuka kartu pemasok (izin `supplier.view`). */}
            <p className="font-semibold"><SupplierCardLink id={po.supplier_id} name={po.supplier_name} perms={currentUser?.permissions} testId="po-supplier-card" /></p>
            <p className="text-[10.5px] text-[#6B6B73]">{po.supplier_contact}</p>
          </div>
          <div className="rounded-md border border-[#EFF0F2] bg-[#FAFBFC] p-2">
            <p className="text-[10px] text-[#6B6B73] uppercase font-semibold mb-0.5">Gudang</p>
            <p className="font-semibold">{po.warehouse_name}</p>
            <p className="text-[10.5px] text-[#6B6B73]">{po.warehouse_city}</p>
          </div>
        </div>
        {po.expected_delivery_date && (() => { const late = lateState(po); return (
          <div data-testid="po-detail-eta" className={`flex items-center justify-between rounded-md border px-2.5 py-1.5 text-[11px] ${late ? "border-red-200 bg-red-50 text-red-700" : "border-[#EFF0F2] bg-[#FAFBFC] text-[#3C3C43]"}`}>
            <span className="text-[10px] uppercase font-semibold">Tgl Kirim Diharap</span>
            <span className="font-semibold tabular-nums">{formatDate(po.expected_delivery_date)}{late ? ` · telat ${late.days} hari` : ""}</span>
          </div>
        ); })()}
        {/* PB-01 — termin & jatuh tempo bayar (turun dari kontrak blanket / supplier) */}
        {(po.payment_term?.code || po.payment_due_date) && (
          <div data-testid="po-detail-terms" className="flex items-center justify-between rounded-md border border-[#DCE7F7] bg-[#F7FAFF] px-2.5 py-1.5 text-[11px] text-[#3C3C43]">
            <span className="text-[10px] uppercase font-semibold">Termin · Jatuh tempo bayar</span>
            <span className="font-semibold tabular-nums">
              {po.payment_term?.code || "—"}{po.payment_term?.net_days ? ` (${po.payment_term.net_days} hari)` : ""}
              {po.payment_due_date ? ` · ${formatDate(po.payment_due_date)}` : ""}
              {po.price_includes_ppn === true ? " · harga sudah termasuk PPN" : po.price_includes_ppn === false ? " · harga belum termasuk PPN" : ""}
              {po.parent_po_number ? ` · dari kontrak ${po.parent_po_number}` : ""}
            </span>
          </div>
        )}

        {/* Items with receive progress */}
        <div className="rounded-md border border-[#EFF0F2] overflow-hidden">
          <div className="px-2.5 py-1.5 bg-[#FAFBFC] text-[10px] font-bold uppercase text-[#6B6B73] border-b border-[#EFF0F2]">
            Barang & Progres Terima ({po.items?.length || 0})
          </div>
          {po.items?.map((item, i) => {
            const ordered = Number(item.quantity || 0);
            const rcv = Number(item.received_qty || 0);
            const pct = ordered > 0 ? Math.min(100, Math.round((rcv / ordered) * 100)) : 0;
            const done = pct >= 100;
            return (
              <div key={i} data-testid={`po-item-${i}`} className="px-2.5 py-1.5 border-b border-[#EFF0F2] last:border-0 text-[11px]">
                <div className="flex justify-between items-center">
                  <div className="min-w-0"><p className="font-mono text-[10px] text-[#9A9BA3]">{item.sku}</p><DualName item={item} testId={`po-item-dualname-${i}`} /></div>
                  <p className="font-bold tabular-nums">{formatCurrency(item.line_total ?? item.subtotal ?? ordered * (item.price || 0))}</p>
                </div>
                <div className="mt-1 flex items-center gap-2">
                  <div className="flex-1 h-1.5 rounded-full bg-[#EFF0F2] overflow-hidden">
                    <div className="h-full rounded-full" style={{ width: `${pct}%`, background: done ? "#16A34A" : "#0058CC" }} />
                  </div>
                  <span className="text-[10px] tabular-nums text-[#6B6B73] whitespace-nowrap">{rcv}/{ordered} {item.unit}</span>
                </div>
                {/* FASE U — DUA SATUAN: rencana roll (diketik) vs roll yang BENAR-BENAR
                    diterima (turunan dari roll yang lahir). Dokumen lama tampil "—". */}
                <div className="mt-1 flex items-center justify-between gap-2 text-[10.5px]">
                  <span className="text-[#6B6B73]">Rencana <QtyDual rolls={item.qty_rolls} measure={item.quantity} unit={item.unit} factor={item.unit_factor} factorTo={item.unit_factor_to} compact testId={`po-item-${i}-plan-dual`} /></span>
                  <span className="text-[#6B6B73]">Diterima <QtyDual rolls={item.received_rolls} measure={item.received_qty} unit={item.unit} compact testId={`po-item-${i}-recv-dual`} /></span>
                </div>
                {/* FIX-6 — penanda minta inspeksi & retur tolak QC (ganti barang / potong tagihan) per baris */}
                {(item.inspection_requested || Number(item.replaced_qty || 0) > 0 || Number(item.returned_qty || 0) > 0) && (
                  <div className="mt-1 flex flex-wrap gap-1 text-fs-12" data-testid={`po-item-${i}-fix6`}>
                    {item.inspection_requested && <StatusBadge tone="special" icon="tag" label="Minta inspeksi" />}
                    {Number(item.replaced_qty || 0) > 0 && <StatusBadge tone="info" icon="truck" testId={`po-item-${i}-replaced`}>ganti barang {item.replaced_qty} {item.unit}</StatusBadge>}
                    {Number(item.returned_qty || 0) > 0 && <StatusBadge tone="neutral" icon="archive" testId={`po-item-${i}-returned`}>diretur (potong tagihan) {item.returned_qty} {item.unit}</StatusBadge>}
                  </div>
                )}
                {/* FASE F-2 — jejak asal harga (kontrak / harga terakhir / manual) */}
                {(item.price_source || item.contract_number || item.supplier_sku) && (() => {
                  const SRC = {
                    contract: { label: "Kontrak", cls: "bg-[#E6F6EC] text-[#1B7F4B]" },
                    manual_override: { label: "Diubah manual", cls: "bg-[#FDF3E7] text-[#B26B00]" },
                    manual: { label: "Manual", cls: "bg-[#EFF0F2] text-[#6B6B73]" },
                    supplier_item: { label: "Harga Terakhir", cls: "bg-[#EAF2FF] text-[#0058CC]" },
                    price_list: { label: "Daftar Harga", cls: "bg-[#EAF2FF] text-[#0058CC]" },
                    pr_estimate: { label: "Estimasi PR", cls: "bg-[#EAF2FF] text-[#0058CC]" },
                    product_master: { label: "Master", cls: "bg-[#EFF0F2] text-[#6B6B73]" },
                  };
                  const s = SRC[item.price_source] || { label: item.price_source || "—", cls: "bg-[#EFF0F2] text-[#6B6B73]" };
                  const explain = Array.isArray(item.sourcing_explain) ? item.sourcing_explain.join("\n") : "";
                  return (
                    <div data-testid={`po-item-source-${i}`} className="mt-1 flex items-center gap-1.5 flex-wrap text-[10px] text-[#8E8E93]" title={explain}>
                      <span className="text-[9px] mr-0.5">Harga @ {formatCurrency(item.price || 0)} —</span>
                      <span className={`text-[9px] font-bold rounded px-1 py-0.5 ${s.cls}`}>{s.label}</span>
                      {item.contract_number && <span className="font-mono text-[9px] text-[#1B7F4B]">{item.contract_number}</span>}
                      {item.supplier_sku && <span className="font-mono text-[9px] text-[#9A9BA3]">SKU {item.supplier_sku}</span>}
                      {explain && <span className="text-[9px] text-[#B9AFC9] cursor-help">· jejak ↗</span>}
                    </div>
                  );
                })()}
              </div>
            );
          })}
        </div>

        <OrderBriefPanel briefs={po.order_briefs} testId="po-order-brief" fileUrl={(id) => `${API}/purchase-orders/${po.id}/order-references/${id}`} />

        {/* P0-1 — Rincian harga: diskon + DPP + PPN Masukan (PO ber-breakdown) */}
        {po.net_subtotal != null && (
          <div data-testid="po-pricing-breakdown" className="rounded-md border border-[#EFF0F2] overflow-hidden text-[11.5px]">
            <div className="px-2.5 py-1.5 bg-[#FAFBFC] text-[10px] font-bold uppercase text-[#6B6B73] border-b border-[#EFF0F2]">Rincian Harga & Pajak</div>
            <div className="p-2.5 space-y-1">
              <Row label="Subtotal" value={formatCurrency(po.total_amount)} />
              {Number(po.discount_total) > 0 && <Row label="Diskon" value={`- ${formatCurrency(po.discount_total)}`} tone="text-amber-700" />}
              {/* Keputusan pemilik K-03 (26 Okt) — DPP = harga sebelum PPN; PPN 12% atas DPP nilai lain → baris
                  "DPP nilai lain (11/12)"; Total = termasuk PPN (sama dengan PDF PO). Dulu "DPP" = nilai 11/12. */}
              {taxBreakdownRows(po, { ppnLabel: "PPN Masukan" }).filter((r) => !r.strong).map((r) => (
                <Row key={r.key} label={r.label} value={formatCurrency(r.value)} />
              ))}
              {!(Number(po.ppn_amount) > 0) && <Row label="PPN Masukan" value="—" />}
              <div className="flex justify-between border-t border-[#EFF0F2] pt-1 mt-1">
                <span className="font-bold">{Number(po.ppn_amount) > 0 ? "Total (termasuk PPN)" : "Total"}</span>
                <span data-testid="po-grand-total" className="font-bold tabular-nums text-[#007AFF]">{formatCurrency(po.grand_total)}</span>
              </div>
            </div>
          </div>
        )}

        {/* Status Penagihan — SSOT hutang ada di Vendor Bill (Tagihan Supplier) */}
        {goodsReceived && <POReceiptVariancePanel variances={po.receipt_variances} />}
        {goodsReceived && (
          <div data-testid="po-billing-summary" className="rounded-md border border-[#EFF0F2] overflow-hidden text-[11.5px]">
            <div className="px-2.5 py-1.5 bg-[#FAFBFC] text-[10px] font-bold uppercase text-[#6B6B73] border-b border-[#EFF0F2]">
              Status Penagihan (Tagihan Supplier)
            </div>
            <div className="p-2.5 space-y-1">
              <Row label="Nilai PO (Grand Total)" value={formatCurrency(grand)} />
              <Row label={`Sudah Ditagih${billCount > 0 ? ` (${billCount} tagihan)` : ""}`} value={formatCurrency(billed)} tone="text-green-700" />
              <div className="flex justify-between border-t border-[#EFF0F2] pt-1 mt-1">
                <span className="font-bold">Belum Ditagih{po.status === "closed_short" ? " (dari nilai diterima)" : ""}</span>
                <span data-testid="po-unbilled" className="font-bold tabular-nums text-amber-700">{formatCurrency(unbilled)}</span>
              </div>
              <div className="flex items-start gap-1.5 mt-1.5 rounded-md border border-[#D6E4FF] bg-[#F5F9FF] px-2 py-1.5 text-[10.5px] text-[#0058CC]">
                <Receipt size={12} className="mt-0.5 shrink-0" />
                <span>Hutang & pembayaran supplier dikelola di menu <b>Tagihan Supplier</b>. Buat tagihan supplier dari menu tersebut untuk menagih & membayar PO ini.</span>
              </div>
            </div>
          </div>
        )}

        {/* Returns linked */}
        {po.returns?.length > 0 && (
          <div className="rounded-md border border-[#EFF0F2] overflow-hidden">
            <div className="px-2.5 py-1.5 bg-[#FAFBFC] text-[10px] font-bold uppercase text-[#6B6B73] border-b border-[#EFF0F2]">Retur Beli</div>
            {po.returns.map((r) => (
              <div key={r.id} className="flex items-center justify-between px-2.5 py-1.5 border-b border-[#EFF0F2] last:border-0 text-[11px]">
                <div><p className="font-semibold">{r.number}</p><p className="text-[10px] text-[#6B6B73]">{r.debit_note_number || r.status}</p></div>
                <span className="font-bold tabular-nums text-amber-700">{formatCurrency(r.total_amount)}</span>
              </div>
            ))}
          </div>
        )}

        {po.status === "waiting_approval" && po.required_approval_role && (
          <div data-testid="po-approval-badge" className="flex items-center gap-2 rounded-md border border-[#FFE2B8] bg-[#FFF7EC] px-2.5 py-1.5 text-[11px] text-[#9A5B00]">
            <AlertCircle size={13} />
            <span>Perlu persetujuan <b>{roleLabel(po.required_approval_role)}</b> sebelum tugas barang masuk dibuat.</span>
          </div>
        )}
        {po.price_deviation?.flagged && <PODeviationBanner deviation={po.price_deviation} />}
        {(po.budget_check?.warnings || []).length > 0 && (
          <div data-testid="po-budget-warning" className="rounded-md border border-[#F5D9A8] bg-[#FFFBF3] px-2.5 py-2 text-[11px] text-[#8A5A00]">
            <div className="flex items-center gap-1.5 font-bold mb-1">
              <AlertCircle size={13} /> Peringatan Anggaran (mode {po.budget_check?.mode === "block" ? "blokir" : "peringatan"})
            </div>
            <div className="space-y-0.5">
              {(po.budget_check.warnings || []).map((w, i) => (
                <p key={i} data-testid={`po-budget-warning-${i}`} className="text-[10.5px]">• {w}</p>
              ))}
            </div>
            {po.budget_key && (
              <p className="mt-1 text-[10.5px] text-[#9A7A3A]">
                Tag anggaran: {po.budget_dimension === "category" ? "kategori" : "akun"} <b>{po.budget_key}</b>
              </p>
            )}
          </div>
        )}
        {po.status === "closed_short" && (
          <div className="rounded-md border border-stone-200 bg-stone-50 px-2.5 py-1.5 text-[11px] text-stone-600">
            PO ditutup-kurang. Alasan: {po.close_reason || "—"}
          </div>
        )}
        {po.status === "closed_short" && <POCloseSettlementPanel po={po} />}

        {/* Riwayat / timeline approval PO */}
        <POVarianceTasksPanel po={po} onAmend={onAmend} />
        <POTimeline po={po} />

        {/* PK-44 (IA-13) — SATU panel relasi: Dokumen Terkait (referensi tersimpan + garis tahapan PR→PO→GRN→Biaya
            Masuk→Tagihan Pemasok) + Jejak Dokumen */}
        <DocRefsPanel docType="purchase_order" docId={po.id} onOpenDocument={onOpenDocument} withStages />

        {/* Phase 7.2 — Riwayat amandemen (snapshot + diff per versi) */}
        {po.amendments?.length > 0 && <POVersionHistory amendments={po.amendments} currentVersion={version} />}

        {/* Actions — `inModal` (D-18): aksi lifecycle sudah ada di kepala ringkas (POCompactPanel) di pop-up
            yang sama; di sini hanya aksi tambahan (cetak label roll, dokumen penerimaan). */}
        <div className="flex flex-col gap-1.5">
          {lifecycle && canReceive && onOpenDocument && (
            <>
            <button data-testid={`${tp}receive-goods-button`} className="primary-button justify-center"
              title="Buka Kedatangan Barang baru dengan supplier & PO ini sudah terisi"
              onClick={() => onOpenDocument({ view: "goods-receipts", nav_id: "wms-operations", focus_type: "purchase_order", focus_id: po.id })}>
              <PackageCheck size={13} /> Terima Barang di Gudang
            </button>
            {!isGrn(po.entity_id) && (
            <button data-testid={`${tp}receive-goods-legacy-button`} className="secondary-button justify-center"
              title="Layar lama: Barang Masuk → Scan Terima PO (mode lama)"
              onClick={() => onOpenDocument({ view: "goods-receipts", nav_id: "wms-operations", tab: "inbound", focus_type: "purchase_order", focus_id: po.id })}>
              Barang Masuk (lama)
            </button>
            )}
            </>
          )}
          {lifecycle && amendable && canManage && (
            <button data-testid={`${tp}amend-po-button`} onClick={() => onAmend?.(po)} className="secondary-button justify-center">
              <FileEdit size={13} /> Revisi / Amandemen PO
            </button>
          )}
          {lifecycle && po.status === "waiting_approval" && canApprove && (
            <button data-testid={`${tp}approve-po-button`} onClick={() => onApprove(po.id)} className="primary-button justify-center">
              <CheckCircle size={13} /> Setujui PO
            </button>
          )}
          {lifecycle && ["receiving", "partial", "pending"].includes(po.status) && canManage && (
            <button data-testid={`${tp}close-po-button`} onClick={() => onCloseShort(po.id)} className="secondary-button justify-center">
              <Ban size={13} /> Tutup PO (Kurang)
            </button>
          )}
          {["receiving", "partial", "completed"].includes(po.status) && can(currentUser?.permissions, "wms", "view") && (
            <PrintPoLabelsButton po={po} tp={tp} />
          )}
          {po.status === "completed" && (
            <button data-testid={`${tp}view-receiving-goods-doc`}
              onClick={() => window.open(`/api/inbound/po/${po.id}/receiving-goods-document`, "_blank")}
              className="secondary-button justify-center">
              <FileText size={13} /> Dokumen Penerimaan Barang
            </button>
          )}
          {lifecycle && ["waiting_approval", "pending"].includes(po.status) && canManage && (
            <button data-testid={`${tp}cancel-po-button`} onClick={() => onCancel(po.id)} className="danger-button justify-center">
              Batalkan PO
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

function Row({ label, value, tone }) {
  return (
    <div className="flex justify-between">
      <span className="text-[#6B6B73]">{label}</span>
      <span className={`font-semibold tabular-nums ${tone || ""}`}>{value}</span>
    </div>
  );
}
