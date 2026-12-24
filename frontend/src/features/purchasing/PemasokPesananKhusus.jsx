/** G1-H — PR barang pesanan khusus: memilih pemasok yang bukan pemenang sample butuh alasan (diperiksa server), dan
    peringatan yang sama dengan panel Pemenuhan pesanannya ditampilkan sesudah PO dibuat. */
import { AlertTriangle } from "lucide-react";
import { Isian } from "./daftarBagian";

const dariPesananKhusus = (pr) => pr?.source === "special_order" || (pr?.special_order_ids || []).length > 0;

export function AlasanPemasok({ prs, value, onChange, testId, className }) {
  if (!prs.some(dariPesananKhusus)) return null;
  return (
    <Isian label="Alasan memilih pemasok" className={className}>
      <input className="field w-full" value={value} onChange={(e) => onChange(e.target.value)} data-testid={testId}
        placeholder="Wajib bila bukan pemenang sample" />
      <span className="mt-1 block text-fs-12 text-kn-text-2">Barang ini dari pesanan khusus. Pemasok yang bukan pemenang sample harus beralasan (minimal 5 huruf).</span>
    </Isian>
  );
}

/** Peringatan PO yang baru dibuat, di jendela rincian yang masih terbuka. */
export const PeringatanPemasok = ({ isi, testId }) => (isi?.length ? (
  <div className="notice-bar warning" data-testid={testId}><AlertTriangle size={14} aria-hidden="true" /><span>{isi.join(" ")}</span></div>
) : null);

/** "PO-1 dibuat." + peringatannya, untuk bilah pemberitahuan. */
export const denganPeringatan = (pesan, hasil) => (hasil?.warnings?.length ? `${pesan} Perhatikan: ${hasil.warnings.join(" ")}` : pesan);
