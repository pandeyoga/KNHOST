/**
 * FASE G-7 · US4 — modal **KEPUTUSAN SELISIH 3-WAY** (INV-CB-03).
 *
 * Selisih di luar toleransi tidak boleh "lewat begitu saja": setiap selisih wajib
 * diputus berlabel — diterima, dipotong, atau disengketakan — sebelum kontrabon
 * bisa diverifikasi. Tindakan & label alasan datang dari backend (`meta`) supaya
 * layar tidak pernah menawarkan keputusan yang tidak ada mesinnya.
 *
 * Fase 4 · R2 (L-03) — `.modal-card` buatan sendiri → `FormModal` baku (Esc/klik latar seragam, layar penuh
 * 1 kolom di HP). Isian & testid tetap; galat tetap di DALAM pop-up.
 */
import MoneyInput from "../../../components/MoneyInput";
import { useMemo, useState } from "react";
import { Scale, Info } from "lucide-react";
import { API } from "../../../services/apiClient";
import { moneyPost } from "../../../utils/moneyRequest";
import useIntentKey from "../../../hooks/useIntentKey";
import ErrorNotice from "../../../components/ErrorNotice";
import FormModal from "../../../components/FormModal";
import { KNSelect } from "../../../components/KNSelect";
import { formatCurrency, formatDecimal } from "../../../utils/formatters";
import { apiErrorText } from "../../../utils/apiError";
import { EXCEPTION_TYPE_LABEL } from "./contraBonApi";
import { teksBaku } from "../../../utils/decimalInput";

export default function DecisionModal({ cb, exception, meta, onClose, onSaved, onError }) {
  const actions = meta?.exception_actions || [];
  const reasons = meta?.reasons || [];
  const [action, setAction] = useState(actions[0]?.action || "accept");
  const [reason, setReason] = useState("");
  const [amount, setAmount] = useState(teksBaku(exception?.amount ?? ""));
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");
  // PK-12 — satu isi putusan = satu Idempotency-Key (putusan "potong" membuat potongan + jurnal: tidak boleh ganda).
  const intent = useIntentKey("cbdec");

  const spec = useMemo(() => actions.find((a) => a.action === action) || null, [actions, action]);
  const reasonOptions = useMemo(
    () => reasons.map((r) => ({ value: r.code, label: r.label })), [reasons]);

  async function save() {
    setSaving(true); setErr("");
    try {
      const body = {
        exception_key: exception.key,
        action,
        reason_code: reason,
        amount: amount === "" ? null : Number(amount),
        note: note.trim(),
      };
      const r = await intent.send(body, (k) => moneyPost(`${API}/contra-bons/${cb.id}/decide`, body, k));
      onSaved(r.data, action);
    } catch (e) {
      setErr(apiErrorText(e));
      onError?.(e);
    } finally { setSaving(false); }
  }

  return (
    <FormModal open onClose={onClose} title="Putuskan selisih 3-way match" icon={Scale} size="lg"
      subtitle={`${cb.number} · ${exception?.bill_number || "—"} — ${exception?.product_name || ""}`}
      testId="cb-decision-modal" busy={saving}
      footer={(
        <div className="flex items-center justify-end gap-2">
          <button type="button" className="secondary-button" onClick={onClose} disabled={saving}>Batal</button>
          <button type="button" className="primary-button" data-testid="cb-decision-save"
            disabled={saving || !reason} onClick={save}>
            {saving ? "Menyimpan…" : "Simpan keputusan"}
          </button>
        </div>
      )}>
      {err && (
        <ErrorNotice message={err} onDismiss={() => setErr("")} testId="cb-decision-error" />
      )}

      <div className="rounded-lg border border-kn-divider bg-kn-neutral-soft px-3 py-2"
        data-testid="cb-decision-detail">
        <p className="text-fs-12 font-bold text-kn-warning-text">
          {EXCEPTION_TYPE_LABEL[exception?.type] || "Selisih 3-way"}
        </p>
        <p className="mt-1 text-fs-12 text-kn-text">{exception?.detail}</p>
        <p className="mt-1 text-fs-12 text-kn-warning-text">
          Nilai selisih <b>{formatCurrency(exception?.amount)}</b>
          {exception?.variance_percent ? ` · ${formatDecimal(exception.variance_percent)}% dari acuan` : ""}
        </p>
      </div>

      <div className="mt-3 space-y-3">
        <div>
          <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">Tindakan</label>
          <KNSelect data-testid="cb-decision-action" value={action} onValueChange={setAction}
            options={actions.map((a) => ({ value: a.action, label: a.label }))} className="field" />
          {spec && (
            <p className="mt-1 flex items-start gap-1 rounded-md bg-kn-neutral-soft px-2 py-1.5 text-fs-12 text-kn-text">
              <Info size={11} className="mt-[2px] shrink-0" /> {spec.help}
            </p>
          )}
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">
              Alasan berlabel (wajib)
            </label>
            <KNSelect data-testid="cb-decision-reason" value={reason} onValueChange={setReason}
              options={reasonOptions} className="field" placeholder="Pilih alasan" />
            <p className="mt-1 text-fs-12 text-kn-text-2">
              Keputusan atas uang harus berlabel supaya bisa dibaca auditor.
            </p>
          </div>
          <div>
            <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">
              Nominal {action === "deduct" ? "yang dipotong" : "selisih"} (Rp)
            </label>
            <MoneyInput testId="cb-decision-amount" className="input-field w-full" value={amount} disabled={action === "dispute"} onChange={(v) => setAmount(v)} />
            {action === "deduct" && (
              <p className="mt-1 text-fs-12 text-kn-warning-text">
                Sistem otomatis membuat potongan “Selisih 3-way match” berikut jurnalnya.
              </p>
            )}
          </div>
        </div>

        <div>
          <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">Catatan</label>
          <textarea data-testid="cb-decision-note" className="textarea w-full" rows={2}
            value={note} onChange={(e) => setNote(e.target.value)}
            placeholder="Mis. sudah dikonfirmasi lewat telepon dengan Bu Sri tanggal 12." />
        </div>

        {action === "dispute" && (
          <p className="rounded-md bg-kn-danger-soft px-2 py-1.5 text-fs-12 text-kn-danger-text">
            Kontrabon akan berpindah ke status <b>Sengketa</b> dan tertahan sampai supplier
            mengoreksi fakturnya. Setelah dikoreksi, kontrabon bisa diajukan ulang.
          </p>
        )}
      </div>
    </FormModal>
  );
}
