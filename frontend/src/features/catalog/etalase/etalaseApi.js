/** Bagian sorotan etalase (G5-B) — `/api/etalase`. Pesan tolakan server diteruskan apa adanya. */
import axios, { API } from "../../../services/apiClient";

const U = `${API}/etalase`;
const pt = (entityId) => (entityId && entityId !== "all" ? entityId : undefined);

export const ambilBagian = (entityId) => axios.get(`${U}/bagian`, { params: { entity_id: pt(entityId) } }).then((r) => r.data);
export const buatBagian = (entityId, isi) => axios.post(`${U}/bagian`, { ...isi, entity_id: pt(entityId) }).then((r) => r.data);
export const ubahBagian = (id, isi) => axios.put(`${U}/bagian/${encodeURIComponent(id)}`, isi).then((r) => r.data);
export const hapusBagian = (id) => axios.delete(`${U}/bagian/${encodeURIComponent(id)}`).then((r) => r.data);
export const susunUrutan = (entityId, ids) => axios.put(`${U}/urutan`, { ids, entity_id: pt(entityId) }).then((r) => r.data);
export const bagianBarang = (productId) => axios.get(`${U}/barang/${encodeURIComponent(productId)}`).then((r) => r.data.bagian);
export const aturBarang = (productId, bagian) => axios.put(`${U}/barang/${encodeURIComponent(productId)}`, { bagian }).then((r) => r.data.bagian);

/** Barang yang boleh dijual untuk pemilih "Tambah barang". */
export const cariBarang = (q) => axios.get(`${API}/products`, { params: { q: q || undefined, orderable_only: true, page: 1, page_size: 50 } })
  .then((r) => (Array.isArray(r.data) ? r.data : r.data?.items || []));

/** Pindahkan satu isi daftar ke atas (-1) atau ke bawah (1). */
export function geser(daftar, i, arah) {
  const j = i + arah;
  if (j < 0 || j >= daftar.length) return daftar;
  const baru = [...daftar];
  [baru[i], baru[j]] = [baru[j], baru[i]];
  return baru;
}
