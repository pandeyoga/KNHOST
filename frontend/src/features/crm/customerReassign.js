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

/** Label jenis baris riwayat pemegang (`GET /customers/{id}/owner-history`, field `kind`). */
export const LABEL_JENIS_PEMEGANG = {
  buat: "Dibuat", pindah_sales: "Pindah sales", pindah_pt: "Pindah PT", lepas: "Dilepas",
  ambil: "Diambil (permintaan pegang)", impor: "Impor", lead: "Dari prospek", isi_awal: "Data awal",
};

/** Teks dampak (KP-5). Pindah sales selalu tampil; pindah PT menambah kalimat PT. */
export const teksDampakSales = (salesLama) =>
  `Angka lama (komisi, capaian, piutang pesanan lama) tetap milik ${salesLama || "sales lama"}.`;
export const teksDampakPt = (ptTujuan, ptAsal) =>
  `Pesanan baru hanya bisa dibuat di ${ptTujuan}. Plafon kredit dan harga khusus mulai dari bawaan ${ptTujuan} (ajukan baru). `
  + `Piutang dan pesanan lama tetap tercatat di ${ptAsal}.`;

/** Opsi dropdown sales tujuan: semua sales kecuali yang sedang menjabat. */
export const salesTujuanOptions = (salesUsers, assignedSalesId) =>
  (salesUsers || []).filter((s) => s.id !== assignedSalesId).map((s) => ({ value: s.id, label: s.name }));

/** Kirim penetapan; galat dilempar ke pemanggil. `to_entity_id` hanya dikirim bila PT pengelola ikut pindah. */
export async function reassignCustomer(customerId, { assigned_sales_id, reason, to_entity_id }) {
  const body = { assigned_sales_id, reason };
  if (to_entity_id) body.to_entity_id = to_entity_id;
  await axios.post(`${API}/customers/${customerId}/reassign`, body);
}
