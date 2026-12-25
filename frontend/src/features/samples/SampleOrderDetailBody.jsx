/**
 * SampleOrderDetailBody — isi rincian SATU pesanan sample (SOS-), dipakai bersama oleh jendela rincian daftar Pesanan Sample
 * (`SampleOrdersView`) dan pratinjau pop-up meja (`SampleOrderPreview`). Dipindah dari sana, bukan disalin.
 *
 * Isi: item + status potong, komponen katalog, subtotal/PPN/total, status bayar, riwayat penyesuaian tagihan, linimasa.
 * Tombol aksi hanya tampil bila callbacknya diberikan DAN pengguna memegang izin yang sama dengan pemeriksaan server:
 *   · Setujui (Ulang) Pembayaran → `sample_order.approve_payment` (`POST /sample-orders/{id}/approve-payment`)
 *   · Ajukan Lagi Pembayaran     → izin yang sama             (`POST /sample-orders/{id}/resubmit-payment`), sesudah ditolak
 *   · Teruskan ke Gudang         → `sample_order.confirm`         (`POST /sample-orders/{id}/confirm`)
 *   · Batalkan                   → `sample_order.cancel`          (`POST /sample-orders/{id}/cancel`)
 * Tanpa callback (pratinjau) tidak ada tombol sama sekali.
 */
import { Banknote, CheckCircle2, Scissors, XCircle } from "lucide-react";
import StatusBadge from "../../components/StatusBadge";
import { can } from "../../config/roles";
import { formatCurrency, formatDateTime, formatPct, formatQty, isMasked } from "../../utils/formatters";
import CatalogueComponents from "./CatalogueComponents";
import { keadaanBayar, sampleKurangBayar } from "./samplePayment";

const CUT = { requested: "menunggu potong", cut: "sudah dipotong", awaiting_internal: "menunggu pembelian internal (stok PT lain)" };
// UAT 24 Okt (audit UI tahap 2) — G2-19: satu istilah "Katalog" (dulu "Catalogue").
const KIND = { standard: "Standar", hanger: "Hanger", catalogue: "Katalog" };

