import axios, { API } from "../../services/apiClient";
import { rememberDocEntities } from "../../services/docEntityRegistry";

export const listSampleOrders = (params = {}) => axios.get(`${API}/sample-orders`, { params }).then((r) => r.data);
// FIX-7 (B3b LST-01) — daftar + jumlah sungguhan (header X-Total-Count/X-Truncated) untuk penanda batas.
export const listSampleOrdersPage = (params = {}) => axios.get(`${API}/sample-orders`, { params })
  .then((r) => ({ rows: Array.isArray(r.data) ? r.data : [], total: Number(r.headers?.["x-total-count"] ?? NaN) }));
// Meja gelombang 3 (T3) — baca satu pesanan sample (`sample_order.view`); `entityId` = PT dokumen (mode "Semua PT").
// Pemuat pratinjau (`documents/preview/docLoaders.loadSampleOrder`) memakai fungsi ini — lapisan API fitur tidak
// bergantung pada modul pratinjau.
export const getSampleOrder = async (id, { entityId } = {}) => {
  if (entityId) rememberDocEntities([{ id, entity_id: entityId }]);
  return axios.get(`${API}/sample-orders/${id}`).then((r) => r.data);
};
export const sampleStats = (params = {}) => axios.get(`${API}/sample-orders/stats/summary`, { params }).then((r) => r.data);
export const sampleDesk = (params = {}) => axios.get(`${API}/sample-orders/desk`, { params }).then((r) => r.data);
export const approveSamplePayment = (id, note = "") => axios.post(`${API}/sample-orders/${id}/approve-payment`, { note }).then((r) => r.data);
// G2-C — bayar yang ditolak diajukan lagi; permintaan barunya menggantikan penolakan lama.
export const resubmitSamplePayment = (id, note = "") => axios.post(`${API}/sample-orders/${id}/resubmit-payment`, { note }).then((r) => r.data);
export const confirmSampleOrder = (id) => axios.post(`${API}/sample-orders/${id}/confirm`).then((r) => r.data);
export const cancelSampleOrder = (id, note = "") => axios.post(`${API}/sample-orders/${id}/cancel`, { note }).then((r) => r.data);
// L06 — catalogue, Meja Cutting & kemampuan lokasi
export const cataloguePreview = (params) => axios.get(`${API}/sample-orders/catalogue/preview`, { params }).then((r) => r.data);
export const catalogueTemplates = (params = {}) => axios.get(`${API}/sample-orders/catalogue/templates`, { params }).then((r) => r.data);
export const changeCatalogueSoft = (id, product_id) => axios.post(`${API}/sample-orders/${id}/catalogue/soft`, { product_id }).then((r) => r.data);
export const cuttingDesk = (params = {}) => axios.get(`${API}/cutting/desk`, { params }).then((r) => r.data);
export const receiveCut = (taskId, to_warehouse_id = "") => axios.post(`${API}/cutting/tasks/${taskId}/receive`, { to_warehouse_id }).then((r) => r.data);
// Trial 22 Okt (A2) — terima SEMUA hasil potong satu pesanan sekaligus (catalogue 9 warna = 1 klik).
export const receiveOrderCuts = (orderId, to_warehouse_id = "") => axios.post(`${API}/cutting/orders/${orderId}/receive`, { to_warehouse_id }).then((r) => r.data);
export const cuttingLocations = () => axios.get(`${API}/cutting/locations`).then((r) => r.data);
export const setCuttingCaps = (wid, caps) => axios.put(`${API}/cutting/locations/${wid}`, { caps }).then((r) => r.data);
export const createCatalogueOrder = (payload) => axios.post(`${API}/sales-orders`, payload).then((r) => r.data);
