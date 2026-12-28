/**
 * markReminded — "Tandai sudah diingatkan / Catat sudah ditagih" (`POST /collection-reminders/mark`, izin `order.update`).
 * Satu jalur untuk Reminder Penagihan (web & HP) dan Meja Keuangan (Meja gelombang 2, Task 7).
 * row: { customer_id, order_id, order_number }; `note` = hasil pembicaraannya, boleh kosong. Galat dilempar ke pemanggil.
 */
import axios, { API } from "../../services/apiClient";

export async function markReminded({ customer_id, order_id, order_number, note = "" }) {
  await axios.post(`${API}/collection-reminders/mark`, {
    customer_id, order_id, note: note.trim() || `Pengingat penagihan ${order_number}`,
  });
}

/** G2-B putaran 1 (b2-I3, O1-6) — baris pesanan bersama tempat pelaku co-sales: melihat, tidak menagih. */
export const TEKS_CO_SALES = "Anda co-sales · ditagih sales penanggung jawab";
