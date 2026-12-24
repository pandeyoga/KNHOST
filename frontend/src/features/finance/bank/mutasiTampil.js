/**
 * mutasiTampil (G7-L4) — cara menulis satu mutasi bank di daftar Rekonsiliasi & jendela rinciannya: status, kalimat sisi buku,
 * dan syarat baris terkunci. Murni (tanpa React), dipakai `ReconLinesTable` dan `RincianMutasi`.
 */
import { formatCurrency } from "../../../utils/formatters";
import { badgeLabel } from "../../sales_admin/workDeskApi";

export const STATUS_MUTASI = {
  unmatched: { label: "Perlu keputusan", tone: "warning", icon: "alert" },
  matched: { label: "Tercocok", tone: "success", icon: "check" },
  ignored: { label: "Diabaikan", tone: "neutral", icon: "ban" },
  holding: { label: "Dititipkan", tone: "info", icon: "clock" },
};

export const KIND_LABEL = { "1:1": "Satu mutasi, satu transaksi", "1:N": "Satu mutasi, beberapa transaksi", "N:1": "Beberapa mutasi, satu transaksi" };

/** G3-E1 perbaikan putaran 1 (I-2) — baris yang sedang dicatat dari mutasi (pengajuan menunggu, dokumen menunggu persetujuan /
 *  sedang diposting) terkunci dari cocok, titipan, abaikan (server menolak 409). Putaran 2 (R-2) — juga baris yang menyimpan kas
 *  catat-langsung yang belum selesai (`kas_tertinggal`). */
export const tertahanMutasi = (l) => l.status === "unmatched" && (l.ajuan_catat?.status === "menunggu"
  || ["proses", "menunggu_persetujuan"].includes(l.dari_mutasi?.status) || Boolean(l.kas_tertinggal));

/** Isi kolom "Catatan di buku": { teks, nada } — satu baris, keterangan lengkapnya di jendela rincian. */
export function sisiBuku(l) {
  const txns = l.matched_txns || [];
  if (txns.length) return { teks: txns.length > 1 ? `${txns[0].number} dan ${txns.length - 1} lagi` : txns[0].number, nada: "" };
  if (l.status === "matched") return { teks: l.dari_mutasi?.doc_number || l.charge?.label || "Tercatat", nada: "" };
  if (l.status === "holding") return { teks: `Titipan, sisa ${formatCurrency(l.holding_remaining || 0)}`, nada: "" };
  if (l.status === "ignored") return { teks: "", nada: "" };
  if (l.ajuan_catat?.status === "menunggu") return { teks: `${l.ajuan_catat.label || "Pencatatan"} menunggu persetujuan`, nada: "perhatian" };
  if (l.kas_tertinggal) return { teks: `Kas ${l.kas_tertinggal.number || ""} belum selesai`, nada: "perhatian" };
  if (l.dari_mutasi?.status === "menunggu_persetujuan") return { teks: `${l.dari_mutasi.doc_number || l.dari_mutasi.label} menunggu persetujuan`, nada: "perhatian" };
  if (l.dari_mutasi?.status === "proses") return { teks: `${l.dari_mutasi.doc_number || l.dari_mutasi.label} belum selesai`, nada: "perhatian" };
  const s = (l.suggestions || [])[0];
  if (s) return { teks: `Usulan ${s.number}, skor ${Number(s.score || 0).toFixed(0)}`, nada: "" };
  if (l.f1?.status === "kartu") return { teks: badgeLabel(l.f1.alasan_kode) || "Kode bayar perlu dicek", nada: "perhatian" };
  if ((l.pay_code_hits || []).length) return { teks: `Kode bayar ${l.pay_code_hits[0].code}`, nada: "" };
  return { teks: "Belum ada catatan", nada: "redup" };
}
