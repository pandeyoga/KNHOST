/**
 * W2-REQ-02 — Tata kelola master: preview data legacy (tanpa mengubah data), eksekusi batch
 * dari usulan preview yang dicentang, dan rollback per batch. SKU tidak pernah diubah.
 */
import { useEffect, useState } from "react";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import { Kotak } from "../../components/Kotak";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";
import { askReason, REASON_MIN_LENGTH } from "../../services/confirmService";
import { BATCH_STATUS } from "./masterCleanupApi";

export const MasterGovernancePanel = () => {
  const [pv, setPv] = useState(null);
  const [batches, setBatches] = useState([]);
  const [picked, setPicked] = useState({});
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const load = async () => {
    setError("");
    try {
      const [a, b] = await Promise.all([axios.get(`${API}/master-governance/preview`), axios.get(`${API}/master-governance/batches`)]);
      setPv(a.data); setBatches(b.data || []); setPicked({});
    } catch (e) { setError(apiErrorText(e, "Usulan perapian gagal dimuat.")); }
  };
  useEffect(() => { load(); }, []);
  const key = (p) => `${p.product_id}:${p.field}`;
  const run = async (fn) => { setBusy(true); setError(""); try { await fn(); await load(); } catch (e) { setError(apiErrorText(e, "Perubahan gagal diproses.")); } finally { setBusy(false); } };
  const apply = () => run(() => axios.post(`${API}/master-governance/batches`, {
    preview_signature: pv.preview_signature, note,
    accepted: pv.proposals.filter((p) => picked[key(p)]).map((p) => ({ product_id: p.product_id, field: p.field })),
  }));
  // Fase 3 · P3 — dialog bawaan `prompt()` (INV-UI-06) → `askReason` (alasan wajib ≥5 huruf, sama dengan server).
  const rollback = async (b) => {
    const reason = await askReason({ title: `Batalkan perubahan ${b.id}?`, confirmLabel: "Batalkan perubahan", danger: true,
      reasonLabel: "Alasan pembatalan", reasonRequired: true, reasonMinLength: REASON_MIN_LENGTH, testId: "mg-rollback-dialog" });
    if (reason && reason.trim().length >= REASON_MIN_LENGTH) run(() => axios.post(`${API}/master-governance/batches/${b.id}/rollback`, { reason: reason.trim() }));
  };
  if (!pv) return <ErrorNotice message={error} onRetry={load} testId="mg-error" />;
  const nPicked = Object.values(picked).filter(Boolean).length;
  return (
    <Kotak testId="master-governance-panel" judul="Tata kelola master" kelasIsi="space-y-3 text-fs-13"
      bantuan={`Usulan perapian isi data produk yang belum mengikuti daftar baku. Tidak ada data yang berubah sebelum Anda menerapkannya. Standar penamaan: ${pv.policy.naming_standard}.`}>
      <p className="text-kn-text-2">{pv.product_count} produk diperiksa: {pv.missing.length} isian kosong, {pv.non_canonical.length} tidak sesuai daftar baku, {pv.conflicts.length} bertentangan, {pv.duplicate_candidates.length} kemungkinan ganda.</p>
      {pv.proposals.length > 0 && (
        <div data-testid="mg-proposals" className="space-y-1">
          {pv.proposals.map((p) => (
            <label key={key(p)} data-testid={`mg-proposal-${p.product_id}-${p.field}`} className="flex items-start gap-2 max-sm:min-h-touch">
              <input type="checkbox" className="mt-1" checked={!!picked[key(p)]} onChange={(e) => setPicked({ ...picked, [key(p)]: e.target.checked })} />
              <span className="min-w-0"><b>{p.sku}</b>, {p.field}: {p.from || "kosong"} menjadi <b>{p.to}</b><span className="block text-fs-12 text-kn-text-2">{p.reason}</span></span>
            </label>
          ))}
          <div className="flex flex-wrap items-end gap-2 pt-1">
            <label className="min-w-[200px] flex-1"><span className="field-label">Catatan perubahan</span>
              <input data-testid="mg-note" value={note} onChange={(e) => setNote(e.target.value)} className="field w-full" /></label>
            <Button testId="mg-apply" jenis="utama" disabled={busy || !nPicked} onClick={apply}>Terapkan {nPicked} perubahan</Button>
          </div>
        </div>
      )}
      {pv.conflicts.length > 0 && <p data-testid="mg-conflicts" className="text-kn-warning-text">Bertentangan, perlu diputuskan sendiri: {pv.conflicts.map((c) => `${c.sku} ${c.field} (${c.candidates.join(" atau ")})`).join("; ")}</p>}
      {pv.duplicate_candidates.length > 0 && <p data-testid="mg-duplicates">Kemungkinan ganda (isi datanya sama): {pv.duplicate_candidates.map((d) => d.products.map((x) => x.sku).join(" = ")).join("; ")}</p>}
      {batches.length > 0 && (
        <div data-testid="mg-batches">
          {batches.map((b) => (
            <div key={b.id} data-testid={`mg-batch-${b.id}`} className="flex flex-wrap items-center justify-between gap-2 border-t border-kn-divider py-2">
              <span>{[b.id, BATCH_STATUS[b.status] || b.status, `${b.changes.length} perubahan`, b.applied_by].filter(Boolean).join(", ")}</span>
              {b.status === "applied" && <Button kecil testId={`mg-rollback-${b.id}`} disabled={busy} onClick={() => rollback(b)}>Batalkan</Button>}
            </div>
          ))}
        </div>
      )}
      <ErrorNotice message={error} onDismiss={() => setError("")} testId="mg-error" />
    </Kotak>
  );
};
