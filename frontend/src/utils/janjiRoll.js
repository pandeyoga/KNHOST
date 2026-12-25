/**
 * janjiRoll — G5-B. Roll yang sudah tiba untuk pesanan yang menunggu boleh ditahan atau dikembalikan ke pemasok (kainnya memang
 * bermasalah), tetapi yang menekan tombolnya tahu pesanan mana yang terdampak.
 *
 *   const p = await pesananTerdampak(`/inventory/rolls/${id}/janji-terdampak`);
 *   kalimatTerdampak(p) → "Barang ini sudah dijanjikan ke KSC/SO-00012 (Toko Maju, 100 m). …" | ""
 */
import axios, { API } from "../services/apiClient";
import { formatQty } from "./formatters";

export async function pesananTerdampak(alamat) {
  try { return (await axios.get(`${API}${alamat}`)).data?.pesanan || []; }
  catch { return null; }   // null = tidak terbaca; aksinya tetap boleh jalan
}

export function kalimatTerdampak(pesanan) {
  if (pesanan === null) return "Pesanan yang menunggu barang ini belum bisa diperiksa.";
  if (!pesanan?.length) return "";
  const tampil = pesanan.slice(0, 3).map((p) => `${p.number} (${[p.customer_name, `${formatQty(p.qty)} ${p.unit}`.trim()].filter(Boolean).join(", ")})`);
  if (pesanan.length > 3) tampil.push(`${pesanan.length - 3} pesanan lain`);
  const daftar = tampil.length > 1 ? `${tampil.slice(0, -1).join(", ")} dan ${tampil[tampil.length - 1]}` : tampil[0];
  return `Barang ini sudah dijanjikan ke ${daftar}. Janjinya dipindah ke barang lain, dan salesnya dikabari.`;
}
