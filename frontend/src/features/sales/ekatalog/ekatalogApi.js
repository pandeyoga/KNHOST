/** G8-A — panggilan server dan teks bersama e-katalog (layar komputer dan HP memakai yang sama). */
import axios, { API } from "../../../services/apiClient";
import { downloadFile } from "../../../hooks/useBlobUrl";

const DASAR = `${API}/ekatalog`;

export const ambilPilihan = async (customerId = "") =>
  (await axios.get(`${DASAR}/pilihan`, { params: customerId ? { customer_id: customerId } : {} })).data;
export const ambilKatalog = async (id) => (await axios.get(`${DASAR}/${id}`)).data;
export const buatKatalog = async (isi) => (await axios.post(DASAR, isi)).data;
export const perbaruiKatalog = async (id) => (await axios.post(`${DASAR}/${id}/perbarui`)).data;
export const cabutKatalog = async (id) => (await axios.post(`${DASAR}/${id}/cabut`)).data;
export const unduhPdf = (d) => downloadFile(`${DASAR}/${d.id}/pdf`, `Katalog - ${d.judul}.pdf`);

/** Pesan galat unduhan (badan jawaban berupa berkas) maupun panggilan biasa. */
export async function teksGalat(e, cadangan) {
  let detail = e?.response?.data;
  if (detail instanceof Blob) {
    try { detail = JSON.parse(await detail.text()); } catch { detail = null; }
  }
  return typeof detail?.detail === "string" ? detail.detail : cadangan;
}

/** Pesan siap kirim: judul, masa berlaku, tautan. */
export const teksBagikan = (d, tanggal) => `${d.judul}\nBerlaku sampai ${tanggal}\n${d.tautan}`;
export const tautanBagikan = (d, tanggal) => `https://wa.me/?text=${encodeURIComponent(teksBagikan(d, tanggal))}`;

/** "Semua 12 warna" · "3 dari 12 warna" */
export const teksWarna = (dipilih, semua) => (!dipilih.length || dipilih.length === semua ? `Semua ${semua} warna` : `${dipilih.length} dari ${semua} warna`);
