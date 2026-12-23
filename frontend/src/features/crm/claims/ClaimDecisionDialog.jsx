import { useState } from "react";
import { Hand } from "lucide-react";
import FormModal from "../../../components/FormModal";
import { apiErrorText } from "../../../utils/apiError";
import { ALASAN_MIN_HURUF, alasanCukup, hitungHuruf } from "../customerReassign";
import { putuskanPermintaan } from "./claimsApi";

const KODE_BASI = ["KASUS_SUDAH_DIPUTUS", "TOKO_SUDAH_DIPEGANG"];
const PILIHAN = [{ key: "setujui", label: "Setujui" }, { key: "tolak", label: "Tolak" }];

/**
 * ClaimDecisionDialog — Admin Sales memutus permintaan pegang toko lepas (PLB-T8): Setujui · Tolak, alasan wajib
 * ≥ 5 huruf. `permintaan` = `{ id, customer_name, requested_by_name, reason }`. Sukses → `onDone(pesan)`; 409
 * `KASUS_SUDAH_DIPUTUS`/`TOKO_SUDAH_DIPEGANG` → galat tampil di pop-up dan `onStale()` memuat ulang meja.
 */
export default function ClaimDecisionDialog({ permintaan, onClose, onDone, onStale, testId = "claim-decision" }) {
  const [aksi, setAksi] = useState("setujui");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const alasanOk = alasanCukup(reason);

  const kirim = async () => {
    if (busy || !alasanOk) return;
    setBusy(true); setErr("");
    try {
      await putuskanPermintaan(permintaan.id, { aksi, reason: reason.trim() });
      onDone?.(`Permintaan pegang ${permintaan.customer_name || "toko"} ${aksi === "setujui" ? "disetujui" : "ditolak"}.`);
    } catch (e) {
      setErr(apiErrorText(e, "Keputusan belum tersimpan."));
      if (e?.response?.status === 409 && KODE_BASI.includes(e?.response?.data?.detail?.code)) onStale?.();
    } finally { setBusy(false); }
  };

  return (
    <FormModal open onClose={onClose} size="sm" icon={Hand} title="Putuskan permintaan pegang"
      subtitle={`${permintaan?.customer_name || ""} · diajukan ${permintaan?.requested_by_name || "-"}`}
      testId={testId} busy={busy} error={err} submitLabel={busy ? "Menyimpan…" : "Simpan keputusan"}
      submitDisabled={!alasanOk} onSubmit={kirim}>
      <div className="space-y-3">
        {permintaan?.reason && (
          <p data-testid={`${testId}-alasan-pengaju`} className="rounded-md bg-kn-surface-2 px-3 py-2 text-fs-12 text-kn-text-2">
            Alasan pengaju: {permintaan.reason}
          </p>
        )}
        <div role="radiogroup" aria-label="Keputusan" className="grid grid-cols-2 gap-2">
          {PILIHAN.map((a) => (
            <label key={a.key} className={`flex cursor-pointer items-center gap-2 rounded-md border px-3 py-2 text-fs-13 ${aksi === a.key ? "border-kn-primary bg-kn-primary-soft font-semibold" : "border-kn-divider"}`}>
              <input type="radio" name={`${testId}-aksi`} value={a.key} checked={aksi === a.key}
                data-testid={`claim-aksi-${a.key}`} onChange={() => setAksi(a.key)} onClick={() => setAksi(a.key)} />
              {a.label}
            </label>
          ))}
        </div>
        <div>
          <label className="mb-1 block text-fs-12 font-medium text-kn-text-2" htmlFor={`${testId}-reason`}>Alasan keputusan</label>
          <input id={`${testId}-reason`} data-testid={`${testId}-reason`} value={reason} className="field"
            placeholder="mis. wilayah sesuai" onChange={(e) => setReason(e.target.value)} />
          <p data-testid={`${testId}-reason-count`} className="mt-1 text-fs-12 text-kn-text-2">
            {Math.min(hitungHuruf(reason), ALASAN_MIN_HURUF)}/{ALASAN_MIN_HURUF} huruf
          </p>
        </div>
      </div>
    </FormModal>
  );
}
