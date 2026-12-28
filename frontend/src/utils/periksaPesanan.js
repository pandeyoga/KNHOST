/** Izin yang dituntut "Periksa & lepas ke gudang", semuanya (sama dengan server: `services/so_release_service.IZIN_PERIKSA`; `view` untuk daftar periksanya). */
export const SYARAT_PERIKSA = [["order", "view"], ["order", "confirm"], ["order", "verify"]];

/** "Diperiksa dan dilepas ke gudang oleh Admin Sales atau Manajer." `w` = `wewenang` dari server. */
export function kalimatPemeriksa(w) {
  if (!w) return "";
  const s = w.siapa || [];
  if (!s.length) return "Belum ada peran yang bisa memeriksa dan melepas pesanan ini. Minta Admin mengatur Hak Akses atau Aturan Persetujuan.";
  return `Diperiksa dan dilepas ke gudang oleh ${s.length === 1 ? s[0] : `${s.slice(0, -1).join(", ")} atau ${s[s.length - 1]}`}.`;
}
