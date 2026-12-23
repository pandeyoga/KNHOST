const LENCANA = {
  terverifikasi: ["Terverifikasi", "bg-[#E8F7EE] text-[#1E7B3F]"],
  menunggu: ["Menunggu verifikasi", "bg-[#FFF4DD] text-[#9A5B00]"],
  ditolak: ["Ditolak", "bg-[#FDECEA] text-[#B23B14]"],
};

/** Lencana verifikasi toko (kartu 360 dan pemilih): hijau / kuning / merah; status `belum` atau tak dikenal = tanpa lencana. */
export default function VerificationBadge({ status, className = "ml-1.5", testId = "verification-badge" }) {
  const l = LENCANA[status];
  if (!l) return null;
  return (
    <span data-testid={testId} className={`${className} whitespace-nowrap rounded-full px-1.5 py-0.5 text-[10px] font-semibold ${l[1]}`}>{l[0]}</span>
  );
}
