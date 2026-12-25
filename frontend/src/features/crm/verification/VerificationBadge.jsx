const LENCANA = {
  terverifikasi: ["Terverifikasi", "bg-kn-success-soft text-kn-success-text"],
  menunggu: ["Menunggu verifikasi", "bg-kn-warning-soft text-kn-warning-text"],
  ditolak: ["Ditolak", "bg-kn-danger-soft text-kn-danger-text"],
};

/** Lencana verifikasi toko (kartu 360 dan pemilih): hijau / kuning / merah; status `belum` atau tak dikenal = tanpa lencana. */
export default function VerificationBadge({ status, className = "ml-1.5", testId = "verification-badge" }) {
  const l = LENCANA[status];
  if (!l) return null;
  return (
    <span data-testid={testId} className={`${className} whitespace-nowrap rounded-full px-1.5 py-0.5 text-fs-12 font-semibold ${l[1]}`}>{l[0]}</span>
  );
}
