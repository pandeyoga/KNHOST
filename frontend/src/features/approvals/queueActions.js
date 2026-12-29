/**
 * queueActions — isi satu antrean persetujuan (`GET /approvals/queue-board/{key}`, sumber yang sama dengan angka beranda)
 * dan keputusan langsung dari barisnya. Dipakai Pusat Persetujuan di komputer dan tab Persetujuan di HP.
 *
 * Aturannya tetap di server: tombol hanya ada bila server mengirim `action` (izin, pemisahan tugas, ambang nilai).
 */
import axios, { API } from "../../services/apiClient";
import { askConfirm, askReason } from "../../services/confirmService";
import { formatCurrency, formatPeriod } from "../../utils/formatters";

export const ISI_ANTREAN = 200;

/** Isi lengkap satu antrean. Jawaban tanpa daftar → `null` (pemanggil memakai cuplikan yang sudah ada). */
export async function muatAntrean(key) {
  const res = await axios.get(`${API}/approvals/queue-board/${key}`, { params: { limit: ISI_ANTREAN } });
  return Array.isArray(res.data?.rows) ? { rows: res.data.rows, hidden: res.data.hidden || 0 } : null;
}

/** Nama antrean tanpa buntut "menunggu ACC/keputusan" — di Pusat Persetujuan semuanya memang menunggu. Kontrabon punya dua
 *  antrean (verifikasi, persetujuan) sehingga namanya tetap utuh. */
export const namaAntrean = (label) => {
  const t = String(label || "").replace(/^Payroll\b/, "Penggajian");
  return /^Kontrabon menunggu/.test(t) ? t
    : t.replace(/ menunggu (ACC|keputusan|persetujuan|pengesahan)\b.*$/, "").replace(/ menunggu$/, "");
};
/** Periode "2026-08" di judul → "Agustus 2026". */
export const judulBaris = (t) => String(t || "")
  .replace(/\b(\d{4}-\d{2})\b(?!-)/g, (m) => formatPeriod(m)).replace(/\bPayroll\b/g, "Penggajian");
export const lamaTunggu = (days) => (Number(days) > 0 ? `${days} hari` : "< 1 hari");
/** Lama menunggu dari tanggal pengajuan (hari penuh 24 jam). */
export const hariSejak = (iso) => {
  const t = iso ? new Date(iso).getTime() : NaN;
  return Number.isNaN(t) ? null : Math.max(0, Math.floor((Date.now() - t) / 86400000));
};
export const nadaTunggu = (days) => (days >= 7 ? "font-semibold text-kn-danger-text" : days >= 3 ? "text-kn-warning-text" : "text-kn-text-2");

/** Kalimat sebelum memutus dari baris. PG-1109 — selisih tagihan dengan PO/penerimaan (`peringatan` dari server) selalu disebut, dari
 *  Pusat Persetujuan, papan beranda, maupun HP. */
export const pesanBaris = (row) => [
  [judulBaris(row?.title), row?.amount > 0 ? formatCurrency(row.amount) : ""].filter(Boolean).join(" · "),
  row?.peringatan ? `Ada selisih: ${row.peringatan}.` : ""].filter(Boolean).join(". ");

/**
 * Jalankan keputusan yang dikirim server untuk satu baris. `null` = dibatalkan pengguna; galat server dilempar.
 * Catatan hanya ditanyakan bila dokumennya memang menyimpan catatan (`note_field`).
 */
export async function putuskanBaris(row, testId = "antrean-putuskan") {
  const a = row?.action;
  if (!a || a.blocked_reason) return null;
  const title = `${a.label} ${row.number}?`;
  const message = pesanBaris(row);
  const body = { ...(a.body || {}) };
  if (a.note_field) {
    const note = await askReason({ title, message, confirmLabel: a.label, reasonLabel: "Catatan (opsional)", reasonRequired: false,
      reasonPlaceholder: "Boleh dikosongkan", testId });
    if (note === null) return null;
    // Catatan kosong tidak dikirim supaya catatan bawaan server tidak tertimpa.
    if (note) body[a.note_field] = note;
  } else if (!(await askConfirm({ title, message, confirmLabel: a.label, testId }))) return null;
  await axios.post(`${API}${a.path}`, body);
  return { label: a.label };
}
