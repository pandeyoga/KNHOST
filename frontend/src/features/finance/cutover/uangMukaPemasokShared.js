/**
 * uangMukaPemasokShared — Kas & Bank bagian 4 (Tugas 4b): aturan layar Pindah saldo uang muka pemasok (spesifikasi §5.4,
 * §7.9.1–§7.9.2), pola `cutoverShared` (Kas & Bank 1).
 *
 * Server: `backend/services/supplier_advance_cutover_service.py` (rute `/api/uang-muka-pemasok/pindah/...`, semua
 * `accounting.manage`). Kalimat 409 yang dikenali layar disalin persis dari server: angka berubah sejak usulan disiapkan
 * (`PESAN_ANGKA_BERUBAH`) — di sini TIDAK cukup dimuat ulang (beda dengan Kas & Bank 1): usulan ditolak lalu disiapkan ulang.
 */
import { formatCurrency, formatDate } from "../../../utils/formatters";

export const PESAN_ANGKA_BERUBAH = "Angka uang muka pemasok berubah sejak usulan ini disiapkan. Tolak usulan ini, lalu "
  + "siapkan ulang.";
export const PESAN_SUDAH_DIPUTUS = "Usulan ini sudah tidak menunggu persetujuan. Tutup lalu muat ulang.";

const rp = (v) => formatCurrency(Number(v) || 0);

/** Kolom buku pembantu per pemasok (urutan = urutan server `supplier_advance_service.KOLOM`) dan judulnya. */
export const KOLOM_PEMASOK = [
  { key: "dari_kas", label: "Lebih bayar (kas)", tanda: "+" },
  { key: "dipotong_terjurnal", label: "Dipotong kontrabon", tanda: "−" },
  { key: "dari_kasus", label: "Dari kasus", tanda: "+" },
  { key: "refund_kasus", label: "Dikembalikan pemasok", tanda: "−" },
  // G5-B — Uang Muka Pemasok (UMP) dibayar, dipotong ke tagihan/faktur jasa, dikembalikan lewat UMP atau jaminan hangus.
  { key: "dari_ump", label: "Uang muka langsung", tanda: "+" },
  { key: "dipotong_tagihan", label: "Dipotong tagihan", tanda: "−" },
  { key: "kembali_hangus", label: "Kembali / hangus (UMP)", tanda: "−" },
];

/**
 * Alasan tombol "Siapkan pindah saldo" nonaktif (kalimat tertulis di sebelahnya, bukan tooltip); "" = boleh.
 * Urutan = urutan penolakan server `siapkan`: PT sudah pindah (tanggal ditulis pemformat baku, bukan ISO server) → usulan
 * hidup (kalimat server) → penahan (ringkas; kalimat lengkap per penahan tampil di daftar penahan di bawah).
 */
export function alasanTidakBisaSiapkan(pv, { canManage }) {
  if (!canManage) return "Menyiapkan pindah saldo butuh akses Akuntansi tingkat kelola.";
  if (!pv) return "Pratinjau belum dimuat.";
  if (pv.aktif) {
    return `${pv.pt || "PT ini"} sudah memakai akun uang muka pemasok sendiri sejak ${formatDate(pv.aktif_sejak)} — `
      + "pindah saldo hanya sekali per PT.";
  }
  const penahan = pv.penahan || [];
  if (!pv.usulan && penahan.length) {
    return `Belum bisa disiapkan: ${penahan.length} hal harus diselesaikan dulu — rinciannya di bawah.`;
  }
  return pv.bisa_siapkan ? "" : (pv.alasan || "Pindah saldo belum bisa disiapkan.");
}

/** Tempat menyelesaikan tiap jenis penahan (`penahan[].jenis` dari server) → tombol ke layarnya. */
export const TOMBOL_PENAHAN = {
  potongan_gagal: { view: "posting-failures", label: "Buka Posting Gagal" },
  kas_tertunda: { view: "posting-failures", label: "Buka Posting Gagal" },
  kasus_tertunda: { view: "posting-failures", label: "Buka Posting Gagal" },
  kontrabon_belum_dibayar: { view: "contra-bons", label: "Buka Kontrabon" },
  baris_negatif: { view: "finance-cases", label: "Buka Kasus Keuangan" },
  akun_pemasok_bersaldo: { view: "general-ledger", label: "Buka Jurnal" },
};

/** Tombol unik (per view) untuk penahan yang bisa diselesaikan di layar lain. */
export function tombolPenahan(penahan) {
  const out = [];
  for (const p of penahan || []) {
    const t = TOMBOL_PENAHAN[p.jenis];
    if (t && !out.some((o) => o.view === t.view)) out.push(t);
  }
  return out;
}

/** Usulan yang ditampilkan: usulan hidup (membawa `kontrol` untuk pembaca) atau usulan terakhir PT itu. */
export const usulanTampil = (pv) => pv?.usulan || pv?.usulan_terakhir || null;

/** Nominal usulan: dipindah sesudah disetujui (`total_dipindah`, termasuk susulan), selain itu total saat disiapkan. */
export const nominalUsulan = (u) => Number(u?.status === "disetujui" ? u.total_dipindah : u?.total) || 0;

/**
 * Alasan tombol Setujui (pop-up, angka dimuat ulang) nonaktif; "" = boleh. Urutan = urutan penolakan server `setujui`:
 * usulan sudah diputus → penahan → sidik berubah sejak disiapkan.
 */
export function alasanTidakBisaSetujui(pv, usulan) {
  if (!pv) return "";
  if (!pv.usulan || pv.usulan.id !== usulan?.id || pv.usulan.status !== "menunggu") return PESAN_SUDAH_DIPUTUS;
  if ((pv.penahan || []).length) return (pv.penahan || []).map((p) => p.kalimat).join(" ");
  if (pv.sidik !== usulan.sidik) return PESAN_ANGKA_BERUBAH;
  return "";
}

/** Selisih akun uang muka pemasok vs buku pembantu PT yang sudah pindah (sen dibulatkan); 0 = cocok. */
export const selisihSesudahPindah = (pv) => Math.round(((Number(pv?.saldo_akun_pemasok) || 0) - (Number(pv?.total) || 0)) * 100) / 100;

/** Kalimat pemeriksa sesudah pindah: akun uang muka pemasok = buku pembantu. */
export function kalimatSesudahPindah(pv) {
  const s = selisihSesudahPindah(pv);
  if (Math.abs(s) < 0.005) return `Saldo akun ${pv.akun_pemasok} sama dengan buku pembantu uang muka pemasok (${rp(pv.total)}).`;
  return `Saldo akun ${pv.akun_pemasok} ${rp(pv.saldo_akun_pemasok)} berselisih ${rp(s)} dengan buku pembantu uang muka `
    + `pemasok ${rp(pv.total)}. Periksa jurnal yang menyentuh akun itu tanpa dokumen uang muka pemasok.`;
}

/** Riwayat usulan (`jejak[].aksi` server) → kata kerja. */
export const AKSI_JEJAK = {
  siapkan: "Disiapkan", setujui: "Disetujui", tolak: "Ditolak", lanjutkan: "Dilanjutkan",
  setujui_gagal: "Persetujuan terhenti", selesai: "Selesai",
};
export const aksiJejak = (a) => AKSI_JEJAK[a] || a || "—";
