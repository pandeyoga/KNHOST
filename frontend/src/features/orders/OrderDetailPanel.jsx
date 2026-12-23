import { AskKnButton } from "../../components/AskKnButton";
import { useEffect, useState } from "react";
import { XCircle, Clock3, PackageX, ShieldAlert, Send, FileText, AlertTriangle, PackageCheck, ClipboardCheck, PackageSearch, Repeat, Unlock, PencilLine } from "lucide-react";
import { can, roleLabel } from "../../config/roles";
import { formatCurrency, formatDateTime, formatQty, isMasked } from "../../utils/formatters";
import { taxBreakdownRows, taxRuleRows } from "../../utils/taxBreakdown";   // K-03 (26 Okt) — rincian PPN seragam layar & PDF
import { hasPartialBackorder, isBackorderSo, isClosedSo, lotModeLabel, lotSelectionLabel, allocationExplain } from "./soStatusView";
import { StagePill, SubStatusChips } from "../../components/SoStatusBadges";
import { QcStatusBadge, soQcStatus } from "../../components/QcStatusBadge";
import PaymentBadge from "../../components/PaymentBadge";
import { IconButton } from "../../components/Button";
import QtyDual from "../../components/QtyDual";      // FASE U — dua satuan
import axios, { API } from "../../services/apiClient";
import DocumentActionsBar from "../documents/DocumentActionsBar";
import RelatedDocsPanel from "../documents/RelatedDocsPanel";
import { printDocsForOrder } from "../documents/orderPrintDocs";
import DocRefsPanel from "../documents/trace/DocRefsPanel";
// G1-E (SJ-1/SJ-2) — Surat Jalan per muatan (satu baris per nomor SJ + cetak per SJ).
import SuratJalanMuatanList from "../logistics/SuratJalanMuatanList";
import SoPaymentPanel from "../finance/payments/SoPaymentPanel";
import DispatchPaymentGatePanel from "./DispatchPaymentGatePanel";
import OrderCreditHold from "./OrderCreditHold";   // CR-T3 — Tahan kredit, izin kredit dipakai, bayar penuh dulu
import PodProgressNote from "./PodProgressNote";
import SoApprovalsPanel from "./SoApprovalsPanel";
import OrderPaymentInstructionCard from "./OrderPaymentInstructionCard";   // PM-T2 — cara bayar, rekening, kode bayar
import OrderFulfillmentBadges from "./OrderFulfillmentBadges";
// FASE E-9 (E9.2 · US23/US24) — pita "diambil dari PT lain lewat KSC/IC-000xx".
import OrderIntercoSupplyPanel from "./OrderIntercoSupplyPanel";
import OrderTransferLinks from "./OrderTransferLinks";
import RestockPanel from "./RestockPanel";
// FASE G-1 — jejak koreksi dokumen (amandemen bernomor + nota kredit/debit).
import AmendmentTrailPanel from "../finance/amendments/AmendmentTrailPanel";
// PK-32 (K-14) — tagihan tambahan dari nota debit; total tagihan = nilai tagihan.
import OrderExtraBilling from "./OrderExtraBilling";
import { billingTotal, extraBillingTotal } from "../../utils/orderBilling";
// Alokasi manual Admin Sales — Ganti Roll pilihan sistem (izin inventory.pegging).
import ReallocateRollsModal from "./ReallocateRollsModal";
// AS-03 — Lepas reservasi SEBAGIAN per baris (Admin Sales, alasan wajib, status SO tetap).
import ReleaseRollsModal from "./ReleaseRollsModal";
import SalesOrderOverrideDialog from "./SalesOrderOverrideDialog";
import CancelOrderDialog from "./CancelOrderDialog";
import CloseRemainingDialog from "./CloseRemainingDialog";
import CancelRequestBar from "./CancelRequestBar";
import OrderFeedbackPanel from "./OrderFeedbackPanel";   // feedback/komplain pelanggan per SO
import VerifyOrderDialog from "../sales_admin/VerifyOrderDialog";
import { issueTaxInvoice, releaseMessage, releaseOrder } from "../sales_admin/workDeskApi";
import TaxIssueDialog from "../finance/TaxIssueDialog";
import { CustomerCardLink } from "../finance/cards/partyCards";
import { useAppNav } from "../../context/AppNavContext";
import ReleaseToWarehouseDialog from "../sales_admin/ReleaseToWarehouseDialog";
// F1b — arti `price_source` yang di-snapshot pada baris SO (dari resolver harga).
const PRICE_SOURCE_LABEL = {
  special_approval: "harga khusus", customer: "harga pelanggan", entity: "harga PT", global: "harga umum",
};

/** TX-T2 — label status faktur pajak (kode mentah tidak tampil). */
const FKT_STATUS_LABEL = { draf: "Draf", normal: "Normal", pengganti: "Pengganti", diganti: "Diganti", batal: "Batal" };

