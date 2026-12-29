/**
 * Menaruh satu atau banyak roll ke satu rak lewat pintu yang sama dengan HP (`POST /inventory/putaway`), satu per satu. Tiap kiriman menyebut rak yang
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

/** Urut nomor roll seperti yang tertulis di labelnya, supaya "RL-9 sampai RL-12" benar-benar berurutan. */
export const urutRoll = (rolls) => [...rolls].sort((a, b) => String(a.roll_no || "").localeCompare(String(b.roll_no || ""), "id", { numeric: true }));

/** Membagi roll (sudah urut) ke beberapa rak menurut banyaknya: [{ bin, n }] → [{ bin, rolls }]. */
export function bagiRoll(rolls, tujuan) {
  let i = 0;
  return tujuan.map((t) => { const n = Math.max(0, Math.min(Number(t.n) || 0, rolls.length - i)); const bagian = rolls.slice(i, i + n); i += n; return { bin: t.bin, rolls: bagian }; });
}

/**
 * Banyak roll tiap rak: dibagi rata sebatas tempat kosongnya; yang diketik sendiri (`tetap`) tidak diubah. `kosong(bin)` = sisa tempat, `null` = tanpa batas.
 */
export function bagiRata(total, tujuan, kosong) {
  let sisa = Math.max(0, total - tujuan.filter((t) => t.tetap).reduce((a, t) => a + (Number(t.n) || 0), 0));
  const muat = (t) => kosong(t.bin) ?? Infinity;
  const n = new Map(tujuan.filter((t) => !t.tetap).map((t) => [t.bin, 0]));
  for (let lagi = [...n.keys()]; sisa > 0 && lagi.length;) {
    const jatah = Math.max(1, Math.floor(sisa / lagi.length));
    lagi = lagi.filter((b) => { const ambil = Math.min(jatah, sisa, muat({ bin: b }) - n.get(b)); n.set(b, n.get(b) + ambil); sisa -= ambil; return muat({ bin: b }) > n.get(b); });
  }
  return tujuan.map((t) => (t.tetap ? t : { ...t, n: n.get(t.bin) }));
}

/** Roll yang ternyata tercatat di rak lain sejak layarnya dibuka. Yang memegang kainnya boleh tetap menaruhnya: raknya sekarang dikirim sebagai yang dilihat. */
export const rakBerubah = (gagal) => gagal.filter((g) => g.kode === "RAK_BERUBAH");
export const dilihatSekarang = (gagal) => Object.fromEntries(gagal.map((g) => [g.roll.id, g.detail?.bin_id || ""]));

/** Menaruh ke beberapa rak berurutan. Rak yang penuh tidak menghentikan rak berikutnya. */
export async function taruhKeBeberapa(bagian, { alasan = "", dilihat, kabar } = {}) {
  const berhasil = [], gagal = [];
  for (const b of bagian.filter((x) => x.rolls.length)) {
    const sudah = berhasil.length + gagal.length;
    const h = await taruhRoll(b.rolls, b.bin, { alasan, dilihat, kabar: (n) => kabar?.(sudah + n) });
    berhasil.push(...h.berhasil);
    gagal.push(...h.gagal.map((g) => ({ ...g, bin: b.bin })));
  }
  return { berhasil, gagal };
}
