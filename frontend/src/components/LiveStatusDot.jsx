import { useLiveStatus } from "../hooks/useLive";

/**
 * LiveStatusDot — penanda koneksi "data seketika" di bilah atas (DS-T7, spec §5.6-6, §11-7).
 * Rancangan Des 2026: saat tersambung penanda tidak dipajang (hanya terbaca pembaca layar); yang tampak hanya bila putus.
 * "Langsung" saat tersambung; "Menyambung ulang…" (titik abu-abu) saat saluran putus dan layar memakai
 * polling cadangan; tidak merender apa pun saat saluran mati. Tidak berbunyi, tidak menghalangi; perubahan status
 * diumumkan sopan ke pembaca layar.
 */
const TAMPILAN = {
  live: { teks: "Langsung", titik: "bg-kn-success-solid" },
  connecting: { teks: "Menyambung ulang…", titik: "bg-kn-field-border" }, // ≥ 3:1 non-teks
};

export default function LiveStatusDot({ className = "" }) {
  const status = useLiveStatus();
  const t = TAMPILAN[status];
  if (!t) return null;
  return (
    <span
      className={status === "live" ? "sr-only" : `inline-flex items-center gap-1.5 whitespace-nowrap text-fs-12 text-kn-text-2 ${className}`}
      role="status"
      aria-live="polite"
      data-testid="live-status"
      data-status={status}
      title={status === "live" ? undefined : t.teks}
    >
      <span aria-hidden="true" className={`inline-block h-2 w-2 shrink-0 rounded-full ${t.titik}`} />
      <span className="live-teks">{t.teks}</span>
    </span>
  );
}
