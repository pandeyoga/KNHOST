import { useState } from "react";
import { Clock, RefreshCw } from "lucide-react";
import { syncQueue } from "../../../utils/offlineQueue";
import DaftarAntrean, { useAntrean } from "../../mobile/antrean/DaftarAntrean";

/** Aksi/pesanan yang belum terkirim dari HP: lihat isinya, perbaiki, kirim lagi, atau hapus. */
export default function MobilePendingQueue() {
  const q = useAntrean();
  const [busy, setBusy] = useState(false);
  if (!q.length) return null;
  const kirim = async () => { setBusy(true); try { await syncQueue(); } finally { setBusy(false); } };
  return (
    <div className="m-card p-3 space-y-2" data-testid="m-pending-queue">
      <div className="flex flex-wrap items-center gap-2 text-fs-14 font-bold"><Clock size={16} className="text-kn-warning-text" /> {q.length} aksi belum terkirim
        {q.some((it) => !it.galat) && (
          <button type="button" className="ml-auto secondary-button btn-touch" disabled={busy || !navigator.onLine} onClick={kirim} data-testid="m-pending-sync"><RefreshCw size={16} className={busy ? "animate-spin" : ""} /> Kirim sekarang</button>
        )}
      </div>
      <DaftarAntrean q={q} />
    </div>
  );
}
