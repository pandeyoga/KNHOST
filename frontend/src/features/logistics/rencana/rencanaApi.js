// API Pengiriman: siap dimuat, pengiriman (perjalanan), rencana kirim, ekspedisi, dan kendaraan.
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
export const siapDimuat = (params) => data(axios.get(`${L}/siap-dimuat`, { params }));
/** Barang keluar dari stok, surat jalannya berlaku, penjualannya dicatat. `tahap`: "berangkat", atau "surat_jalan" lebih dulu di gudang bergerbang. */
/** `rollIds` = roll yang tampil dan bertanda dimuat (`rollTampil`): bila orang lain baru saja mengubahnya, server menolak dan menyebut rollnya. */
export const berangkatkan = (id, { tahap = "berangkat", setujuKurang = false, rollIds } = {}) => data(axios.post(`${L}/perjalanan/${id}/berangkat`, { tahap, setuju_kurang: setujuKurang, ...(rollIds ? { roll_ids: rollIds } : {}) }));
/** Surat jalan satu pengiriman di daftar: `{ baru, ulang }`. Kiriman yang hanya dibawa lagi tidak punya surat jalan baru. */
export const suratDaftar = (p) => (p.muatan || []).reduce((n, m) => { const u = (m.kirim_ulang || []).length; return { ulang: n.ulang + u, baru: n.baru + (u && !m.surat ? 0 : 1) }; }, { baru: 0, ulang: 0 });
/** Surat jalan yang terbit dari pengiriman ini mengunci isinya: dibatalkan dulu baru isinya diubah. Surat jalan lama hanya menumpang, jadi tidak mengunci. */
export const mengunci = (m) => Boolean(m.surat?.berlaku && !m.surat.lama);
/** Yang suratnya sudah berlaku (tahap pertama di gudang bergerbang) tidak ikut: rollnya sudah keluar dari daftar muat. */
export const rollTampil = (p) => { const r = (p?.muatan || []).filter((m) => !m.surat?.berlaku).flatMap((m) => m.rolls || []).filter((x) => x.dimuat); return r.length ? r.map((x) => x.roll_id) : undefined; };
export const serahkanAmbil = (id, isi) => data(axios.post(`${L}/perjalanan/${id}/serahkan`, isi));
/** Satu kiriman keluar dari pengiriman: nomor suratnya ditandai batal, barangnya kembali Siap dimuat. */
export const keluarkanMuatan = (id, muatanId, alasan) => data(axios.post(`${L}/perjalanan/${id}/muatan/${muatanId}/keluarkan`, { alasan }));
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
// Kiriman lewat ekspedisi: resi per surat jalan dan sampainya. Jawabannya { tersimpan: [id], gagal: [{ id, surat_jalan, pesan }] }.
export const simpanResi = (isian) => data(axios.post(`${L}/kiriman-ekspedisi/resi`, { isian }));
export const tandaiSampai = (ids, isi) => data(axios.post(`${L}/kiriman-ekspedisi/sampai`, { ids, ...isi }));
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
