// Kotak Kerja (G8-B) — klien API `/api/kerja/*`: daftar pekerjaan, obrolan, kanal tim. Wewenang dijaga server.
import axios, { API } from "../../services/apiClient";

const data = (r) => r.data;
const ruang = (tipe, id) => `${API}/kerja/obrolan/${tipe}/${encodeURIComponent(id)}`;

export const kotakKerja = (params) => axios.get(`${API}/kerja/kotak`, { params }).then(data);
export const bacaObrolan = (tipe, id, sebelum = "") => axios.get(ruang(tipe, id), { params: sebelum ? { sebelum } : {} }).then(data);
export const orangObrolan = (tipe, id, q = "") => axios.get(`${ruang(tipe, id)}/orang`, { params: q ? { q } : {} }).then((r) => r.data.items || []);
export function kirimPesan(tipe, id, { teks, sebut = [], berkas = [] }) {
  const f = new FormData();
  f.append("teks", teks);
  f.append("sebut", JSON.stringify(sebut));
  berkas.forEach((b) => f.append("berkas", b));
  return axios.post(ruang(tipe, id), f).then(data);
}
export const ringkasObrolan = (tipe, id) => axios.post(`${ruang(tipe, id)}/asisten`).then(data);
export const hapusPesan = (id) => axios.post(`${API}/kerja/pesan/${id}/hapus`).then(data);
export const alamatBerkas = (pesanId, berkasId) => `${API}/kerja/berkas/${pesanId}/${berkasId}`;
export const daftarKanal = (params) => axios.get(`${API}/kerja/kanal`, { params }).then(data);
export const pilihanKanal = () => axios.get(`${API}/kerja/kanal/pilihan`).then(data);
export const simpanKanal = (id, isi) => (id ? axios.patch(`${API}/kerja/kanal/${id}`, isi) : axios.post(`${API}/kerja/kanal`, isi)).then(data);
