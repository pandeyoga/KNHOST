/**
 * customerReassign — satu jalur "Pindahkan / tetapkan sales penanggung jawab" (`POST /customers/{id}/reassign`,
 * izin `sales_force.assign`). Dipakai kartu pelanggan (`ReassignModal`) dan Meja Admin Sales (`AssignSalesDialog`,
 * Meja gelombang 2 Task 8) — teks & pilihan sales tujuan satu sumber.
 * PLG-T2 — server memakai pintu kepemilikan tunggal (`customer_ownership.pindah_pengelola`): alasan WAJIB ≥ 5 huruf
 * (400 `ALASAN_WAJIB`), jadi tombol simpan mati sampai alasannya cukup (`alasanCukup`) dengan petunjuk
 * `TEKS_ALASAN_WAJIB` (kalimat sama dengan server).
 */
import axios, { API } from "../../services/apiClient";

export const TEKS_PILIH_SALES = "Pilih sales tujuan.";
export const TEKS_GAGAL_PINDAH = "Gagal memindahkan pelanggan.";
export const TEKS_BERHASIL_PINDAH = "Pelanggan dipindahkan ke sales baru.";
export const CONTOH_ALASAN = "mis. wilayah sales berubah";
export const ALASAN_MIN_HURUF = 5;
export const TEKS_ALASAN_WAJIB = "Tulis alasan pindah (minimal 5 huruf).";

/** Jumlah huruf (angka, spasi, dan tanda baca tidak dihitung) — sama dengan pemeriksa server. */
export const hitungHuruf = (teks) => (String(teks || "").match(/\p{L}/gu) || []).length;

/** Alasan pindah cukup (≥ 5 huruf)? */
export const alasanCukup = (teks) => hitungHuruf(teks) >= ALASAN_MIN_HURUF;

/** Opsi dropdown sales tujuan: semua sales kecuali yang sedang menjabat. */
export const salesTujuanOptions = (salesUsers, assignedSalesId) =>
  (salesUsers || []).filter((s) => s.id !== assignedSalesId).map((s) => ({ value: s.id, label: s.name }));

/** Kirim penetapan; galat dilempar ke pemanggil. `to_entity_id` hanya dikirim bila PT pengelola ikut pindah. */
export async function reassignCustomer(customerId, { assigned_sales_id, reason, to_entity_id }) {
  const body = { assigned_sales_id, reason };
  if (to_entity_id) body.to_entity_id = to_entity_id;
  await axios.post(`${API}/customers/${customerId}/reassign`, body);
}
