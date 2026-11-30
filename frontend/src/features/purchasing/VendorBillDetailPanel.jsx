import { AskKnButton } from "../../components/AskKnButton";
import { useState } from "react";
import useIntentKey from "../../hooks/useIntentKey";
import { API } from "../../services/apiClient";
import { moneyPost } from "../../utils/moneyRequest";
import { askBillCancel, askBillReject, confirmBillApprove } from "../../utils/moneyConfirm";
import { useEntityScope } from "../../context/EntityScopeContext";
import { X, CheckCircle2, AlertTriangle, Wallet, Send, XCircle, Ban } from "lucide-react";
import { formatCurrency, formatQty } from "../../utils/formatters";
import DocumentActionsBar from "../documents/DocumentActionsBar";
import DocRefsPanel from "../documents/trace/DocRefsPanel";
import GrnDocVariance from "./GrnDocVariance";
import VendorBillPayments from "./VendorBillPayments";
import { can } from "../../config/roles";
import ErrorNotice from "../../components/ErrorNotice";
// MN-T3 — bayar lewat SATU form "Bayar pemasok" (form bayar di panel ini dihapus).
import PaySupplierModal from "../finance/payments/PaySupplierModal";
import { isZeroMetric } from "../../components/ListPageParts";
import { JournalStatusBar } from "../../components/JournalStatusBadge";   // PK-18 — status jurnal tagihan
import { BudgetCheckNotice } from "../../components/BudgetCheckNotice";   // PK-39 — tagihan tanpa PO
import { ExpenseBillAttachments, ExpenseBillLines, tagihanBiaya } from "./ExpenseBillParts";   // G4-C T10

/**
 * VendorBillDetailPanel (Fase 5.2) — detail bill: 3-way match, keuangan, aksi.
 * MN-T3 (b) — tombol "Bayar" (pemegang `vendor_bill.pay`) membuka satu form `PaySupplierModal`; panel isian bayar
 * yang dulu diselipkan di sini (PK-05) dihapus — pintu server tetap sama.
 * G4-C T10 — tagihan BIAYA (`bill_type="expense"`, pemasok non-produk): izin per jenis `expense_bill.*` (server
 * `_izin_jenis`), baris uraian + akun beban, lampiran faktur, tanpa 3-way match/PO; "Ajukan" = POST …/submit.
 */
function StatusPill({ status }) {
  const map = {
    draft: ["pill-muted", "Draf"], pending_approval: ["pill-warning", "Menunggu Persetujuan"],   // S2 — sama dengan daftar
    posted: ["pill-info", "Terposting"], paid: ["pill-success", "Lunas"], cancelled: ["pill-danger", "Dibatalkan"],
  };
  const [cls, label] = map[status] || ["pill-muted", status];
  return <span className={`status-pill ${cls}`} data-testid="vb-detail-status">{label}</span>;
}
function MatchPill({ status }) {
  const map = {
    matched: ["pill-success", "Match Bersih"], warning: ["pill-warning", "Ada Selisih"], blocked: ["pill-danger", "Lebih Tagih"],
  };
  const [cls, label] = map[status] || ["pill-muted", status];
  return <span className={`status-pill ${cls}`} data-testid="vb-detail-match">{label}</span>;
}

