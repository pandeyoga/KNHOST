import axios, { API } from "../../services/apiClient";

/** Alasan pengajuan harga: huruf, sama dengan server (`input_rules.MIN_REASON_LETTERS`). */
export const HURUF_ALASAN = 5;
export const alasanKurang = (t) => (String(t || "").match(/\p{L}/gu) || []).length < HURUF_ALASAN;

/**
 * Harga seterusnya satu toko (PP-08, A14) — satu jalan untuk semua layar: `POST /customer-prices`. Yang hanya berizin mengajukan mendapat
 * pengajuan berstatus draf (`perlu_bukti`): buktinya diunggah, lalu dikirim ke manajer. Putus di tengah = pengajuannya tetap ada di Harga per
 * Pelanggan bertanda "belum dikirim" dan bisa dilanjutkan dari Persetujuan Harga Khusus.
 */
export async function ajukanHargaPelanggan(isi, bukti) {
  const { data: rec } = await axios.post(`${API}/customer-prices`, isi);
  const alamat = rec.price_approval_id && `${API}/price-approvals/${rec.price_approval_id}`;
  if (alamat && bukti) {
    const fd = new FormData(); fd.append("file", bukti);
    await axios.post(`${alamat}/attachments`, fd, { headers: { "Content-Type": "multipart/form-data" } });
  }
  if (alamat && rec.perlu_bukti) await axios.post(`${alamat}/submit`);
  return rec;
}
