/**
 * temuanOpname — kode yang tidak dikenal saat opname per roll, dan persetujuan hasilnya; dipakai layar komputer, HP, dan kartu
 * persetujuan supaya aturannya sama di mana pun (G3-A).
 *
 * Kode yang tidak dikenal diisi produk, PT, dan panjangnya → menjadi roll baru saat opname disetujui; atau ditutup sebagai salah
 * pindai dengan alasan. Yang belum diisi saat disetujui dilanjutkan server di opname hitung ulang.
 */
import axios, { API } from "../../services/apiClient";
import { askReason } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import { entityShortById } from "../../utils/entityLabel";
import { formatQty } from "../../utils/formatters";

/** Kode yang tidak dikenal sistem dan rollnya belum dibuat. */
export const kodeTakDikenal = (ln) => (ln.kinds || []).includes("unknown") && ln.adjustment?.status !== "applied";
/** … dan belum diisi maupun ditutup. */
export const belumDiisi = (ln) => kodeTakDikenal(ln) && !ln.temuan?.owner_entity_id && !ln.temuan?.bukan_roll;

/** Isian yang tersimpan sebagai satu kalimat; "" = belum diisi. */
export function kalimatTemuan(ln, entities) {
  const t = ln.temuan || {};
  if (t.bukan_roll) return `bukan roll: ${t.alasan}${t.by ? `, ditutup ${t.by}` : ""}`;
  if (!t.owner_entity_id) return "";
  return `roll temuan ${t.sku || t.product_name || ""}, ${entityShortById(entities, t.owner_entity_id)}, ${formatQty(t.qty)} ${t.unit || ""}`.trim();
}

const kirim = (sid, scanId, isi) => axios.post(`${API}/cycle-count/sessions/${sid}/roll-scans/${scanId}/temuan`, isi);
export const simpanTemuan = (sid, scanId, isi) => kirim(sid, scanId, isi);

/** Tutup satu kode sebagai salah pindai; `false` = dibatalkan di kotak alasannya. `ketik` = panjang yang sedang diketik di formulirnya.
 *  Yang sempat diukur berarti ada barangnya: alasannya satu kalimat dan penyetuju melihatnya bertanda kuning (aturan server sama). */
export async function tutupBukanRoll(sid, ln, ketik) {
  const beda = Number(ketik) > 0 && Number(ketik) !== Number(ln.measured_qty) ? Number(ketik) : null;
  const panjang = beda || Number(ln.temuan?.qty) || Number(ln.measured_qty) || 0;
  const alasan = await askReason({ title: `Tutup kode ${ln.code}?`, reasonLabel: "Kode apa ini?", confirmLabel: "Tutup",
    message: panjang > 0 ? `Kode ini sempat diukur ${formatQty(panjang)}. Tulis satu kalimat: barang apa ini dan kenapa bukan roll. Penyetuju akan membacanya.`
      : "Kode ini tidak menjadi roll dan tidak mengubah stok.",
    ...(panjang > 0 ? { reasonMinLength: 20 } : {}) });
  return alasan ? kirim(sid, ln.id, { bukan_roll: true, alasan, ...(beda ? { qty: beda } : {}) }) : false;
}

/** Setujui hasil opname. Barang yang belum punya harga pokok: alasannya ditanyakan, lalu persetujuannya diteruskan.
 *  → isi jawaban server; `null` = dibatalkan di kotak alasannya. */
export async function setujuiOpname(sid, reason) {
  const url = `${API}/cycle-count/sessions/${sid}/approve`;
  try { return (await axios.post(url, { reason })).data; } catch (e) {
    if (e?.response?.data?.detail?.code !== "alasan_biaya_nol") throw e;
    const alasan = await askReason({ title: "Barang ini belum punya harga pokok", message: `${apiErrorText(e)}. Kelebihannya dicatat bernilai nol.`,
      reasonLabel: "Kenapa dicatat tanpa harga pokok?", confirmLabel: "Lanjutkan" });
    return alasan ? (await axios.post(url, { reason, zero_cost_reason: alasan })).data : null;
  }
}

/** Kabar sesudah hasil opname disetujui, dari jawaban server: selesai, ada yang harus dihitung lagi, atau masih disesuaikan di belakang layar. */
export function kabarSetuju(data, selesai = "Stok sudah disesuaikan.") {
  if (data?.recount?.length) return { judul: "Ada yang harus dihitung lagi", teks: data.message };
  if (data?.status === "diproses") return { judul: "Stok sedang disesuaikan", teks: data.message };
  return { judul: "Opname disetujui", teks: [selesai, data?.message].filter(Boolean).join(" ") };
}
