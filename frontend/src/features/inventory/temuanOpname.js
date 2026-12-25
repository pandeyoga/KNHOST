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
  if (t.bukan_roll) return `bukan roll: ${t.alasan}`;
  if (!t.owner_entity_id) return "";
  return `roll temuan ${t.sku || t.product_name || ""}, ${entityShortById(entities, t.owner_entity_id)}, ${formatQty(t.qty)} ${t.unit || ""}`.trim();
}

const kirim = (sid, scanId, isi) => axios.post(`${API}/cycle-count/sessions/${sid}/roll-scans/${scanId}/temuan`, isi);
export const simpanTemuan = (sid, scanId, isi) => kirim(sid, scanId, isi);

/** Tutup satu kode sebagai salah pindai; `false` = dibatalkan di kotak alasannya. */
export async function tutupBukanRoll(sid, ln) {
  const alasan = await askReason({ title: `Tutup kode ${ln.code}?`, message: "Kode ini tidak menjadi roll dan tidak mengubah stok.", reasonLabel: "Kode apa ini?", confirmLabel: "Tutup" });
  return alasan ? kirim(sid, ln.id, { bukan_roll: true, alasan }) : false;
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
