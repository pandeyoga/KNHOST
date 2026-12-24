/**
 * hrCsv — kolom Unduh CSV daftar SDM (INV-UI-07; dipakai `PaginationBar exportConfig`). Isinya sama dengan yang tampil di
 * daftarnya: angka yang disembunyikan server menurut izin tetap kosong di berkas. Butir Excel memakai Pusat Export
 * (`unduhExcel` → `exportSpec`); saringan yang belum bisa diikuti berkas Excel mematikan butirnya dengan alasan tertulis.
 */
import { LEAVE_TYPE_LABEL } from "./leaveUtils";
import { RUN_STATUS, runTypeLabel, slipDeductions } from "./payrollUtils";
import { labelKaryawan, labelKehadiran, labelPengajuan } from "./hrShared";

const BELUM_IKUT = "Pencarian atau saringan ini belum bisa diikuti berkas Excel. Kosongkan dulu, atau pakai CSV.";
export const unduhExcel = (dataset, label, filters = [], belumIkut = false) => ({ dataset, label, filters, unsupported: belumIkut ? BELUM_IKUT : "" });

export const CSV_KARYAWAN = [
  { key: "code", header: "Kode" }, { key: "name", header: "Nama" }, { key: "position_name", header: "Jabatan" },
  { key: "department_name", header: "Departemen" }, { key: "employment_type", header: "Tipe" }, { key: "join_date", header: "Tanggal masuk", type: "date" },
  { header: "Gaji pokok", type: "num", get: (e) => (e.pii_redacted ? "" : e.base_salary) }, { header: "Status", get: (e) => labelKaryawan(e.status) },
];
export const CSV_KEHADIRAN = [
  { key: "date", header: "Tanggal", type: "date" }, { key: "employee_code", header: "Kode" }, { key: "employee_name", header: "Karyawan" },
  { key: "shift_name", header: "Shift" }, { header: "Masuk", get: (r) => String(r.clock_in || "").slice(11, 16) },
  { header: "Keluar", get: (r) => String(r.clock_out || "").slice(11, 16) }, { key: "late_min", header: "Telat (menit)", type: "num" },
  { key: "work_min", header: "Lama kerja (menit)", type: "num" }, { header: "Status", get: (r) => labelKehadiran(r.status) },
];
export const CSV_CUTI = [
  { key: "employee_name", header: "Karyawan" }, { header: "Jenis", get: (r) => LEAVE_TYPE_LABEL[r.leave_type] || r.leave_type },
  { key: "date_from", header: "Mulai", type: "date" }, { key: "date_to", header: "Sampai", type: "date" }, { key: "days", header: "Hari kerja", type: "num" },
  { key: "reason", header: "Alasan" }, { header: "Sisa cuti (hari)", type: "num", get: (r) => r.saldo?.remaining ?? "" },
  { header: "Status", get: (r) => labelPengajuan(r.status) },
];
export const CSV_LEMBUR = [
  { key: "employee_name", header: "Karyawan" }, { key: "date", header: "Tanggal", type: "date" }, { key: "hours", header: "Jam", type: "num" },
  { key: "reason", header: "Alasan" }, { header: "Status", get: (r) => labelPengajuan(r.status) },
];
export const CSV_PROSES_GAJI = [
  { key: "period", header: "Periode" }, { key: "number", header: "Nomor" }, { header: "Jenis", get: (r) => runTypeLabel(r.run_type) },
  { header: "Karyawan", type: "num", get: (r) => r.totals?.employees ?? 0 }, { header: "Pendapatan", type: "num", get: (r) => r.totals?.gross },
  { header: "Gaji bersih", type: "num", get: (r) => r.totals?.net }, { key: "paid_date", header: "Dibayar", type: "date" },
  { header: "Status", get: (r) => (RUN_STATUS[r.status] || RUN_STATUS.draft).label },
];
export const CSV_SLIP = [
  { key: "employee_name", header: "Karyawan" }, { key: "period", header: "Periode" }, { header: "Jenis", get: (s) => runTypeLabel(s.run_type) },
  { key: "gross", header: "Pendapatan", type: "num" }, { header: "Potongan", type: "num", get: (s) => slipDeductions(s) },
  { key: "pph21", header: "PPh 21", type: "num" }, { key: "net", header: "Gaji bersih", type: "num" },
];
