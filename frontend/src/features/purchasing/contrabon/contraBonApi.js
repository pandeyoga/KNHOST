/**
 * FASE G-7 — Kamus tampilan **KONTRABON** (siklus tukar faktur supplier).
 *
 * Hanya label/warna/format. Sumber kebenaran siklus, jenis potongan, tindakan
 * selisih, dan label alasan tetap di backend (`GET /api/contra-bons/meta`) supaya
 * layar tidak pernah menawarkan langkah yang tidak punya mesinnya.
 */
import { formatDate, formatDateTime } from "../../../utils/formatters";

import { todayWib } from "../../../utils/formatters";

/** Warna pil status — mengikuti bahasa visual pil status modul lain. */
/** Nada + ikon lencana status kontrabon (`<StatusBadge status {...STATUS_TAMPIL[s]} label />`). */
export const STATUS_TAMPIL = {
  draft: { tone: "neutral", icon: "draft" }, submitted: { tone: "warning", icon: "clock" }, verified: { tone: "info", icon: "check" },
  approved: { tone: "special", icon: "check" }, scheduled_payment: { tone: "info", icon: "clock" }, paid: { tone: "success", icon: "check" },
  disputed: { tone: "danger", icon: "alert" }, cancelled: { tone: "neutral", icon: "x" },
};

export const STATUS_FILTERS = [
  { value: "", label: "Semua status" },
  { value: "draft", label: "Draf" },
  { value: "submitted", label: "Diajukan" },
  { value: "verified", label: "Terverifikasi" },
  { value: "approved", label: "Disetujui" },
  { value: "scheduled_payment", label: "Dijadwalkan bayar" },
  { value: "paid", label: "Sudah dibayar" },
  { value: "disputed", label: "Sengketa" },
  { value: "cancelled", label: "Dibatalkan" },
];

// PM-T1 — pilihan cara bayar kontrabon dari daftar induk: `usePaymentMethods("keluar", cb.entity_id)`
// (`config/paymentMethods.js`); dulu `METHOD_OPTIONS` ditulis di sini.

export const CASH_TYPE_OPTIONS = [
  { value: "kas_besar", label: "Kas Besar" },
  { value: "kas_kecil", label: "Kas Kecil" },
];

/** Jenis selisih 3-way — kalimat singkat untuk kepala baris pengecualian. */
export const EXCEPTION_TYPE_LABEL = {
  qty_over_billed: "Ditagih lebih banyak dari yang diterima",
  price_variance: "Harga faktur berbeda dari harga PO",
  supplier_mismatch: "Pemasoknya bukan pemasok PO-nya",
};

/** Peristiwa jejak waktu → kalimat manusia. */
export const EVENT_LABEL = {
  dibuat: "Kontrabon dibuat",
  perlu_setuju_lagi: "Kembali menunggu persetujuan",
  potongan_ditarik: "Potongan ditarik",
  diajukan: "Diajukan untuk verifikasi",
  diverifikasi: "3-way match diverifikasi",
  disetujui: "Disetujui",
  dijadwalkan: "Pembayaran dijadwalkan",
  dibayar: "Pembayaran dicatat",
  pembayaran_dibatalkan: "Pembayaran dibatalkan",   // perbaikan G4 (X-1)
  potongan: "Potongan ditambah",
  potongan_hapus: "Potongan dihapus",
  keputusan: "Keputusan selisih",
  sengketa: "Disengketakan",
  dibatalkan: "Dibatalkan",
};

// PK-42 (UX-18) — satu pemformat tanggal WIB bersama (`utils/formatters`); dulu zona perangkat / bentuk sendiri.
export const fmtDate = (s) => formatDate(s);

export const fmtDateTime = (s) => formatDateTime(s);

/** Tanggal hari ini `YYYY-MM-DD` menurut WIB (dulu zona perangkat — salah di perangkat yang tidak berzona WIB). */
export const todayISO = () => todayWib();

/** Umur/sisa hari dalam kalimat manusia, bukan angka telanjang. */
export function humanDays(days) {
  const n = Number(days || 0);
  if (n <= 0) return "hari ini";
  if (n === 1) return "1 hari";
  return `${Math.round(n)} hari`;
}

/** Kalimat SLA verifikasi untuk satu kontrabon. */
export function slaText(cb) {
  const sla = cb?.sla || {};
  if (!sla.sla_days) return "—";
  if (["paid", "cancelled"].includes(cb.status)) return "Selesai";
  if (sla.overdue) return `Terlambat, sudah ${humanDays(sla.age_days)}`;
  const left = Math.max(0, Number(sla.sla_days || 0) - Number(sla.age_days || 0));
  return `Sisa ${humanDays(left)}`;
}

/**
 * Langkah BERIKUTNYA yang wajar untuk satu kontrabon — dipakai tombol utama
 * panel detail supaya petugas tidak perlu menghafal urutan siklus.
 * `null` bila memang tidak ada langkah lanjutan (lunas / dibatalkan).
 */
export function nextStep(cb) {
  switch (cb?.status) {
    case "draft": return { action: "submit", label: "Ajukan ke verifikasi" };
    case "submitted": return { action: "verify", label: "Verifikasi 3-way match" };
    case "verified": return { action: "approve", label: "Setujui kontrabon" };
    case "approved": return { action: "schedule", label: "Jadwalkan pembayaran" };
    case "scheduled_payment": return { action: "pay", label: "Catat pembayaran" };
    case "disputed": return { action: "submit", label: "Ajukan ulang setelah koreksi" };
    default: return null;
  }
}

/** Daftar pengecualian 3-way yang BELUM diputus (dipakai badge & modal keputusan). */
export function pendingExceptions(cb) {
  const decided = new Set((cb?.decisions || []).map((d) => d.exception_key));
  const out = [];
  (cb?.bills || []).forEach((b) => {
    ((b.match || {}).exceptions || []).forEach((e) => {
      if (!decided.has(e.key)) out.push(e);
    });
  });
  return out;
}
