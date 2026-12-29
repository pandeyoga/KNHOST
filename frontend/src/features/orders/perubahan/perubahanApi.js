/**
 * G6-B — satu pintu "Permintaan perubahan" pesanan (keputusan pemilik 6), untuk komputer dan HP.
 *
 * Server yang memeriksa dan menghitung (`services/permintaan_perubahan_service.py`): layar hanya mengirim yang diubah dan
 * menampilkan jawabannya. Isian yang tidak berubah tidak ikut dikirim.
 */
import axios, { API } from "../../../services/apiClient";
import { can } from "../../../config/roles";
import { isMasked } from "../../../utils/formatters";
import { parseDecimal } from "../../../utils/decimalInput";

export const konteksPerubahan = async (id) => (await axios.get(`${API}/sales-orders/${id}/change-context`)).data;
export const pratinjauPerubahan = async (id, body) => (await axios.post(`${API}/sales-orders/${id}/change-preview`, body)).data;
export const ajukanPerubahan = async (id, body, kunci) =>
  (await axios.post(`${API}/sales-orders/${id}/changes`, body, { headers: { "Idempotency-Key": kunci } })).data;

/** Unggah satu bukti → daftar bukti terbaru. */
export async function unggahBukti(amdId, file) {
  const isi = new FormData();
  isi.append("file", file);
  return (await axios.post(`${API}/amendments/${amdId}/attachments`, isi)).data.attachments;
}

/** PP-27 — pengusul menarik permintaannya sendiri selama belum diputus. */
export const tarikPermintaan = async (amdId, note = "") => (await axios.post(`${API}/amendments/${amdId}/tarik`, { note })).data;

/** Permintaan perubahan pesanan (satu pintu) vs koreksi angka lama & keputusan pemenuhan. */
export const adalahPerubahan = (amd) => amd?.jenis === "perubahan_pesanan";

/** Bukti untuk `AttachmentGallery`; bukti lama yang berupa alamat web dipisah (`tautan`). */
export function buktiOf(amd) {
  const semua = amd?.attachments || [];
  return {
    berkas: semua.filter((a) => a.id && a.filename).map((a) => ({
      url: `${API}/amendments/${amd.id}/attachments/${a.id}`, filename: a.filename, content_type: a.content_type })),
    tautan: semua.filter((a) => !a.filename && a.url),
  };
}

export const angka = (v) => (v === "" || v === null || v === undefined || isMasked(v) ? null : parseDecimal(v));
const beda = (baru, lama) => baru !== null && !Number.isNaN(baru) && Math.abs(baru - (Number(lama) || 0)) > 0.0001;

/** PP-27 — jumlah semua kiriman satu barang; `isi` = kiriman yang memuatnya (`b` = barisnya), `nilai` = {id kiriman: isian}. */
export const jumlahKiriman = (isi, nilai = {}) => Math.round(isi.reduce((s, k) => s + (nilai[k.id] === undefined ? Number(k.b.qty) || 0 : angka(nilai[k.id]) || 0), 0) * 10000) / 10000;

/** PP-27 — barang per roll sesudah roll dilepas atau ditambah → { n, panjang } (satuan dasar). */
export function jumlahRoll(data, { lepas = [], tambah = [] } = {}) {
  const ikut = [...data.dipegang.filter((r) => !lepas.includes(r.id)), ...data.tersedia.filter((r) => tambah.includes(r.id))];
  return { n: ikut.length, panjang: Math.round(ikut.reduce((s, r) => s + Number(r.length || 0), 0) * 100) / 100 };
}

