/**
 * Pola kode produk di layar. Hanya ditulis di sini (cermin `backend/services/kode_produk_service.py`; penjaga INV-VP-01).
 *
 * artikel           KF-WV26000001                 (VP-1, 28 Des 2026: asal dan pemasok pindah ke variannya)
 * artikel lama      KF-WV26000001-L-ABC           (juga tersamar `KF-WV26000001-•-•••` untuk yang tidak boleh melihat pemasok)
 * varian            KF-WV26000001-L-ABC-002-B     (tidak berubah; kode lama tanpa akhiran mutu dibaca A)
 */
const PENDEK = "[A-Z]{2}-[A-Z]{2}\\d{8}";
const PEMASOK = "-(?:[LI]|•)-(?:[A-Z0-9]{3}|•••)";

export const ARTIKEL_RE = new RegExp(`^${PENDEK}(?:${PEMASOK})?$`);
export const ARTIKEL_PENDEK_RE = new RegExp(`^${PENDEK}$`);
/** Kelompok 1 = nomor warna, 2 = mutu; artikel (tanpa keduanya) juga cocok. */
export const VARIAN_RE = new RegExp(`^${PENDEK}-[LI]-[A-Z0-9]{3}(?:-(\\d{3})(?:-([A-Z0-9]{1,3}))?)?$`);

const BERPEMASOK_RE = new RegExp(`^${PENDEK}-[LI]-([A-Z0-9]{3})$`);
/** Kode pemasok di kode artikel ("GST"); "" bila kodenya pendek, lama, atau tersamar. */
export const kodePemasokDariKode = (artikel) => (BERPEMASOK_RE.exec(String(artikel || "")) || [])[1] || "";

/** Nomor warna di kode varian milik artikel berkode `artikel` (panjang atau pendek); 0 = bukan. */
export function nomorWarnaDariKode(artikel, sku) {
  const ekor = String(sku || "").slice(String(artikel || "").length);
  const m = ekor.match(new RegExp(`^${ARTIKEL_PENDEK_RE.test(String(artikel || "")) ? PEMASOK : ""}-(\\d{3})(?:-|$)`));
  return m ? Number(m[1]) : 0;
}
