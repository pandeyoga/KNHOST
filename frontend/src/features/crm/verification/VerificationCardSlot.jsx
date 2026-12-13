import { useEffect, useState } from "react";
import { Camera } from "lucide-react";
import VerificationBadge from "./VerificationBadge";
import { VerificationSendDialog } from "./VerificationCapture";
import { bacaVerifikasi } from "./verificationApi";

/**
 * VerificationCardSlot — kepala kartu 360 (PLB-T10): lencana verifikasi + tombol `Kirim foto toko` (hanya bila boleh
 * mengubah toko dan statusnya belum / ditolak). Tanpa akses baca (403) atau galat → tidak tampil apa-apa.
 */
export default function VerificationCardSlot({ customerId, entityId = "", canSend = false, onSent }) {
  const [status, setStatus] = useState(null);
  const [buka, setBuka] = useState(false);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let hidup = true;
    if (customerId) {
      bacaVerifikasi(customerId).then((m) => { if (hidup) setStatus(m?.status || "belum"); })
        .catch(() => { if (hidup) setStatus(null); });
    }
    return () => { hidup = false; };
  }, [customerId, tick]);
  if (status === null) return null;
  return (
    <>
      <VerificationBadge status={status} testId="customer-360-verification" className="" />
      {canSend && (status === "belum" || status === "ditolak") && (
        <button type="button" data-testid="customer-360-send-photo" className="secondary-button btn-sm whitespace-nowrap" onClick={() => setBuka(true)}>
          <Camera size={13} /> Kirim foto toko
        </button>
      )}
      {buka && (
        <VerificationSendDialog customerId={customerId} entityId={entityId} onClose={() => setBuka(false)}
          onDone={(msg) => { setBuka(false); setTick((t) => t + 1); onSent?.(msg); }} />
      )}
    </>
  );
}
