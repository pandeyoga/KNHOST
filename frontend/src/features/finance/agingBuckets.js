/**
 * agingBuckets — SATU definisi kelompok umur untuk layar Piutang (`ar-aging`) dan Uang Muka Pelanggan
 * (`advance-report`). Fase 3 · P4 (D-12, butir B).
 *
 * KENAPA ADA: dua layar menampilkan "umur" dengan kelompok berbeda — Piutang: Lancar / 1-30 / 31-60 / 61-90 / 90+;
 * Uang Muka: ≤ 30 / 31–60 / 61–90 / > 90 hari, dengan warna & label sendiri. Pengguna membaca dua layar itu
 * berdampingan (uang muka = piutang negatif) dan mengira batasnya beda. Keputusan pemilik D-12 B: layar dibiarkan,
 * kelompok umurnya disamakan lewat util ini (label, batas hari, warna).
 *
 * Batas sama dengan server (`ar_aging_service` & `advance_report_service`: ≤30, ≤60, ≤90, >90).
 *  · Piutang: umur = hari lewat jatuh tempo; "Lancar" = belum jatuh tempo (server mengisi `current`).
 *  · Uang Muka: umur = hari sejak kwitansi pertama; "Lancar" = diterima hari ini (umur 0 hari).
 */
export const AGING_BUCKETS = [
  { key: "current", label: "Lancar", short: "Lancar", tone: "var(--kn-success-text)", bg: "var(--kn-success-soft)" },
  { key: "b1_30", label: "1-30 hr", short: "1-30", tone: "var(--kn-warning-text)", bg: "var(--kn-warning-soft)" },
  { key: "b31_60", label: "31-60 hr", short: "31-60", tone: "var(--kn-warning-text)", bg: "var(--kn-warning-soft)" },
  { key: "b61_90", label: "61-90 hr", short: "61-90", tone: "var(--kn-danger-text)", bg: "var(--kn-danger-soft)" },
  { key: "b90_plus", label: "90+ hr", short: "90+", tone: "var(--kn-danger-text)", bg: "var(--kn-danger-soft)" },
];

export const AGING_KEYS = AGING_BUCKETS.map((b) => b.key);

/** Batas bawaan (= bawaan `ar.aging_buckets`); dipakai hanya bila server tidak mengirim batas. */
const BATAS_BAWAAN = [30, 60, 90];
const batasPakai = (edges) => {
  const e = (Array.isArray(edges) ? edges : []).map(Number).filter((n) => Number.isFinite(n) && n > 0);
  return (e.length ? [...new Set(e)].sort((a, b) => a - b) : BATAS_BAWAAN).slice(0, 3);
};
const KUNCI_UMUR = ["b1_30", "b31_60", "b61_90"];

/** Kelompok untuk umur `days` (≤ 0 → "current"). G2-D (4a) — `edges` = batas `ar.aging_buckets` dari server
 * (`totals.aging_batas` laporan uang muka); tanpa itu batas bawaan 30/60/90. */
export function bucketForDays(days, edges) {
  const d = Number(days);
  if (!Number.isFinite(d) || d <= 0) return "current";
  const e = batasPakai(edges);
  for (let i = 0; i < e.length; i += 1) if (d <= e[i]) return KUNCI_UMUR[i];
  return "b90_plus";
}

/** Metadata kelompok (label/warna) dari kuncinya; kunci tak dikenal → "Lancar". Dengan `edges` judulnya mengikuti batas
 * server ("1-15 hr", …, "75+ hr"); tanpa `edges` judul baku. */
export function bucketMeta(key, edges) {
  const m = AGING_BUCKETS.find((b) => b.key === key) || AGING_BUCKETS[0];
  if (!edges || m.key === "current") return m;
  const e = batasPakai(edges);
  const i = KUNCI_UMUR.indexOf(m.key);
  const label = i < 0 ? `${e[e.length - 1]}+ hr` : `${i === 0 ? 1 : e[i - 1] + 1}-${e[i]} hr`;
  return { ...m, label, short: label.replace(" hr", "") };
}

/** Jumlahkan `amountOf(item)` per kelompok umur `daysOf(item)` → { current, b1_30, b31_60, b61_90, b90_plus }. */
export function sumByBucket(items, daysOf, amountOf) {
  const out = Object.fromEntries(AGING_KEYS.map((k) => [k, 0]));
  for (const it of items || []) {
    const k = bucketForDays(daysOf(it));
    out[k] = Math.round((out[k] + Number(amountOf(it) || 0)) * 100) / 100;
  }
  return out;
}

/**
 * PK-41 (RP-12) — kolom umur PIUTANG dari `bucket_labels` jawaban server (judul mengikuti batas `ar.aging_buckets` PT
 * itu; kolom pertama "Belum jatuh tempo"). Warna tetap dari `AGING_BUCKETS`. Tanpa jawaban server → judul bawaan
 * batas 30/60/90 hari. Kolom yang tidak dikirim server (batas kurang dari tiga) tidak ditampilkan.
 */
export const AR_DEFAULT_LABELS = [
  { key: "current", label: "Belum jatuh tempo" },
  { key: "b1_30", label: "1–30 hari" },
  { key: "b31_60", label: "31–60 hari" },
  { key: "b61_90", label: "61–90 hari" },
  { key: "b90_plus", label: "> 90 hari" },
];

export function bucketColumns(labels) {
  const src = Array.isArray(labels) && labels.length ? labels : AR_DEFAULT_LABELS;
  return src
    .filter((b) => AGING_KEYS.includes(b.key))
    .map((b) => ({ ...bucketMeta(b.key), key: b.key, label: b.label, short: b.label }));
}

/** U-17 — "n% dari belum lunas" pada kartu Lewat jatuh tempo, sama untuk Piutang dan Hutang. Persen kecil (> 0, < 1) = "<1"
 * supaya tidak terbaca 0% (G1-51). */
export function persenLewat(lewat, total) {
  const p = Number(total) > 0 ? (Number(lewat || 0) / Number(total)) * 100 : 0;
  return p > 0 && p < 1 ? "<1" : String(Math.round(p));
}
