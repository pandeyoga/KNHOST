/**
 * muatTruk — cek muat satu surat jalan di satu pengiriman: alamat server, lingkupnya, cek per roll, dan izin mengirim tanpa cek muat. Dipakai rincian pengiriman
 * di komputer, cek muat di HP, dan tombol Beri izin di lonceng. Isi truknya sendiri dipilih saat pengiriman dibuat (Siap dimuat).
 */
import axios, { API } from "../../../services/apiClient";
import { formatQty } from "../../../utils/formatters";

/** Lingkup satu truk untuk server: tempat muat, kiriman (kosong bila pesanannya satu kiriman), dan pengirimannya. */
export const lingkupMuat = (gudang, kiriman = "", perjalanan = "") => ({ ...(gudang ? { warehouse_id: gudang } : {}), ...(kiriman ? { rencana_id: kiriman } : {}), ...(perjalanan ? { perjalanan_id: perjalanan } : {}) });
const alamat = (orderId) => `${API}/outbound/so/${orderId}/loading-check`;
export const lihatMuat = (orderId, lingkup) => axios.get(alamat(orderId), { params: lingkup }).then((r) => r.data);
/** Izin mengirim tanpa cek muat, hanya untuk roll yang disebut (`wms.approve`). */
export const izinkanMuat = (orderId, lingkup, rolls, reason) => axios.post(`${alamat(orderId)}/override`, { reason, ...lingkup, roll_ids: rolls.map((r) => r.id) }).then((r) => r.data);
export const mintaIzinMuat = (orderId, isi) => axios.post(`${alamat(orderId)}/minta-izin`, isi).then((r) => r.data);

/** Satu roll dicek naik truk; `cara` = "ketik" atau "qr". Yang bukan isi surat jalannya ditolak server beserta sebabnya. */
export const cekRollMuat = (sesiId, code, cara) => axios.post(`${API}/outbound/loading-check/${sesiId}/scan-roll`, { code, cara }).then((r) => r.data);
export const batalkanCekMuat = (sesiId, reason) => axios.post(`${API}/outbound/loading-check/${sesiId}/cancel`, { reason }).then((r) => r.data);

/** Kalimat di kepala kelompok barang: "3 roll, 270 meter. 2 roll lain tidak ikut." */
export function jumlahKelompok(k) {
  const lain = k.rolls.length - k.jumlah;
  if (!k.jumlah) return `Belum ada yang dicentang dari ${k.rolls.length} roll`;
  return `${k.jumlah} roll, ${formatQty(k.panjang)} ${k.satuan}`.trim() + (lain ? `. ${lain} roll lain tidak ikut.` : "");
}
