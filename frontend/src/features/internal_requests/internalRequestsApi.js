/**
 * internalRequestsApi.js — FASE E-7 (E7d) · **Permintaan Internal** (`<ENT>/PIN-#####`).
 *
 * Satu tempat untuk semua panggilan + label status, supaya layar (papan stok,
 * daftar permintaan, panel detail) tidak menyalin string status masing-masing lalu
 * berbeda kata untuk keadaan yang sama.
 */
import axios, { API } from "../../services/apiClient";

export const PIN_STATUS_LABEL = {
  submitted: "Menunggu ditindak",
  converted: "Jadi transaksi antar-PT",
  rejected: "Ditolak",
  cancelled: "Dibatalkan",
};

/** Nada `StatusBadge` per status. */
export const PIN_STATUS_TONE = { submitted: "warning", converted: "success", rejected: "danger", cancelled: "neutral" };

export const pinMeta = () =>
  axios.get(`${API}/internal-requests/meta`).then((r) => r.data);

export const listInternalRequests = (params = {}) =>
  axios.get(`${API}/internal-requests`, { params }).then((r) => r.data);

export const getInternalRequest = (id) =>
  axios.get(`${API}/internal-requests/${id}`).then((r) => r.data);

export const createInternalRequest = (payload) =>
  axios.post(`${API}/internal-requests`, payload).then((r) => r.data);

export const internalRequestSources = (id) =>
  axios.get(`${API}/internal-requests/${id}/sources`).then((r) => r.data);

export const convertInternalRequest = (id, payload) =>
  axios.post(`${API}/internal-requests/${id}/convert`, payload).then((r) => r.data);

export const rejectInternalRequest = (id, reason) =>
  axios.post(`${API}/internal-requests/${id}/reject`, { reason }).then((r) => r.data);

export const cancelInternalRequest = (id, reason) =>
  axios.post(`${API}/internal-requests/${id}/cancel`, { reason }).then((r) => r.data);

/** Isyarat stok satu barang (angka gabungan untuk sales, rinci untuk admin/manajer). */
export const productAvailability = (productId) =>
  axios.get(`${API}/internal-requests-availability/${productId}`).then((r) => r.data);

export const apiText = (e, fallback = "Terjadi kesalahan.") =>
  e?.response?.data?.detail || e?.message || fallback;
