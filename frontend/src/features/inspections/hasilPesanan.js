/**
 * hasilPesanan (GQ-1) — SPK QC yang diminta sales: petugas memutus Lolos atau Tidak lolos per roll, lalu mengirim hasilnya sendiri.
 * Tidak ada keputusan kedua di atasnya; akibatnya (tahan, ganti roll, kabari sales) dikerjakan server. Dipakai komputer dan HP.
 */
import { askConfirm } from "../../services/confirmService";
import { finishInspection } from "./inspectionsApi";

export const PUTUSAN_PESANAN = [{ value: "terima", label: "Lolos" }, { value: "tolak", label: "Tidak lolos" }];

/** { belum, lolos, tolak } — baris SPK menurut putusannya sejauh ini. */
export function ringkasHasil(lines = []) {
  const sudah = lines.filter((ln) => ln.qc_at);
  const tolak = sudah.filter((ln) => ln.decision === "tolak");
  return { belum: lines.filter((ln) => !ln.qc_at), lolos: sudah.filter((ln) => ln.decision !== "tolak"), tolak };
}

const nomor = (ls) => ls.map((ln) => ln.roll_no || ln.sku || "barang").join(", ");

/** Kalimat hasil dan akibatnya: "3 roll lolos. 1 roll tidak lolos (RL-9): ditahan dan gantinya dicarikan." */
export function kalimatHasil(lines) {
  const { belum, lolos, tolak } = ringkasHasil(lines);
  if (belum.length) return `${belum.length} roll belum diperiksa: ${nomor(belum.slice(0, 5))}${belum.length > 5 ? `, dan ${belum.length - 5} lagi` : ""}.`;
  return [lolos.length > 0 && `${lolos.length} roll lolos.`, tolak.length > 0 && `${tolak.length} roll tidak lolos (${nomor(tolak)}): ditahan, dan gantinya dicarikan lalu ikut diperiksa.`].filter(Boolean).join(" ");
}

/** Pesan bila alasan roll yang tidak lolos belum cukup; "" bila lengkap (ambangnya dari server, sama dengan yang menolak). */
export const alasanKurang = (putusan, alasan, minimal) => (putusan === "tolak" && String(alasan || "").trim().length < minimal
  ? `Tulis kenapa tidak lolos, minimal ${minimal} huruf. Sales dan gudang membaca alasan ini.` : "");

/** Tanya sekali, lalu kirim. Mengembalikan SPK terbaru, atau null bila dibatalkan. */
export async function kirimHasilPesanan(doc) {
  const { tolak } = ringkasHasil(doc.lines);
  const ya = await askConfirm({ title: `Kirim hasil ${doc.number}?`, message: `${kalimatHasil(doc.lines)} Sales dan gudang langsung dikabari, dan hasilnya tidak bisa diubah lagi.`,
    confirmLabel: "Kirim hasil", cancelLabel: "Periksa lagi", danger: tolak.length > 0 });
  return ya ? finishInspection(doc.id, tolak.length === (doc.lines || []).length ? "tolak" : tolak.length ? "terima_sebagian" : "terima", "", {}) : null;
}
