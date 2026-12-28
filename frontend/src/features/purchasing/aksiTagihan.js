/* PP-12 — satu pembantu kirim untuk tagihan pemasok yang sudah tersimpan: ajukan, setujui, tolak, batalkan, dan unggah buktinya. Dipakai
 * form Buat tagihan, rincian dan daftar Tagihan, lonceng, dan tab tagihan kampanye. `key` = kunci niat uang (useMoneyIntent). */
import axios, { API } from "../../services/apiClient";
import { moneyPost } from "../../utils/moneyRequest";

const KIRIM = {
  submit: (id, body, key) => moneyPost(`${API}/vendor-bills/${id}/submit`, body, key),
  approve: (id, body, key) => moneyPost(`${API}/vendor-bills/${id}/approve`, body, key),
  reject: (id, body, key) => moneyPost(`${API}/vendor-bills/${id}/reject`, body, key),
  cancel: (id, body, key) => moneyPost(`${API}/vendor-bills/${id}/cancel`, body, key),
};

export const aksiTagihan = (aksi, billId, body, key) => KIRIM[aksi](billId, body, key);

export const hapusBukti = (billId, attId) => axios.delete(`${API}/vendor-bills/${billId}/attachments/${attId}`);

export function unggahBukti(billId, file) {
  const fd = new FormData();
  fd.append("file", file);
  return axios.post(`${API}/vendor-bills/${billId}/attachments`, fd);
}
