/** G1-H — PR barang pesanan khusus: memilih pemasok yang bukan pemenang sample butuh alasan (diperiksa server), dan
    peringatan yang sama dengan panel Pemenuhan pesanannya ditampilkan sesudah PO dibuat. */
const dariPesananKhusus = (pr) => pr?.source === "special_order" || (pr?.special_order_ids || []).length > 0;

export function AlasanPemasok({ prs, value, onChange, testId }) {
  if (!prs.some(dariPesananKhusus)) return null;
  return (
    <label className="mb-2 grid gap-1">
      <span className="field-label">Alasan memilih pemasok</span>
      <input className="field w-full" value={value} onChange={(e) => onChange(e.target.value)} data-testid={testId}
        placeholder="Wajib bila bukan pemenang sample" />
      <span className="text-fs-12 text-[color:var(--kn-text-2)]">Barang ini dari pesanan khusus. Pemasok yang bukan pemenang sample harus beralasan (minimal 5 huruf).</span>
    </label>
  );
}

/** "PO-1 dibuat." + peringatannya, untuk bilah pemberitahuan. */
export const denganPeringatan = (pesan, hasil) => (hasil?.warnings?.length ? `${pesan} Perhatikan: ${hasil.warnings.join(" ")}` : pesan);
