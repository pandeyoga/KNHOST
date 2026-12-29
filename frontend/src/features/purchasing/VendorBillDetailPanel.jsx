import { AskKnButton } from "../../components/AskKnButton";
import { useState } from "react";
import useIntentKey from "../../hooks/useIntentKey";
import { aksiTagihan } from "./aksiTagihan";
import { askBillCancel, askBillReject, confirmBillApprove } from "../../utils/moneyConfirm";
import { useEntityScope } from "../../context/EntityScopeContext";
import { CalendarClock, Pencil, X, CheckCircle2, AlertTriangle, Wallet, Send, XCircle, Ban } from "lucide-react";
import { formatCurrency, formatDate, formatQty, formatDecimal } from "../../utils/formatters";
import DocumentActionsBar from "../documents/DocumentActionsBar";
import DocRefsPanel from "../documents/trace/DocRefsPanel";
import GrnDocVariance from "./GrnDocVariance";
import VendorBillPayments from "./VendorBillPayments";
import { labelDitahan } from "./tagihanPo";
import { can } from "../../config/roles";
import ErrorNotice from "../../components/ErrorNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { Angka, KakiTotal } from "../finance/tabelUang";
// MN-T3 — bayar lewat SATU form "Bayar pemasok" (form bayar di panel ini dihapus).
import PaySupplierModal from "../finance/payments/PaySupplierModal";
import ExpenseBillModal from "./ExpenseBillModal";   // PP-15 — ubah draf tagihan biaya
import JatuhTempoModal from "./JatuhTempoModal";   // PP-22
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
// Label sama dengan daftar Tagihan Pemasok.
const STATUS = { draft: "Draf", pending_approval: "Menunggu persetujuan", posted: "Terposting", paid: "Lunas", cancelled: "Dibatalkan", awaiting_invoice: "Menunggu faktur" };
const COCOK = { matched: ["success", "check", "Cocok"], warning: ["warning", "alert", "Selisih"], blocked: ["danger", "ban"] };
const StatusPill = ({ status }) => <StatusBadge status={status} domain="vendor_bill" label={STATUS[status]} testId="vb-detail-status" />;
function MatchPill({ bill }) {
  if (!COCOK[bill.match_status]) return null;
  const [tone, icon, label] = COCOK[bill.match_status];
  return <StatusBadge tone={tone} icon={icon} label={label || labelDitahan(bill)} testId="vb-detail-match" />;
}
const keterangan = (bill, biaya) => [bill.supplier_name,
  biaya ? "Tagihan biaya (pemasok non-produk)" : bill.repair_order_id ? `Ongkos perbaikan ${bill.repair_number || ""}`.trim() : bill.bill_type === "makloon_service" ? "Jasa makloon" : bill.po_number ? `PO ${bill.po_number}` : "Tanpa PO",
  !biaya && bill.po_number && bill.match_mode === "ordered" && "dicocokkan ke jumlah dipesan (cara lama)",
  bill.supplier_invoice_no && `Faktur ${bill.supplier_invoice_no}`].filter(Boolean).join(" · ");

