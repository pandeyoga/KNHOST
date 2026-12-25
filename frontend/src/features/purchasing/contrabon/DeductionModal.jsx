/**
 * FASE G-7 · US5 — modal **POTONGAN TERSTRUKTUR**.
 *
 * Lima jenis potongan; yang menunjuk dokumen (retur beli & uang muka) hanya boleh
 * memilih dokumen yang MEMANG tersedia (dikirim backend lewat `prepare`), sehingga
 * layar tidak pernah menawarkan nota yang sudah terpakai. Potongan klaim makloon
 * sengaja TIDAK ada di daftar — nilainya sudah menempel di faktur (Fase D) dan
 * backend menolaknya dengan alasan.
 *
 * Fase 4 · R2 (L-03) — `.modal-card` buatan sendiri → `FormModal` baku (layar penuh 1 kolom di HP). Isian & testid
 * tetap; galat tetap di DALAM pop-up.
 */
import MoneyInput from "../../../components/MoneyInput";
import { useEffect, useMemo, useState } from "react";
import { Scissors, Info } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { moneyPost } from "../../../utils/moneyRequest";
import useIntentKey from "../../../hooks/useIntentKey";
import ErrorNotice from "../../../components/ErrorNotice";
import FormModal from "../../../components/FormModal";
import { KNSelect } from "../../../components/KNSelect";
import { diffMoney, formatCurrency, isMasked } from "../../../utils/formatters";
import { apiErrorText } from "../../../utils/apiError";
import { fmtDate } from "./contraBonApi";

