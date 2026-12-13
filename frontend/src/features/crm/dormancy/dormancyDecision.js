/**
 * dormancyDecision — logika murni keputusan kasus toko tanpa belanja (PLB-T6, spec §6.5): daftar aksi, teks dampak,
 * tanggal `keep_until` (sama dengan server: hari ini + batas hari kalender) dan panggilan `POST …/decide`.
 */
import axios, { API } from "../../../services/apiClient";

export const AKSI_KASUS = [
  { key: "pertahankan", label: "Pertahankan" },
  { key: "pindah_sales", label: "Pindah sales" },
  { key: "pindah_pt", label: "Pindah PT" },
  { key: "lepas", label: "Lepas" },
];

/** Tanggal buku WIB hari ini (`YYYY-MM-DD`). */
export function hariIniWib(now = new Date()) {
  return new Date(now.getTime() + 7 * 3600 * 1000).toISOString().slice(0, 10);
}

/** `hariIni` + `batas` hari kalender, `YYYY-MM-DD` (aritmetika UTC murni, tanpa pergeseran zona). */
export function keepUntil(hariIni, batas) {
  const [y, m, d] = String(hariIni).slice(0, 10).split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d + Number(batas || 0))).toISOString().slice(0, 10);
}

/** Teks dampak yang tampil di bawah pilihan (kalimat persis rancangan). */
export function teksDampak(aksi, { sales = "", keepUntil: sampai = "" } = {}) {
  if (aksi === "pertahankan") return `Toko tetap dipegang ${sales}. Toko muncul lagi bila sampai ${sampai} belum belanja.`;
  if (aksi === "pindah_sales" || aksi === "pindah_pt") return `Angka lama (komisi, capaian, piutang pesanan lama) tetap milik ${sales}.`;
  if (aksi === "lepas") return "Toko masuk antrean Pelanggan tanpa sales.";
  return "";
}

/** Kirim keputusan; galat dilempar ke pemanggil (`apiErrorText`). */
export async function putuskanKasus(caseId, { aksi, reason, to_sales_id = "", to_entity_id = "" }) {
  const r = await axios.post(`${API}/customer-dormancy-cases/${caseId}/decide`, { aksi, reason, to_sales_id, to_entity_id });
  return r?.data;
}
