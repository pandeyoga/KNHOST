import { useEffect, useState } from "react";
import { AlertTriangle, WifiOff, RefreshCw, CheckCircle2, CloudUpload } from "lucide-react";
import FormModal from "../../components/FormModal";
import { bentrok, results, subscribe, syncQueue, clearResults, milikSaya } from "../../utils/offlineQueue";
import DaftarAntrean, { useAntrean } from "./antrean/DaftarAntrean";
import { jawabanLabel, mintaLantai } from "./antrean/isianAntrean";

/** Banner antrean kirim (HP dan komputer): jumlah aksi menunggu / perlu diperbaiki, tombol kirim, dan daftarnya.
 *  Kepala bertanda "perlu diperbaiki" tidak bisa ditutup sebelum butirnya dikirim lagi atau dihapus. */
export default function OfflineBanner() {
  const [online, setOnline] = useState(navigator.onLine);
  const q = useAntrean();
  const [rs, setRs] = useState(results());
  const [busy, setBusy] = useState(false);
  const [lihat, setLihat] = useState(false);
  useEffect(() => {
    const un = subscribe(() => setRs(results()));
    const on = () => setOnline(true); const off = () => setOnline(false);
    window.addEventListener("online", on); window.addEventListener("offline", off);
    if (navigator.onLine && q.length) syncQueue();
    return () => { un(); window.removeEventListener("online", on); window.removeEventListener("offline", off); };
  }, []);
  const sync = async () => { setBusy(true); try { await syncQueue(); } finally { setBusy(false); } };
  const macet = q.filter((it) => it.galat && milikSaya(it)).length;
  const ulang = q.filter((it) => bentrok(it) && milikSaya(it)).length;
  const tanya = q.filter((it) => (jawabanLabel(it).length || mintaLantai(it)) && milikSaya(it)).length;
  const rusak = macet - ulang - tanya;
  const antre = q.length - macet;
  if (online && !q.length && !rs.length) return null;
  const judul = [ulang > 0 && `${ulang} aksi perlu diperiksa ulang`, tanya > 0 && `${tanya} aksi perlu dijawab`, rusak > 0 && `${rusak} aksi perlu diperbaiki`, antre > 0 && (online ? `${antre} aksi menunggu dikirim` : `${antre} aksi tersimpan di perangkat ini`)]
    .filter(Boolean).join(" · ");
  return (
    <div className={`pita-antrean rounded-xl border p-3 text-fs-14 ${online && !macet ? "border-kn-divider bg-kn-action-soft" : "border-kn-field-border bg-kn-danger-soft"}`} data-testid="mw-offline-banner">
      <div className="flex flex-wrap items-center gap-2 font-semibold">
        {macet ? <AlertTriangle size={16} className="text-kn-danger-text" /> : online ? <CloudUpload size={16} /> : <WifiOff size={16} />}
        <span className="min-w-0 flex-1" data-testid="mw-offline-status">{online ? "" : "Offline · "}{judul || (online ? "Semua aksi terkirim" : "aksi akan disimpan di perangkat ini")}</span>
        {q.length > 0 && <button type="button" className="secondary-button btn-touch" onClick={() => setLihat(true)} data-testid="mw-offline-lihat">Lihat</button>}
        {online && antre > 0 && <button type="button" className="secondary-button btn-touch" disabled={busy} onClick={sync} data-testid="mw-offline-sync"><RefreshCw size={16} className={busy ? "animate-spin" : ""} /> Kirim</button>}
        {!q.length && rs.length > 0 && <button type="button" className="ghost-button btn-touch underline" onClick={clearResults} data-testid="mw-offline-clear">Tutup</button>}
      </div>
      {!online && <p className="mt-1 kn-hp-support">Aksi tetap bisa dilakukan; dikirim otomatis saat sinyal kembali, tanpa dobel.</p>}
      {rs.length > 0 && (
        <ul className="mt-2 space-y-1" data-testid="mw-offline-results">
          {rs.slice(0, 5).map((r) => (
            <li key={r.key + r.at} className="flex items-start gap-1.5 text-fs-14" data-testid={`mw-offline-result-${r.ok ? "ok" : "fail"}`}>
              {r.ok ? <CheckCircle2 size={14} className="mt-0.5 shrink-0 text-kn-success-text" /> : <AlertTriangle size={14} className="mt-0.5 shrink-0 text-kn-danger-text" />}
              <span><b>{r.label}</b>: {r.ok ? (r.replay ? "sudah tercatat sebelumnya (tidak dobel)" : "berhasil") : `ditolak (${r.status}): ${r.detail}`}</span>
            </li>
          ))}
        </ul>
      )}
      {lihat && q.length > 0 && (
        <FormModal open onClose={() => setLihat(false)} size="md" icon={CloudUpload} title="Aksi belum terkirim" testId="antrean-modal"
          subtitle="Tersimpan di perangkat ini sampai berhasil dikirim atau Anda hapus.">
          <DaftarAntrean q={q} />
        </FormModal>
      )}
    </div>
  );
}
