/**
 * perubahanUang — SATU pemberitahuan "data berubah" sesudah uang tersimpan (P1-E, K-3).
 *
 * Tiap jawaban berhasil dari pintu tulis uang (bayar pemasok, kwitansi, kas, uang muka, selisih, nota) mengirim sinyal muat
 * ulang yang sama dengan `MUAT_ULANG_EVENT`: daftar berhalaman, meja, kartu pemasok, dan kartu pelanggan yang sedang tampil
 * memuat ulang datanya diam-diam. Dulu tiap layar menyegarkan bagiannya sendiri, jadi ada angka yang tertinggal: kartu
 * pemasok menulis sisa hutang baru di atas dan sisa lama di bawahnya. Beberapa simpanan beruntun (bayar banyak tagihan)
 * digabung menjadi satu muat ulang. Isian yang sedang diketik tidak tersentuh.
 */
import { kirimMuatUlang } from "../utils/refreshSignal";

/** Kelompok alamat yang menulis uang, hutang, atau piutang. */
export const PINTU_UANG = ["amendments", "ap-payments", "ar", "ar-receipts", "bank-accounts", "bank-reconciliation", "bank-statement-lines",
  "cash-advance-settlements", "cash-advances", "cash-counts", "cash-deposits", "cash-out-requests", "cash-transactions", "contra-bons",
  "credit-notes", "customer-claims", "expense-bills", "finance", "finance-cases", "gl", "interco", "landed-costs", "payment-plans",
  "payment-reports", "payment-variances", "penalties", "penghapusan", "purchase-returns", "recurring-bills", "sales-returns", "store-credit",
  "supplier-prepayments", "tax-invoices", "uang-muka-pemasok", "vendor-bills"];
const POLA = new RegExp(`/api/(${PINTU_UANG.join("|")})(/|\\?|$)`);
const POLA_CUSTOMER = /\/api\/customers\/[^/]+\/(payment-reports|deposit|credit)/;
/** Kiriman yang hanya membaca (pratinjau, periksa). */
const BACA = /\/(preview|precheck|check|search|export|simulate)(\?|$)/;
const TULIS = ["post", "put", "patch", "delete"];
export const JEDA_GABUNG_MS = 300;

export const mengubahUang = (method, url) => {
  const u = String(url || "");
  return TULIS.includes(String(method || "").toLowerCase()) && !BACA.test(u) && (POLA.test(u) || POLA_CUSTOMER.test(u));
};

let jam = null;
export function kabariUangBerubah() {
  if (jam !== null || typeof window === "undefined") return;
  jam = window.setTimeout(() => { jam = null; kirimMuatUlang(); }, JEDA_GABUNG_MS);
}

/** Dipasang sekali di `apiClient`: jawaban berhasil dari pintu uang → satu sinyal. */
export function pasangKabarUang(axios) {
  axios.interceptors.response.use((res) => {
    if (mengubahUang(res?.config?.method, res?.config?.url)) kabariUangBerubah();
    return res;
  });
}
