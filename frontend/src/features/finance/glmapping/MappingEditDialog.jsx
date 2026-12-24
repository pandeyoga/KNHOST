import { useEffect, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import FormModal from "../../../components/FormModal";
import KNSelect from "../../../components/KNSelect";
import useIntentKey from "../../../hooks/useIntentKey";
import { apiErrorText } from "../../../utils/apiError";
import { moneyPost, moneyPut } from "../../../utils/moneyRequest";

// GL-08 — Finance/Admin mengubah langsung (tanpa persetujuan kedua), alasan wajib, berlaku ke jurnal baru.
export function MappingEditDialog({ row, entityId, scopeLabel, onClose, onSaved }) {
  const [cands, setCands] = useState(null);   // null = sedang dimuat
  const [code, setCode] = useState(row.account_code);
  const [reason, setReason] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  // PK-12 — tulis ke /api/gl/ ber-Idempotency-Key; satu kunci per aksi (simpan / kembali ke bawaan).
  const saveIntent = useIntentKey("glmap");
  const resetIntent = useIntentKey("glmapr");
  useEffect(() => {
    axios.get(`${API}/gl/account-mappings/${row.key}/candidates`, { params: entityId ? { entity_id: entityId } : {} })
      .then((r) => setCands(r.data || [])).catch(() => setCands([]));
  }, [row.key, entityId]);
  const canReset = (entityId && row.source === "entity") || (!entityId && row.source === "global");
  const run = async (fn) => {
    setBusy(true); setErr("");
    try { await fn(); onSaved(); } catch (e) { setErr(apiErrorText(e, "Gagal menyimpan akun.")); } finally { setBusy(false); }
  };
  const save = () => run(() => {
    const body = { account_code: code, entity_id: entityId || "", reason };
    return saveIntent.send({ id: row.key, ...body }, (k) => moneyPut(`${API}/gl/account-mappings/${row.key}`, body, k));
  });
  const reset = () => run(() => {
    const body = { entity_id: entityId || "", reason };
    return resetIntent.send({ id: row.key, aksi: "reset", ...body },
      (k) => moneyPost(`${API}/gl/account-mappings/${row.key}/reset`, body, k));
  });
  return (
    <FormModal open onClose={onClose} size="md" title={`Akun untuk ${row.label}`} subtitle={`Berlaku untuk ${scopeLabel}`} testId="glmap-edit-modal"
      busy={busy} error={err}
      footer={({ tutup }) => (
        <>
          {canReset ? <Button testId="glmap-edit-reset" disabled={busy || reason.trim().length < 5} onClick={reset}>{entityId ? "Ikuti semua PT" : "Kembali ke bawaan"}</Button> : null}
          <span className="ml-auto flex gap-2">
            <Button testId="glmap-edit-cancel" disabled={busy} onClick={tutup}>Batal</Button>
            <Button jenis="utama" testId="glmap-edit-save" sibuk={busy} disabled={!code || reason.trim().length < 5} onClick={save}>Simpan</Button>
          </span>
        </>
      )}>
      <div className="grid gap-3">
        <label className="grid gap-1"><span className="form-label">Akun <span className="text-kn-danger-text">*</span></span>
          <KNSelect searchable data-testid="glmap-edit-account" className="field" value={code} onValueChange={setCode}
            options={(cands || []).map((a) => ({ value: a.code, label: `${a.name} (${a.code})` }))} placeholder="Cari nama atau kode akun" />
          <span className="text-fs-12 text-kn-text-2">Hanya akun berjenis {row.allowed_type_labels.join(" atau ")} yang aktif.</span>
        </label>
        {/* UAT 24 Okt (audit UI tahap 2) — G1-08: daftar kandidat kosong dijelaskan, bukan sekadar "Tidak ada hasil". */}
        {cands && cands.length === 0 && (
          <p className="text-fs-13 text-kn-danger-text" data-testid="glmap-edit-no-cands">
            Belum ada akun berjenis {row.allowed_type_labels.join(" atau ")} yang aktif. Tambahkan atau aktifkan dulu akunnya di Bagan Akun.
          </p>
        )}
        <label className="grid gap-1"><span className="form-label">Alasan perubahan <span className="text-kn-danger-text">*</span></span>
          <textarea data-testid="glmap-edit-reason" className="field min-h-[72px]" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Paling sedikit 5 huruf" />
        </label>
        <p className="text-fs-13 text-kn-text-2" data-testid="glmap-edit-warning">Berlaku untuk jurnal baru. Jurnal lama tidak berubah.</p>
      </div>
    </FormModal>
  );
}
