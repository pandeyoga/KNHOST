/**
 * KodeSkuAcc — KODE (22 Des, R-12) — bagian "Kode SKU" di layar ACC spesifikasi R&D (panel Master data sample, rincian
 * spesifikasi, keputusan pemenang, Persetujuan Saya), menurut `kode_sku` dari server (`rnd_spec_service.kode_sku_acc`,
 * aturan sama dengan ACC sungguhan):
 *  · `otomatis`    — induk berkode baru: kode varian dibuat sistem (`KF-WV26000001-L-ABC-001-A`), TANPA isian SKU;
 *  · `wajib`       — induk berkode format lama: isian Kode SKU wajib (tidak ada lagi SKU `RND-…` otomatis);
 *  · `konsep`      — SKU konsep yang dipilih di spesifikasi dipakai, tanpa isian;
 *  · `tanpa_induk` — belum ada induk artikel: arahan memilihnya dulu (ACC ditolak server `INDUK_WAJIB`).
 * Tanpa `kode_sku` (jawaban server lama) → isian SKU wajib seperti `wajib`.
 */
export const modeSkuAcc = (kodeSku) => kodeSku?.mode || "";

/** Isian SKU diperlukan? (induk format lama / tanpa info). */
export const perluSkuAcc = (kodeSku) => ["wajib", ""].includes(modeSkuAcc(kodeSku));

/** Boleh menekan ACC? Tanpa induk tidak; SKU ketikan (bila perlu) minimal 3 huruf. */
export const bolehAccSku = (kodeSku, sku) => modeSkuAcc(kodeSku) !== "tanpa_induk"
  && (!perluSkuAcc(kodeSku) || String(sku || "").trim().length >= 3);

/** SKU yang dikirim ke server: hanya bila memang diketik (induk berkode baru / SKU konsep → kosong). */
export const skuKirimAcc = (kodeSku, sku) => (perluSkuAcc(kodeSku) ? String(sku || "").trim().toUpperCase() : "");

export default function KodeSkuAcc({ kodeSku, sku = "", onSku, inputTestId, testId = "kode-sku-acc", placeholder = "mis. KNWVN0012-NAVY" }) {
  const mode = modeSkuAcc(kodeSku);
  const induk = kodeSku?.induk_nama ? `induk ${kodeSku.induk_nama}` : "induk artikel";
  if (mode === "otomatis") {
    return (
      <p data-testid={`${testId}-otomatis`} className="text-fs-12 text-kn-text-2">
        Kode SKU dibuat otomatis dari {induk} (<span className="font-mono">{kodeSku.induk_kode}-001-A</span>, …) — tidak perlu diketik.
      </p>
    );
  }
  if (mode === "konsep") {
    return (
      <p data-testid={`${testId}-konsep`} className="text-fs-12 text-kn-text-2">
        Memakai SKU konsep <b className="font-mono">{kodeSku.sku}</b> yang dipilih di spesifikasi.
      </p>
    );
  }
  if (mode === "tanpa_induk") {
    return (
      <p data-testid={`${testId}-tanpa-induk`} role="alert" className="rounded-md bg-kn-warning-soft px-2.5 py-1.5 text-fs-12 text-kn-warning-text">
        Spesifikasi ini belum punya induk artikel. Ubah spesifikasi dan pilih atau buat induk artikel (PT, kategori, asal,
        pemasok) dulu — kode produk dibuat otomatis dari induk itu.
      </p>
    );
  }
  return (
    <label className="grid gap-1 text-fs-12 font-semibold text-kn-text-2" data-testid={`${testId}-wajib`}>
      {mode === "wajib"
        ? `Kode SKU * (wajib — ${induk} masih berkode format lama, min. 3 huruf)`
        : "Kode SKU produk baru (wajib, min. 3 huruf)"}
      <input className="field font-normal" data-testid={inputTestId} value={sku} placeholder={placeholder}
        onChange={(e) => onSku?.(e.target.value.toUpperCase())} />
    </label>
  );
}
