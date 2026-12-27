// G4-A — API papan Rencana kirim, perjalanan, surat jalan, ekspedisi, dan kendaraan.
import axios, { API } from "../../../services/apiClient";
import { rememberDocEntities } from "../../../services/docEntityRegistry";
import { simpanBlob } from "../../../hooks/useBlobUrl";
import { formatQty } from "../../../utils/formatters";
import { formatDateId } from "../../../components/KNDatePicker";

const L = `${API}/logistics`;
const data = (p) => p.then((r) => r.data);
export const satuRencana = (r) => data(axios.get(`${L}/rencana/${r.order_id}/${r.rencana_id}`));
export const tetapkanRencana = (r, isi) => data(axios.post(`${L}/rencana/${r.order_id}/${r.rencana_id}/tetapkan`, isi));
export const satuPerjalanan = (id) => data(axios.get(`${L}/perjalanan/${id}`));
export const simpanPerjalanan = (id, isi) => data(id ? axios.put(`${L}/perjalanan/${id}`, isi) : axios.post(`${L}/perjalanan`, isi));
export const batalkanPerjalanan = (id, alasan) => data(axios.post(`${L}/perjalanan/${id}/batal`, { alasan }));
/** Muatan perjalanan `p` yang siap dibuatkan surat jalan, beserta roll yang tampil di layarnya (PP-03): persis itulah isinya. */
export const siapTerbit = (p) => (p?.muatan || []).flatMap((m) => (m.isi_truk || []).filter((g) => g.rolls.length).map((g) => ({ order_id: m.order_id, rencana_id: m.rencana_id, warehouse_id: g.warehouse_id, roll_ids: g.rolls.map((r) => r.id) })));
export const terbitkanSJ = (p) => data(axios.post(`${L}/perjalanan/${p.id}/surat-jalan`, { muatan: siapTerbit(p) }));
export const berangkatkan = (id, setujuKurang = false) => data(axios.post(`${L}/perjalanan/${id}/berangkat`, { setuju_kurang: setujuKurang }));
/** Isian perjalanan yang sudah ada, dengan daftar kiriman `muatan` (mis. satu dikeluarkan). */
export const isiPerjalanan = (p, muatan) => ({ ...Object.fromEntries(["mode", "tanggal", "vehicle_id", "driver_user_id", "vehicle_plate", "driver_name", "ekspedisi_id", "service_level", "tracking_no", "catatan", "versi"].map((k) => [k, p[k] ?? ""])),
  alasan: "", jemput: (p.jemput || []).map((j) => j.return_id), muatan: muatan.map((m) => ({ id: m.id, order_id: m.order_id, rencana_id: m.rencana_id, versi: m.versi, baris: m.baris || [] })) });
/** Serah barang yang diambil sendiri dari satu gudang: surat jalannya berisi `rollIds`. Yang naik truk terbit dari perjalanannya. */
export const terbitkanKiriman = (r, gudangId, rollIds) => data(axios.post(`${L}/surat-jalan/${r.order_id}/terbit`, { warehouse_id: gudangId, rencana_id: r.rencana_id, roll_ids: rollIds }));
/** Daftar ambil gabungan dan cek siap, untuk kiriman yang dipilih. */
const pilihan = (rows, perjalananId = "") => ({ kiriman: rows.map((r) => ({ order_id: r.order_id, rencana_id: r.rencana_id, ...(perjalananId ? { perjalanan_id: perjalananId } : {}) })) });
export const daftarAmbil = (rows) => data(axios.post(`${L}/trip/picking-list`, pilihan(rows)));
export const cekSiap = (rows, perjalananId = "") => data(axios.post(`${L}/trip/check`, pilihan(rows, perjalananId)));
export const cetakDaftarAmbil = (rows) => data(axios.post(`${L}/trip/picking-list/cetak`, pilihan(rows), { responseType: "blob" })).then((isi) => simpanBlob(isi, "daftar-ambil.pdf"));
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
/** Sopir: barang retur yang ditolak di jalan sudah diserahkan lagi ke pelanggan, berfoto. */
export const kembalikanJemput = (id, returnId, { catatan = "", file }) => {
  const fd = new FormData(); fd.append("catatan", catatan); fd.append("file", file);
  return data(axios.post(`${L}/perjalanan/${id}/jemput/${returnId}/kembalikan`, fd, { headers: { "Content-Type": "multipart/form-data" } }));
};
export const simpanEkspedisi = (id, isi) => data(id ? axios.patch(`${L}/ekspedisi/${id}`, isi) : axios.post(`${L}/ekspedisi`, isi));
export const daftarKendaraan = () => data(axios.get(`${L}/kendaraan`, { params: { aktif: true } }));
export const daftarSopir = () => data(axios.get(`${L}/drivers`));

export const tanggal = (v) => (v ? formatDateId(v, "dd MMM yyyy") : "Belum ditentukan");
export const barangTeks = (rows) => (rows || []).map((b) => `${b.product_name} ${formatQty(b.qty)} ${b.unit || ""}`.trim()).join(", ");
const jumlahDulu = (rows) => (rows || []).map((b) => `${formatQty(b.qty)} ${b.unit || ""} ${b.product_name}`).join(", ");
/** Isi satu baris papan. Yang gagal kirim dipisah dari yang belum pernah berangkat; jumlahnya di depan supaya terbaca di kolom sempit. */
export const barisBarang = (r) => (!r.gagal ? [barangTeks(r.baris)] : [`Gagal: ${jumlahDulu(r.gagal.baris)}`,
  r.gagal.lain?.length ? `Belum berangkat: ${jumlahDulu(r.gagal.lain)}` : ""].filter(Boolean));
export const barangKiriman = (r) => barisBarang(r).join(". ");
export const MODE_PERJALANAN = [{ value: "own_fleet", label: "Armada sendiri" }, { value: "expedition", label: "Ekspedisi" }];

// Ongkir nyata. PT catatannya diingat dari daftar (`rememberDocEntities`), jadi langkah berikutnya memakai PT itu.
const O = `${L}/ongkir`;
export const rancangOngkir = (sumber) => data(axios.get(`${O}/rancang`, { params: { jenis: sumber.jenis, sumber_id: sumber.id } }));
export const catatOngkir = (isi) => data(axios.post(O, isi)).then((rows) => { rememberDocEntities(rows); return rows; });
export const satuOngkir = (id) => data(axios.get(`${O}/${id}`));
export const aksiOngkir = (id, aksi, isi = {}) => data(axios.post(`${O}/${id}/${aksi}`, isi));
export const urlOngkir = (id) => `${O}/${id}`;
export const isianTagihan = (pt) => data(axios.get(`${API}/expense-bills/meta`, { headers: { "X-Entity-Id": pt } }));
