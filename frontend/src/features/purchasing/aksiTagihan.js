/* PP-12 — satu pembantu kirim untuk tagihan pemasok yang sudah tersimpan: ajukan, setujui, tolak, batalkan, dan unggah buktinya. Dipakai
 * form Buat tagihan, rincian dan daftar Tagihan, lonceng, dan tab tagihan kampanye. `key` = kunci niat uang (useMoneyIntent). */
import { API } from "../../services/apiClient";
import { moneyDelete, moneyPost } from "../../utils/moneyRequest";

const KIRIM = {
  submit: (id, body, key) => moneyPost(`${API}/vendor-bills/${id}/submit`, body, key),
  approve: (id, body, key) => moneyPost(`${API}/vendor-bills/${id}/approve`, body, key),
  reject: (id, body, key) => moneyPost(`${API}/vendor-bills/${id}/reject`, body, key),
  cancel: (id, body, key) => moneyPost(`${API}/vendor-bills/${id}/cancel`, body, key),
};

export const aksiTagihan = (aksi, billId, body, key) => KIRIM[aksi](billId, body, key);

/** Isi niat satu berkas (`useIntentKey.send`): berkas yang sama dikirim ulang sesudah koneksi putus tidak menjadi dua lampiran. */
export const niatBerkas = (billId, file) => ({ bill: billId, nama: file.name, ukuran: file.size, diubah: file.lastModified });

export function unggahBukti(billId, file, key) {
  const fd = new FormData();
  fd.append("file", file);
  return moneyPost(`${API}/vendor-bills/${billId}/attachments`, fd, key);
}

export const hapusBukti = (billId, attId, key) => moneyDelete(`${API}/vendor-bills/${billId}/attachments/${attId}`, key);
