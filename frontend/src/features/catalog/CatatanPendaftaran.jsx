/** Catatan saat barang didaftarkan (berkas impor, batch, pemasok, ukuran yang belum diukur). Hanya dikirim server kepada yang boleh mengubah produk; tidak bisa diubah. */
export default function CatatanPendaftaran({ teks, testId, className = "" }) {
  return (
    <p className={`rounded-[10px] bg-[color:var(--kn-side)] px-3 py-2 text-fs-13 font-normal text-kn-text-2 ${className}`} data-testid={testId}>
      <b className="font-semibold text-kn-text">Catatan saat didaftarkan, tidak terlihat pelanggan dan sales:</b> {teks}
    </p>
  );
}
