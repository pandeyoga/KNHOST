import { formatQty } from "./formatters";

/** LN-012 — kainnya ada, tetapi mutunya di bawah batas yang diminta toko. Mutunya sendiri tidak disebut: sales tidak melihat grade. */
export const DI_BAWAH_BATAS = "Di bawah batas mutu toko ini";
export const kalimatBatasMutu = (qty, satuan = "") =>
  (Number(qty) > 0 ? `${formatQty(qty)}${satuan ? ` ${satuan}` : ""} ada di gudang, tetapi mutunya di bawah batas toko ini.` : "");
