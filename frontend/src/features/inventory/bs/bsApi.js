/**
 * bsApi (BSK-T9) — semua panggilan layar Barang BS (barang sortir) di satu tempat. Galat server berbentuk
 * `detail: {code, message}`; layar menampilkannya lewat `apiErrorText` (teks baku spec §14).
 */
import axios, { API } from "../../../services/apiClient";
import { withKey } from "../../../utils/moneyRequest";   // G1-F — kunci isian ikut sebagai header: putar ulang dikenali layar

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
  return (await axios.post(`${API}/bs/karung`, body, withKey({}, body.kunci))).data;
}

export async function turunkanKeBs(body) {
  return (await axios.post(`${API}/bs/turunkan`, body, withKey({}, body.kunci))).data;
}

export async function turunkanNilai(body) {
  return (await axios.post(`${API}/bs/turunkan-nilai`, body, withKey({}, body.kunci))).data;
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

// ── BSK-T11 — Jual BS (Pesanan BS) dan Penghapusan ───────────────────────────────────────────────────────────────
export const HAPUS_ENDPOINT = "/bs/penghapusan";
export const HAPUS_STATUS_OPSI = [
  { key: "menunggu", label: "Menunggu" },
  { key: "disetujui", label: "Disetujui" },
  { key: "ditolak", label: "Ditolak" },
  { key: "selesai", label: "Selesai" },
];
export const HAPUS_STATUS_LABEL = Object.fromEntries(HAPUS_STATUS_OPSI.map((o) => [o.key, o.label]));

/** Harga jual BS efektif per produk untuk pelanggan ini (`order.create`): `{harga: {product_id: {harga, satuan, kosong}}}`. */
export async function hargaBs(customerId, productIds, entityId = "") {
  const params = { customer_id: customerId, product_ids: productIds.join(",") };
  if (entityId && entityId !== "all") params.entity_id = entityId;
  return (await axios.get(`${API}/bs/harga`, { params })).data;
}

/** Pesanan BS = `POST /sales-orders` (`quality_class: "bs"`); `Idempotency-Key` = niat dari layar (sama dengan checkout). */
export async function buatPesananBs(payload, kunci) {
  return (await axios.post(`${API}/sales-orders`, payload, { headers: { "Idempotency-Key": kunci } })).data;
}

export async function ajukanHapus(body) {
  return (await axios.post(`${API}/bs/penghapusan`, body, withKey({}, body.kunci))).data;
}

export async function rincianHapus(id) {
  return (await axios.get(`${API}/bs/penghapusan/${id}`)).data;
}

export async function putuskanHapus(id, body) {
  return (await axios.post(`${API}/bs/penghapusan/${id}/putuskan`, body)).data;
}

/** Satu PT dari barang terpilih (`owner_entity_id`); `null` bila bercampur PT. Kosong → `fallback`. */
export function ptTunggal(items, fallback = "") {
  const ids = [...new Set((items || []).map((r) => r.owner_entity_id).filter(Boolean))];
  if (ids.length > 1) return null;
  return ids[0] || (fallback && fallback !== "all" ? fallback : "");
}
export const TEKS_BEDA_PT = "Barang yang dipilih berasal dari lebih dari satu PT. Pilih barang dari satu PT saja.";
