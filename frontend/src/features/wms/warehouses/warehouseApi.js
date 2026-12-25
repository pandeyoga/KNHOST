/**
 * warehouseApi (FASE E-4 · E4.1) — satu pintu panggilan API gudang.
 *
 * Kenapa terpusat: layar master gudang, drawer mode pemakaian, dan panel isi
 * gudang memakai endpoint yang sama. Kalau tiap komponen memanggil axios
 * sendiri, satu perubahan kontrak harus dikejar ke banyak berkas.
 */
import axios, { API } from "../../../services/apiClient";
import { permissionDeniedText } from "../../../utils/apiError";

/** Semua gudang beserta lencana modenya (untuk layar MASTER, termasuk yang tak boleh dipakai). */
export const listAllWarehouses = () =>
  axios.get(`${API}/warehouses`, { params: { scope: "all" } }).then((r) => r.data || []);

/** Gudang yang boleh dipakai badan usaha aktif, TERMASUK yang nonaktif (layar Data Gudang non-master perlu
 *  melihat & mengaktifkannya lagi). Pemilih gudang lain memakai `GET /warehouses` polos = hanya yang aktif. */
export const listUsableWarehouses = () =>
  axios.get(`${API}/warehouses`, { params: { include_inactive: true } }).then((r) => r.data || []);

export const createWarehouse = (payload) =>
  axios.post(`${API}/warehouses`, payload).then((r) => r.data);

export const patchWarehouse = (id, data) =>
  axios.patch(`${API}/warehouses/${id}`, { data }).then((r) => r.data);

export const deactivateWarehouse = (id) =>
  axios.delete(`${API}/warehouses/${id}`).then((r) => r.data);

/** Isi gudang per badan usaha — dipakai untuk menjelaskan penolakan mode "khusus". */
export const warehouseOccupancy = (id) =>
  axios.get(`${API}/warehouses/${id}/occupancy`).then((r) => r.data);

/** Gudang yang isinya boleh dibaca akun ini; `null` = semua (juga bila lokasinya belum terbaca: server yang memutuskan). */
export const warehouseIdsInScope = () =>
  axios.get(`${API}/location-scope`).then((r) => (Array.isArray(r.data?.warehouse_ids) ? r.data.warehouse_ids : null)).catch(() => null);

/* ── FASE R0 — lokasi (site), profil gedung, seed blueprint ────────────────── */
export const listSites = () =>
  axios.get(`${API}/warehouse-sites`).then((r) => r.data.sites || []);

export const createSite = (payload) =>
  axios.post(`${API}/warehouse-sites`, payload).then((r) => r.data);

export const deleteSite = (id) =>
  axios.delete(`${API}/warehouse-sites/${id}`).then((r) => r.data);

export const seedBlueprint = () =>
  axios.post(`${API}/warehouse-sites/seed-blueprint`).then((r) => r.data);

export const listCategories = () =>
  axios.get(`${API}/product-categories`).then((r) => r.data || []);

export const WH_ROLES = [
  { key: "transit", label: "Transit" },
  { key: "storage", label: "Penyimpanan" },
  { key: "return", label: "Retur" },
  { key: "staging", label: "Staging" },
  { key: "central_inbound", label: "Penerimaan Pusat" },
  // PREP-C (K-GDG-04/06) — tempat inspeksi (kini Gedung Retur RCM) & gudang bahan (greige, benang, …)
  { key: "inspection", label: "Inspeksi" },
  { key: "material", label: "Gudang Bahan" },
];

/* ── PREP-C (8 Nov 2026) — perangkat gate & kebijakan konfirmasi gerak per gedung ── */
/** Reader GATE yang terdaftar di gedung ini (Pengaturan RFID → Perangkat). */
export const listGateDevices = (warehouseId) =>
  axios.get(`${API}/rfid/devices`, { params: { warehouse_id: warehouseId } })
    .then((r) => (r.data?.devices || []).filter((d) => d.type === "gate"));

export const getGatePolicy = (id) =>
  axios.get(`${API}/warehouses/${id}/gate-policy`).then((r) => r.data);

/** Artikel (template produk) untuk aturan zona/gedung — daftar ringkas {id, name}. */
export const listTemplates = () =>
  axios.get(`${API}/product-templates`, { params: { ringkas: true } }).then((r) => (Array.isArray(r.data) ? r.data : r.data?.items || [])
    .map((t) => ({ id: t.id, name: t.name || t.code || "Templat tanpa nama" })));

/** Pesan galat yang layak dibaca (jangan pernah menampilkan "[object Object]"). */
export const errText = (e, fallback = "Terjadi kesalahan.") => {
  const d = e?.response?.data?.detail;
  // UAT 24 Okt (audit UI tahap 2) — "Permission ditolak: …" (kode izin) → kalimat akses (G0-03).
  if (typeof d === "string" && d.trim()) return permissionDeniedText(d) || d;
  if (Array.isArray(d) && d.length) return d.map((x) => x?.msg || "").join(" ") || fallback;
  return e?.message || fallback;
};
