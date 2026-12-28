/**
 * simpanUsang (P1-C) — simpanan orang lain tidak tertimpa diam-diam. Pasangannya di server: `services/simpan_usang.py`.
 *
 * Formulir ubah mengirim HANYA isian yang diubah penggunanya beserta `dilihat`, yaitu nilai isian itu saat layarnya dibuka. Bila
 * orang lain sudah mengubah isian yang sama, server menolak (409 `ISIAN_USANG`) dan menyebut siapa serta kapan; isian lain tidak
 * tersentuh. Dipakai lewat `hooks/useSimpanUsang.js`.
 */
import { isMasked } from "./formatters";

/** Pengganti nilai "••••" di dalam `dilihat`: server melewati bagian itu (sama dengan `simpan_usang.TAK_TAMPIL`). */
export const TAK_TAMPIL = "(tidak tampil)";
export const BELUM_BERUBAH = "Belum ada isian yang diubah.";

/** Daftar pilihan (kata semua) tidak punya urutan: dilepas lalu dicentang lagi bukan perubahan. `urut` = isian yang urutannya berarti. */
const rapi = (v, urut) => (!urut && Array.isArray(v) && v.every((x) => typeof x === "string") ? [...v].sort() : v ?? "");
const samaNilai = (a, b, urut) => JSON.stringify(rapi(a, urut)) === JSON.stringify(rapi(b, urut));

const tanpaPenanda = (v) => {
  if (isMasked(v)) return TAK_TAMPIL;
  if (Array.isArray(v)) return v.map(tanpaPenanda);
  if (v && typeof v === "object") return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, tanpaPenanda(x)]));
  return v ?? null;
};

/**
 * Isian yang berubah + nilai yang dilihat.
 * `kini` / `awal` = badan kiriman dari isian sekarang / dari dokumen saat dibuka (dibangun dengan cara yang sama, supaya bentuk isian
 * yang dirapikan formulir tidak terbaca sebagai perubahan); `dok` = dokumen mentah dari server; `berurut` = nama isian daftar yang
 * urutannya berarti (urutan tahap, urutan bagian dokumen).
 */
export function isianBerubah(kini, awal, dok, berurut = []) {
  const isi = {}, dilihat = {};
  Object.entries(kini).forEach(([k, v]) => {
    if (v === undefined || isMasked(v) || samaNilai(v, awal[k], berurut.includes(k))) return;
    isi[k] = v;
    dilihat[k] = tanpaPenanda(dok?.[k]);
  });
  return { isi, dilihat, ada: Object.keys(isi).length > 0 };
}

/** Rincian penolakan "isian sudah diubah orang lain", atau null bila galatnya hal lain. */
export function bentrokDari(e) {
  const d = e?.response?.data?.detail;
  return d && typeof d === "object" && d.code === "ISIAN_USANG" ? d : null;
}
