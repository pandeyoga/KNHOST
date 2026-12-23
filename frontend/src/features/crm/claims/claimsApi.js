/** claimsApi — panggilan permintaan pegang toko lepas (PLB-T8, spec §5.6). Galat dilempar ke pemanggil (`apiErrorText`). */
import axios, { API } from "../../../services/apiClient";

export async function ajukanPegang(customerId, reason) {
  const r = await axios.post(`${API}/customers/${customerId}/claim-requests`, { reason });
  return r?.data;
}

export async function putuskanPermintaan(requestId, { aksi, reason }) {
  const r = await axios.post(`${API}/customer-claims/${requestId}/decide`, { aksi, reason });
  return r?.data;
}

export async function batalkanPermintaan(requestId) {
  const r = await axios.post(`${API}/customer-claims/${requestId}/cancel`);
  return r?.data;
}
