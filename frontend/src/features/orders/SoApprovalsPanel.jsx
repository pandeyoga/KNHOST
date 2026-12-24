import { useRef, useState } from "react";
import AttachmentGallery from "../../components/AttachmentThumb";
import {
  ShieldCheck, CreditCard, Tag, CheckCircle2, XCircle, Paperclip,
  Plus, Send, AlertTriangle, Loader2, FileCheck2,
} from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { formatCurrency } from "../../utils/formatters";
import KNSelect from "../../components/KNSelect";
import SpecialPriceRequestForm from "../pricing/SpecialPriceRequestForm";
import { can } from "../../config/roles";
import OrderReleaseSummary from "./OrderReleaseSummary";
import { continueNormalPrice } from "../sales_admin/workDeskApi";
import { diajukan, pesanDiajukan } from "./cancelRequestUtil";

const TYPE_META = {
  nilai: { label: "Persetujuan Nilai Pesanan", icon: ShieldCheck, color: "#5856D6" },
  kredit: { label: "Persetujuan Kredit (Melebihi Batas)", icon: CreditCard, color: "#FF3B30" },
  special_price: { label: "Persetujuan Harga Khusus", icon: Tag, color: "#FF9500" },
};
const STATUS_META = {
  pending: { label: "Menunggu", cls: "border-[#FFE2B8] bg-[#FFF7EC] text-[#9A5B00]" },
  approved: { label: "Disetujui", cls: "border-[#BFE6CD] bg-[#E5F6EC] text-[#1B7A43]" },
  rejected: { label: "Ditolak", cls: "border-[#F5C2C2] bg-[#FDE2E2] text-[#9B1C1C]" },
  superseded: { label: "Digantikan pengajuan baru", cls: "border-[#E2E2E2] bg-[#F4F4F4] text-[#666]" },
  // Keputusan owner 2026-10-21 — baris produknya dihapus dari pesanan; entri tidak lagi memblokir.
  cancelled: { label: "Dibatalkan — baris dihapus", cls: "border-[#E2E2E2] bg-[#F4F4F4] text-[#666]" },
};
const OPEN_STATES = ["reserved", "waiting_approval", "waiting_stock", "draft"];