export default function DeductionModal({ cb, meta, onClose, onSaved, onError }) {
  const kinds = meta?.deduction_kinds || [];
  const reasons = meta?.reasons || [];
  const [kind, setKind] = useState(kinds[0]?.kind || "purchase_return");
  const [refId, setRefId] = useState("");
  const [billId, setBillId] = useState("");
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const [credits, setCredits] = useState({ purchase_returns: [], supplier_advances: [] });
  const [saving, setSaving] = useState(false);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState("");
  // PK-12 — satu isi potongan = satu Idempotency-Key (klik ganda / kirim ulang = satu potongan).
  const intent = useIntentKey("cbded");

  const spec = useMemo(() => kinds.find((k) => k.kind === kind) || null, [kinds, kind]);

  // Dokumen potongan yang tersedia diambil dari `prepare` supaya daftarnya sama
  // dengan yang dipakai penjaga backend (INV-CB-04): satu nota hanya sekali pakai.
  useEffect(() => {
    let alive = true;
    (async () => {
      setLoading(true);
      try {
        const r = await axios.get(`${API}/contra-bons/prepare`, {
          params: { supplier_id: cb.supplier_id, entity_id: cb.entity_id, exclude_cb_id: cb.id },
        });
        if (alive) setCredits(r.data?.credits || { purchase_returns: [], supplier_advances: [] });
      } catch (e) {
        if (alive) setErr(apiErrorText(e));
      } finally { if (alive) setLoading(false); }
    })();
    return () => { alive = false; };
  }, [cb.supplier_id, cb.entity_id, cb.id]);

  const refOptions = useMemo(() => {
    const pool = kind === "purchase_return" ? credits.purchase_returns
      : kind === "supplier_advance" ? credits.supplier_advances : [];
    return pool.map((c) => ({
      value: c.ref_id,
      label: `${c.label} · sisa ${formatCurrency(c.amount)}${c.date ? ` · ${fmtDate(c.date)}` : ""}`,
    }));
  }, [kind, credits]);

  const picked = useMemo(() => {
    const pool = [...credits.purchase_returns, ...credits.supplier_advances];
    return pool.find((c) => c.ref_id === refId) || null;
  }, [credits, refId]);

  const billOptions = useMemo(() => (cb.bills || []).map((b) => ({
    value: b.bill_id,
    label: `${b.bill_number}${b.po_number ? ` · ${b.po_number}` : ""} · ${formatCurrency(b.applied_amount)}`,
  })), [cb.bills]);

  const reasonOptions = useMemo(
    () => reasons.map((r) => ({ value: r.code, label: r.label })), [reasons]);

  const sisa = diffMoney((cb.totals || {}).bills_total, (cb.totals || {}).deductions_total);
  const room = isMasked(sisa) ? sisa : Math.max(0, sisa);

  async function save() {
    setSaving(true); setErr("");
    try {
      const body = {
        kind,
        ref_id: spec?.needs_ref ? refId : "",
        bill_id: kind === "match_variance" ? billId : "",
        amount: amount === "" ? null : Number(amount),
        reason_code: reason,
        note: note.trim(),
      };
      const r = await intent.send(body, (k) => moneyPost(`${API}/contra-bons/${cb.id}/deductions`, body, k));
      onSaved(r.data);
    } catch (e) {
      setErr(apiErrorText(e));
      onError?.(e);
    } finally { setSaving(false); }
  }

  const blocked = saving
    || (spec?.needs_ref && !refId)
    || (kind === "match_variance" && !billId)
    || (spec?.reason_required && !reason)
    || (!spec?.needs_ref && (amount === "" || Number(amount) <= 0));

  return (
    <FormModal open onClose={onClose} title="Tambah potongan kontrabon" icon={Scissors} size="lg"
      subtitle={(
        <>
          {cb.number} · {cb.supplier_name} — sisa ruang potongan <b>{formatCurrency(room)}</b>{" "}
          (nilai bersih kontrabon tidak boleh negatif).
        </>
      )}
      testId="cb-deduction-modal" busy={saving}
      footer={(
        <div className="flex items-center justify-end gap-2">
          <button type="button" className="secondary-button" onClick={onClose} disabled={saving}>Batal</button>
          <button type="button" className="primary-button" data-testid="cb-deduction-save"
            disabled={blocked} onClick={save}>
            {saving ? "Menyimpan…" : "Tambah potongan"}
          </button>
        </div>
      )}>
      {err && (
        <ErrorNotice message={err} onDismiss={() => setErr("")} testId="cb-deduction-error" />
      )}

      <div className="space-y-3">
        <div>
          <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">Jenis potongan</label>
          <KNSelect data-testid="cb-deduction-kind" value={kind}
            onValueChange={(v) => { setKind(v); setRefId(""); setAmount(""); setReason(""); }}
            options={kinds.map((k) => ({ value: k.kind, label: k.label }))} className="field" />
          {spec && (
            <p className="mt-1 flex items-start gap-1 rounded-md bg-kn-neutral-soft px-2 py-1.5 text-fs-12 text-kn-text">
              <Info size={11} className="mt-[2px] shrink-0" /> {spec.help}
            </p>
          )}
          {spec && !spec.posts_gl && (
            <p className="mt-1 text-fs-12 text-kn-warning-text">
              Tidak dijurnal ulang — jurnalnya sudah lahir di dokumen sumbernya. Di sini ia
              diterapkan sebagai pelunasan non-kas pada faktur.
            </p>
          )}
        </div>

        {spec?.needs_ref && (
          <div>
            <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">
              Dokumen sumber (wajib)
            </label>
            {loading
              ? <p className="text-fs-12 text-kn-text-2">Memuat dokumen yang tersedia…</p>
              : refOptions.length === 0
                ? (
                  <p className="rounded-md bg-kn-warning-soft px-2 py-1.5 text-fs-12 text-kn-warning-text"
                    data-testid="cb-deduction-no-ref">
                    Tidak ada dokumen tersedia untuk jenis ini. Nota debit harus sudah disetujui
                    dengan konsekuensi potong hutang, dan uang muka belum terpakai di kontrabon lain.
                  </p>
                )
                : (
                  <KNSelect data-testid="cb-deduction-ref" value={refId} onValueChange={setRefId}
                    options={refOptions} className="field" placeholder="Pilih dokumen" />
                )}
            {picked && (
              <p className="mt-1 text-fs-12 text-kn-text-2">
                Sisa nilai dokumen {formatCurrency(picked.amount)} dari total{" "}
                {formatCurrency(picked.total_amount)}
                {picked.po_number ? ` · ${picked.po_number}` : ""}
                {picked.reason ? ` · ${picked.reason}` : ""}
              </p>
            )}
          </div>
        )}

        {kind === "match_variance" && (
          <div>
            <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">
              Tagihan yang selisihnya dipotong (wajib)
            </label>
            <KNSelect data-testid="cb-deduction-bill" value={billId} onValueChange={setBillId}
              options={billOptions} className="field" placeholder="Pilih tagihan" />
          </div>
        )}

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">
              Nominal potongan (Rp)
            </label>
            <MoneyInput testId="cb-deduction-amount" className="input-field w-full" value={amount} onChange={(v) => setAmount(v)} />
          </div>
          <div>
            <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">
              Alasan berlabel {spec?.reason_required ? "(wajib)" : "(otomatis bila dikosongkan)"}
            </label>
            <KNSelect data-testid="cb-deduction-reason" value={reason} onValueChange={setReason}
              options={reasonOptions} className="field" placeholder="Pilih alasan" />
          </div>
        </div>

        <div>
          <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">Catatan</label>
          <textarea data-testid="cb-deduction-note" className="textarea w-full" rows={2}
            value={note} onChange={(e) => setNote(e.target.value)}
            placeholder="Mis. kain cacat 3 roll sudah diambil kurir supplier tanggal 12." />
        </div>
      </div>
    </FormModal>
  );
}