export default function VendorBillDetailPanel({ bill, canApprove, decideHint = "", currentUser, onClose, onAction, onError, onBasi, onOpenDocument }) {
  const [payOpen, setPayOpen] = useState(false);
  const [tempoOpen, setTempoOpen] = useState(false);
  const [ubahOpen, setUbahOpen] = useState(false);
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
  const { entities, selectedEntity } = useEntityScope();
  // Fase 4 · R3 — galat aksi juga tampil DI DALAM pop-up (bilah halaman `onError` tertutup lapisan DetailModal).
  const [err, setErr] = useState("");
  const fail = (m) => { setErr(m); onError?.(m); };

  if (!bill) return null;
  const fin = bill.financials || { grand_total: bill.grand_total, outstanding: bill.outstanding, amount_paid: bill.amount_paid, payment_status: bill.payment_status };

  async function act(action, body) {
    setBusy(true); setErr("");
    try {
      const payload = body || {};
      const r = await actIntents[action].send({ id: bill.id, aksi: action, ...payload },
        (k) => aksiTagihan(action, bill.id, payload, k));
      onAction?.(action, r.data);
    } catch (e) {
      fail(e.response?.data?.detail || `Gagal ${action}.`);
      if (action === "approve") onBasi?.(bill.id);   // PP-12 — isinya bisa berubah sejak diajukan: tampilkan yang terbaru di bawah pesannya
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
      className="kn-jendela-panel mx-auto w-full max-w-[880px]">
      <div>
        {/* Header */}
        <div className="kn-modal-head kn-kepala-panel">
          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <h2 className="kn-modal-title" data-testid="vb-detail-number">{bill.bill_number}</h2>
              <StatusPill status={bill.status} />
              {!biaya && <MatchPill bill={bill} />}
              <AskKnButton type="vendor_bill" id={bill.id} label={bill.bill_number} />
            </div>
            <p className="text-fs-12 text-kn-text-2 mt-0.5" data-testid="vb-detail-subtitle">
              {keterangan(bill, biaya)}
            </p>
          </div>
          <button type="button" data-testid="vb-detail-close" onClick={onClose} className="icon-button" aria-label="Tutup"><X size={16} /></button>
        </div>

        <div className="p-4 space-y-3">
          <ErrorNotice message={err} onDismiss={() => setErr("")} testId="vb-detail-error" />
          <JournalStatusBar doc={bill} testId="vb-journal-status" />
          <BudgetCheckNotice check={bill.budget_check} testId="vb-budget-check" />
          {warn && <div className="notice-bar warning" data-testid="vb-pay-warning"><span className="text-fs-12">{warn}</span></div>}
          <DocumentActionsBar docType="vendor_bill" sourceId={bill.id} entityId={bill.entity_id}
            number={bill.bill_number} label="Tagihan Pemasok" esignable currentUser={currentUser}
            className="rounded-lg border border-kn-divider bg-kn-neutral-soft px-2.5 py-2" />
          {/* FASE G-4 — 3-way match bisa ditelusuri: tagihan → PO → Penerimaan Barang */}
          <DocRefsPanel docType="vendor_bill" docId={bill.id} onOpenDocument={onOpenDocument} />
          {/* Financial cards */}
          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
            <Card label="Total Tagihan" value={formatCurrency(fin.grand_total)} testId="vb-fin-grand" />
            <Card label="Sudah Dibayar" value={formatCurrency(fin.amount_paid)} testId="vb-fin-paid" tone="text-kn-success-text" />
            {/* S2 (pelatihan 18 Nov) — draf/menunggu persetujuan/dibatalkan belum (atau tidak lagi) menjadi hutang. */}
            <Card label="Sisa Hutang" value={["posted", "paid"].includes(bill.status) ? formatCurrency(fin.outstanding) : "— (belum hutang)"}
              testId="vb-fin-outstanding" tone="text-kn-danger-text" />
            <Card label="PPN Masukan" value={formatCurrency(bill.ppn_amount)} testId="vb-fin-ppn" />
          </div>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-fs-13" data-testid="vb-due">
            <span className="text-kn-text-2">Jatuh tempo</span>
            <b className="tabular-nums" data-testid="vb-due-tampil">{bill.due_date ? formatDate(bill.due_date) : "menurut termin pemasok"}</b>
            {canUpdate && (["draft", "pending_approval", "awaiting_invoice"].includes(bill.status) || (bill.status === "posted" && Number(fin.outstanding) > 0.01)) && (
              <button type="button" className="link-button inline-flex items-center gap-1" data-testid="vb-due-ubah" onClick={() => setTempoOpen(true)}>
                <CalendarClock size={12} aria-hidden="true" /> Ganti</button>
            )}
          </div>
          <PriceVarianceRow bill={bill} />

          {/* Match exceptions */}
          {exceptions.length > 0 && (
            <div className="rounded-md border border-kn-divider bg-kn-warning-soft px-3 py-2" data-testid="vb-match-exceptions">
              <div className="flex items-center gap-1.5 mb-1">
                <AlertTriangle size={13} className="text-kn-warning-text" />
                <span className="text-fs-12 font-bold text-kn-warning-text">Selisih dengan PO atau barang diterima ({exceptions.length})</span>
              </div>
              <ul className="space-y-0.5">
                {exceptions.map((ex, i) => (
                  <li key={i} data-testid={`vb-exception-${i}`} className="text-fs-12 text-kn-warning-text">• {(ex.sku || ex.product_name) && <><b>{ex.sku || ex.product_name}</b>: </>}{ex.detail}</li>
                ))}
              </ul>
            </div>
          )}
          {(bill.match_notes || []).length > 0 && (
            <p className="text-fs-12 text-kn-text-2" data-testid="vb-match-notes">Beda kecil di dalam batas: {bill.match_notes.join("; ")}.</p>)}
          {(biaya || bill.bill_type !== "makloon_service" || (bill.attachments || []).length > 0) && (
            <ExpenseBillAttachments bill={bill} canUpload={canUpdate} onUploaded={() => onAction?.("attachment", bill)} />)}
          {exceptions.length === 0 && bill.match_status === "matched" && (
            <div className="flex items-center gap-1.5 text-fs-12 text-kn-success-text" data-testid="vb-match-clean">
              <CheckCircle2 size={14} /> Cocok: jumlah dan harganya sesuai PO dan barang yang diterima.
            </div>
          )}

          {!biaya && ((bill.po_ids || []).length > 1 ? bill.po_ids : [bill.po_id || ""]).map((id, i) => (
            <GrnDocVariance key={id || "jasa"} poId={id} mkoId={id ? "" : bill.makloon_order_id || ""} stepSeq={bill.step_seq ?? null} testId={`vb-grn-variance${i ? `-${i}` : ""}`} />))}
          {biaya && <ExpenseBillLines bill={bill} />}
          {!biaya && (
            <div className="rounded-md border border-kn-divider max-sm:px-3" data-testid="vb-detail-lines">
              <ResponsiveTable rows={bill.items || []} rowKey={(_it, i) => i} rowTestId={(_it, i) => `vb-detail-item-${i}`} what="barang" empty="Tagihan ini tidak punya baris barang." cardFields={6} columns={[
                { key: "product_name", header: "Barang", mobile: "title", lebar: 220, render: (it) => <span className="font-semibold" title={it.sku}>{it.product_name}</span> },
                { key: "sku", header: "Kode", mobile: "subtitle", lebar: 140, render: (it) => it.sku || "–" },
                { key: "ordered_qty", header: "Pesan", align: "right", render: (it) => formatQty(it.ordered_qty) },
                { key: "received_qty", header: "Terima", align: "right", render: (it) => formatQty(it.received_qty) },
                { key: "billed_qty", header: "Tagih", align: "right", render: (it) => <b>{formatQty(it.quantity ?? it.billed_qty)}{it.po_unit && it.unit !== it.po_unit ? ` ${it.unit}` : ""}</b> },
                { key: "po_price", header: "Harga PO (Rp)", align: "right", render: (it) => <Angka v={it.po_price} /> },
                { key: "price", header: "Harga tagihan (Rp)", align: "right",
                  render: (it) => <Angka v={it.price} nada={it.match?.price_status === "price_variance" ? "perhatian" : ""} /> },
                (bill.items || []).some((it) => Number(it.discount_percent) > 0) && { key: "discount_percent", header: "Diskon", align: "right",
                  render: (it) => (Number(it.discount_percent) > 0 ? `${formatDecimal(it.discount_percent)}%` : "") },
                { key: "line_total", header: "Jumlah (Rp)", align: "right", mobile: "amount", render: (it) => <Angka v={it.line_total ?? it.subtotal} tebal /> },
              ]} />
              <KakiTotal butir={[{ label: Number(bill.ppn_rate) > 0 ? `Total termasuk PPN ${formatDecimal(bill.ppn_rate)}%` : "Total", nilai: bill.grand_total, testId: "vb-detail-total" }]} />
            </div>
          )}

          <VendorBillPayments bill={bill} canVoid={canPay} onAction={onAction} onError={onError} />

          {/* Timeline */}
          {(bill.timeline || []).length > 0 && (
            <div className="rounded-md border border-kn-divider overflow-hidden">
              <div className="px-3 py-1.5 bg-kn-neutral-soft text-fs-12 font-bold text-kn-text-2">Riwayat</div>
              <ol className="p-2.5 space-y-1.5" data-testid="vb-timeline">
                {bill.timeline.map((t, i) => (
                  <li key={i} className="flex gap-2 text-fs-12">
                    <span className="w-1.5 h-1.5 rounded-full bg-kn-action mt-1.5 shrink-0" />
                    <div><span className="font-semibold">{t.label}</span> <span className="text-kn-text-2">· {t.actor}</span>{t.note ? <span className="text-kn-text-2"> — {t.note}</span> : null}</div>
                  </li>
                ))}
              </ol>
            </div>
          )}

        </div>

        {/* Actions footer */}
        <div className="kn-modal-foot sticky bottom-0 z-10">
          {bill.status === "draft" && canUpdate && (
            <>
              <button data-testid="vb-action-cancel" onClick={() => cancelBill()} disabled={busy} className="secondary-button"><Ban size={13} /> Batalkan</button>
              {biaya && <button data-testid="vb-action-edit" onClick={() => setUbahOpen(true)} disabled={busy} className="secondary-button"><Pencil size={13} /> Ubah</button>}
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
            <span className="text-fs-12 text-kn-text-2" data-testid="vb-decide-hint">{decideHint || "Menunggu persetujuan."}</span>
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
          {bill.status === "paid" && <span className="text-fs-12 font-semibold text-kn-success-text flex items-center gap-1"><CheckCircle2 size={14} /> Tagihan lunas.</span>}
          {bill.status === "cancelled" && <span className="text-fs-12 text-kn-text-2">Bill dibatalkan.</span>}
        </div>
      </div>
      {ubahOpen && (   /* PP-15 (PG-515) — nominal perkiraan, nomor faktur, dan PPN draf dilengkapi di sini */
        <ExpenseBillModal open bill={bill} selectedEntity={selectedEntity === bill.entity_id ? selectedEntity : "all"} onClose={() => setUbahOpen(false)}
          onCreated={(data) => { setUbahOpen(false); onAction?.("ubah", data); }} />
      )}
      {tempoOpen && (
        <JatuhTempoModal bill={bill} onClose={() => setTempoOpen(false)} onSaved={(data) => { setTempoOpen(false); onAction?.("jatuh_tempo", data); }} />
      )}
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
    <div className="rounded-md border border-kn-divider px-3 py-2 text-fs-12" data-testid="vb-price-variance">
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
    <div className="rounded-md border border-kn-divider px-3 py-2" data-testid={testId}>
      <p className="text-fs-12 font-bold text-kn-text-2">{label}</p>
      <p className={`text-fs-14 font-bold tabular-nums ${zero ? "text-kn-text-2" : (tone || "text-kn-text")}`}>{value}</p>
    </div>
  );
}
