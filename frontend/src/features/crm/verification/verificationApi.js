/** verificationApi — panggilan verifikasi toko (PLB-T10, spec §6.7). Galat dilempar ke pemanggil (`apiErrorText`). */
import axios, { API } from "../../../services/apiClient";

/** Kirim foto + lokasi. `bukti` = `{ file, lat, lng, accuracy, capturedAt }` (lokasi boleh kosong bila PT tidak mewajibkan). */
export async function kirimBukti(customerId, bukti) {
  const fd = new FormData();
  fd.append("file", bukti.file);
  if (bukti.lat != null && bukti.lng != null) {
    fd.append("lat", String(bukti.lat));
    fd.append("lng", String(bukti.lng));
    if (bukti.accuracy != null) fd.append("accuracy_m", String(bukti.accuracy));
  }
  fd.append("captured_at", bukti.capturedAt || new Date().toISOString());
  const r = await axios.post(`${API}/customers/${customerId}/verification`, fd);
  return r?.data;
}

/** Metadata verifikasi (tanpa jalur berkas) — `GET /customers/{id}/verification`. */
export async function bacaVerifikasi(customerId) {
  const r = await axios.get(`${API}/customers/${customerId}/verification`);
  return r?.data || {};
}

/** Foto bukti sebagai blob (klien axios membawa header otorisasi; `<img src>` polos tidak). */
export async function ambilFoto(customerId) {
  const r = await axios.get(`${API}/customers/${customerId}/verification/photo`, { responseType: "blob" });
  return r?.data;
}

export async function putuskanVerifikasi(customerId, { hasil, note = "" }) {
  const r = await axios.post(`${API}/customers/${customerId}/verification/decide`, { hasil, note });
  return r?.data;
}
