import { useState } from "react";
import { Hand } from "lucide-react";
import FormModal from "../../../components/FormModal";
import { apiErrorText } from "../../../utils/apiError";
import { ALASAN_MIN_HURUF, alasanCukup, hitungHuruf } from "../customerReassign";
import { ajukanPegang } from "./claimsApi";

/**
 * ClaimRequestDialog — sales mengajukan diri memegang toko lepas (PLB-T8, spec §5.6). `toko` = `{ id, name }`.
 * Alasan wajib ≥ 5 huruf (penghitung, sama dengan server). Galat (mis. 409 `PERMINTAAN_PEGANG_ADA`) tampil di dalam
 * pop-up; sukses → `onDone(pesan)`. Pada 409 `PERMINTAAN_PEGANG_ADA`/`TOKO_SUDAH_DIPEGANG` `onStale()` dipanggil agar
 * daftar pemilih dimuat ulang.
 */
export default function ClaimRequestDialog({ toko, onClose, onDone, onStale, testId = "claim-request" }) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const alasanOk = alasanCukup(reason);

  const kirim = async () => {
    if (busy || !alasanOk) return;
    setBusy(true); setErr("");
    try {
      await ajukanPegang(toko.id, reason.trim());
      onDone?.(`Permintaan pegang ${toko.name || "toko"} dikirim. Tunggu keputusan Admin Sales/manajer.`);
    } catch (e) {
      setErr(apiErrorText(e, "Permintaan pegang belum terkirim."));
      if (e?.response?.status === 409) onStale?.();
    } finally { setBusy(false); }
  };

  return (
    <FormModal open onClose={onClose} size="sm" icon={Hand} title="Ajukan pegang toko" subtitle={toko?.name || ""}
      testId={testId} busy={busy} error={err} submitLabel={busy ? "Mengirim…" : "Kirim permintaan"}
      submitDisabled={!alasanOk} onSubmit={kirim}>
      <div className="space-y-2">
        <p className="rounded-md bg-kn-surface-2 px-3 py-2 text-fs-12 text-kn-text-2">
          Toko ini belum dipegang sales. Admin Sales/manajer akan memutuskan permintaan Anda.
        </p>
        <label className="block text-fs-12 font-medium text-kn-text-2" htmlFor={`${testId}-reason`}>Alasan ingin memegang toko ini</label>
        <input id={`${testId}-reason`} data-testid={`${testId}-reason`} value={reason} className="field"
          placeholder="mis. toko dekat wilayah saya" onChange={(e) => setReason(e.target.value)} />
        <p data-testid={`${testId}-reason-count`} className="text-fs-12 text-kn-text-2">
          {Math.min(hitungHuruf(reason), ALASAN_MIN_HURUF)}/{ALASAN_MIN_HURUF} huruf
        </p>
      </div>
    </FormModal>
  );
}
