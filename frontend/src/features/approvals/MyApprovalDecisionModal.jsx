/**
 * MyApprovalDecisionModal — pop-up Setujui/Tolak panel Matriks divisi untuk ACC desain, permintaan pembelian dan
 * klaim selisih makloon (fase 3 · P3: `.modal-card` buatan sendiri → `FormModal`, L-03).
 *
 * PO Custom TIDAK lewat sini: dialognya `services/approvalDecisions.js` (D-07, satu dialog dengan Pesanan Khusus &
 * HP Persetujuan). ACC Sample tidak diputus dari panel (butuh pemenang supplier + harga → layar Permintaan Sample).
 * Keputusan dikirim ke endpoint dokumen ASLI (`approvalsMatrixApi`) — tidak ada jalur tulis status kedua.
 *
 * KODE (22 Des, R-12) — ACC desain: isian Kode SKU mengikuti `item.kode_sku` dari antrean (induk berkode baru = kode
 * otomatis tanpa isian; induk format lama = wajib diketik; tanpa induk = arahan memilih induk, tombol Setujui mati).
 */
import { useState } from "react";
import { Check, X } from "lucide-react";
import FormModal from "../../components/FormModal";
import { formatCurrency } from "../../utils/formatters";
import { useSaatBuka } from "../../hooks/useSaatBuka";
import { REASON_MIN_LENGTH } from "../../services/confirmService";
import {
  apiErr, approveMakloonClaim, approveMakloonOrder, approvePr, approveSpec, kabarOrder, rejectMakloonClaim, rejectMakloonOrder, rejectPr, rejectSpec,
} from "./approvalsMatrixApi";
import { STAGE_META } from "./myApprovalsParts";
import { kabarSetujuPr } from "../purchasing/prConstants";
import KodeSkuAcc, { bolehAccSku, skuKirimAcc } from "../rnd/KodeSkuAcc";

/** G1-H — order makloon diputus di tahap yang sama dengan permintaan pembelian, lewat pintunya sendiri. */
const orderMakloon = (item) => item.stage === "purchase_request" && item.doc_type === "makloon_order";

async function send(item, action, form) {
  const approve = action === "approve";
  if (item.stage === "design_acc") {
    return approve
      ? approveSpec(item.id, { sku: skuKirimAcc(item.kode_sku, form.sku), name: form.name.trim(), note: form.note, warna_sama: form.warnaSama })
      : rejectSpec(item.id, { reason: form.reason });
  }
  if (orderMakloon(item)) {
    return approve ? approveMakloonOrder(item.id, { notes: form.note }) : rejectMakloonOrder(item.id, { notes: form.reason });
  }
  if (item.stage === "purchase_request") {
    return approve ? approvePr(item.id, { notes: form.note }) : rejectPr(item.id, { notes: form.reason });
  }
  if (item.stage === "makloon_claim") {
    // G2-C — klaim yang tampil di antrean ikut dikirim: sudah diajukan ulang dengan nilai lain → 409.
    const dilihat = { status: "pending_approval", action: item.claim_action, amount: item.amount };
    return approve
      ? approveMakloonClaim(item.id, { step_seq: item.step_seq, note: form.note, dilihat })
      : rejectMakloonClaim(item.id, { step_seq: item.step_seq, reason: form.reason, dilihat });
  }
  throw new Error("Tahap ini tidak diputus dari panel Matriks divisi.");
}

/** `modal` = `{ item, action: "approve"|"reject" }` | null. `onDone(text)` setelah tersimpan; `onFailed(e)` opsional bila gagal. */
export default function MyApprovalDecisionModal({ modal, requesterText = (v) => v, onClose, onDone, onFailed }) {
  const [form, setForm] = useState({ sku: "", name: "", note: "", reason: "", warnaSama: false });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const item = modal?.item;
  useSaatBuka(modal && `${item?.id || item?.number || ""}|${item?.stage || ""}|${item?.step_seq ?? ""}|${modal.action}`, () => {
    setForm({ sku: "", name: modal.item?.title || "", note: "", reason: "", warnaSama: false });
    setError("");
  });
  if (!modal) return null;

  const approve = modal.action === "approve";
  const needSku = approve && item.stage === "design_acc";
  const canSubmit = approve
    ? (!needSku || bolehAccSku(item.kode_sku, form.sku, form.warnaSama))
    : form.reason.trim().length >= REASON_MIN_LENGTH;   // K-14 (26 Okt): alasan minimum seragam 5 huruf

  async function submit() {
    setBusy(true); setError("");
    try {
      const hasil = await send(item, modal.action, form);
      const bertingkat = approve && item.stage === "purchase_request" && hasil?.status === "pending_approval";   // G1-H — tingkat berikutnya masih menunggu
      onDone?.(orderMakloon(item) ? kabarOrder(hasil) : bertingkat ? kabarSetujuPr(hasil) : `${item.number} — ${approve ? "disetujui" : "ditolak"}.`);
    } catch (e) {
      setError(apiErr(e, "Keputusan gagal disimpan."));
      onFailed?.(e);   // opsional: pemanggil (Meja MD) memuat ulang daftar — dokumen bisa sudah diputus orang lain
    } finally { setBusy(false); }
  }

  return (
    <FormModal open onClose={onClose} size="sm" busy={busy} error={error} testId="my-approvals-modal"
      icon={approve ? Check : X}
      title={`${approve ? "Setujui" : "Tolak"} ${orderMakloon(item) ? item.doc_label : STAGE_META[item.stage]?.label || ""} · ${item.number}`}
      subtitle={`${item.title || ""}${item.amount ? ` · ${formatCurrency(item.amount)}` : ""} · diajukan ${requesterText(item.requester)}`}
      onSubmit={submit} submitDisabled={!canSubmit} submitLabel={approve ? "Setujui" : "Tolak"}
      submitTestId="my-approvals-modal-submit">
      <div className="grid gap-2.5">
        {needSku && (
          <>
            <KodeSkuAcc kodeSku={item.kode_sku} warnaSama={form.warnaSama} onWarnaSama={(v) => setForm({ ...form, warnaSama: v })} sku={form.sku} onSku={(v) => setForm({ ...form, sku: v })}
              inputTestId="my-approvals-sku" testId="my-approvals-kode-sku" placeholder="mis. KN-RAYON-PARANG" />
            <label className="grid gap-1 text-fs-12 font-semibold text-kn-text">
              Nama produk
              <input className="field" data-testid="my-approvals-name"
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })} />
            </label>
            <p className="text-fs-12 text-kn-text-2">
              ACC desain melahirkan produk berstatus <strong>disetujui</strong> — belum
              boleh dijual sampai dirilis ke produksi.
            </p>
          </>
        )}
        {approve ? (
          <label className="grid gap-1 text-fs-12 font-semibold text-kn-text">
            Catatan (opsional)
            <textarea className="field !h-16" data-testid="my-approvals-note"
              value={form.note}
              onChange={(e) => setForm({ ...form, note: e.target.value })} />
          </label>
        ) : (
          <label className="grid gap-1 text-fs-12 font-semibold text-kn-text">
            Alasan penolakan (wajib, min. {REASON_MIN_LENGTH} huruf)
            <textarea className="field !h-16" data-testid="my-approvals-reason"
              value={form.reason}
              onChange={(e) => setForm({ ...form, reason: e.target.value })} />
          </label>
        )}
      </div>
    </FormModal>
  );
}
