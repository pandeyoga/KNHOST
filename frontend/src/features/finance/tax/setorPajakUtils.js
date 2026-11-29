/**
 * setorPajakUtils — G1-B (TAX-S) pembantu murni tab Setor pajak (`TaxRemittancePanel.jsx`): teks alasan tombol mati,
 * galat isian, kalimat selisih, status untuk `StatusBadge`. Dipisah dari komponen (putaran 1, M-13: batas ukuran berkas).
 */
import { parseDecimal } from "../../../utils/decimalInput";

export const TEKS_SEMUA_PT = "Pilih satu PT dulu";
export const TEKS_TANPA_IZIN = "Membuat setor pajak butuh izin membuat setor pajak.";
export const STATUS_OPSI = [{ key: "semua", label: "Semua status" }, { key: "draf", label: "Draf" },
  { key: "diposting", label: "Diposting" }, { key: "memposting", label: "Sedang diposting" }, { key: "batal", label: "Dibatalkan" }];

/** Rupiah bersen (setoran PPh bisa bersen) — bilangan bulat tampil sama dengan formatCurrency. */
export const rpSen = (n) => new Intl.NumberFormat("id-ID", { style: "currency", currency: "IDR", minimumFractionDigits: 0,
  maximumFractionDigits: 2 }).format(Number(n) || 0);

/** Status baris untuk `StatusBadge`: ikon + teks + nada (label sama dengan server `STATUS_LABEL`). */
export function statusSetor(d) {
  if (d.status === "batal") return { tone: "neutral", icon: "x", label: "Dibatalkan" };
  if (d.status === "diposting") return { tone: "success", icon: "check", label: "Diposting" };
  if (d.status === "membatalkan") return { tone: "warning", icon: "clock", label: "Sedang dibatalkan" };
  if (d.status === "memposting") {
    return d.gl_status === "failed" ? { tone: "danger", icon: "alert", label: "Jurnal gagal" }
      : { tone: "warning", icon: "clock", label: "Sedang diposting" };
  }
  return { tone: "info", icon: "draft", label: "Draf" };
}

/** Alasan tombol "Buat setor pajak" mati (ditulis di samping tombol — bukan tooltip). "" = boleh. */
export function alasanTidakBisaBuat({ canWrite, canCreate, jenisCount = null, jenisGagal = false }) {
  if (!canWrite) return TEKS_SEMUA_PT;
  if (!canCreate) return TEKS_TANPA_IZIN;
  if (jenisGagal) return "Jenis setor pajak tidak bisa dimuat — muat ulang halaman.";
  if (jenisCount === 0) return "Belum ada jenis setor pajak yang aktif (Pengaturan › Pajak › Setor pajak).";
  return "";
}

/** Galat isian form (sebelum kirim); "" = siap dikirim. */
export function galatFormSetor(f) {
  const n = parseDecimal(f.nominal);
  if (!f.jenis || !f.masa) return "Pilih jenis dan masa pajak.";
  if (!(n > 0)) return "Nominal harus lebih dari 0.";
  if (!f.tanggal_setor) return "Isi tanggal setor.";
  return "";
}

/** Kalimat selisih nominal terhadap sisa kewajiban buku besar ("" bila sama atau sisa tidak diketahui). */
export function teksSelisih(nominal, sisa) {
  if (sisa == null || nominal == null || nominal === "") return "";
  const sel = Math.round(((Number(nominal) || 0) - (Number(sisa) || 0)) * 100) / 100;
  if (Math.abs(sel) < 0.005) return "";
  return sel > 0 ? `Lebih ${rpSen(sel)} dari sisa kewajiban.` : `Kurang ${rpSen(-sel)} dari sisa kewajiban.`;
}
