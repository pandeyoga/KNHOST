/**
 * MakloonClaimPanel (FASE D · PS-11 · D-09)
 * Panel selisih & klaim untuk SATU langkah makloon:
 *   selisih vs estimasi → ajukan tindakan (potong bon / ganti rugi / terima) →
 *   persetujuan manajer/admin → dampak (tagihan & jurnal) terlihat.
 */
import { useState } from "react";
import { CheckCircle2, ShieldCheck, TriangleAlert, XCircle } from "lucide-react";
import Button from "../../../components/Button";
import KNSelect from "../../../components/KNSelect";
import StatusBadge from "../../../components/StatusBadge";
import { apiErrorText } from "../../../utils/apiError";
import { formatCurrency, formatQty, formatDecimal, formatDesimalInText } from "../../../utils/formatters";
import { approveClaim, CLAIM_ACTION_LABELS, CLAIM_STATUS_META, proposeClaim, rejectClaim } from "./makloonApi";
import { can } from "../../../config/roles";
import MoneyInput from "../../../components/MoneyInput";
import { parseDecimal, teksBaku } from "../../../utils/decimalInput";

/** Kelas pil status klaim → nada lencana baku. */
export const nadaKlaim = (meta) => ({ "pill-warning": "warning", "pill-info": "info", "pill-success": "success", "pill-danger": "danger" }[meta?.cls] || "neutral");
const ACTION_OPTS = Object.entries(CLAIM_ACTION_LABELS).map(([value, label]) => ({ value, label }));