export function OrderDetailPanel({
  order: sel,
  user,
  onRefresh,
  onApprove,
  onConfirm,
  onCancel,
  onGenerateDocument,
  onReleaseReservation,
  onSubmitForApproval,
  onMarkDelivered,
  onOpenDocument,
  onClose,
  // UAT 24 Okt (audit UI tahap 2) — G2-06: true bila dibungkus pop-up (DetailPopup) yang sudah punya ×,
  // nomor & pelanggan di kepalanya → panel tidak mengulang kepala kartu & tombol tutup sendiri.
  embedded = false,
}) {
  const [taxInvoices, setTaxInvoices] = useState([]);
  // Pelatihan 18 Nov (S1): dulu "Belum ada Faktur Pajak" + [Terbitkan Faktur Pajak] tampil selama daftar faktur dimuat.
  const [taxLoading, setTaxLoading] = useState(false);
  const [issueOpen, setIssueOpen] = useState(false);
  // TX-T2 (K-32) — pemicu faktur PT pesanan (`tax.pemicu_faktur`): per surat jalan → tombol terbit manual diganti tautan draf.
  const [pemicuFaktur, setPemicuFaktur] = useState("pesanan");
  const nav = useAppNav();
  const [reallocItem, setReallocItem] = useState(null);   // Ganti Roll (alokasi manual)
  const [releaseItem, setReleaseItem] = useState(null);   // AS-03 — Lepas roll sebagian
  const [showOverride, setShowOverride] = useState(false);
  const [showCancel, setShowCancel] = useState(false);
  const [showCloseRemaining, setShowCloseRemaining] = useState(false);
  const [flash, setFlash] = useState("");
  const [releaseOpen, setReleaseOpen] = useState(false);   // Meja gelombang 1 (Task 10) — pratinjau lepas tahanan
  const [reviewOpen, setReviewOpen] = useState(false);   // Trial 22 Okt (E8) — Periksa & lepas ke gudang
  const TAX_ELIGIBLE = ["confirmed", "partially_picked", "picked", "partially_shipped", "shipped", "done"];
  const taxEligible = sel?.is_pkp !== false && Number(sel?.ppn_amount) > 0 && TAX_ELIGIBLE.includes(sel?.status);
  // FASE E-8 (E8.1/E8.2) — wewenang dibaca dari IZIN EFEKTIF yang dikirim server
  // (`can(perms, modul, aksi)`), bukan dari nama peran. Dulu satu bendera
  // `isApprover = admin|manager` mengunci DUA hal berbeda (setujui NILAI dan
  // konfirmasi rutin), sehingga peran Admin Sales lahir tanpa tombol Konfirmasi
  // walau server sudah mengizinkannya — dan tombol Faktur Pajak/uang masuk tetap
  // muncul untuk sales lalu ditolak 403 (pengguna menyalahkan dirinya sendiri).
  const perms = user?.permissions || {};
  const canApprove = can(perms, "order", "approve");     // NILAI/kredit → manajer
  const canConfirm = can(perms, "order", "confirm");     // rutin → + Admin Sales
  const canDeliver = can(perms, "order", "deliver");     // gudang & Admin Sales
  const canIssueTax = can(perms, "tax_invoice", "create");   // Finance
  const canPrintDoc = can(perms, "document", "print");       // C-1 — tombol "Faktur (PPN)" = `GET /pdf/render/invoice`
  const doRelease = () => setReleaseOpen(true);
  // AUDIT SALES vs ADMIN SALES (2026-08-15) — `GET /shipments` menuntut `wms.view`,
  // izin yang SENGAJA dicabut dari sales di E8.3. Dulu panggilannya tetap jalan dan
  // 403-nya diserap `.catch` → seksi Surat Jalan berbunyi "Belum ada pengiriman
  // tercatat" padahal surat jalannya ADA. Kalimat salah lebih buruk daripada kalimat
  // "tidak boleh": sales menelepon gudang menanyakan barang yang sudah dikirim.
  // Sekarang: tidak dipanggil bila tak berhak, dan layarnya menunjuk ke tab
  // "Perjalanan Pesanan" (E8.14) yang memang dirancang untuk sales.
  const canSeeShipments = can(perms, "wms", "view");
  // 2026-10 — override SO (Admin Sales/Manager/Admin) & pembatalan ber-alasan — izin bisa diatur di matriks peran.
  const canOverride = can(perms, "order", "override") && sel?.order_type !== "sample" &&
    ["draft", "reserved", "waiting_approval", "approved", "waiting_stock", "confirmed"].includes(sel?.status);
  const canCancel = can(perms, "order", "cancel");
  const cancelPending = sel?.cancel_request?.status === "pending";
  // Ganti Roll = KEPUTUSAN PEMENUHAN (izin inventory.pegging — Admin Sales/manajer/admin,
  // BUKAN sales lapangan), hanya sebelum pesanan dikonfirmasi/dipicking.
  const canReallocate = can(perms, "inventory", "pegging") &&
    ["draft", "reserved", "waiting_approval", "approved", "waiting_stock"].includes(sel?.status);

  useEffect(() => {
    let active = true;
    if (sel?.id && TAX_ELIGIBLE.includes(sel.status) && can(perms, "tax_invoice", "view")) {
      setTaxLoading(true);
      axios.get(`${API}/tax-invoices`, { params: { order_id: sel.id } })
        .then((r) => { if (active) setTaxInvoices(Array.isArray(r.data) ? r.data : []); })
        .catch(() => { if (active) setTaxInvoices([]); })
        .finally(() => { if (active) setTaxLoading(false); });
      axios.get(`${API}/settings/effective`, { params: { entity_id: sel.entity_id } })
        .then((r) => { if (active) setPemicuFaktur(r?.data?.tax?.pemicu_faktur || "pesanan"); })
        .catch(() => { if (active) setPemicuFaktur("pesanan"); });
    } else {
      setTaxInvoices([]);
      setTaxLoading(false);
    }
    return () => { active = false; };
  }, [sel?.id, sel?.status]);

  const openFakturDocument = (fid) => {
    window.open(`${API}/tax-invoices/${fid}/document`, "_blank", "noopener,noreferrer");
  };
  // Terbit faktur dari rincian pesanan: pratinjau + konfirmasi (TaxIssueDialog); galat tampil di dalam pop-up.
  const handleIssueTax = () => setIssueOpen(true);
  const submitIssueTax = (body) => issueTaxInvoice(sel.id, body);
  const afterIssueTax = async () => {
    setIssueOpen(false);
    try {
      const r = await axios.get(`${API}/tax-invoices`, { params: { order_id: sel.id } });
      setTaxInvoices(Array.isArray(r.data) ? r.data : []);
    } catch { /* daftar faktur dimuat ulang pada pembukaan berikutnya */ }
    onRefresh?.();
  };
  const ff = sel.fulfillment || {};
  const closed = isClosedSo(sel);
  const unitOf = (pid) => (sel.items || []).find((it) => it.product_id === pid)?.unit || "";
  return (
    <aside data-testid="order-detail-panel" className={embedded ? "self-start" : "section-card self-start"}>
      <div className={embedded ? "flex items-start justify-between gap-2 pb-2" : "section-head"}>
        <div className="min-w-0">
          {!embedded && <p className="text-fs-13 font-bold text-kn-action">{sel.number}</p>}
          <div className="flex items-center gap-1.5 mt-0.5 flex-wrap">
            <StagePill order={sel} testId="order-stage-pill" />
            <SubStatusChips order={sel} testIdPrefix="order-substatus" />
            <PaymentBadge order={sel} showRemaining testId="order-payment-pill" />
            <QcStatusBadge status={soQcStatus(sel)} testId="order-qc-status-badge" />
            {isBackorderSo(sel) && (   /* R5 — Backorder = status Menunggu stok (bukan penanda baris) */
              <span data-testid="order-backorder-chip" className="rounded bg-kn-warning-soft px-1.5 py-0.5 text-fs-12 font-bold text-kn-warning-text">
                Backorder
              </span>
            )}
            {sel.has_mixed_lot && (
              <span data-testid="order-mixedlot-chip" className="rounded bg-kn-neutral-soft px-1.5 py-0.5 text-fs-12 font-bold text-kn-text-2">
                Campur lot
              </span>
            )}
          </div>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <AskKnButton type="sales_order" id={sel.id} label={sel.number} />
          {!embedded && <IconButton icon={XCircle} label="Tutup" onClick={onClose} />}
        </div>
      </div>
      <div className={embedded ? "space-y-3" : "section-body space-y-3"}>
        <div>
          <p data-testid="order-customer-detail" className={embedded ? "sr-only" : "text-fs-12 font-semibold"}>
            {/* MN-T3 — nama pelanggan membuka kartu pelanggan (izin `customer.view`). */}
            <CustomerCardLink id={sel.customer_id} name={sel.customer_name} perms={user?.permissions} testId="order-customer-card" /></p>
          <p className="text-fs-12 text-kn-text-2">{sel.customer_city || sel.shipping_city || "—"} · Sales: {sel.sales_name || "—"}</p>
          {/* G2-06 — dulu tanggal ungu tanpa label ("28/10/2026, 12.53.59"), juga pada SO batal/selesai. */}
          {sel.reservation_expires_at && ["reserved", "waiting_approval", "approved", "waiting_stock", "draft"].includes(sel.status) && (
            <p data-testid="order-expiry-detail" className="mt-0.5 flex items-center gap-1 text-fs-12 text-kn-text-2">
              <Clock3 size={11} /> Reservasi berlaku s/d {formatDateTime(sel.reservation_expires_at)}
            </p>
          )}
        </div>

        {/* E8.13 — hasil VERIFIKASI ADMINISTRATIF harus terbaca di detail pesanan,
            bukan hanya di Meja Admin Sales: siapa memeriksa kelengkapan, kapan. */}
        {sel.verification?.status === "verified" ? (
          <div data-testid="order-verification-badge"
               className="flex items-start gap-2 rounded-md border border-kn-divider bg-kn-success-soft px-2.5 py-1.5 text-fs-12 text-kn-success-text">
            <ClipboardCheck size={13} className="mt-0.5 shrink-0" />
            <span>
              <b>Terverifikasi Admin Sales</b> — {sel.verification.by}
              {sel.verification.by_role ? ` (${roleLabel(sel.verification.by_role)})` : ""}
              {" · "}{formatDateTime(sel.verification.at)}
              {sel.verification.note ? ` · “${sel.verification.note}”` : ""}
            </span>
          </div>
        ) : ["draft", "reserved", "waiting_stock", "waiting_approval", "approved"].includes(sel.status) ? (
          <div data-testid="order-verification-pending"
               className="flex items-center gap-2 rounded-md border border-kn-divider px-2.5 py-1.5 text-fs-12 text-kn-text-2">
            <ClipboardCheck size={12} className="shrink-0" />
            Belum diverifikasi Admin Sales (kelengkapan alamat · termin · isi) — dilakukan lewat Meja Admin Sales.
          </div>
        ) : null}

        {/* E8.10b#4 — keputusan pemenuhan (interco/reorder/tahan) menempel pada
            pesanannya; tanpa baris ini keputusan hanya terlihat di Meja Admin Sales. */}
        {sel.fulfillment_decision && (
          <div data-testid="order-fulfillment-decision"
               className="flex items-start gap-2 rounded-md border border-kn-divider bg-kn-action-soft px-2.5 py-1.5 text-fs-12 text-kn-text">
            <PackageSearch size={13} className="mt-0.5 shrink-0 text-kn-action" />
            <span>
              <b className="text-kn-action">Keputusan pemenuhan:</b> {sel.fulfillment_decision.summary}
              {" — "}oleh {sel.fulfillment_decision.by || "—"}
              {sel.fulfillment_decision.ref_number ? ` · ref ${sel.fulfillment_decision.ref_number}` : ""}
              {sel.fulfillment_decision.note ? ` · “${sel.fulfillment_decision.note}”` : ""}
            </span>
          </div>
        )}

        {/* Sub-fase 1.6 — banner backorder (waiting_stock). R5 — SO hidup di tahap lain = "Sebagian menunggu stok";
            SO tutup (batal/selesai) dengan penanda basi tidak lagi memunculkan banner. */}
        {(isBackorderSo(sel) || hasPartialBackorder(sel)) && sel.has_backorder && (sel.backorders || []).length > 0 && (
          <div data-testid="order-backorder-panel" className="rounded-md border border-kn-divider bg-kn-warning-soft p-2.5">
            <div className="flex items-center gap-1.5 mb-1.5">
              <AlertTriangle size={13} className="text-kn-warning-text" />
              <p className="text-fs-13 font-bold text-kn-warning-text">{isBackorderSo(sel) ? "Menunggu Stok (Backorder)" : "Sebagian Menunggu Stok"}</p>
            </div>
            <p className="text-fs-12 text-kn-warning-text mb-2">
              Sebagian item menunggu barang masuk. Akan otomatis ter-reservasi saat barang diterima (Goods Receipt).
            </p>
            <div className="space-y-1">
              {(sel.backorders || []).filter((b) => Number(b.backorder_qty) > 0).map((b) => (
                <div
                  key={b.id || b.product_id}
                  data-testid={`order-backorder-line-${b.product_id}`}
                  className="flex items-center justify-between rounded bg-white px-2 py-1 text-fs-12"
                >
                  <span className="font-semibold text-kn-text truncate">{b.product_name || b.sku}</span>
                  <span className="tabular-nums text-kn-warning-text font-bold shrink-0">{formatQty(b.backorder_qty)} menunggu</span>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Rancangan Des 2026 — yang paling sering dicari (barang & harga) di atas; dokumen, bayar, dan jejak menyusul. */}
        <div className="rounded-md border border-kn-divider overflow-hidden">
          <div className="px-2.5 py-1.5 text-fs-13 font-bold text-kn-text-2 border-b border-kn-divider">Item</div>
          {(sel.items || []).map((item, idx) => (
            <div
              data-testid={`order-item-${sel.id}-${item.id || item.product_id || idx}`}
              key={item.id || item.product_id || idx}
              className="px-2.5 py-1.5 border-b border-kn-divider last:border-0"
            >
              <p className="text-fs-12 font-bold text-kn-action">{item.sku}{item.is_sample && <span data-testid={`order-item-sample-${item.product_id}`} className="ml-1.5 rounded-full bg-kn-warning-soft px-1.5 py-0.5 text-fs-12 font-bold text-kn-warning-text">SAMPEL</span>}</p>
              <div className="flex justify-between">
                <p className="text-fs-12">{item.product_name}</p>
                <p className="text-fs-12 font-semibold"><QtyDual rolls={item.qty_rolls} measure={item.quantity} unit={item.unit} factor={item.unit_factor} factorTo={item.unit_factor_to} testId={`order-item-qty-${item.product_id}`} /></p>
              </div>
              {item.quantity_ordered_original != null && Number(item.quantity_ordered_original) !== Number(item.quantity) && (
                <p data-testid={`order-item-original-${item.product_id}`} className="mt-0.5 text-fs-12 text-kn-text-2">
                  Dipesan semula {formatQty(item.quantity_ordered_original)} {item.unit} (sisa ditutup)
                </p>
              )}
              {item.is_sample && (
                <p data-testid={`order-item-sample-status-${item.product_id}`} className="mt-0.5 text-fs-12 text-kn-warning-text">
                  {item.sample_cut_status === "cut"
                    ? <>Dipotong dari <b>{item.cut_roll_no}</b> → <b>{item.child_roll_no}</b>{item.off_suggestion_reason ? ` · bukan saran: ${item.off_suggestion_reason}` : ""}</>
                    : <>Menunggu potong gudang · saran FIFO {item.suggested_roll_no || "—"} · harga {item.sample_price_source === "manual_sampel" ? "manual" : item.sample_price_source === "master_sampel" ? "master sample" : "daftar"}</>}
                </p>
              )}
              {Number(item.backorder_qty) > 0 && (
                <div data-testid={`order-item-backorder-${item.product_id}`} className="mt-0.5 flex gap-3 text-fs-12 tabular-nums">
                  <span className="font-semibold text-kn-success-text">Dipesan {formatQty(item.reserved_qty)}</span>
                  <span className="font-semibold text-kn-warning-text">Backorder {formatQty(item.backorder_qty)}</span>
                </div>
              )}
              <div className="flex justify-between text-fs-12 text-kn-text-2">
                <span>
                  {formatCurrency(item.price)}/{item.unit}
                  {/* F1b — dari mana harga baris ini datang (snapshot saat SO dibuat). */}
                  {item.price_source && (
                    <span className="ml-1" data-testid={`order-item-price-source-${item.product_id}`}>· {PRICE_SOURCE_LABEL[item.price_source] || item.price_source}</span>
                  )}
                  {Number(item.discount_percent) > 0 && (
                    <span className="ml-1 text-kn-warning-text font-semibold">· disc {formatQty(item.discount_percent)}%</span>
                  )}
                </span>
                <span className="font-semibold text-kn-text">
                  {formatCurrency(item.line_total != null ? item.line_total : item.subtotal)}
                </span>
              </div>
              {canReallocate && (
                <div className="mt-1 flex flex-wrap gap-1">
                  <button data-testid={`order-item-realloc-${item.product_id}`}
                    onClick={() => setReallocItem(item)}
                    className="flex items-center gap-1 rounded border border-kn-divider bg-kn-action-soft px-1.5 py-0.5 text-fs-12 font-semibold text-kn-action hover:bg-kn-action-soft">
                    <Repeat size={10} /> Ganti Roll
                  </button>
                  {(sel.allocations || []).some((a) => a.product_id === item.product_id && (a.rolls || []).length > 0) && (
                    <button data-testid={`order-item-release-${item.product_id}`}
                      onClick={() => setReleaseItem(item)}
                      title="Lepas sebagian roll ter-reserve baris ini (status pesanan tetap)"
                      className="flex items-center gap-1 rounded border border-kn-divider bg-kn-warning-soft px-1.5 py-0.5 text-fs-12 font-semibold text-kn-warning-text hover:bg-kn-warning-soft">
                      <Unlock size={10} /> Lepas Roll
                    </button>
                  )}
                </div>
              )}
            </div>
          ))}
        </div>

        {/* Ringkasan harga + pajak (Fase 1B) */}
        <div data-testid="order-pricing-breakdown" className="rounded-md border border-kn-divider p-2.5 space-y-1 text-fs-12">
          <p className="text-fs-13 font-bold text-kn-text-2 mb-1">Ringkasan Harga</p>
          <BreakRow label="Subtotal (bruto)" value={formatCurrency(sel.total_amount)} />
          {Number(sel.discount_total) > 0 && (
            <BreakRow label="Diskon" value={`− ${formatCurrency(sel.discount_total)}`} amber />
          )}
          {/* Keputusan pemilik K-03 (26 Okt) — sama dengan PDF SO: DPP (harga sebelum PPN) · DPP nilai lain (11/12)
              (rezim PPN 12%) · PPN · Total (termasuk PPN). Dulu: "Subtotal netto (DPP)" · "PPN x%" · "Grand Total". */}
          {Number(sel.ppn_amount) > 0 ? (
            taxBreakdownRows(sel).filter((r) => !r.strong).map((r) => (
              <div key={r.key} data-testid={`order-break-${r.key}`}>
                <BreakRow label={r.label} value={formatCurrency(r.value)} />
              </div>
            ))
          ) : (
            <>
              {Number(sel.discount_total) > 0 && (
                <BreakRow label="Subtotal netto (DPP)" value={formatCurrency(sel.net_subtotal != null ? sel.net_subtotal : sel.total_amount)} />
              )}
              {/* G3-C — PPN tersamar server: "Rp ••••" (bukan "Rp 0"); tarif PPN tetap di "Aturan pajak" (M36 c). */}
              <BreakRow label="PPN" value={sel.is_pkp === false ? "Non-PKP (0)"
                : formatCurrency(isMasked(sel.ppn_amount) ? sel.ppn_amount : 0)} muted />
            </>
          )}
          {/* TX-T1 — "Aturan pajak" dari potret pesanan (tidak dihitung ulang walau pengaturan berubah). */}
          {taxRuleRows(sel) && (
            <p className="text-fs-12 text-kn-text-2" data-testid="order-tax-rule">
              Aturan pajak: {taxRuleRows(sel).map((r) => (r.key === "pkp" ? r.value : `${r.label.toLowerCase()} ${r.value}`)).join(" · ")}
            </p>
          )}
          {sel.tax_override === "non_ppn" && (
            <p className="rounded-md bg-kn-neutral-soft px-2 py-1 text-fs-12 text-kn-text" data-testid="order-non-ppn-note">
              Pesanan tanpa PPN{sel.tax_override_by ? ` — dibuat ${sel.tax_override_by}` : ""}
              {sel.tax_override_reason ? `. Alasan: ${sel.tax_override_reason}` : ""}
            </p>
          )}
          {sel.needs_tax_invoice && (
            <div data-testid="order-needs-faktur-badge" className="mt-1 flex items-center gap-1 rounded bg-kn-action-soft px-2 py-1 text-fs-12 font-semibold text-kn-action">
              <FileText size={11} /> Pelanggan minta Faktur Pajak
            </div>
          )}
          <div className="flex items-center justify-between border-t border-kn-divider pt-1 mt-1">
            <span className="text-fs-13 font-bold text-kn-text-2" data-testid="order-grand-total-label">
              {Number(sel.ppn_amount) > 0 ? "Total (termasuk PPN)" : "Grand Total"}
            </span>
            <span data-testid="order-grand-total" className="text-fs-16 font-bold text-kn-action">
              {formatCurrency(sel.grand_total != null ? sel.grand_total : sel.total_amount)}
            </span>
          </div>
          {extraBillingTotal(sel) > 0 && (
            <>
              <BreakRow label="Tagihan tambahan (nota debit)" value={formatCurrency(extraBillingTotal(sel))} />
              <div className="flex items-center justify-between gap-2" data-testid="order-billing-total-row">
                <span className="text-fs-12 font-bold text-kn-text-2">Total tagihan</span>
                <span data-testid="order-billing-total" className="text-fs-14 font-bold text-kn-action">
                  {formatCurrency(billingTotal(sel))}
                </span>
              </div>
            </>
          )}
          {sel.payment_term_name && (
            <p className="text-fs-12 text-kn-text-2 pt-0.5">Termin: <span className="font-semibold text-kn-text">{sel.payment_term_name}</span></p>
          )}
        </div>

        <DocumentActionsBar docType="sales_order" sourceId={sel.id} entityId={sel.entity_id}
          number={sel.number} label="Pesanan Penjualan" esignable currentUser={user} onChanged={onRefresh}
          className="rounded-lg border border-kn-divider px-2.5 py-2" />
        {/* Dokumen gudang & penagihan (gap docs) — muncul saat order sudah diproses */}
        {/* Lapor Bayar (LB-T7) — pesanan disetujui yang ditahan bayar: hanya Faktur Komersial (berinstruksi bayar). */}
        {printDocsForOrder(sel).length > 0 && (
          <RelatedDocsPanel
            title="Cetak Dokumen · Gudang & Penagihan"
            docs={printDocsForOrder(sel)}
            sourceId={sel.id}
            entityId={sel.entity_id}
            number={sel.number}
            currentUser={user}
            onChanged={onRefresh}
          />
        )}
        {/* FASE E-9 (E9.2 · US24) — kekurangan yang diurus lewat PEMBELIAN INTERNAL:
            sebutkan dari PT mana & lewat dokumen apa, supaya tidak ada yang menerbitkan
            permintaan beli kedua untuk barang yang sudah di jalan.
            Panel MENGAMBIL DATANYA SENDIRI: `interco_supply` hanya ada di respons
            DETAIL, sedangkan `sel` di sini berasal dari respons DAFTAR — lihat
            penjelasan lengkap di `OrderIntercoSupplyPanel.jsx`. */}
        <OrderIntercoSupplyPanel orderId={sel.id} fallback={sel.interco_supply} />

        {/* PS-21 — pendingan + repeat/restock 1 klik (SO → PR + notifikasi MD) */}
        <RestockPanel order={sel} currentUser={user} onNavigate={onOpenDocument}
          onChanged={onRefresh} />

        {/* CR-T3 — gerbang kredit: lencana Tahan kredit + alasan + Periksa ulang kredit */}
        <OrderCreditHold order={sel} user={user} onRefresh={onRefresh} />

        {/* F-10 — termin CBD/DP: wajib bayar sebelum kirim + pengecualian berizin (alasan wajib) */}
        <DispatchPaymentGatePanel key={`${sel.id}:${sel.paid_total || 0}`} orderId={sel.id} currentUser={user} onChanged={onRefresh}
                                  order={sel} customerId={sel.customer_id} customerName={sel.customer_name} />

        {/* FASE G-2 — Jadwal pembayaran (DP/cicilan/milestone) + antrean denda */}
        <SoPaymentPanel order={sel} currentUser={user} onChanged={onRefresh} />

        {/* PK-44 (IA-13) — SATU panel relasi: Dokumen Terkait (referensi tersimpan + garis tahapan EPIC6) + Jejak Dokumen */}
        <DocRefsPanel docType="sales_order" docId={sel.id} onOpenDocument={onOpenDocument} withStages />

        {/* Feedback / komplain pelanggan per SO (2026-09) */}
        <OrderFeedbackPanel order={sel} canEdit={can(perms, "order", "update")} />

        {/* AS-03 — jejak pelepasan reservasi sebagian (siapa · kapan · alasan) */}
        {(sel.reservation_releases || []).length > 0 && (
          <div data-testid="order-release-log" className="rounded-md border border-kn-divider overflow-hidden">
            <div className="px-2.5 py-1.5 bg-kn-warning-soft text-fs-13 font-bold text-kn-warning-text border-b border-kn-divider">Reservasi dilepas sebagian</div>
            {sel.reservation_releases.map((r) => (
              <div key={r.id} data-testid={`order-release-${r.id}`} className="px-2.5 py-1.5 border-b border-kn-divider last:border-0 text-fs-12">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-kn-text truncate">{r.product_name} · {formatQty(r.qty)} {r.unit} · {(r.roll_nos || []).filter(Boolean).join(", ") || `${(r.roll_ids || []).length} roll`}</span>
                  <span className="shrink-0 text-kn-text-2">{r.by} · {formatDateTime(r.at)}</span>
                </div>
                <p className="text-kn-text-2">Alasan: {r.reason}</p>
              </div>
            ))}
          </div>
        )}

        {/* Sub-fase 1.7 — Alokasi Stok (Lot & Gudang) + penjelasan (CLARITY).
            G2-06 — SO batal/kedaluwarsa: alokasi tidak lagi berlaku → hanya catatan singkat. */}
        {closed && (sel.allocations || []).length > 0 && (
          <p data-testid="order-allocation-closed" className="rounded-md border border-kn-divider px-2.5 py-1.5 text-fs-12 text-kn-text-2">
            Pesanan {sel.status === "expired" ? "kedaluwarsa" : "dibatalkan"} — alokasi stok tidak berlaku lagi.
          </p>
        )}
        {!closed && (sel.allocations || []).length > 0 && (
          <div data-testid="order-allocation-panel" className="rounded-md border border-kn-divider overflow-hidden">
            <div className="px-2.5 py-1.5 text-fs-13 font-bold text-kn-text-2 border-b border-kn-divider flex items-center justify-between gap-2">
              <span>Alokasi Stok (Lot & Gudang)</span>
              {sel.allocation_policy?.lot_selection && (
                <span className="text-fs-12 font-semibold text-kn-text-2 normal-case">{lotSelectionLabel(sel.allocation_policy.lot_selection)} · {lotModeLabel(sel.allocation_policy.lot_mode)}</span>
              )}
            </div>
            {(sel.allocations || []).map((a, idx) => (
              <div key={a.id || idx} data-testid={`order-alloc-${a.id || idx}`} className="px-2.5 py-1.5 border-b border-kn-divider last:border-0">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-fs-12 font-semibold text-kn-text truncate">{a.warehouse_name}{a.warehouse_city ? ` · ${a.warehouse_city}` : ""}</span>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <span className={`rounded px-1.5 py-0.5 text-fs-12 font-bold ${a.lot_mode === "mixed" ? "bg-kn-neutral-soft text-kn-text-2" : "bg-kn-success-soft text-kn-success-text"}`}>
                      {a.lot_mode === "mixed" ? "Campur lot" : "Satu lot"}
                    </span>
                    <span className="text-fs-12 font-semibold tabular-nums">{formatQty(a.quantity)} {a.unit || unitOf(a.product_id)}</span>
                  </div>
                </div>
                {(a.lots || []).length > 0 && (
                  <p className="text-fs-12 text-kn-text-2 mt-0.5">Lot: <span className="font-medium text-kn-text">{(a.lots || []).join(", ")}</span></p>
                )}
                {a.allocation_explanation && (
                  <p data-testid={`order-alloc-explain-${a.id || idx}`} className="text-fs-12 text-kn-text-2 mt-0.5 italic">{allocationExplain(a.allocation_explanation, a.unit || unitOf(a.product_id))}</p>
                )}
              </div>
            ))}
          </div>
        )}

        {can(perms, "transfer", "view") && <OrderTransferLinks orderId={sel.id} />}

        {/* Sub-fase 1.8 — Progres Pemenuhan + Pengiriman (Surat Jalan) */}
        {["partially_picked", "picked", "partially_shipped", "shipped", "done"].includes(sel.status) && (
          <div data-testid="order-fulfillment-panel" className="rounded-md border border-kn-divider p-2.5">
            <div className="flex items-center gap-1.5 mb-1.5">
              <PackageCheck size={13} className="text-kn-action" />
              <p className="text-fs-13 font-bold text-kn-action">Pemenuhan & Pengiriman</p>
            </div>
            {ff.total_qty != null && (
              <div className="grid grid-cols-3 gap-2 mb-2 text-center">
                <div className="rounded bg-white px-1.5 py-1">
                  <p className="text-fs-12 text-kn-text-2">Total</p>
                  <p data-testid="ff-total" className="text-fs-12 font-bold tabular-nums">{formatQty(ff.total_qty)}</p>
                </div>
                <div className="rounded bg-white px-1.5 py-1">
                  <p className="text-fs-12 text-kn-text-2">Dikirim</p>
                  <p data-testid="ff-shipped" className="text-fs-12 font-bold tabular-nums text-kn-action">{formatQty(ff.shipped_qty)}</p>
                </div>
                <div className="rounded bg-white px-1.5 py-1">
                  <p className="text-fs-12 text-kn-text-2">Sisa</p>
                  <p data-testid="ff-remaining" className="text-fs-12 font-bold tabular-nums text-kn-warning-text">{formatQty(ff.remaining_qty)}</p>
                </div>
              </div>
            )}
            {/* G1-E (SJ-1/SJ-2) — satu baris per nomor SJ (muatan) + cetak Surat Jalan per muatan (lampiran daftar
                kemasan). Dulu satu baris per barang dengan cetakan HTML lama per barang. */}
            {canSeeShipments ? (
              <SuratJalanMuatanList orderId={sel.id} currentUser={user} testId="order-shipments"
                emptyText="Belum ada pengiriman tercatat." />
            ) : (
              <p className="text-fs-12 text-kn-text-2"
                 data-testid="order-shipments-no-access">
                Rincian surat jalan diurus gudang. Status pengirimannya bisa Anda lihat
                di tab <strong>Perjalanan Pesanan</strong>.
              </p>
            )}
          </div>
        )}

        <OrderExtraBilling order={sel} />

        {sel.order_type !== "sample" && <OrderPaymentInstructionCard order={sel} />}

        {/* Faktur Pajak Jual (Sub-fase 1.9) — opsional, hanya entitas PKP + ber-PPN */}
        {taxEligible && (
          <div data-testid="order-tax-invoice-section" className="rounded-md border border-kn-divider p-2.5">
            <div className="flex items-center justify-between mb-1.5">
              <p className="text-fs-13 font-bold text-kn-action flex items-center gap-1">
                <FileText size={12} /> Faktur Pajak
              </p>
              {pemicuFaktur === "surat_jalan" && (
                <button type="button" data-testid="order-tax-draft-link" className="link-button whitespace-nowrap"
                  onClick={() => {
                    const d = taxInvoices.find((f) => f.status === "draf");
                    nav?.openDocument && nav.openDocument({ view: "tax-invoices", nav_id: "tax-hub", focus_type: "tax_invoice",
                      focus_id: d?.id, number: d?.number || "" });
                  }}>
                  Lihat draf faktur ({taxInvoices.filter((f) => f.status === "draf").length})
                </button>
              )}
              {pemicuFaktur !== "surat_jalan" && !taxLoading && taxInvoices.filter((f) => f.status !== "batal").length === 0 && canIssueTax && (
                <button
                  data-testid="issue-tax-invoice-btn"
                  onClick={handleIssueTax}
                  className="primary-button btn-sm"
                >
                  Terbitkan Faktur Pajak
                </button>
              )}
              {issueOpen && (
                <TaxIssueDialog
                  target={{ kind: "order", id: sel.id, number: sel.number, orderNumber: sel.number,
                    customerName: sel.customer_name || "", npwp: sel.customer_npwp || sel.customer?.npwp || "",
                    entityId: sel.entity_id, dpp: sel.dpp ?? null, ppnAmount: sel.ppn_amount, total: sel.grand_total ?? null }}
                  submit={submitIssueTax}
                  onClose={() => setIssueOpen(false)}
                  onDone={afterIssueTax} />
              )}
            </div>
            {taxInvoices.length > 0 ? (
              <div className="space-y-1">
                {taxInvoices.map((f) => (
                  <div
                    key={f.id}
                    data-testid={`tax-invoice-row-${f.id}`}
                    className="flex items-center justify-between gap-2 rounded bg-white px-2 py-1.5 border border-kn-divider"
                  >
                    <div className="min-w-0">
                      <p className="text-fs-12 font-bold text-kn-action">
                        {f.number}
                        <span
                          className={`ml-1 rounded px-1 py-0.5 text-fs-12 font-bold ${
                            f.status === "batal"
                              ? "bg-kn-danger-soft text-kn-danger-text"
                              : f.status === "pengganti"
                              ? "bg-kn-warning-soft text-kn-warning-text"
                              : f.status === "draf"
                              ? "bg-kn-action-soft text-kn-action"
                              : f.status === "diganti"
                              ? "bg-kn-neutral-soft text-kn-neutral"
                              : "bg-kn-success-soft text-kn-success-text"
                          }`}
                        >
                          {FKT_STATUS_LABEL[f.status] || "Lainnya"}
                        </span>
                        {f.doc_kind === "retur" && <span className="ml-1 text-fs-12 font-normal text-kn-text-2">dokumen retur</span>}
                        {f.shipment_no && <span className="ml-1 text-fs-12 font-normal text-kn-text-2">· {f.shipment_no}</span>}
                      </p>
                      <p className="text-fs-12 text-kn-text-2 truncate">
                        {f.nsfp ? `NSFP ${f.nsfp}` : "NSFP belum diisi"} · PPN {formatCurrency(f.ppn_amount)}
                      </p>
                    </div>
                    <button
                      data-testid={`tax-invoice-doc-btn-${f.id}`}
                      className="icon-button"
                      title="Cetak Faktur Pajak"
                      onClick={() => openFakturDocument(f.id)}
                    >
                      <FileText size={13} />
                    </button>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-fs-12 text-kn-text-2" data-testid="order-tax-invoice-empty">
                {taxLoading ? "Memuat faktur pajak…" : "Belum ada Faktur Pajak. Bersifat opsional (pajak tidak wajib)."}
              </p>
            )}
          </div>
        )}

        {/* Badge kebutuhan approval (Fase 1B) */}
        {sel.approval_required && sel.required_approval_role && ["reserved", "waiting_approval"].includes(sel.status) && (
          <div data-testid="order-approval-badge" className="flex items-center gap-2 rounded-md border border-kn-divider bg-kn-warning-soft px-2.5 py-1.5 text-fs-12 text-kn-warning-text">
            <ShieldAlert size={13} />
            <span>Butuh persetujuan <b>{roleLabel(sel.required_approval_role)}</b> ({formatCurrency(sel.approval_amount || sel.grand_total)})</span>
          </div>
        )}

        <OrderFulfillmentBadges order={sel} />

        {/* F-06 — SO Dikirim: progres bukti terima (POD) per Surat Jalan; tertutup otomatis saat lengkap */}
        {sel.status === "shipped" && <PodProgressNote key={sel.id} orderId={sel.id} />}

        {/* FASE G-1 — Koreksi & Amandemen: tidak ada perubahan angka secara diam-diam. */}
        <AmendmentTrailPanel order={sel} currentUser={user} onRefresh={onRefresh} />


        {/* BTP-6 — permintaan batal / tutup sisa yang menunggu keputusan */}
        <CancelRequestBar order={sel} perms={perms} userId={user?.id || ""}
          onDone={(msg) => { setFlash(msg); onRefresh?.(); }} />
        {/* BTP-6 — ringkasan sesudah sisa ditutup: nilai lama → baru, uang yang jadi titipan */}
        {sel.closed_short && (
          <div className="notice-bar" data-testid="closed-short-summary">
            <span>Sisa pesanan ditutup oleh {sel.closed_short.by || "-"}: nilai {formatCurrency(sel.closed_short.grand_total_before)} →{" "}
              {formatCurrency(sel.closed_short.grand_total_after)}
              {Number(sel.closed_short.excess_to_deposit) > 0 ? `; ${formatCurrency(sel.closed_short.excess_to_deposit)} menjadi titipan pelanggan` : ""}.
              {sel.closed_short.reason ? ` Alasan: ${sel.closed_short.reason}.` : ""}</span>
          </div>
        )}

        {/* F5 — Unified Approval (special price + over-credit + nilai) */}
        <SoApprovalsPanel order={sel} user={user} onRefresh={onRefresh} />

        <div className="sticky bottom-0 z-[1] -mx-[18px] -mb-4 flex flex-wrap gap-2 empty:hidden border-t border-kn-divider bg-white px-[18px] py-3" data-testid="order-actions">
          {flash && <p data-testid="order-flash" className="w-full rounded-md bg-kn-success-soft px-2.5 py-1.5 text-fs-12 font-semibold text-kn-success-text">{flash}</p>}
          {canOverride && (
            <button data-testid={`override-order-button-${sel.id}`} className="secondary-button" onClick={() => setShowOverride(true)}>
              <PencilLine size={13} /> Edit / Override SO
            </button>
          )}
          {/* Trial 22 Okt (E8) — satu langkah Admin Sales menggantikan Ajukan + Confirm. */}
          {canConfirm && sel.order_type !== "sample" && ["reserved", "waiting_stock", "waiting_approval", "approved"].includes(sel.status) && !sel.release?.requested && (
            <button data-testid={`review-release-button-${sel.id}`} className="primary-button" onClick={() => setReviewOpen(true)}>
              <Send size={13} /> Periksa & lepas ke gudang
            </button>
          )}
          {canConfirm && sel.release?.requested && sel.release?.hold && ["reserved", "waiting_approval", "approved"].includes(sel.status) && (
            <button data-testid={`release-order-button-${sel.id}`} className="primary-button" onClick={doRelease}>
              <Send size={13} /> Lepas ke gudang
            </button>
          )}
          {sel.status === "waiting_approval" && canApprove && (
            <button data-testid={`approve-order-button-${sel.id}`} className="primary-button" onClick={() => onApprove(sel.id)}>
              <FileText size={13} /> Setujui{sel.required_approval_role ? ` (${roleLabel(sel.required_approval_role)})` : ""}
            </button>
          )}
          {/* PK-19 (SL-05) — tombol simulasi bayar dihapus: pembayaran pesanan dicatat lewat kwitansi. */}
          {["reserved", "waiting_approval", "approved", "waiting_stock"].includes(sel.status) && (
            <button data-testid={`release-reservation-button-${sel.id}`} className="secondary-button" onClick={() => onReleaseReservation(sel.id)}>
              <PackageX size={13} /> Lepas Reservasi
            </button>
          )}
          {sel.status === "shipped" && onMarkDelivered && canDeliver && (
            <button data-testid={`mark-delivered-button-${sel.id}`} className="primary-button" onClick={() => onMarkDelivered(sel.id)}>
              <PackageCheck size={13} /> Tandai Diterima (Selesai)
            </button>
          )}
          {/* BTP-6 — Batal & Tutup sisa disembunyikan selama ada permintaan menunggu (bilah di atas yang memutus). */}
          {canCancel && !cancelPending && !["done", "cancelled", "expired", "partially_shipped", "shipped"].includes(sel.status) && (
            <button data-testid={`cancel-order-button-${sel.id}`} className="secondary-button text-kn-danger-text" onClick={() => setShowCancel(true)}>
              <XCircle size={13} /> Batal
            </button>
          )}
          {canCancel && !cancelPending && sel.status === "partially_shipped" && (
            <button data-testid={`close-remaining-button-${sel.id}`} className="secondary-button text-kn-danger-text" onClick={() => setShowCloseRemaining(true)}>
              <PackageX size={13} /> Tutup sisa
            </button>
          )}
          {/* Tinjauan akhir G3 (C-1) — cetak lewat `/pdf/render` (izin `document.print`, nominal tersamar per pembaca). */}
          {["confirmed", "partially_picked", "picked", "partially_shipped", "shipped", "done"].includes(sel.status) && canPrintDoc && (
            <>
              <button data-testid={`generate-invoice-button-${sel.id}`} className="secondary-button" onClick={() => onGenerateDocument("invoice", sel.id)}>
                <FileText size={13} /> Faktur (PPN)
              </button>
            </>
          )}
        </div>
      </div>
      {reallocItem && (
        <ReallocateRollsModal order={sel} item={reallocItem}
          onClose={() => setReallocItem(null)}
          onDone={() => { setReallocItem(null); onRefresh?.(); }} />
      )}
      {releaseItem && (
        <ReleaseRollsModal order={sel} item={releaseItem}
          onClose={() => setReleaseItem(null)}
          onDone={() => { setReleaseItem(null); onRefresh?.(); }} />
      )}
      {showOverride && (
        <SalesOrderOverrideDialog order={sel} onClose={() => setShowOverride(false)}
          onDone={(msg) => { setShowOverride(false); setFlash(msg); onRefresh?.(); }} />
      )}
      {showCloseRemaining && (
        <CloseRemainingDialog order={sel} onClose={() => setShowCloseRemaining(false)}
          onDone={(msg) => { setShowCloseRemaining(false); setFlash(msg); onRefresh?.(); }} />
      )}
      {showCancel && (
        <CancelOrderDialog order={sel} onClose={() => setShowCancel(false)}
          onDone={(msg) => { setShowCancel(false); setFlash(msg); onRefresh?.(); }} />
      )}
      {releaseOpen && (
        <ReleaseToWarehouseDialog
          order={{ id: sel.id, number: sel.number, title: sel.customer_name, entity_id: sel.entity_id, items: sel.items || [] }}
          run={() => releaseOrder(sel.id)}
          onClose={() => setReleaseOpen(false)}
          onDone={(res) => { setReleaseOpen(false); setFlash(releaseMessage(res, sel.number)); onRefresh?.(); }} />
      )}
      {reviewOpen && (
        <VerifyOrderDialog orderId={sel.id} orderNumber={sel.number} customerName={sel.customer_name}
          onClose={() => setReviewOpen(false)}
          onVerified={(msg) => { setReviewOpen(false); setFlash(msg); onRefresh?.(); }} />
      )}
    </aside>
  );
}

function BreakRow({ label, value, amber = false, muted = false }) {
  return (
    <div className="flex items-center justify-between">
      <span className="text-kn-text-2">{label}</span>
      <span className={amber ? "font-semibold text-kn-warning-text" : muted ? "text-kn-text-2" : "font-semibold text-kn-text"}>{value}</span>
    </div>
  );
}
