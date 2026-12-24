/**
 * HasilPindai — pita hasil pindai terakhir: ikon, kalimat, dan warna (bukan warna saja).
 * `hasil` = `{ jenis, teks, rinci? }`; jenis: cocok (hijau) · ganda (sudah dipindai) · antre (tersimpan di HP) · gagal (merah).
 */
import { AlertTriangle, CheckCircle2, CloudUpload, Copy, Loader2 } from "lucide-react";

const BENTUK = {
  cocok: { Ikon: CheckCircle2, kelas: "bg-kn-success-soft text-kn-success-text" },
  ganda: { Ikon: Copy, kelas: "bg-kn-warning-soft text-kn-warning-text" },
  antre: { Ikon: CloudUpload, kelas: "bg-kn-warning-soft text-kn-warning-text" },
  gagal: { Ikon: AlertTriangle, kelas: "bg-kn-danger-soft text-kn-danger-text" },
};

export default function HasilPindai({ hasil, sibuk = false, testId = "hasil-pindai" }) {
  if (sibuk) {
    return <p className="flex min-h-touch items-center gap-2 rounded-xl bg-kn-neutral-soft px-3 text-fs-14 text-kn-text" role="status" data-testid={testId}>
      <Loader2 size={18} className="animate-spin" aria-hidden="true" /> Memeriksa…</p>;
  }
  const b = BENTUK[hasil?.jenis];
  if (!b) return null;
  return (
    <div className={`flex min-h-touch items-center gap-2 rounded-xl px-3 py-2 text-fs-14 ${b.kelas}`} role={hasil.jenis === "gagal" ? "alert" : "status"}
      data-testid={testId} data-jenis={hasil.jenis}>
      <b.Ikon size={20} className="shrink-0" aria-hidden="true" />
      <span className="min-w-0"><b>{hasil.teks}</b>{hasil.rinci ? <span className="block">{hasil.rinci}</span> : null}</span>
    </div>
  );
}