/** Isian satu baris → bentuk server; null bila tidak ada yang diubah. `kiriman` = kiriman pesanan yang dipecah (`change-context.kiriman`). */
export function barisBerubah(it, v = {}, kiriman = []) {
  const pid = it.product_id;
  if (v.remove) return { product_id: pid, remove: true };
  const out = { product_id: pid };
  if (v.ganti) out.replace_with = v.ganti.id;
  if (!v.ganti && v.roll) {
    if (v.roll.lepas?.length) out.roll_lepas = v.roll.lepas;
    if (v.roll.tambah?.length) out.roll_tambah = v.roll.tambah;
    if (v.roll.tanpaTunggu) out.tanpa_tunggu = true;
  }
  if (v.kiriman) {
    const isi = kiriman.map((k) => ({ ...k, b: k.baris.find((b) => b.product_id === pid) })).filter((k) => k.b);
    if (isi.some((k) => v.kiriman[k.id] !== undefined && beda(angka(v.kiriman[k.id]) ?? 0, k.b.qty))) {
      out.kiriman = Object.fromEntries(isi.map((k) => [k.id, v.kiriman[k.id] === undefined ? Number(k.b.qty) : angka(v.kiriman[k.id]) ?? 0]));
      out.quantity = jumlahKiriman(isi, v.kiriman);
    }
  }
  if (v.quantity !== undefined && (v.quantity === "" || beda(angka(v.quantity), it.quantity))) out.quantity = angka(v.quantity) ?? 0;
  if (v.price !== undefined && v.price !== "" && (v.ganti || beda(angka(v.price), it.price))) out.price = angka(v.price);
  if (v.discount_percent !== undefined && beda(angka(v.discount_percent) ?? 0, v.ganti ? 0 : it.discount_percent)) out.discount_percent = angka(v.discount_percent) ?? 0;
  return Object.keys(out).length > 1 ? out : null;
}

/** Seluruh isian → isi permintaan. */
export function susunPermintaan({ order, versi, header, baris, tambah, kiriman = [], diskonPesanan, rollKotaLain, alasan, catatan, penyetuju = "" }) {
  const add = tambah.map((a) => ({
    product_id: a.id, quantity: angka(a.quantity) ?? 0,
    ...(a.price !== undefined && a.price !== "" ? { price: angka(a.price) } : {}),
  }));
  return {
    header, lines: (order.items || []).map((it) => barisBerubah(it, baris[it.product_id], kiriman)).filter(Boolean), add_items: add,
    ...(diskonPesanan !== undefined && beda(angka(diskonPesanan) ?? 0, order.order_discount_percent)
      ? { order_discount_percent: angka(diskonPesanan) ?? 0 } : {}),
    // penanda isi pesanan yang sedang dilihat: server menolak bila orang lain sudah mengubahnya lebih dulu
    ...(versi ? { version: versi } : {}),
    other_city_rolls: rollKotaLain, reason_code: alasan, note: catatan.trim(),
    ...(cukupHuruf(penyetuju) ? { versi_approval: { approved_by: penyetuju.trim() } } : {}),   // VP-3
  };
}

export const adaPerubahan = (b) => Object.keys(b.header).length + b.lines.length + b.add_items.length > 0 || b.order_discount_percent !== undefined;

/** Ditolak karena pesanannya baru saja diubah orang lain → layar menawarkan muat ulang. */
export const pesananBerubah = (e) => e?.response?.status === 409 && ["pesanan_berubah", "STATE_CHANGED"].includes(e?.response?.data?.detail?.code);

/** VP-3 — server minta nama orang toko yang setuju versi warnanya diganti atau dicampur → { message, can_record }, selain itu null. */
export const perluPenyetujuVersi = (e) => (e?.response?.data?.detail?.code === "VERSI_PERLU_SETUJU" ? e.response.data.detail : null);
const cukupHuruf = (v) => (String(v || "").match(/\p{L}/gu) || []).length >= 3;

/** Tombol "Ubah pesanan" = izin rutenya (`routers/order_changes.py`); boleh atau tidaknya isi tiap bagian dijawab server. */
export const bolehAjukanPerubahan = (perms, order) => Boolean(order?.id) && order.order_type !== "sample"
  && !["cancelled", "expired", "rejected", "draft"].includes(order.status)   // draf lama: Pesan ulang barangnya dulu (PP-28)
  && (can(perms, "finance_amendment", "propose") || can(perms, "order", "override"));

export const LABEL_AKSI = { tambah: "Tambah", hapus: "Hapus", ganti: "Ganti", ganti_nilai: "Ganti", ubah: "Ubah", pindah_versi: "Pindah versi" };
export const daftarNama = (xs) => {
  const n = (xs || []).filter(Boolean);
  return n.length < 2 ? n[0] || "" : `${n.slice(0, -1).join(", ")} atau ${n[n.length - 1]}`;
};