export default function MakloonClaimPanel({ mkoId, step, currentUser, onDone, onError, compact = false, tanpaJudul = false }) {
  const claim = step.claim || {};
  const variance = step.variance || {};
  const [action, setAction] = useState(claim.action || "potong_bon");
  const [amount, setAmount] = useState(teksBaku(claim.amount || claim.amount_suggested || 0));
  const [reason, setReason] = useState(claim.reason || "");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const canPropose = can(currentUser?.permissions, "makloon_order", "claim");   // Sisir lanjutan gerbang peran (2026-10-21)
  const canDecide = can(currentUser?.permissions, "makloon_order", "claim_approve");
  const meta = CLAIM_STATUS_META[claim.status || "none"] || CLAIM_STATUS_META.none;

  if (!claim.status || claim.status === "none") {
    if (!variance.variance_pct && variance.variance_pct !== 0) return null;
    return (
      <p className="mt-2 text-fs-13 text-kn-success-text" data-testid={`claim-ok-${step.seq}`}>
        <CheckCircle2 size={14} className="mr-1 inline" aria-hidden="true" />
        Selisih {formatDecimal(variance.variance_pct)}% masih dalam toleransi {formatDecimal(variance.tolerance_pct)}%. Tidak ada klaim.
      </p>
    );
  }

  // G2-C — yang diputus harus yang dibaca: klaim di layar ikut dikirim, dan server menolak (409) bila sudah berubah.
  const dilihat = { status: claim.status, action: claim.action || "", amount: claim.amount ?? null };   // nominal yang tidak tampil bagi akun ini tidak ikut dibandingkan
  const act = async (fn, payload, label) => {
    setBusy(true);
    try {
      await fn(mkoId, { ...payload, dilihat });
      onDone?.();
    } catch (e) {
      onError?.(apiErrorText(e, `Gagal ${label}.`));
      if (e.response?.status === 409) onDone?.();   // G2-C — sudah diputus atau diajukan ulang orang lain: tampilkan yang terbaru
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mt-2" data-testid={`claim-panel-${step.seq}`}>
      {!tanpaJudul && (
        <div className="flex flex-wrap items-center gap-2">
          <h4 className="text-fs-14 font-bold">Selisih dan klaim</h4>
          <StatusBadge tone={nadaKlaim(meta)} label={meta.label} testId={`claim-status-${step.seq}`} />
        </div>
      )}
      <div className="mt-1.5 grid grid-cols-2 gap-x-4 gap-y-2 md:grid-cols-4">
        <Mini label="Perkiraan" value={`${formatQty(variance.expected_qty || 0)} ${variance.unit || ""}`} />
        <Mini label="Hasil nyata" value={`${formatQty(variance.actual_qty || 0)} ${variance.unit || ""}`} />
        <Mini label="Selisih" value={`${formatDecimal(variance.variance_pct)}%, batas ${formatDecimal(variance.tolerance_pct)}%`} tone="var(--kn-danger-text)" />
        <Mini label="Nilai kekurangan" value={formatCurrency(variance.shortfall_value || claim.amount_suggested || 0)} tone="var(--kn-danger-text)" />
      </div>
      {claim.message && <p className="mt-1 text-fs-13 text-kn-text-2">{formatDesimalInText(claim.message)}</p>}

      {claim.status === "approved" && (
        <div className="mt-2 text-fs-13" data-testid={`claim-result-${step.seq}`}>
          <p className="font-semibold text-kn-success-text">
            <ShieldCheck size={14} className="mr-1 inline" aria-hidden="true" />
            {CLAIM_ACTION_LABELS[claim.action] || claim.action}, {formatCurrency(claim.amount || 0)}
          </p>
          <p className="text-kn-text-2">Disetujui {claim.approved_by}. Alasan: {claim.reason}</p>
          {claim.effect?.accounting_effect === "ap_reduced" && (
            <p className="text-kn-text-2">Tagihan mitra dipotong, sisanya {formatCurrency(claim.effect.bill_new_total || 0)}. Jurnal: Dr Hutang, Cr Pendapatan Klaim.</p>
          )}
          {claim.effect?.accounting_effect === "claim_receivable" && (
            <p className="text-kn-text-2">Piutang klaim mitra dibukukan (Dr 1-1260, Cr 4-9200).</p>
          )}
          {claim.effect?.accounting_effect === "none" && (
            <p className="text-kn-text-2">{claim.effect?.note || "Tidak ada jurnal tambahan."}</p>
          )}
          {/* G6-B (O9-5) — PT ber-pengaturan susut di atas toleransi dibebankan sebagai kerugian. */}
          {claim.effect?.accounting_effect === "abnormal_loss_expense" && (
            <p className="text-kn-text-2" data-testid={`claim-susut-beban-${step.seq}`}>{claim.effect?.note}</p>
          )}
        </div>
      )}

      {/* MP-T4a — pengajuan yang ditolak mengembalikan klaim ke "perlu tindakan"; alasan penolakan tetap terlihat. */}
      {claim.status === "open" && claim.rejected_reason && (
        <p className="mt-2 text-fs-13 text-kn-danger-text" data-testid={`claim-last-rejected-${step.seq}`}>
          <XCircle size={14} className="mr-1 inline" aria-hidden="true" /> Pengajuan terakhir ditolak oleh {claim.rejected_by}: {claim.rejected_reason}. Ajukan keputusan baru.
        </p>
      )}
      {(claim.qc_rejects || []).length > 0 && (
        <p className="mt-1 text-fs-13 text-kn-warning-text" data-testid={`claim-qc-rejects-${step.seq}`}>
          Ditolak QC: {claim.qc_rejects.map((q) => `${formatQty(q.qty)} ${q.unit}${q.reason ? ` (${q.reason})` : ""}`).join(" · ")}
        </p>
      )}
      {claim.status === "rejected" && (
        <p className="mt-2 text-fs-13 text-kn-danger-text" data-testid={`claim-rejected-${step.seq}`}>
          <XCircle size={14} className="mr-1 inline" aria-hidden="true" /> Ditolak oleh {claim.rejected_by}: {claim.rejected_reason}
        </p>
      )}

      {claim.status === "open" && canPropose && !compact && (
        <div className="mt-2 grid grid-cols-1 gap-2 md:grid-cols-[1.2fr_0.8fr_1.5fr_auto]">
          <KNSelect data-testid={`claim-action-${step.seq}`} className="field" value={action}
            onValueChange={setAction} options={ACTION_OPTS} />
          <MoneyInput testId={`claim-amount-${step.seq}`} className="field" value={amount}
            onChange={setAmount} placeholder="Nilai klaim (Rp)"
            disabled={action === "terima_catatan"} />
          <input data-testid={`claim-reason-${step.seq}`} className="field" value={reason}
            onChange={(e) => setReason(e.target.value)} placeholder="Alasan, wajib diisi" />
          <Button jenis="utama" testId={`claim-submit-${step.seq}`} sibuk={busy}
            onClick={() => act(proposeClaim, {
              step_seq: step.seq, action,
              amount: action === "terima_catatan" ? 0 : parseDecimal(amount) || 0,
              reason,
            }, "mengajukan klaim")}>Ajukan</Button>
        </div>
      )}

      {claim.status === "pending_approval" && (
        <div className="mt-2" data-testid={`claim-pending-${step.seq}`}>
          <p className="text-fs-13 text-kn-neutral">
            Diajukan {claim.proposed_by}: <b>{CLAIM_ACTION_LABELS[claim.action] || claim.action}</b>, {formatCurrency(claim.amount || 0)}. {claim.reason}
          </p>
          {canDecide ? (
            <div className="mt-1.5 grid grid-cols-1 gap-2 md:grid-cols-[2fr_auto_auto]">
              <input data-testid={`claim-note-${step.seq}`} className="field" value={note}
                onChange={(e) => setNote(e.target.value)} placeholder="Catatan keputusan, wajib bila menolak" />
              <Button jenis="bahaya" icon={XCircle} testId={`claim-reject-${step.seq}`} disabled={busy || !note.trim()}
                onClick={() => act(rejectClaim, { step_seq: step.seq, reason: note }, "menolak klaim")}>Tolak</Button>
              <Button jenis="utama" icon={CheckCircle2} testId={`claim-approve-${step.seq}`} disabled={busy}
                onClick={() => act(approveClaim, { step_seq: step.seq, note }, "menyetujui klaim")}>Setujui</Button>
            </div>
          ) : (
            <p className="mt-1 text-fs-13 text-kn-warning-text">
              <TriangleAlert size={14} className="mr-1 inline" aria-hidden="true" /> Menunggu keputusan manajer/admin.
            </p>
          )}
        </div>
      )}
    </div>
  );
}

function Mini({ label, value, tone = "var(--kn-text)" }) {
  return (
    <div>
      <p className="text-fs-12 text-kn-text-2">{label}</p>
      <p className="text-fs-13 font-bold tabular-nums" style={{ color: tone }}>{value}</p>
    </div>
  );
}
