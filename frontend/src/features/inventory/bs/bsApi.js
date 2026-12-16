/**
 * bsApi (BSK-T9) — semua panggilan layar Barang BS (barang sortir) di satu tempat. Galat server berbentuk
 * `detail: {code, message}`; layar menampilkannya lewat `apiErrorText` (teks baku spec §14).
 */
import axios, { API } from "../../../services/apiClient";

/** Saringan baku (label persis spec §13). Kunci `""` = tanpa saringan. */
export const BENTUK_OPSI = [
  { key: "", label: "Semua bentuk" },
  { key: "roll", label: "Roll" },
  { key: "karung", label: "Karung" },
];
export const KEADAAN_OPSI = [
  { key: "", label: "Semua keadaan" },
  { key: "tersedia", label: "Tersedia" },
  { key: "dipesan", label: "Dipesan" },
  { key: "menunggu_hapus", label: "Menunggu hapus" },
  { key: "klaim", label: "Diklaim ke pemasok" },
  { key: "bernilai", label: "Masih bernilai" },
];
export const KEADAAN_LABEL = Object.fromEntries(KEADAAN_OPSI.filter((o) => o.key).map((o) => [o.key, o.label]));
KEADAAN_LABEL.lainnya = "Lainnya";

export const STOK_ENDPOINT = "/bs/stok";

export async function daftarJenis() {
  const r = await axios.get(`${API}/bs/jenis`);
  return Array.isArray(r.data) ? r.data : [];
}

/** SPK makloon PT ini yang belum dibatalkan (pemilih "Dari SPK makloon"). */
export async function daftarSpk(entityId) {
  const params = { limit: 500 };
  if (entityId && entityId !== "all") params.entity_id = entityId;
  const r = await axios.get(`${API}/makloon-orders`, { params });
  return (Array.isArray(r.data) ? r.data : []).filter((s) => s && s.status !== "cancelled");
}

export async function daftarGudang() {
  const r = await axios.get(`${API}/warehouses`);
  return Array.isArray(r.data) ? r.data : [];
}

export async function terimaKarung(body) {
  return (await axios.post(`${API}/bs/karung`, body)).data;
}

export async function turunkanKeBs(body) {
  return (await axios.post(`${API}/bs/turunkan`, body)).data;
}

export async function turunkanNilai(body) {
  return (await axios.post(`${API}/bs/turunkan-nilai`, body)).data;
}

/** Pindai / ketik nomor roll → dokumen roll (tanpa mencatat jejak pindai). */
export async function cariRoll(kode) {
  const r = await axios.get(`${API}/rfid/lookup`, { params: { code: String(kode || "").trim(), record: false } });
  return r.data;
}

/** Antrean printer label gudang untuk roll/karung terpilih. */
export async function cetakLabel(rollIds, source = "stok_bs") {
  const r = await axios.post(`${API}/rfid/print-jobs`, { roll_ids: rollIds, kind: "qr_label", source });
  return r.data;
}
