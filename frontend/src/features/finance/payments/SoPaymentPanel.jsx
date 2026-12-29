/**
 * SoPaymentPanel — FASE G-2 · panel **Jadwal Pembayaran & Denda** di detail Pesanan.
 *
 * Menjawab dua pertanyaan yang tiap hari ditanyakan di lapangan:
 *   “Kapan pelanggan ini janji bayar, berapa per tahap?” dan
 *   “Ada denda tidak? Sudah jadi dokumen, atau masih usulan?”
 *
 * MN-T3 (b) — panel bayar detail pesanan: tombol **Terima pembayaran** (pemegang `ar_receipt.create`, pesanan belum
 * lunas) membuka satu form `ReceivePaymentModal` dengan pelanggan & pesanan terisi (pengganti tombol simulasi bayar
 * yang dicabut PK-19). Semua PT → tombol mati + alasan tertulis di bilah sendiri.
 */
import ResponsiveTable from "../../../components/ResponsiveTable";
import { useCallback, useEffect, useState } from "react";
import { diffMoney, formatDate, isMasked } from "../../../utils/formatters";
import { CalendarClock, Loader2, PencilLine, RefreshCw, Timer } from "lucide-react";
import PaymentPlanBuilder from "./PaymentPlanBuilder";
import PenaltyPanel from "./PenaltyPanel";
import { accrueNow, errText, fetchMeta, lineMeta, money, planByDoc, voidPlan } from "./paymentApi";
import { askReason } from "../../../services/confirmService";
import { can } from "../../../config/roles";
import useIntentKey from "../../../hooks/useIntentKey";
import { billingTotal } from "../../../utils/orderBilling";   // PK-32 — nilai tagihan
import { useEntityScope } from "../../../context/EntityScopeContext";
import ReceivePaymentModal, { TEKS_PILIH_PT } from "./ReceivePaymentModal";

const DEAD = new Set(["cancelled", "expired", "draft"]);

