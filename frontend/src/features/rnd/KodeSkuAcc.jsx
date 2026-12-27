/**
 * KodeSkuAcc — KODE (22 Des, R-12) — bagian "Kode SKU" di layar ACC spesifikasi R&D (panel Master data sample, rincian
 * spesifikasi, keputusan pemenang, Persetujuan Saya), menurut `kode_sku` dari server (`rnd_spec_service.kode_sku_acc`,
 * aturan sama dengan ACC sungguhan):
 *  · `otomatis`    — induk berkode baru: kode varian dibuat sistem (`KF-WV26000001-L-ABC-001-A`), TANPA isian SKU;
 *  · `wajib`       — induk berkode format lama: isian Kode SKU wajib (tidak ada lagi SKU `RND-…` otomatis);
 *  · `konsep`      — SKU konsep yang dipilih di spesifikasi dipakai, tanpa isian;
 *  · `tanpa_induk` — belum ada induk artikel: arahan memilihnya dulu (ACC ditolak server `INDUK_WAJIB`).
 * `warna_beda` (T-31) — varian yang dipilih berwarna lain dari labdipnya: sebabnya tampil dan ACC-nya mati.
 * Tanpa `kode_sku` (jawaban server lama) → isian SKU wajib seperti `wajib`.
 */
export const modeSkuAcc = (kodeSku) => kodeSku?.mode || "";

/** Isian SKU diperlukan? (induk format lama / tanpa info). */
export const perluSkuAcc = (kodeSku) => ["wajib", ""].includes(modeSkuAcc(kodeSku));

/** Boleh menekan ACC? Tanpa induk tidak; SKU ketikan (bila perlu) minimal 3 huruf. */
export const bolehAccSku = (kodeSku, sku) => modeSkuAcc(kodeSku) !== "tanpa_induk" && !kodeSku?.warna_beda
  && (!perluSkuAcc(kodeSku) || String(sku || "").trim().length >= 3);

/** SKU yang dikirim ke server: hanya bila memang diketik (induk berkode baru / SKU konsep → kosong). */
export const skuKirimAcc = (kodeSku, sku) => (perluSkuAcc(kodeSku) ? String(sku || "").trim().toUpperCase() : "");

export default function KodeSkuAcc({ kodeSku, sku = "", onSku, inputTestId, testId = "kode-sku-acc", placeholder = "Contoh: KNWVN0012-NAVY" }) {
  const mode = modeSkuAcc(kodeSku);
  const induk = kodeSku?.induk_nama ? `induk ${kodeSku.induk_nama}` : "induk artikel";
  if (kodeSku?.warna_beda) {
    return (
      <p data-testid={`${testId}-warna-beda`} role="alert" className="notice-bar warning">
        <span>{kodeSku.warna_beda} Tekan Ubah di spesifikasinya, lalu pilih variannya lagi.</span>
      </p>
    );
  }
  if (mode === "otomatis") {
    return (
      <p data-testid={`${testId}-otomatis`} className="text-fs-12 text-kn-text-2">
        Kode barang dibuat otomatis dari {induk}, contohnya {kodeSku.induk_kode}-001-A.
      </p>
    );
  }
  if (mode === "konsep") {
    return (
      <p data-testid={`${testId}-konsep`} className="text-fs-12 text-kn-text-2">
        Memakai kode barang konsep <b>{kodeSku.sku}</b> dari spesifikasi.
      </p>
    );
  }
  if (mode === "tanpa_induk") {
    return (
      <p data-testid={`${testId}-tanpa-induk`} role="alert" className="notice-bar warning">
        <span>Spesifikasi ini belum punya induk artikel. Tekan Ubah di spesifikasinya dan pilih induknya dulu, karena kode barang dibuat dari induk itu.</span>
      </p>
    );
  }
  return (
    <label className="block" data-testid={`${testId}-wajib`}>
      <span className="field-label">Kode barang baru wajib diisi, paling sedikit 3 huruf{mode === "wajib" ? ` (${induk} masih berkode format lama)` : ""}</span>
      <input className="field" data-testid={inputTestId} value={sku} placeholder={placeholder}
        onChange={(e) => onSku?.(e.target.value.toUpperCase())} />
    </label>
  );
}
