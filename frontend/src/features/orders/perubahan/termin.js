/**
 * PK-38 (FX-16) — arah termin sama dengan server (`so_override_service.lebih_longgar`): persen wajib bayar sebelum kirim turun,
 * atau sama dan hari tempo bertambah. Termin tak dikenal = 0 % / 0 hari.
 */
const bentuk = (t) => ({ dp: Number(t?.dp_percent) || 0, hari: Number(t?.net_days) || 0 });
export function terminLebihLonggar(lama, baru) {
  const a = bentuk(lama); const b = bentuk(baru);
  return b.dp < a.dp || (b.dp === a.dp && b.hari > a.hari);
}
export const PETUNJUK_TERMIN_MATI = "Butuh akses pengecualian kirim sebelum bayar";
export const PERINGATAN_TERMIN_LONGGAR = "Termin ini lebih longgar. Pesanan bisa dikirim sebelum dibayar; perubahan dicatat atas nama Anda.";
