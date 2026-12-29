/**
 * PP-41 — uang yang sudah tercatat dibatalkan dari dokumennya. Satu rute untuk semua jenis: `/api/pembatalan/{jenis}/{id}` (`backend/services/pembatalan.py`).
 *
 * `IZIN` = izin tiap jenis (semuanya wajib), sama dengan izin mencatat uangnya. Server yang memutuskan; daftar ini hanya menyembunyikan tombol.
 * Penjaga `verify_pembatal_kas.py` memerah bila daftarnya berbeda dari server, atau ada jenis yang tombolnya tidak dipasang di layar mana pun.
 */
import { canCurrent } from "../config/roles";

export const IZIN = {
  bayar_biaya_masuk: [["landed_cost", "pay"]],
  biaya_masuk: [["landed_cost", "approve"]],
  bayar_uang_muka: [["supplier_prepayment", "pay"]],
  kembali_uang_muka: [["supplier_prepayment", "pay"]],
  bayar_reimbursement: [["reimbursement", "pay"]],
  terima_setoran: [["cash_holding", "approve"]],
  cair_pd: [["cash_advance", "disburse"]],
  pd_kembali_utuh: [["cash_advance", "disburse"]],
  lpj: [["cash_settlement", "approve"]],
  bayar_lebih_lpj: [["cash_settlement", "pay"]],
  terima_sisa_lpj: [["cash_settlement", "pay"]],
  bayar_denda: [["penalty", "pay"]],
  perolehan_aset: [["fixed_asset", "create"]],
  bayar_gaji: [["payroll", "pay"]],
  pelunasan_kurang_kas: [["cash", "approve"]],
  pelunasan_antar_pt: [["interco", "settle"]],
  cair_pinjaman: [["interco_finance", "view"], ["interco", "approve"]],
  angsur_pinjaman: [["interco_finance", "view"], ["interco", "settle"]],
  bayar_tagihan_insentif: [["interco", "settle"]],
  bayar_pindah_aset: [["fixed_asset", "update"]],
};

/** `biaya` = uang muka vendor biaya: izinnya tagihan biaya (`expense_bill.pay`), sama dengan membayarnya. */
export const bolehBatalkan = (jenis, { biaya = false } = {}) => (biaya && jenis.endsWith("uang_muka") ? [["expense_bill", "pay"]] : IZIN[jenis] || [["__tidak_ada__", "x"]])
  .every(([modul, aksi]) => canCurrent(modul, aksi));

export const alamatBatal = (jenis, docId, butir = "") => `/pembatalan/${jenis}/${docId}${butir !== "" ? `?butir=${encodeURIComponent(butir)}` : ""}`;
