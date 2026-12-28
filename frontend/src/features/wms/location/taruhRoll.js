/**
 * Menaruh satu atau banyak roll ke satu kotak lewat pintu yang sama dengan HP (`POST /inventory/putaway`), satu per satu. Tiap kiriman menyebut rak yang
 * dilihat layar (`seen_bin_id`), jadi roll yang baru saja dipindah orang lain tidak terseret. → { berhasil: [id], gagal: [{ roll, kode, pesan, detail }] }.
 * Rak yang penuh menghentikan sisanya: menekan ulang untuk tiap roll tidak ada gunanya.
 */
import axios, { API } from "../../../services/apiClient";
import { apiErrorText } from "../../../utils/apiError";

export async function taruhRoll(rolls, binId, { alasan = "", dilihat, kabar } = {}) {
  const berhasil = [], gagal = [];
  for (const r of rolls) {
    try {
      await axios.post(`${API}/inventory/putaway`, { roll_id: r.id, bin_id: binId, seen_bin_id: dilihat?.[r.id] ?? (r.bin_id || ""), ...(alasan ? { override_reason: alasan } : {}) });
      berhasil.push(r.id);
      kabar?.(berhasil.length + gagal.length);
    } catch (e) {
      const d = e.response?.data?.detail || {};
      gagal.push({ roll: r, kode: d.code || "", pesan: apiErrorText(e, "Belum berhasil. Coba lagi."), detail: d });
      kabar?.(berhasil.length + gagal.length);
      if (d.code === "BIN_CAPACITY_FULL" || !e.response) {
        const sisa = rolls.slice(berhasil.length + gagal.length);
        sisa.forEach((s) => gagal.push({ roll: s, kode: d.code || "", pesan: gagal[gagal.length - 1].pesan, detail: d }));
        break;
      }
    }
  }
  return { berhasil, gagal };
}
