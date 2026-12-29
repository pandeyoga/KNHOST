import { formatDate } from "../../../utils/formatters";

/** C43 — dari kapan batas retur dihitung (`reference_source.basis` di server). Satu kalimat untuk form ajukan retur dan rincian retur. */
const SEJAK = { diterima: "diterima toko", berangkat: "berangkat", surat_jalan: "surat jalan terbit" };

export function kalimatDasar(sumber) {
  if (!sumber?.date) return "";
  if (sumber.type !== "shipment") return `tanggal pesanan ${formatDate(sumber.date)}`;
  const nomor = sumber.number ? ` (${sumber.number})` : "";
  return `${SEJAK[sumber.basis] || "surat jalan"} ${formatDate(sumber.date)}${nomor}${["berangkat", "surat_jalan"].includes(sumber.basis) ? ", belum ditandai diterima" : ""}`;
}

/** Roll yang dicentang dan batasnya sudah lewat. */
export const rollLewat = (form, pilih) => (form?.rolls || []).filter((r) => r.lewat_batas && pilih?.[r.roll_id]);

/** Barang yang lewat batas wajib berfoto: penyetujunya memakai foto dari form ini. */
export const fotoMinimal = (form, pilih) => Math.max(Number(form?.photo_min || 0), rollLewat(form, pilih).length ? 1 : 0);

/** Pemberitahuan di form; "" = masih dalam batas. Sebelum ada yang dicentang yang disebut pesanannya. */
export function kalimatLewat(form, pilih) {
  const TETAP = "Tetap bisa diajukan: penyetuju menulis alasannya saat menyetujui.";
  const lewat = rollLewat(form, pilih);
  if (lewat.length) {
    const tanggal = lewat.map((r) => r.batas_retur).sort()[0];
    return `${lewat.length} roll yang dipilih sudah lewat batas retur (${formatDate(tanggal)}). ${TETAP}`;
  }
  const w = form?.window || {};
  if (w.within && !w.blocked) return "";
  return `Batas retur pesanan ini sudah lewat${w.deadline ? ` (${formatDate(w.deadline)})` : ""}. ${TETAP}`;
}
