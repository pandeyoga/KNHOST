// G4-A — API papan Rencana kirim, perjalanan, surat jalan, ekspedisi, dan kendaraan.
import axios, { API } from "../../../services/apiClient";
import { rememberDocEntities } from "../../../services/docEntityRegistry";
import { formatQty } from "../../../utils/formatters";
import { formatDateId } from "../../../components/KNDatePicker";

const L = `${API}/logistics`;
const data = (p) => p.then((r) => r.data);
export const satuRencana = (r) => data(axios.get(`${L}/rencana/${r.order_id}/${r.rencana_id}`));
export const tetapkanRencana = (r, isi) => data(axios.post(`${L}/rencana/${r.order_id}/${r.rencana_id}/tetapkan`, isi));
export const satuPerjalanan = (id) => data(axios.get(`${L}/perjalanan/${id}`));
export const simpanPerjalanan = (id, isi) => data(id ? axios.put(`${L}/perjalanan/${id}`, isi) : axios.post(`${L}/perjalanan`, isi));
export const batalkanPerjalanan = (id, alasan) => data(axios.post(`${L}/perjalanan/${id}/batal`, { alasan }));
export const terbitkanSJ = (id) => data(axios.post(`${L}/perjalanan/${id}/surat-jalan`));
export const berangkatkan = (id) => data(axios.post(`${L}/perjalanan/${id}/berangkat`));
export const batalkanSJ = (id, alasan) => data(axios.post(`${L}/surat-jalan/${id}/batal`, { alasan }));
export const unggahFoto = (id, file) => {
  const fd = new FormData(); fd.append("file", file);
  return data(axios.post(`${L}/perjalanan/${id}/foto`, fd, { headers: { "Content-Type": "multipart/form-data" } }));
};
export const returJemput = (perjalananId = "") => data(axios.get(`${L}/retur-jemput`, { params: { perjalanan_id: perjalananId } }));
/** Sopir: `hasil` "dibawa" (dengan `file` foto) atau "gagal" (dengan `catatan` alasan). */
export const catatJemput = (id, returnId, { hasil, catatan = "", file = null }) => {
  const fd = new FormData(); fd.append("hasil", hasil); fd.append("catatan", catatan);
  if (file) fd.append("file", file);
  return data(axios.post(`${L}/perjalanan/${id}/jemput/${returnId}`, fd, { headers: { "Content-Type": "multipart/form-data" } }));
};
export const simpanEkspedisi = (id, isi) => data(id ? axios.patch(`${L}/ekspedisi/${id}`, isi) : axios.post(`${L}/ekspedisi`, isi));
export const daftarKendaraan = () => data(axios.get(`${L}/kendaraan`, { params: { aktif: true } }));
export const daftarSopir = () => data(axios.get(`${L}/drivers`));

export const tanggal = (v) => (v ? formatDateId(v, "dd MMM yyyy") : "Belum ditentukan");
export const barangTeks = (rows) => (rows || []).map((b) => `${b.product_name} ${formatQty(b.qty)} ${b.unit || ""}`.trim()).join(", ");
export const MODE_PERJALANAN = [{ value: "own_fleet", label: "Armada sendiri" }, { value: "expedition", label: "Ekspedisi" }];

// Ongkir nyata. PT catatannya diingat dari daftar (`rememberDocEntities`), jadi langkah berikutnya memakai PT itu.
const O = `${L}/ongkir`;
export const rancangOngkir = (sumber) => data(axios.get(`${O}/rancang`, { params: { jenis: sumber.jenis, sumber_id: sumber.id } }));
export const catatOngkir = (isi) => data(axios.post(O, isi)).then((rows) => { rememberDocEntities(rows); return rows; });
export const satuOngkir = (id) => data(axios.get(`${O}/${id}`));
export const aksiOngkir = (id, aksi, isi = {}) => data(axios.post(`${O}/${id}/${aksi}`, isi));
export const urlOngkir = (id) => `${O}/${id}`;
export const isianTagihan = (pt) => data(axios.get(`${API}/expense-bills/meta`, { headers: { "X-Entity-Id": pt } }));
