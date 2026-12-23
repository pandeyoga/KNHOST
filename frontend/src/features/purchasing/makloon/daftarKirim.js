/**
 * GRG-T6 — logika MURNI layar "Daftar kirim roll utuh" (spec 2026-12-16-greige-keluar-per-yard §5, §6, §10).
 *
 * Target dan batas toleransi SELALU dari server (saran / tampilan daftar): layar hanya menjumlah ulang roll yang
 * dicentang supaya petugas melihat akibat tiap centang sebelum menyimpan. Penjaga yang mengikat tetap `issue_step`.
 */
import { formatQty } from "../../../utils/formatters";

/** ε pembanding batas — sama dengan server (`makloon_kirim_toleransi.dalam_batas`, 0,005). */
const EPS = 0.005;
const bulat2 = (x) => Math.round((Number(x) || 0) * 100) / 100;

/**
 * Ringkasan roll terpilih terhadap target SPK.
 * @param {{id: string, length: number}[]} rolls  semua roll yang dikenal layar (saran, daftar, tambahan)
 * @param {string[]} terpilihIds                  id roll yang dicentang
 * @param {{target: number, bawah: number, atas: number}} batas
 * @returns {{n: number, total: number, selisih: number, selisihPct: number, status: "pas"|"di_luar"|"kosong"}}
 */
export function ringkasan(rolls, terpilihIds, { target, bawah, atas }) {
  const pilih = new Set(terpilihIds || []);
  const dipilih = (rolls || []).filter((r) => pilih.has(r.id));
  const total = bulat2(dipilih.reduce((a, r) => a + (Number(r.length) || 0), 0));
  const t = Number(target) || 0;
  const selisih = bulat2(total - t);
  const selisihPct = t > 0 ? bulat2((selisih / t) * 100) : 0;
  let status = "di_luar";
  if (!dipilih.length) status = "kosong";
  else if (total >= Number(bawah) - EPS && total <= Number(atas) + EPS) status = "pas";
  return { n: dipilih.length, total, selisih, selisihPct, status };
}

/** Teks cip status toleransi (spec §10, persis). `kosong` = belum ada roll dicentang. */
export const LABEL_STATUS_TOLERANSI = {
  pas: "Di dalam toleransi",
  di_luar: "Di luar toleransi — perlu persetujuan",
  stok_kurang: "Stok kurang",
  tanpa_kandidat: "Tidak ada roll yang bisa disarankan",
  kosong: "Belum ada roll dicentang",
};
/** Nada & ikon `StatusBadge` per status cip. */
export const NADA_STATUS_TOLERANSI = {
  pas: ["success", "check"], di_luar: ["warning", "alert"], stok_kurang: ["warning", "alert"],
  tanpa_kandidat: ["neutral", "ban"], kosong: ["neutral", "circle"],
};

/**
 * Kunci cip pop-up: hasil hitung layar, dengan dua keadaan dari server yang tidak bisa disimpulkan layar sendiri —
 * `tanpa_kandidat` (gudang tidak punya roll layak) dan `stok_kurang` (semua roll layak pun di bawah batas bawah).
 */
export function statusCip(r, saranStatus, adaRoll, bawah) {
  if (!adaRoll && saranStatus === "tanpa_kandidat") return "tanpa_kandidat";
  if (r.status !== "di_luar") return r.status;
  return saranStatus === "stok_kurang" && r.total < Number(bawah) ? "stok_kurang" : "di_luar";
}

/** Status dokumen daftar kirim → teks layar (spec §10; progres sesi C5 saat `loading`). */
export function labelStatusDaftar(plan) {
  const st = plan?.status;
  if (st === "draft") return "Siap dicek di handheld";
  if (st === "loading") {
    const c = plan.cek || {};
    return `Sedang dicek di handheld (${Number(c.matched) || 0}/${Number(c.expected) || 0})`;
  }
  if (st === "checked") return "Sudah dicek";
  if (st === "issued") return "Terkirim";
  if (st === "cancelled") return "Dibatalkan";
  return "";
}
/** Nada & ikon `StatusBadge` per status daftar. */
export const NADA_STATUS_DAFTAR = {
  draft: ["info", "draft"], loading: ["warning", "clock"], checked: ["success", "check"], issued: ["success", "truck"],
  cancelled: ["neutral", "ban"],
};

/** Hasil cek muat C5 (`check.result`) → teks pendek. */
export const LABEL_HASIL_CEK = { clean: "BERSIH", with_issues: "TIDAK BERSIH", simulated: "SIMULASI" };

/** Angka selisih bertanda: +12,5 · −3 · 0 (minus tipografis seperti layar lain). */
export function tandaAngka(x) {
  const n = Number(x) || 0;
  if (Math.abs(n) < EPS) return "0";
  return `${n > 0 ? "+" : "−"}${formatQty(Math.abs(n))}`;
}

/** `Target SPK {T} {unit} · batas {bawah}–{atas} ({p}%)` — dipakai pop-up dan panel. */
export function teksTarget({ target, bawah, atas, pct, unit }) {
  return `Target SPK ${formatQty(target)} ${unit} · batas ${formatQty(bawah)}–${formatQty(atas)} (${formatQty(pct)}%)`;
}

/** `(selisih {±x} {unit} / {±p}%)` */
export function teksSelisih(selisih, selisihPct, unit) {
  return `(selisih ${tandaAngka(selisih)} ${unit} / ${tandaAngka(selisihPct)}%)`;
}

/** Ringkasan pop-up (spec §10): `Target SPK … · batas … (p%) · terpilih {n} roll = {total} {unit} (selisih …)`. */
export function teksRingkasan(dasar, r) {
  return `${teksTarget(dasar)} · terpilih ${r.n} roll = ${formatQty(r.total)} ${dasar.unit} `
    + teksSelisih(r.selisih, r.selisihPct, dasar.unit);
}

/** Status HTTP galat aksi daftar yang berarti "keadaan di server sudah lain" → layar memuat ulang daftar & SPK. */
export const perluMuatUlang = (e) => [404, 409].includes(Number(e?.response?.status || 0));
