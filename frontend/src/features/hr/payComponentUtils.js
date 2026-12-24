// Aturan dan label bersama layar Komponen Gaji dan Masukan Bulanan (dulu satu layar).
import { formatCurrency } from "../../utils/formatters";

export const TEKS_SEMUA_PT = "Pilih satu PT dulu";
export const KIND_LABEL = { pendapatan: "Pendapatan", potongan: "Potongan", tanggungan_perusahaan: "Tanggungan perusahaan" };
export const CALC_LABEL = { tetap_bulanan: "Tetap bulanan", per_jam: "Per jam", masukan: "Masukan", undang_undang: "Menurut undang-undang",
  absensi: "Dari absensi & pengaturan", per_hari_hadir: "Per hari hadir", persen_dasar: "Persen gaji pokok" };
/** PY-T3 — cara hitung yang boleh dipilih untuk komponen baru. */
export const CALC_BARU = [{ value: "masukan", label: "Masukan (nilai dari Masukan Bulanan)" },
  { value: "per_hari_hadir", label: "Per hari hadir (nilai × hari hadir)" }, { value: "persen_dasar", label: "Persen gaji pokok" }];
export const RATE_CALCS = ["per_hari_hadir", "persen_dasar"];
/** Teks nilai komponen ber-rate ("Rp 25.000/hari hadir", "1 % gaji pokok"); "" bila bukan. */
export function teksNilai(c) {
  if (c?.calc === "per_hari_hadir") return `${formatCurrency(c.rate)}/hari hadir`;
  if (c?.calc === "persen_dasar") return `${String(c.rate ?? "").replace(".", ",")} % gaji pokok`;
  return "";
}
export const RUN_TYPE_LABEL = { regular: "Reguler", thr: "THR", susulan: "Susulan" };
export const SOURCE_LABEL = { incentive_sheet: "Lembar insentif", overtime: "Lembur", cash_advance: "Kasbon", rapel: "Rapel", manual: "Isian manual",
  reimbursement: "Reimbursement" };   // G5-C (KK-1, O7-5) — klaim reimbursement karyawan lewat slip gaji
/** Status masukan: ikon + teks + warna (bukan warna saja). */
export const INPUT_STATUS = {
  pending: { label: "Menunggu disahkan", tone: "warning", icon: "clock" },
  approved: { label: "Disahkan", tone: "info", icon: "check" },
  used: { label: "Terpakai", tone: "success", icon: "lock" },
  cancelled: { label: "Dibatalkan", tone: "neutral", icon: "ban" },
};

/** Alasan tombol "Tambah komponen" mati (ditulis di samping tombol — bukan tooltip). */
export function alasanTambahKomponen({ canWrite, canManage }) {
  if (!canWrite) return TEKS_SEMUA_PT;
  if (!canManage) return "Mengubah komponen gaji butuh izin mengatur penggajian.";
  return "";
}
/** Alasan tombol "Tambah masukan" mati. */
export function alasanTambahMasukan({ canWrite, canCreate }) {
  if (!canWrite) return TEKS_SEMUA_PT;
  if (!canCreate) return "Menambah masukan butuh izin menyiapkan gaji.";
  return "";
}

/** Galat isian komponen baru (sebelum kirim); "" = siap. */
export function galatKomponen(f) {
  if (!/^[A-Z][A-Z0-9_]{1,29}$/.test(String(f.code || ""))) return "Kode 2–30 huruf besar, angka, atau garis bawah, diawali huruf (mis. BONUS).";
  if (!String(f.name || "").trim()) return "Isi nama komponen.";
  if (f.kind === "potongan" && !String(f.account_code || "").trim()) return "Komponen potongan wajib punya akun.";
  if (!(f.allowed_run_types || []).length) return "Pilih minimal satu jenis proses gaji.";
  if (RATE_CALCS.includes(f.calc)) {
    const r = Number(f.rate);
    if (!Number.isFinite(r) || r <= 0 || (f.calc === "persen_dasar" && r > 100)) return "Nilai per hari hadir harus lebih dari 0; persen gaji pokok 0–100.";
  }
  return "";
}
/** Galat isian masukan baru; "" = siap. */
export function galatMasukan(f) {
  if (!f.employee_id) return "Pilih karyawan.";
  if (!f.component_code) return "Pilih komponen.";
  if (!f.pay_period) return "Pilih periode bayar.";
  const n = Number(f.amount);
  if (!Number.isInteger(n) || n === 0) return "Nominal harus rupiah bulat dan tidak nol (boleh negatif untuk penyesuaian).";
  if (!String(f.reason || "").trim()) return "Alasan wajib diisi.";
  return "";
}

/** Tiga tanda komponen dalam satu sel ("Dasar BPJS, Dasar lembur" / "—"). */
export function tandaKomponen(c) {
  const on = [c.in_bpjs_base && "Dasar BPJS", c.in_overtime_base && "Dasar lembur", c.prorate && "Diprorata"].filter(Boolean);
  return on.length ? on.join(", ") : "—";
}
