import { useRef, useState } from "react";
import AttachmentGallery from "../../components/AttachmentThumb";
import { CreditCard, FileCheck2, Paperclip, ShieldCheck, Tag } from "lucide-react";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import { Kotak, Pesan } from "../../components/Kotak";
import OkNotice from "../../components/OkNotice";
import StatusBadge from "../../components/StatusBadge";
import axios, { API } from "../../services/apiClient";
import { formatCurrency } from "../../utils/formatters";
import KNSelect from "../../components/KNSelect";
import SpecialPriceRequestForm from "../pricing/SpecialPriceRequestForm";
import { can, roleLabel } from "../../config/roles";
import OrderReleaseSummary from "./OrderReleaseSummary";
import { continueNormalPrice } from "../sales_admin/workDeskApi";
import { diajukan, pesanDiajukan } from "./cancelRequestUtil";

const TYPE_META = {
  nilai: { label: "Persetujuan nilai pesanan", icon: ShieldCheck },
  kredit: { label: "Persetujuan kredit (melebihi batas)", icon: CreditCard },
  special_price: { label: "Persetujuan harga khusus", icon: Tag },
};
const STATUS_META = {
  pending: { label: "Menunggu", tone: "warning" },
  approved: { label: "Disetujui", tone: "success" },
  rejected: { label: "Ditolak", tone: "danger" },
  superseded: { label: "Digantikan pengajuan baru", tone: "neutral" },
  // Keputusan owner 2026-10-21 — baris produknya dihapus dari pesanan; entri tidak lagi memblokir.
  cancelled: { label: "Dibatalkan, barisnya dihapus", tone: "neutral" },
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
      "Permintaan persetujuan kredit terkirim.", () => { setCreditOpen(false); setCreditReason(""); });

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
    <Kotak testId="so-approvals-panel" ikon={FileCheck2} judul="Persetujuan"
      kanan={pa.some((p) => p.status === "pending")
        ? <span className="text-fs-12 text-kn-warning-text">{pa.filter((p) => p.status === "pending").length} menunggu</span> : null}>
      <OkNotice message={msg} testId="so-appr-msg" />
      <ErrorNotice message={err} testId="so-appr-err" />

      {/* Daftar entri approval */}
      <div className="divide-y divide-kn-divider">
        {pa.length === 0 && <Pesan>Belum ada pengajuan persetujuan untuk pesanan ini.</Pesan>}
        {pa.map((entry) => {
          const tm = TYPE_META[entry.type] || TYPE_META.nilai;
          const sm = STATUS_META[entry.status] || STATUS_META.pending;
          const Icon = tm.icon;
          const ev = (entry.evidence || []).filter((a) => !a.is_deleted);
          return (
            <div key={entry.id} data-testid={`so-appr-entry-${entry.id}`} className="py-2.5 first:pt-0 last:pb-0">
              <div className="flex items-start justify-between gap-2">
                <div className="flex min-w-0 items-start gap-2">
                  <Icon size={15} className="mt-0.5 shrink-0 text-kn-action" aria-hidden="true" />
                  <div className="min-w-0">
                    <p className="text-fs-13 font-semibold text-kn-text">{tm.label}</p>
                    {entry.type === "special_price" && (
                      <p className="text-fs-12 text-kn-text-2 tabular-nums">
                        {entry.product_name} · <span className="line-through">{formatCurrency(entry.normal_price)}</span>{" "}
                        → <b className="text-kn-warning-text">{formatCurrency(entry.requested_price)}</b>
                      </p>
                    )}
                    {entry.amount != null && entry.type !== "special_price" && (
                      <p className="text-fs-12 text-kn-text-2 tabular-nums">Nilai {formatCurrency(entry.amount)}</p>
                    )}
                  </div>
                </div>
                <StatusBadge status={entry.status} label={sm.label} tone={sm.tone} />
              </div>
              {entry.reason && <p className="mt-1.5 text-fs-12 text-kn-neutral">“{entry.reason}”</p>}
              <p className="mt-1 text-fs-12 text-kn-text-2">
                Diminta oleh {entry.requested_by || "-"} · perlu keputusan {roleLabel(entry.required_role) || "atasan"}
                {entry.decided_by && ` · diputuskan ${entry.decided_by}`}
              </p>
              {/* Cek UI UAT v3 — alasan pemutus (mis. kenapa harga ditolak) dulu tidak terlihat oleh sales. */}
              {entry.decision_notes && (
                <p className="mt-0.5 text-fs-12 text-kn-neutral" data-testid={`so-appr-decision-notes-${entry.id}`}>
                  Catatan pemutus: “{entry.decision_notes}”
                </p>
              )}
              {entry.status === "cancelled" && entry.cancel_reason && (
                <p className="mt-0.5 text-fs-12 text-kn-text-2" data-testid={`so-appr-cancel-reason-${entry.id}`}>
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
                <div data-testid={`so-appr-rejected-actions-${entry.id}`} className="mt-2 grid grid-cols-1 gap-1.5 sm:grid-cols-3">
                  {canAskPrice && <Button kecil testId={`so-appr-ask-again-${entry.id}`} disabled={busy} onClick={() => askAgain(entry)}>Ajukan harga lain</Button>}
                  {canUpdateSo && <Button kecil testId={`so-appr-keep-normal-${entry.id}`} disabled={busy} onClick={() => keepNormal(entry)}>
                    Lanjut harga normal ({formatCurrency(entry.normal_price)})
                  </Button>}
                  {canCancelSo && <Button kecil className="text-kn-danger-text" testId={`so-appr-cancel-order-${entry.id}`} disabled={busy}
                    onClick={() => { setCancelOpen((v) => !v); setSpOpen(false); }}>Batalkan pesanan</Button>}
                </div>
              )}
              {/* Aksi per entri */}
              {entry.status === "pending" && (
                <div className="mt-2 flex flex-wrap items-center gap-1.5">
                  {isApprover && (
                    <>
                      <Button kecil jenis="utama" testId={`so-appr-approve-${entry.id}`} disabled={busy} onClick={() => decide(entry, "approve")}>Setujui</Button>
                      <Button kecil className="text-kn-danger-text" testId={`so-appr-reject-${entry.id}`} disabled={busy} onClick={() => decide(entry, "reject")}>Tolak</Button>
                    </>
                  )}
                  <Button kecil icon={Paperclip} testId={`so-appr-evidence-${entry.id}`} disabled={busy} onClick={() => fileRefs.current[entry.id]?.click()}>Unggah bukti</Button>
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
        <div className="mt-2.5 border-t border-kn-divider pt-2.5">
          <div className="flex flex-wrap gap-1.5">
            {canAskPrice && <Button kecil icon={Tag} testId="so-appr-request-sp-toggle" disabled={busy} aria-expanded={spOpen}
              onClick={() => { setSpOpen((v) => !v); setCreditOpen(false); }}>Ajukan harga khusus</Button>}
            {showCreditCta && canUpdateSo && (
              <Button kecil icon={CreditCard} testId="so-appr-request-credit-toggle" disabled={busy} aria-expanded={creditOpen}
                onClick={() => { setCreditOpen((v) => !v); setSpOpen(false); }}>Minta persetujuan kredit</Button>
            )}
          </div>

          {spOpen && (
            <div data-testid="so-appr-sp-form" className="mt-2 space-y-2 rounded-lg bg-kn-neutral-soft p-2.5">
              <KNSelect data-testid="so-appr-sp-item" className="field" aria-label="Barang yang diajukan harganya" value={String(spItem)}
                onValueChange={(v) => setSpItem(v)}
                options={items.map((it, i) => ({ value: String(i), label: `${it.product_name || it.name}, ${formatCurrency(it.price)}/${it.unit || "satuan"}` }))} />
              <SpecialPriceRequestForm compact
                product={{ id: items[Number(spItem)]?.product_id, name: items[Number(spItem)]?.product_name || items[Number(spItem)]?.name, price: items[Number(spItem)]?.normal_price || items[Number(spItem)]?.price }}
                customer={{ id: order.customer_id, name: order.customer_name }} entityId={order.entity_id || ""} soId={order.id}
                defaultQty={items[Number(spItem)]?.quantity || 0}
                onSubmitted={() => { setSpOpen(false); onRefresh?.(); }} onCancel={() => setSpOpen(false)} />
            </div>
          )}

          {cancelOpen && (
            <div data-testid="so-appr-cancel-form" className="mt-2 space-y-2 rounded-lg bg-kn-danger-soft p-2.5">
              <textarea data-testid="so-appr-cancel-reason" rows={2} value={cancelReason} onChange={(e) => setCancelReason(e.target.value)}
                aria-label="Alasan pembatalan" placeholder="Alasan pembatalan (wajib), contoh: pelanggan tidak setuju harga normal" className="textarea" />
              <Button jenis="bahaya" testId="so-appr-cancel-submit" sibuk={busy} disabled={cancelReason.trim().length < 5} onClick={cancelOrder}>
                Batalkan pesanan dan lepas stok yang ditahan
              </Button>
            </div>
          )}

          {creditOpen && (
            <div data-testid="so-appr-credit-form" className="mt-2 space-y-2 rounded-lg bg-kn-neutral-soft p-2.5">
              <textarea data-testid="so-appr-credit-reason" rows={2} value={creditReason} onChange={(e) => setCreditReason(e.target.value)}
                aria-label="Alasan permintaan persetujuan kredit" placeholder="Alasan permintaan persetujuan kredit (wajib)" className="textarea" />
              <Button jenis="utama" testId="so-appr-credit-submit" sibuk={busy} onClick={requestCredit}>Kirim permintaan</Button>
            </div>
          )}
        </div>
      )}
    </Kotak>
    </>
  );
}
