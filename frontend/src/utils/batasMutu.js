import { formatQty } from "./formatters";

/**
 * LN-012 — kainnya ada, tetapi tertahan batas mutu yang diminta toko: mutunya di bawah batas, atau grade rollnya memang belum diisi (dua sebab
 * yang jalan keluarnya berbeda). Mutunya sendiri tidak disebut: sales tidak melihat grade.
 */
export const DI_BAWAH_BATAS = "Di bawah batas mutu toko ini";
export const GRADE_KOSONG = "Grade belum diisi";
export function kalimatBatasMutu(qty, satuan = "", belumDiisi = 0) {
  const n = (v) => `${formatQty(v)}${satuan ? ` ${satuan}` : ""}`;
  return [Number(qty) > 0 && `${n(qty)} ada di gudang, tetapi mutunya di bawah batas toko ini.`,
    Number(belumDiisi) > 0 && `${n(belumDiisi)} ada di gudang, tetapi grade-nya belum diisi. Minta gudang atau QC mengisinya.`].filter(Boolean).join(" ");
}
