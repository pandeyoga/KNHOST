import { formatQty } from "./formatters";

/**
 * Siapa yang punya barang ini di luar PT yang dibuka, dari baris `/inventory/status-board` (T-43).
 * Nama PT hanya ada bila server mengirimnya (`pt_lain`: PT yang ditugaskan pada orangnya); sisanya disebut "PT lain" dengan angka gabungan.
 */
export function sebutPtLain(row) {
  const satuan = row?.unit || "meter";
  const kenal = row?.pt_lain || [];
  const sisa = Math.round((Number(row?.other_entities_available || 0) - kenal.reduce((n, p) => n + Number(p.available || 0), 0)) * 100) / 100;
  const isi = [...kenal.map((p) => `${p.entity_name} ${formatQty(p.available)} ${satuan}`), ...(sisa > 0.01 ? [`PT lain ${formatQty(sisa)} ${satuan}`] : [])];
  return isi.length > 1 ? `${isi.slice(0, -1).join(", ")} dan ${isi[isi.length - 1]}` : isi[0] || "";
}
