/**
 * PP-28 (A15) — satu tempat melepas semua roll sebuah pesanan dan memesannya lagi, dipakai rincian pesanan dan Keep & Pending.
 * Melepas selalu bertanya alasannya; pesanannya tetap hidup sebagai Pending. Memesan ulang tidak membuat pesanan baru.
 */
import axios, { API } from "../../services/apiClient";
import { askReason } from "../../services/confirmService";
import { notifySuccess } from "../../utils/feedback";
import { formatDateTime, formatQty } from "../../utils/formatters";
import { subStatusLabel } from "../../utils/soStatus";

/** Satu-satunya pengirim ke dua alamat ini: melepas roll (satu barang, atau "semua"), dan menahan barangnya (perpanjang, pesan ulang). */
export const kirimLepas = (orderId, productId, isi) => axios.post(`${API}/sales-orders/${orderId}/items/${productId}/release-rolls`, isi);
export const kirimTahan = (orderId, isi) => axios.post(`${API}/sales-orders/${orderId}/extend-reservation`, isi);

const BISA = ["reserved", "waiting_approval", "approved", "waiting_stock"];   // sama dengan `lepas_reservasi.BISA`

const SISA = ["confirmed", "partially_picked", "picked", "partially_shipped"];   // barang lain sudah di gudang: hanya bisa dipesan ulang

export const memegangRoll = (o) => BISA.includes(o?.status) && (o.allocations || []).some((a) => Number(a.quantity || 0) > 0.01);

/** Barangnya pernah dilepas orang dan belum diminta lagi, atau pesanan draf lama (cermin `lepas_reservasi.bisa_dipesan_ulang`). */
export const bisaDipesanUlang = (o) => o?.status === "draft" || Boolean(o?.pesan_ulang_pada)
  || ([...BISA, ...SISA].includes(o?.status) && (o.backorders || []).some((b) => b.stok_sejak && b.status !== "fulfilled" && Number(b.backorder_qty || 0) > 0.01));

/** Kalimat di rincian pesanan yang barangnya sudah dilepas: siapa, kapan, kenapa, dan jalannya. */
export function kalimatDilepas(o) {
  if (o?.status === "draft") {
    return "Barang pesanan ini sudah dilepas, jadi bisa dijual ke pesanan lain. Pesanannya masih bisa dilanjutkan: tekan Pesan ulang barangnya. Kalau memang tidak jadi, tekan Batal.";
  }
  const c = (o?.reservation_releases || []).slice(-1)[0];
  const siapa = c ? ` ${c.by ? `oleh ${c.by} ` : ""}${formatDateTime(c.at)}${c.reason ? `, alasannya: ${c.reason}` : ""}` : "";
  return `Roll pesanan ini dilepas${siapa}. Tekan Pesan ulang barangnya untuk menahannya lagi dari stok yang ada, atau biarkan menunggu kedatangan berikutnya.`;
}

/** → jawaban server, atau null bila orangnya batal menekan. Penolakan dilempar ke pemanggilnya. */
export async function lepasSemuaRoll({ id, number, customer_name: toko }) {
  const alasan = await askReason({
    title: `Lepas semua roll ${number}?`, danger: true, confirmLabel: "Lepas semua roll", reasonLabel: "Alasan melepas",
    message: `Semua roll yang ditahan untuk ${toko || "pesanan ini"} dilepas dan bisa dijual ke pesanan lain. Pesanannya tetap ada sebagai `
      + `${subStatusLabel("menunggu_stok")} ` + "dan bisa dipesan ulang. Kalau pesanannya memang tidak jadi, tekan Batal di rincian pesanan.",
  });
  if (alasan === null) return null;
  const { data } = await kirimLepas(id, "semua", { roll_ids: [], reason: alasan.trim() });
  notifySuccess(`Roll ${number} dilepas`, "Pesanannya tetap ada sebagai Pending. Barangnya bisa ditahan lagi dengan Pesan ulang barangnya.");
  return data;
}

export async function pesanUlang({ id, number }) {
  const { data } = await kirimTahan(id, { pesan_ulang: true });
  const kurang = Number(data?.kurang || 0), ditahan = Number(data?.ditahan || 0);
  notifySuccess(ditahan > 0 ? `Barang ${number} ditahan lagi` : `${number} masuk antrean Pending`,
    kurang > 0 ? `Ditahan ${formatQty(ditahan)}, masih ditunggu ${formatQty(kurang)}. Yang menunggu lebih lama didahulukan.`
      : `Semua barangnya ditahan${data?.reservation_expires_at && data.status === "reserved" ? ` sampai ${formatDateTime(data.reservation_expires_at)}` : ""}.`);
  return data;
}