export default function SoApprovalsPanel({ order, user, onRefresh }) {
  const isApprover = can(user?.permissions, "order", "approve");   // Sisir lanjutan gerbang peran (2026-10-21) — POST .../approvals/{id}/decide
  // PR-T7 — aksi pengaju dari izin endpoint-nya (dulu "sales/Admin Sales atau penyetuju"): ajukan harga khusus
  // `POST /price-approvals` = price_approval.create · minta kredit & lanjut harga normal = order.update ·
  // batalkan pesanan `POST /sales-orders/{id}/cancel` = order.cancel.
  const canAskPrice = can(user?.permissions, "price_approval", "create");
  const canUpdateSo = can(user?.permissions, "order", "update");
  const canCancelSo = can(user?.permissions, "order", "cancel");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [spOpen, setSpOpen] = useState(false);
  const [spItem, setSpItem] = useState(0);
  const [creditOpen, setCreditOpen] = useState(false);
  const [creditReason, setCreditReason] = useState("");
  const [cancelOpen, setCancelOpen] = useState(false);
  const [cancelReason, setCancelReason] = useState("");
  const fileRefs = useRef({});

  const pa = order.pending_approvals || [];
  const items = order.items || [];
  const canRequest = OPEN_STATES.includes(order.status);
  const hasPendingCredit = pa.some((p) => p.type === "kredit" && p.status === "pending");
  const showCreditCta = canRequest && (order.credit_hold || order.credit_warning) && !hasPendingCredit;

  async function run(fn, okMsg, after) {
    setBusy(true); setErr(""); setMsg("");
    try {
      const res = await fn();
      setMsg(typeof okMsg === "function" ? okMsg(res) : okMsg);
      after && after();
      await onRefresh?.();
    } catch (e) {
      const d = e.response?.data?.detail;
      setErr((d && (d.message || (typeof d === "string" ? d : null))) || "Aksi gagal. Coba lagi.");
    } finally {
      setBusy(false);
    }
  }

  const decide = (entry, decision) =>
    run(() => axios.post(`${API}/sales-orders/${order.id}/approvals/${entry.id}/decide`, { decision, notes: "" }),
      decision === "approve" ? "Persetujuan disimpan." : "Ditolak.");

  const requestCredit = () =>
    run(() => axios.post(`${API}/sales-orders/${order.id}/request-credit-approval`, { reason: creditReason.trim() }),
      "Permintaan approval kredit terkirim.", () => { setCreditOpen(false); setCreditReason(""); });

  const onPickFile = (entry, e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData(); fd.append("file", file);
    run(() => axios.post(`${API}/sales-orders/${order.id}/approvals/${entry.id}/evidence`, fd,
      { headers: { "Content-Type": "multipart/form-data" } }), "Bukti terunggah.");
    e.target.value = "";
  };

  // Trial 22 Okt (E10) — harga khusus DITOLAK: sales memilih ajukan harga lain · lanjut harga normal · batalkan.
  const askAgain = (entry) => {
    const idx = items.findIndex((it) => it.product_id === entry.product_id);
    setSpItem(idx >= 0 ? idx : 0); setSpOpen(true); setCreditOpen(false); setCancelOpen(false);
  };
  const keepNormal = (entry) => run(() => continueNormalPrice(order.id, entry.id),
    "Lanjut dengan harga normal — pesanan lanjut (dilepas ke gudang otomatis bila sudah diperiksa Admin Sales).");
  const cancelOrder = () => run(() => axios.post(`${API}/sales-orders/${order.id}/cancel`, { reason: cancelReason.trim() }),
    // BTP-6 — 202 = permintaan diajukan (menunggu persetujuan), pesanan belum batal.
    (res) => (diajukan(res) ? pesanDiajukan(order, res.data) : "Pesanan dibatalkan, barang yang ditahan dilepas."), () => { setCancelOpen(false); setCancelReason(""); });

  if (!pa.length && !canRequest) return <OrderReleaseSummary order={order} />;

  return (
    <>
    <OrderReleaseSummary order={order} />
    <div data-testid="so-approvals-panel" className="rounded-lg border border-[#EFF0F2] bg-white p-3">
      <div className="mb-2 flex items-center gap-2">
        <FileCheck2 size={14} className="text-[#0058CC]" />
        <h4 className="text-[12px] font-bold text-[#1C1C1E]">Persetujuan</h4>
        {pa.some((p) => p.status === "pending") && (
          <span className="rounded-full bg-[#FFF7EC] px-2 py-0.5 text-[10px] font-bold text-[#9A5B00]">
            {pa.filter((p) => p.status === "pending").length} menunggu
          </span>
        )}
      </div>

      {msg && <div data-testid="so-appr-msg" className="mb-2 rounded-md bg-[#E5F6EC] px-2.5 py-1.5 text-[11px] text-[#1B7A43]">{msg}</div>}
      {err && <div data-testid="so-appr-err" className="mb-2 flex items-center gap-1.5 rounded-md bg-[#FDE2E2] px-2.5 py-1.5 text-[11px] text-[#9B1C1C]"><AlertTriangle size={12} />{err}</div>}

      {/* Daftar entri approval */}
      <div className="space-y-2">
        {pa.length === 0 && (
          <p className="text-[11px] text-[#8E8E93]">Belum ada pengajuan persetujuan untuk pesanan ini.</p>
        )}
        {pa.map((entry) => {
          const tm = TYPE_META[entry.type] || TYPE_META.nilai;
          const sm = STATUS_META[entry.status] || STATUS_META.pending;
          const Icon = tm.icon;
          const ev = (entry.evidence || []).filter((a) => !a.is_deleted);
          return (
            <div key={entry.id} data-testid={`so-appr-entry-${entry.id}`} className="rounded-lg border border-[#EFF0F2] bg-[#FAFBFC] p-2.5">
              <div className="flex items-start justify-between gap-2">
                <div className="flex min-w-0 items-center gap-2">
                  <span className="grid h-6 w-6 shrink-0 place-items-center rounded-md" style={{ background: `${tm.color}1A` }}>
                    <Icon size={13} style={{ color: tm.color }} />
                  </span>
                  <div className="min-w-0">
                    <p className="text-[11.5px] font-bold text-[#1C1C1E]">{tm.label}</p>
                    {entry.type === "special_price" && (
                      <p className="text-[10.5px] text-[#6B6B73] tabular-nums">
                        {entry.product_name} · <span className="line-through">{formatCurrency(entry.normal_price)}</span>{" "}
                        → <b className="text-[#FF9500]">{formatCurrency(entry.requested_price)}</b>
                      </p>
                    )}
                    {entry.amount != null && entry.type !== "special_price" && (
                      <p className="text-[10.5px] text-[#6B6B73] tabular-nums">Nilai {formatCurrency(entry.amount)}</p>
                    )}
                  </div>
                </div>
                <span className={`shrink-0 rounded-full border px-2 py-0.5 text-[9.5px] font-bold uppercase ${sm.cls}`}>{sm.label}</span>
              </div>
              {entry.reason && <p className="mt-1.5 text-[10.5px] text-[#3C3C43]">“{entry.reason}”</p>}
              <p className="mt-1 text-[9.5px] text-[#8E8E93]">
                Diminta oleh {entry.requested_by || "-"} · butuh peran <b className="uppercase">{entry.required_role}</b>
                {entry.decided_by && ` · diputuskan ${entry.decided_by}`}
              </p>
              {/* Cek UI UAT v3 — alasan pemutus (mis. kenapa harga ditolak) dulu tidak terlihat oleh sales. */}
              {entry.decision_notes && (
                <p className="mt-0.5 text-[10.5px] text-[#3C3C43]" data-testid={`so-appr-decision-notes-${entry.id}`}>
                  Catatan pemutus: “{entry.decision_notes}”
                </p>
              )}
              {entry.status === "cancelled" && entry.cancel_reason && (
                <p className="mt-0.5 text-[9.5px] text-[#8E8E93]" data-testid={`so-appr-cancel-reason-${entry.id}`}>
                  {entry.cancel_reason}{entry.cancelled_by ? ` · ${entry.cancelled_by}` : ""}
                </p>
              )}
              {ev.length > 0 && (
                <div className="mt-1">
                  {/* UAT 24 Okt (P17) — bukti dimuat lewat axios (header sesi & badan usaha) dan dibuka di lightbox;
                      dulu tautan membawa token di URL (`?auth=`) yang terekam di riwayat/log. */}
                  <AttachmentGallery size={40} showName testId={`so-appr-evidence-${entry.id}`}
                    items={ev.map((a) => ({ url: `${API}/sales-orders/${order.id}/approvals/${entry.id}/evidence/${a.id}/download`,
                      filename: a.original_filename, content_type: a.content_type }))} />
                </div>
              )}

              {entry.status === "rejected" && entry.type === "special_price" && canRequest && (canAskPrice || canUpdateSo || canCancelSo) && (
                <div data-testid={`so-appr-rejected-actions-${entry.id}`} className="mt-2 grid gap-1.5 sm:grid-cols-3">
                  {canAskPrice && <button data-testid={`so-appr-ask-again-${entry.id}`} disabled={busy} onClick={() => askAgain(entry)}
                    className="rounded-md border border-[#FFE2B8] bg-[#FFF7EC] px-2.5 py-1.5 text-[11px] font-semibold text-[#9A5B00]">
                    Ajukan harga lain
                  </button>}
                  {canUpdateSo && <button data-testid={`so-appr-keep-normal-${entry.id}`} disabled={busy} onClick={() => keepNormal(entry)}
                    className="rounded-md border border-[#CBDFFF] bg-[#F2F7FF] px-2.5 py-1.5 text-[11px] font-semibold text-[#0058CC]">
                    Lanjut harga normal ({formatCurrency(entry.normal_price)})
                  </button>}
                  {canCancelSo && <button data-testid={`so-appr-cancel-order-${entry.id}`} disabled={busy}
                    onClick={() => { setCancelOpen((v) => !v); setSpOpen(false); }}
                    className="rounded-md border border-[#F5C2C2] bg-white px-2.5 py-1.5 text-[11px] font-semibold text-[#9B1C1C]">
                    Batalkan pesanan
                  </button>}
                </div>
              )}
              {/* Aksi per entri */}
              {entry.status === "pending" && (
                <div className="mt-2 flex flex-wrap items-center gap-1.5">
                  {isApprover && (
                    <>
                      <button data-testid={`so-appr-approve-${entry.id}`} disabled={busy}
                        className="inline-flex items-center gap-1 rounded-md bg-[#1B7A43] px-2.5 py-1 text-[10.5px] font-semibold text-white disabled:opacity-50"
                        onClick={() => decide(entry, "approve")}>
                        <CheckCircle2 size={12} /> Setujui
                      </button>
                      <button data-testid={`so-appr-reject-${entry.id}`} disabled={busy}
                        className="inline-flex items-center gap-1 rounded-md border border-[#F5C2C2] bg-white px-2.5 py-1 text-[10.5px] font-semibold text-[#9B1C1C] disabled:opacity-50"
                        onClick={() => decide(entry, "reject")}>
                        <XCircle size={12} /> Tolak
                      </button>
                    </>
                  )}
                  <button data-testid={`so-appr-evidence-${entry.id}`} disabled={busy}
                    className="inline-flex items-center gap-1 rounded-md border border-[#E5E5EA] bg-white px-2.5 py-1 text-[10.5px] font-semibold text-[#3A3A3C] disabled:opacity-50"
                    onClick={() => fileRefs.current[entry.id]?.click()}>
                    <Paperclip size={12} /> Unggah Bukti
                  </button>
                  <input ref={(el) => (fileRefs.current[entry.id] = el)} type="file" accept="image/*,application/pdf"
                    className="hidden" onChange={(e) => onPickFile(entry, e)} />
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* Aksi pengajuan (sales / requester) */}
      {canRequest && (canAskPrice || (showCreditCta && canUpdateSo)) && (
        <div className="mt-2.5 border-t border-[#EFF0F2] pt-2.5">
          <div className="flex flex-wrap gap-1.5">
            {canAskPrice && <button data-testid="so-appr-request-sp-toggle" disabled={busy}
              className="inline-flex items-center gap-1 rounded-md border border-[#FFE2B8] bg-[#FFF7EC] px-2.5 py-1 text-[10.5px] font-semibold text-[#9A5B00]"
              onClick={() => { setSpOpen((v) => !v); setCreditOpen(false); }}>
              <Tag size={12} /> Ajukan Harga Khusus
            </button>}
            {showCreditCta && canUpdateSo && (
              <button data-testid="so-appr-request-credit-toggle" disabled={busy}
                className="inline-flex items-center gap-1 rounded-md border border-[#F5C2C2] bg-[#FDECEC] px-2.5 py-1 text-[10.5px] font-semibold text-[#9B1C1C]"
                onClick={() => { setCreditOpen((v) => !v); setSpOpen(false); }}>
                <CreditCard size={12} /> Minta Persetujuan Kredit
              </button>
            )}
          </div>

          {spOpen && (
            <div data-testid="so-appr-sp-form" className="mt-2 space-y-2 rounded-lg border border-[#EFF0F2] bg-[#FAFBFC] p-2.5">
              <KNSelect data-testid="so-appr-sp-item" className="field !py-1.5 !text-[11px]" value={String(spItem)}
                onValueChange={(v) => setSpItem(v)}
                options={items.map((it, i) => ({ value: String(i), label: `${it.product_name || it.name} · ${formatCurrency(it.price)}/unit` }))} />
              <SpecialPriceRequestForm compact
                product={{ id: items[Number(spItem)]?.product_id, name: items[Number(spItem)]?.product_name || items[Number(spItem)]?.name, price: items[Number(spItem)]?.normal_price || items[Number(spItem)]?.price }}
                customer={{ id: order.customer_id, name: order.customer_name }} entityId={order.entity_id || ""} soId={order.id}
                defaultQty={items[Number(spItem)]?.quantity || 0}
                onSubmitted={() => { setSpOpen(false); onRefresh?.(); }} onCancel={() => setSpOpen(false)} />
            </div>
          )}

          {cancelOpen && (
            <div data-testid="so-appr-cancel-form" className="mt-2 space-y-2 rounded-lg border border-[#F5C2C2] bg-[#FFF7F7] p-2.5">
              <textarea data-testid="so-appr-cancel-reason" rows={2} value={cancelReason} onChange={(e) => setCancelReason(e.target.value)}
                placeholder="Alasan pembatalan (wajib, mis. pelanggan tidak setuju harga normal)" className="w-full rounded-md border border-[#E5E5EA] bg-white px-2 py-1.5 text-[11px]" />
              <button data-testid="so-appr-cancel-submit" disabled={busy || cancelReason.trim().length < 5} onClick={cancelOrder}
                className="w-full rounded-md bg-[#9B1C1C] py-1.5 text-[11px] font-semibold text-white disabled:opacity-50">
                Batalkan pesanan & lepas booking stok
              </button>
            </div>
          )}

          {creditOpen && (
            <div data-testid="so-appr-credit-form" className="mt-2 space-y-2 rounded-lg border border-[#EFF0F2] bg-[#FAFBFC] p-2.5">
              <textarea data-testid="so-appr-credit-reason" rows={2} value={creditReason} onChange={(e) => setCreditReason(e.target.value)}
                placeholder="Alasan permintaan persetujuan kredit (wajib)" className="w-full rounded-md border border-[#E5E5EA] bg-white px-2 py-1.5 text-[11px]" />
              <button data-testid="so-appr-credit-submit" disabled={busy} onClick={requestCredit}
                className="primary-button w-full justify-center py-1.5 text-[11px]">
                {busy ? <Loader2 size={12} className="animate-spin" /> : <Plus size={12} />} Kirim Permintaan
              </button>
            </div>
          )}
        </div>
      )}
    </div>
    </>
  );
}
