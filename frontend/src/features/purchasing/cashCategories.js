/**
 * cashCategories — kategori kas manual (Kas & Bank › Transaksi Kas) dan label kategori kas lama.
 *
 * Satu sumber untuk form Catat Transaksi (`CashManagementView`), bagian "Menunggu persetujuan" dan pratinjau pengajuan
 * kas keluar (`features/finance/cashout/`). Berkas data tanpa React supaya isi pratinjau bisa memakainya tanpa
 * mengimpor layar (registri pratinjau ↔ layar tidak boleh saling impor).
 *
 * Kas & Bank 1 (Tugas 5/6) — kategori "Transfer / Top-up" DITUTUP untuk kas manual baru (setor tunai, isi kas kecil, dan
 * pindah antar rekening lewat Pindah Dana). Kas & Bank 2 (Tugas 1/4, C5) — "Pembelian" dan "Gaji / Upah" DITUTUP
 * (`cash_ledger.PESAN_KATEGORI_PEMBELIAN_GAJI_DITUTUP`): barang lewat PO/tagihan pemasok, gaji lewat Proses Gaji, belanja
 * kecil kebutuhan kantor pakai Operasional. Labelnya tetap untuk kas LAMA berkategori itu (daftar, CSV, pratinjau).
 *
 * G1-A (FIX-14, 14-KK-03) — kategori bisa terikat arah (`arah`): "Setoran Modal" hanya untuk uang MASUK (dulu kas keluar
 * berkategori ini dijurnal ke beban 6-4000), "Prive" hanya untuk uang KELUAR (uang perusahaan diambil pemilik; akunnya
 * dari Pemetaan Akun, ditolak server bila belum dipetakan). Form memakai `kategoriUntukArah`.
 */
export const CATEGORIES = [
  { value: "operasional", label: "Operasional" },
  { value: "modal", label: "Setoran Modal", arah: "in" },
  { value: "prive", label: "Prive (diambil pemilik)", arah: "out" },
  { value: "lain", label: "Lain-lain" },
];

/** Pilihan kategori form untuk arah kas (`in` | `out`): kategori tanpa `arah` berlaku untuk keduanya. */
export const kategoriUntukArah = (arah) =>
  CATEGORIES.filter((c) => !c.arah || c.arah === arah).map(({ value, label }) => ({ value, label }));

/** Kategori yang dipilih masih berlaku untuk arah baru? Bila tidak, form kembali ke "operasional". */
export const kategoriSahUntukArah = (kategori, arah) =>
  kategoriUntukArah(arah).some((c) => c.value === kategori) ? kategori : "operasional";

export const CATEGORY_LABEL = {
  ...Object.fromEntries(CATEGORIES.map((c) => [c.value, c.label])),
  pembelian: "Pembelian", gaji: "Gaji / Upah", penagihan: "Penagihan", transfer: "Transfer / Top-up",
  "pindah dana": "Pindah Dana", "biaya bank": "Biaya bank",
};

export const categoryLabel = (c) => {
  if (!c) return "—";
  const s = String(c);
  return CATEGORY_LABEL[s] || (s.charAt(0).toUpperCase() + s.slice(1)).replace(/_/g, " ");
};