export default function SampleOrderDetailBody({ order, perms, busyId = "", onApprovePay, onResubmitPay, onForward, onCancel, onCatalogueChanged }) {
  const sel = order;
  const canPay = can(perms, "sample_order", "approve_payment");
  const canConfirm = can(perms, "sample_order", "confirm");
  const canCancel = can(perms, "sample_order", "cancel");
  const canCreateCat = can(perms, "sample_order", "create");
  const sibuk = busyId === sel.id;
  const { ditolak, menunggu } = keadaanBayar(sel);   // G2-C — ditolak: ajukan lagi atau batalkan, bukan Setujui
  const beres = !ditolak && !menunggu;
  const ulang = sel.sample_payment_status === "reapproval_required";
  return (
    <div className="grid gap-3 text-fs-13" data-testid="sample-order-detail-body">
      <ul data-testid="sample-detail-items" className="divide-y divide-kn-divider rounded-md border border-kn-divider">
        {(sel.items || []).map((i) => (
          <li key={i.product_id} className="px-2.5 py-1.5">
            <p className="flex flex-wrap items-center gap-x-2 text-fs-13 font-semibold text-kn-text">
              <span>{i.product_name} <span className="font-normal text-kn-text-2">{i.sku}</span></span>
              <StatusBadge tone="warning" label={KIND[i.sample_kind || "standard"]} testId={`sample-line-kind-${i.product_id}`} />
            </p>
            {/* G2-18 — SOS batal tidak lagi berbunyi "menunggu potong · saran roll …". */}
            <p className="text-fs-12 font-normal text-kn-text" data-testid={`sample-line-cut-${i.product_id}`}>{formatQty(i.quantity)} {i.base_unit || i.unit} · {
              ["cancelled", "expired"].includes(sel.status) && i.sample_cut_status !== "cut"
                ? "dibatalkan — tidak dipotong"
                : <>{CUT[i.sample_cut_status] || i.sample_cut_status || "—"}{i.child_roll_no ? ` · potongan ${i.child_roll_no} dari ${i.cut_roll_no}` : i.suggested_roll_no ? ` · saran roll ${i.suggested_roll_no}` : ""}</>}</p>
            {sel.sample_billing === "paid" && <p className="text-fs-12 font-normal tabular-nums text-kn-text">{formatCurrency(i.price)}/{i.base_unit || i.unit} → {formatCurrency(i.line_total ?? i.subtotal ?? i.price * i.quantity)}</p>}
          </li>
        ))}
      </ul>
      <CatalogueComponents order={sel} canEdit={canCreateCat && !!onCatalogueChanged} onChanged={onCatalogueChanged} />
      {/* G2-18 — subtotal + PPN + total tertulis (dulu "Rp 15.000 → Rp 15.000" lalu "Total Rp 16.650" tanpa PPN). */}
      {sel.sample_billing === "paid" && (
        <div data-testid="sample-detail-totals" className="grid gap-0.5 text-fs-13 tabular-nums">
          <p className="flex justify-between"><span className="text-kn-text-2">Subtotal</span><span>{formatCurrency(sel.net_subtotal ?? sel.total_amount ?? (sel.grand_total - Number(sel.ppn_amount || 0)))}</span></p>
          {Number(sel.ppn_amount) > 0 && (
            <p className="flex justify-between" data-testid="sample-detail-ppn"><span className="text-kn-text-2">PPN{sel.ppn_rate ? ` ${formatPct(sel.ppn_rate, 2, { trim: true })}` : ""}</span><span>{formatCurrency(sel.ppn_amount)}</span></p>
          )}
          <p className="flex justify-between border-t border-kn-divider pt-0.5 font-semibold"><span>Total</span><span>{formatCurrency(sel.grand_total)}</span></p>
        </div>
      )}
      {sel.sample_billing === "paid" && (
        <p data-testid="sample-detail-payment" className={`rounded-md px-2.5 py-1.5 text-fs-12 ${beres ? "bg-kn-success-soft text-kn-success-text" : "bg-kn-warning-soft text-kn-warning-text"}`}>
          {beres ? <><CheckCircle2 size={12} className="inline" aria-hidden="true" /> Pembayaran disetujui {sel.sample_payment_approved_by}</>
            : ditolak ? `Pembayaran ditolak${ditolak.decided_by ? ` oleh ${ditolak.decided_by}` : ""}${ditolak.decision_notes ? `: ${ditolak.decision_notes}` : ""}. Ajukan lagi bila keadaannya sudah berubah, atau batalkan pesanannya.`
            : sel.sample_payment_status === "reapproval_required" ? "Tagihan berubah melewati toleransi sesudah dipotong — perlu persetujuan ULANG Finance/Admin Sample. Kiriman sample ditahan."
            : "Pembayaran belum disetujui Finance/Admin Sample."}
          {!beres && (
            <span className="block tabular-nums" data-testid="sample-detail-paid">
              Uang tercatat masuk: {formatCurrency(isMasked(sel.paid_total) ? sel.paid_total : Number(sel.paid_total) || 0)} dari {formatCurrency(sel.grand_total)}
              {[sel.grand_total, sel.paid_total].some(isMasked) ? "" : sampleKurangBayar(sel) > 0 ? ` — kurang ${formatCurrency(sampleKurangBayar(sel))}` : " — lunas"}
            </span>
          )}
        </p>
      )}
      {/* F-15 — riwayat penyesuaian tagihan karena panjang aktual potong (≤ toleransi otomatis, di atasnya disetujui ulang) */}
      {(sel.sample_payment_adjustments || []).map((a, i) => (
        <p key={i} data-testid={`sample-detail-adjustment-${i}`} className="text-fs-12 font-normal text-kn-text-2">
          {a.auto ? "Disesuaikan otomatis" : "Melewati toleransi → persetujuan ulang"}: {formatCurrency(a.from)} → {formatCurrency(a.to)} ({formatPct(a.pct, 2, { trim: true })} · toleransi {formatPct(a.tolerance_pct, 2, { trim: true })})
        </p>
      ))}
      <div className="flex flex-wrap gap-2">
        {onApprovePay && canPay && menunggu && !ulang && ["waiting_approval", "approved"].includes(sel.status) && (
          <button type="button" data-testid="sample-detail-approve-payment" className="primary-button" disabled={sibuk} onClick={() => onApprovePay(sel)}><Banknote size={14} aria-hidden="true" /> Setujui Pembayaran</button>
        )}
        {onApprovePay && canPay && menunggu && ulang && (
          <button type="button" data-testid="sample-detail-reapprove-payment" className="primary-button" disabled={sibuk} onClick={() => onApprovePay(sel)}><Banknote size={14} aria-hidden="true" /> Setujui Ulang Pembayaran ({formatCurrency(sel.grand_total)})</button>
        )}
        {onResubmitPay && canPay && ditolak && !["cancelled", "expired"].includes(sel.status) && (
          <button type="button" data-testid="sample-detail-resubmit-payment" className="primary-button" disabled={sibuk} onClick={() => onResubmitPay(sel)}><Banknote size={14} aria-hidden="true" /> Ajukan Lagi Pembayaran</button>
        )}
        {onForward && canConfirm && sel.status === "approved" && !menunggu && !ditolak && (
          <button type="button" data-testid="sample-detail-confirm" className="primary-button" disabled={sibuk} onClick={() => onForward(sel)}><Scissors size={14} aria-hidden="true" /> Teruskan ke Gudang</button>
        )}
        {onCancel && canCancel && ["waiting_approval", "approved"].includes(sel.status) && (
          <button type="button" data-testid="sample-detail-cancel" className="secondary-button" disabled={sibuk} onClick={() => onCancel(sel)}><XCircle size={14} aria-hidden="true" /> Batalkan</button>
        )}
      </div>
      <div>
        <p className="text-fs-12 font-semibold text-kn-text-2">Riwayat</p>
        <ul data-testid="sample-detail-timeline" className="mt-1 grid gap-1 text-fs-12 font-normal text-kn-text">
          {(sel.timeline || []).slice().reverse().slice(0, 8).map((t, i) => <li key={i}>• {t.label || t.event || t.action} <span className="text-kn-text-2">— {t.actor || "Sistem"} · {formatDateTime(t.at || t.timestamp)}</span></li>)}
          {!(sel.timeline || []).length && <li className="text-kn-text-2" data-testid="sample-detail-timeline-empty">Belum ada riwayat.</li>}
        </ul>
      </div>
    </div>
  );
}