export default function SoPaymentPanel({ order, currentUser, onChanged }) {
  const [data, setData] = useState(null);
  const [tolerance, setTolerance] = useState(1);
  const [edit, setEdit] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const accrueIntent = useIntentKey("pp-denda");   // PK-12 — satu niat hitung denda = satu Idempotency-Key
  const voidIntent = useIntentKey("rcvoid");
  const [receive, setReceive] = useState(false);
  const { selectedEntity } = useEntityScope();
  const allPt = !selectedEntity || selectedEntity === "all";

  const docId = order?.id;
  const total = billingTotal(order);   // PK-32 — grand total + tagihan tambahan nota debit

  const load = useCallback(async () => {
    if (!docId) return;
    setLoading(true);
    try {
      const [res, meta] = await Promise.all([
        planByDoc("sales_order", docId),
        fetchMeta(order?.entity_id || "", order?.customer_id || "").catch(() => ({})),
      ]);
      setData(res);
      setTolerance(Number(meta?.plan_policy?.tolerance ?? 1));
      setErr("");
    } catch (e) { setErr(errText(e, "Gagal memuat jadwal pembayaran.")); }
    finally { setLoading(false); }
  }, [docId, order?.entity_id, order?.customer_id]);

  useEffect(() => { load(); }, [load]);

  const plan = data?.plan;
  const tagihan = plan ? [] : data?.tagihan || [];      // tagihan dari termin pesanan; ada walau rencananya belum disusun
  // Sisir gerbang peran (2026-10-20): susun/ubah rencana = payment_plan.create/update, hitung denda = penalty.issue.
  // Rencana yang nominalnya tidak tampil bagi akun ini tidak dibuka untuk diubah: penandanya akan ikut tersimpan.
  const canEdit = can(currentUser?.permissions, "payment_plan", plan?.id ? "update" : "create") && !isMasked(plan?.total_amount);
  const canAccrue = can(currentUser?.permissions, "penalty", "issue");
  const penalties = data?.penalties || [];
  const canReceive = can(currentUser?.permissions, "ar_receipt", "create") && Boolean(order?.customer_id)
    && order?.payment_status !== "paid" && !DEAD.has(order?.status);

  /** PP-41 (PG-489) — rencana yang salah buat dibatalkan: pesanannya kembali ke jatuh tempo biasa. Jadwal dari termin tidak dibatalkan. */
  const bisaBatal = Boolean(plan?.id) && plan.origin !== "term" && can(currentUser?.permissions, "payment_plan", "void");
  const batalkanRencana = async () => {
    const reason = await askReason({ title: `Batalkan rencana ${plan.number || "cicilan"}?`, danger: true, confirmLabel: "Batalkan rencana", testId: "sop-void-alasan",
      message: "Pesanan ini kembali ke jatuh tempo biasa. Pembayaran yang sudah masuk tidak berubah." });
    if (reason === null) return;
    setBusy(true); setErr("");
    try {
      await voidIntent.send({ id: plan.id, reason }, (k) => voidPlan(plan.id, reason, k));
      await load();
      if (onChanged) onChanged();
    } catch (e) { setErr(errText(e, "Rencananya belum dibatalkan. Coba lagi.")); } finally { setBusy(false); }
  };

  const runAccrual = async () => {
    if (!plan?.id) return;
    setBusy(true);
    try {
      await accrueIntent.send({ id: plan.id, aksi: "accrue" }, (k) => accrueNow(plan.id, k));
      await load();
    }
    catch (e) { setErr(errText(e, "Gagal menghitung denda.")); }
    finally { setBusy(false); }
  };

  return (
    <div data-testid="so-payment-panel" className="rounded-lg border border-kn-divider bg-kn-neutral-soft p-2.5">
      <div className="mb-2 flex items-center justify-between gap-2">
        <p className="flex items-center gap-1.5 text-fs-12 font-bold text-kn-text-2">
          <CalendarClock size={12} className="text-kn-action" /> Jadwal Pembayaran & Denda
          {plan?.number && <span className="rounded-full bg-kn-action-soft px-1.5 text-fs-12 font-bold text-kn-action">{plan.number}</span>}
        </p>
        <div className="flex flex-wrap items-center justify-end gap-1">
          {canReceive && (
            <button type="button" className="primary-button btn-sm whitespace-nowrap" disabled={allPt}
              onClick={() => setReceive(true)} data-testid="sop-receive">Terima pembayaran</button>
          )}
          <button type="button" title="Muat ulang" onClick={load} data-testid="sop-refresh"
            className="rounded-md border border-kn-divider bg-white p-1 text-kn-neutral hover:bg-kn-neutral-soft">
            {loading ? <Loader2 size={11} className="animate-spin" /> : <RefreshCw size={11} />}
          </button>
          {plan?.id && canAccrue && (
            <button type="button" className="secondary-button btn-sm" onClick={runAccrual}
              disabled={busy} data-testid="sop-accrue">
              {busy ? <Loader2 size={12} className="animate-spin" /> : <Timer size={12} />} Hitung Denda
            </button>
          )}
          {bisaBatal && <button type="button" className="ghost-button btn-sm" onClick={batalkanRencana} disabled={busy} data-testid="sop-void">Batalkan rencana</button>}
          {canEdit && (
            <button type="button" className="secondary-button btn-sm" onClick={() => setEdit((v) => !v)}
              data-testid="sop-edit">
              <PencilLine size={12} /> {plan?.id ? "Ubah Jadwal" : "Susun Jadwal"}
            </button>
          )}
        </div>
      </div>

      {canReceive && allPt && <p className="mb-2 text-fs-12 text-kn-text-2" data-testid="sop-receive-reason">{TEKS_PILIH_PT}</p>}
      {receive && (
        <ReceivePaymentModal customerId={order.customer_id} customerName={order.customer_name || ""} preselectOrderId={order.id}
          onClose={() => setReceive(false)}
          onDone={async () => { setReceive(false); await load(); if (onChanged) onChanged(); }} />
      )}
      {err && <div className="notice-bar danger !py-1.5" data-testid="sop-error">
        <span className="text-fs-12">{err}</span></div>}

      {loading && !data && (
        <p className="animate-pulse py-3 text-center text-fs-12 text-kn-text-2">Memuat jadwal…</p>
      )}

      {edit && (
        <div className="mb-2">
          <PaymentPlanBuilder docType="sales_order" docId={docId} total={total} plan={plan}
            tolerance={tolerance}
            onSaved={async () => { setEdit(false); await load(); if (onChanged) onChanged(); }}
            onCancel={() => setEdit(false)} />
        </div>
      )}

      {!loading && !plan && !edit && !err && !tagihan.length && (
        <p data-testid="sop-empty" className="py-2 text-fs-12 text-kn-text-2">
          Belum ada tagihan. Tagihannya terbit saat barang dikirim, mengikuti termin pesanan{canEdit ? <>. Untuk DP atau cicilan, tekan <b>Susun Jadwal</b></> : ""}.
        </p>
      )}

      {tagihan.length > 0 && !edit && (
        <div className="space-y-1.5" data-testid="sop-tagihan">
          <p className="text-fs-12 text-kn-text-2">Mengikuti termin pesanan{canEdit ? <>. Untuk DP atau cicilan, tekan <b>Susun Jadwal</b></> : ""}.</p>
          <ResponsiveTable testId="sop-tagihan-baris" rowKey="line_id" what="tagihan" rows={tagihan} columns={[
            { key: "label", header: "Tagihan", wrap: true, render: (l) => l.label || "Tagihan" },
            { key: "due_date", header: "Jatuh tempo", mobile: "subtitle", render: (l) => formatDate(l.due_date) || "Belum ada" },
            { key: "amount", header: "Nominal", align: "right", mobile: "amount", render: (l) => money(l.amount) },
            { key: "paid_amount", header: "Terbayar", align: "right", render: (l) => money(l.paid_amount) },
            { key: "outstanding", header: "Sisa", align: "right", mobile: "badge", render: (l) => (isMasked(l.outstanding) || l.outstanding > 0 ? <b>{money(l.outstanding)}</b> : "Lunas") },
          ]} />
        </div>
      )}

      {plan && !edit && (
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2 text-fs-12 text-kn-text-2">
            <span className="rounded bg-kn-neutral-soft px-1.5 py-0.5 font-semibold text-kn-neutral">{plan.mode_label}</span>
            <span>Terbayar <b className="tabular-nums">{money(plan.paid_total)}</b> dari {money(plan.total_amount)}</span>
            {data?.next_due && (
              <span data-testid="sop-next-due">· berikutnya {formatDate(data.next_due.due_date)}
                {" "}<b className="tabular-nums">{money(diffMoney(data.next_due.amount, data.next_due.paid_amount))}</b></span>
            )}
            {(data?.overdue || []).length > 0 && (
              <span data-testid="sop-overdue" className="rounded bg-kn-danger-soft px-1.5 py-0.5 font-semibold text-kn-danger-text">
                {(data.overdue || []).length} baris telat
              </span>
            )}
          </div>
          <ResponsiveTable testId="sop-lines" rowKey="seq" what="tahap bayar" rows={plan.lines || []} rowTestId={(l) => `sop-line-${l.seq}`} columns={[
            { key: "label", header: "Tahap", wrap: true },
            { key: "due_date", header: "Jatuh tempo", mobile: "subtitle", render: (l) => formatDate(l.due_date) || "—" },
            { key: "amount", header: "Nominal", align: "right", mobile: "amount", render: (l) => money(l.amount) },
            { key: "paid_amount", header: "Terbayar", align: "right", render: (l) => <span className="text-kn-success-text">{money(l.paid_amount)}</span> },
            { key: "status", header: "Status", mobile: "badge", render: (l) => {
              const lm = lineMeta(l.status);
              return <span className="rounded px-1.5 py-0.5 text-fs-12 font-semibold" style={{ background: lm.bg, color: lm.fg }}>{lm.label}</span>;
            } },
          ]} />
          <PenaltyPanel rows={penalties} currentUser={currentUser}
            entityId={order?.entity_id || ""} onChanged={load} />
        </div>
      )}
    </div>
  );
}