export default function VendorBillDetailPanel({ bill, canApprove, decideHint = "", currentUser, onClose, onAction, onError, onOpenDocument }) {
  const [payOpen, setPayOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [warn, setWarn] = useState("");
  // PK-12 — aksi alur tagihan: satu niat per aksi = satu Idempotency-Key (klik ganda / kirim ulang = satu efek).
  const actIntents = {
    submit: useIntentKey("vbsub"), approve: useIntentKey("vbapv"),
    reject: useIntentKey("vbrej"), cancel: useIntentKey("vbcan"),
  };
  // G4-C T10 — izin per jenis hutang: tagihan biaya = `expense_bill.*`, tagihan pemasok = `vendor_bill.*` (sama dengan server).
  const biaya = tagihanBiaya(bill);
  const modul = biaya ? "expense_bill" : "vendor_bill";
  const canPay = can(currentUser?.permissions, modul, "pay");   // = POST /vendor-bills/{id}/pay
  // Pelatihan keuangan 18 Nov (temuan F11) — Kirim & Batalkan = `vendor_bill.update` (POST …/submit, …/cancel). Dulu tampil
  // untuk semua peran: Finance (izin lihat & bayar, K-17) menekan Batalkan lalu ditolak 403 di server.
  const canUpdate = can(currentUser?.permissions, modul, "update");
  const { entities } = useEntityScope();
  // Fase 4 · R3 — galat aksi juga tampil DI DALAM pop-up (bilah halaman `onError` tertutup lapisan DetailModal).
  const [err, setErr] = useState("");
  const fail = (m) => { setErr(m); onError?.(m); };

  if (!bill) return null;
  const fin = bill.financials || { grand_total: bill.grand_total, outstanding: bill.outstanding, amount_paid: bill.amount_paid, payment_status: bill.payment_status };

  async function act(action, body) {
    setBusy(true); setErr("");
    try {
      const urls = {
        submit: `${API}/vendor-bills/${bill.id}/submit`,
        approve: `${API}/vendor-bills/${bill.id}/approve`,
        reject: `${API}/vendor-bills/${bill.id}/reject`,
        cancel: `${API}/vendor-bills/${bill.id}/cancel`,
      };
      const payload = body || {};
      const r = await actIntents[action].send({ id: bill.id, aksi: action, ...payload },
        (k) => moneyPost(urls[action], payload, k));
      onAction?.(action, r.data);
    } catch (e) {
      fail(e.response?.data?.detail || `Gagal ${action}.`);
    } finally { setBusy(false); }
  }

  // PK-13 (UX-03) — setujui/tolak/batal bertanya dulu dengan nominal & PT; tolak/batal wajib beralasan (→ `notes`).
  async function approveBill() {
    if (await confirmBillApprove(bill, entities)) await act("approve");
  }
  async function rejectBill() {
    const notes = await askBillReject(bill, entities);
    if (notes !== null) await act("reject", { notes });
  }
  async function cancelBill() {
    const notes = await askBillCancel(bill, entities);
    if (notes !== null) await act("cancel", { notes });
  }

  const exceptions = bill.match_exceptions || [];

  return (
    // Fase 4 · R3 (L-03) — panel ini SUDAH dibungkus DetailModal oleh VendorBillsView, tetapi dulu merakit lagi
    // `modal-overlay` + `.modal-card` sendiri (dua latar, dua penutup). Kini kartu saja: lapisan, Esc, klik latar &
    // layar penuh HP milik DetailModal. Testid `vendor-bill-detail-panel` tetap (pada kartu).
    <div data-testid="vendor-bill-detail-panel"
      className="mx-auto w-full max-w-[880px] rounded-2xl bg-white shadow-2xl max-h-[calc(100dvh-2rem)] overflow-y-auto">
      <div>
        {/* Header */}
        <div className="flex items-start justify-between px-4 py-3 border-b border-[#EFF0F2] sticky top-0 bg-white z-10">
          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <h2 className="text-[15px] font-bold" data-testid="vb-detail-number">{bill.bill_number}</h2>
              <StatusPill status={bill.status} />
              {!biaya && <MatchPill status={bill.match_status} />}
              <AskKnButton type="vendor_bill" id={bill.id} label={bill.bill_number} />
            </div>
            <p className="text-[11.5px] text-[#6B6B73] mt-0.5" data-testid="vb-detail-subtitle">
              {biaya ? `${bill.supplier_name} · Tagihan biaya (pemasok non-produk)`
                : `${bill.supplier_name} · PO ${bill.po_number} · ${bill.match_mode === "received" ? "basis diterima" : "basis dipesan"}`}
              {bill.supplier_invoice_no ? ` · Inv: ${bill.supplier_invoice_no}` : ""}
            </p>
          </div>
          <button type="button" data-testid="vb-detail-close" onClick={onClose} className="icon-button" aria-label="Tutup"><X size={16} /></button>
        </div>

        <div className="p-4 space-y-3">
          <ErrorNotice message={err} onDismiss={() => setErr("")} testId="vb-detail-error" />
          <JournalStatusBar doc={bill} testId="vb-journal-status" />
          <BudgetCheckNotice check={bill.budget_check} testId="vb-budget-check" />
          {warn && <div className="notice-bar warning" data-testid="vb-pay-warning"><span className="text-[12px]">{warn}</span></div>}
          <DocumentActionsBar docType="vendor_bill" sourceId={bill.id} entityId={bill.entity_id}
            number={bill.bill_number} label="Tagihan Pemasok" esignable currentUser={currentUser}
            className="rounded-lg border border-[#EDEEF1] bg-[#FAFBFC] px-2.5 py-2" />
          {/* FASE G-4 — 3-way match bisa ditelusuri: tagihan → PO → Penerimaan Barang */}
          <DocRefsPanel docType="vendor_bill" docId={bill.id} onOpenDocument={onOpenDocument} />
          {/* Financial cards */}
          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
            <Card label="Total Tagihan" value={formatCurrency(fin.grand_total)} testId="vb-fin-grand" />
            <Card label="Sudah Dibayar" value={formatCurrency(fin.amount_paid)} testId="vb-fin-paid" tone="text-green-700" />
            {/* S2 (pelatihan 18 Nov) — draf/menunggu persetujuan/dibatalkan belum (atau tidak lagi) menjadi hutang. */}
            <Card label="Sisa Hutang" value={["posted", "paid"].includes(bill.status) ? formatCurrency(fin.outstanding) : "— (belum hutang)"}
              testId="vb-fin-outstanding" tone="text-red-600" />
            <Card label="PPN Masukan" value={formatCurrency(bill.ppn_amount)} testId="vb-fin-ppn" />
          </div>
          <PriceVarianceRow bill={bill} />

          {/* Match exceptions */}
          {exceptions.length > 0 && (
            <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2" data-testid="vb-match-exceptions">
              <div className="flex items-center gap-1.5 mb-1">
                <AlertTriangle size={13} className="text-amber-600" />
                <span className="text-[11.5px] font-bold text-amber-800">Selisih 3-Way Matching ({exceptions.length})</span>
              </div>
              <ul className="space-y-0.5">
                {exceptions.map((ex, i) => (
                  <li key={i} data-testid={`vb-exception-${i}`} className="text-[10.5px] text-amber-800">• <b>{ex.sku || ex.product_name}</b>: {ex.detail}</li>
                ))}
              </ul>
            </div>
          )}
          {biaya && <ExpenseBillAttachments bill={bill} canUpload={canUpdate} onUploaded={() => onAction?.("attachment", bill)} />}
          {exceptions.length === 0 && bill.match_status === "matched" && (
            <div className="flex items-center gap-1.5 text-[11.5px] text-green-700" data-testid="vb-match-clean">
              <CheckCircle2 size={14} /> 3-way match bersih: qty & harga sesuai PO/penerimaan.
            </div>
          )}

          {!biaya && <GrnDocVariance poId={bill.po_id || ""} mkoId={bill.po_id ? "" : bill.makloon_order_id || ""} stepSeq={bill.step_seq ?? null} testId="vb-grn-variance" />}
          {biaya && <ExpenseBillLines bill={bill} />}
          {/* Items table */}
          {/* Fase 4 · R3 — tabel baris bergulir di dalam kotaknya sendiri di HP (tidak melebarkan pop-up). */}
          {!biaya && <div className="rounded-md border border-[#EFF0F2] overflow-x-auto">
            <div className="min-w-[640px]">
              <div className="grid grid-cols-[1.6fr_78px_78px_82px_84px_110px_110px] px-2.5 py-1.5 bg-[#FAFBFC] text-[10px] font-bold uppercase text-[#6B6B73] border-b border-[#EFF0F2]">
                <span>Produk</span><span className="text-right">Pesan</span><span className="text-right">Terima</span>
                <span className="text-right">Tagih</span><span className="text-right">Harga PO</span><span className="text-right">Harga Bill</span><span className="text-right">Subtotal</span>
              </div>
              {(bill.items || []).map((it, i) => (
                <div key={i} data-testid={`vb-detail-item-${i}`} className="grid grid-cols-[1.6fr_78px_78px_82px_84px_110px_110px] items-center px-2.5 py-1.5 border-b border-[#EFF0F2] last:border-0">
                  <div className="min-w-0"><p className="text-[11.5px] font-semibold truncate">{it.product_name}</p><p className="text-[10px] text-[#9A9BA3]">{it.sku}</p></div>
                  <span className="text-[11px] tabular-nums text-right">{formatQty(it.ordered_qty)}</span>
                  <span className="text-[11px] tabular-nums text-right">{formatQty(it.received_qty)}</span>
                  <span className="text-[11px] tabular-nums text-right font-semibold">{formatQty(it.billed_qty)}</span>
                  <span className="text-[11px] tabular-nums text-right text-[#6B6B73]">{formatCurrency(it.po_price)}</span>
                  <span className={`text-[11px] tabular-nums text-right ${it.match?.price_status === "price_variance" ? "text-amber-600 font-semibold" : ""}`}>{formatCurrency(it.price)}</span>
                  <span className="text-[11px] tabular-nums text-right">{formatCurrency(it.line_total ?? it.subtotal)}</span>
                </div>
              ))}
              <div className="grid grid-cols-[1.6fr_78px_78px_82px_84px_110px_110px] px-2.5 py-1.5 bg-[#FAFBFC] border-t border-[#EFF0F2]">
                <span className="text-[10.5px] font-bold uppercase text-[#6B6B73] col-span-6 text-right pr-2">Subtotal · PPN {bill.ppn_rate || 0}% · Grand Total</span>
                <span className="text-[11.5px] font-bold tabular-nums text-right">{formatCurrency(bill.grand_total)}</span>
              </div>
            </div>
          </div>}

          <VendorBillPayments bill={bill} canVoid={canPay} onAction={onAction} onError={onError} />

          {/* Timeline */}
          {(bill.timeline || []).length > 0 && (
            <div className="rounded-md border border-[#EFF0F2] overflow-hidden">
              <div className="px-3 py-1.5 bg-[#FAFBFC] text-[10px] font-bold uppercase text-[#6B6B73]">Riwayat</div>
              <ol className="p-2.5 space-y-1.5" data-testid="vb-timeline">
                {bill.timeline.map((t, i) => (
                  <li key={i} className="flex gap-2 text-[11px]">
                    <span className="w-1.5 h-1.5 rounded-full bg-[#0058CC] mt-1.5 shrink-0" />
                    <div><span className="font-semibold">{t.label}</span> <span className="text-[#9A9BA3]">· {t.actor}</span>{t.note ? <span className="text-[#6B6B73]"> — {t.note}</span> : null}</div>
                  </li>
                ))}
              </ol>
            </div>
          )}

        </div>

        {/* Actions footer */}
        <div className="flex items-center justify-end gap-2 px-4 py-3 border-t border-[#EFF0F2] sticky bottom-0 bg-white">
          {bill.status === "draft" && canUpdate && (
            <>
              <button data-testid="vb-action-cancel" onClick={() => cancelBill()} disabled={busy} className="secondary-button"><Ban size={13} /> Batalkan</button>
              <button data-testid="vb-action-submit" onClick={() => act("submit")} disabled={busy} className="primary-button"><Send size={13} /> {biaya ? "Ajukan" : "Kirim"}</button>
            </>
          )}
          {bill.status === "pending_approval" && canApprove && (
            <>
              <button data-testid="vb-action-reject" onClick={() => rejectBill()} disabled={busy} className="danger-button"><XCircle size={13} /> Tolak</button>
              <button data-testid="vb-action-approve" onClick={() => approveBill()} disabled={busy} className="primary-button"><CheckCircle2 size={13} /> Setujui & Posting</button>
            </>
          )}
          {bill.status === "pending_approval" && !canApprove && (   /* KP-T4 — petunjuk dari Aturan Persetujuan */
            <span className="text-[11px] text-[#9A9BA3]" data-testid="vb-decide-hint">{decideHint || "Menunggu persetujuan."}</span>
          )}
          {bill.status === "posted" && (
            <>
              {bill.bill_type !== "makloon_service" && canUpdate && (
                <button data-testid="vb-action-cancel-posted" onClick={() => cancelBill()} disabled={busy} className="secondary-button"><Ban size={13} /> Batalkan</button>
              )}
              {canPay && Number(fin.outstanding) > 0.01 && (
                <button data-testid="vb-action-pay" onClick={() => setPayOpen(true)} disabled={busy} className="primary-button btn-sm whitespace-nowrap"><Wallet size={13} /> Bayar</button>
              )}
            </>
          )}
          {bill.status === "paid" && <span className="text-[11.5px] font-semibold text-green-700 flex items-center gap-1"><CheckCircle2 size={14} /> Tagihan lunas.</span>}
          {bill.status === "cancelled" && <span className="text-[11.5px] text-[#9A9BA3]">Bill dibatalkan.</span>}
        </div>
      </div>
      {payOpen && (
        <PaySupplierModal target={{ type: "vendor_bill", id: bill.id }} onClose={() => setPayOpen(false)}
          onPaid={(data) => { setPayOpen(false); if (data?.warning) setWarn(data.warning); onAction?.("pay", data); }} />
      )}
    </div>
  );
}

/** PK-28 (IV-03) — selisih harga faktur terhadap harga neto PO (disembunyikan bila 0). Bila akun "Selisih harga
 *  pembelian" belum diatur saat faktur dijurnal, selisihnya masih di akun GR/IR — ditulis terang di sini. */
export function PriceVarianceRow({ bill }) {
  const v = Number(bill?.price_variance_amount) || 0;
  if (Math.abs(v) <= 0.005) return null;
  return (
    <div className="rounded-md border border-kn-divider px-3 py-2 text-[12px]" data-testid="vb-price-variance">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-semibold">Selisih harga terhadap PO</span>
        <span className="tabular-nums font-semibold" data-testid="vb-price-variance-amount">{formatCurrency(v)}</span>
      </div>
      {bill.price_variance_posted === false && (
        <p className="mt-1 text-kn-warning-text" data-testid="vb-price-variance-unposted">
          Selisih ini masih berada di akun GR/IR karena akun "Selisih harga pembelian" belum diatur di Pemetaan Akun.</p>
      )}
    </div>
  );
}

function Card({ label, value, tone, testId }) {
  const zero = isZeroMetric(value);   // L-08 — "Rp 0" netral (dulu "Sudah Dibayar" Rp 0 hijau, "Sisa Hutang" Rp 0 merah)
  return (
    <div className="rounded-md border border-[#EFF0F2] px-3 py-2" data-testid={testId}>
      <p className="text-[9.5px] font-bold uppercase text-[#6B6B73]">{label}</p>
      <p className={`text-[14px] font-bold tabular-nums ${zero ? "text-[#8E8E93]" : (tone || "text-[#0F1115]")}`}>{value}</p>
    </div>
  );
}
