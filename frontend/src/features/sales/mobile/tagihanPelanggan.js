// G1-C — tagihan terbuka seorang pelanggan di HP: angka dan penggolongannya dari server (`GET /customers/{id}/360`),
// bukan "total pesanan − bayar" yang dihitung di layar (dulu pesanan batal ikut terhitung "Belum lunas").
import { diffMoney, isMasked } from "../../../utils/formatters";

/** Sisa satu pesanan: `outstanding` server; jawaban lama tanpa kolom itu → total − bayar. */
export const sisaPesanan = (o) => o.outstanding ?? diffMoney(o.grand_total || o.total_amount || 0, o.paid || 0);

// Nominal tersamar ("••••") tidak bisa dibandingkan → server mengirim penanda `is_open`; tanpa itu dibaca dari status bayar.
const terbuka = (o) => {
  if (o.is_open !== undefined) return Boolean(o.is_open);
  const s = sisaPesanan(o);
  return isMasked(s) ? o.payment_status !== "paid" : s > 0.01;
};

/** Riwayat pesanan → `{ piutang, tunai }` yang masih bersisa. Pesanan tunai bukan piutang, tetapi tetap perlu dibayar. */
export function pisahTagihan(rows) {
  const buka = (rows || []).filter(terbuka);
  return { piutang: buka.filter((o) => o.is_receivable !== false), tunai: buka.filter((o) => o.is_receivable === false) };
}
