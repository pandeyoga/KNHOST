/**
 * TagihanMungkinDibayar (PP-15) — jawaban server `MUNGKIN_PEMBAYARAN` saat mutasi keluar akan dicatat sebagai tagihan biaya baru, padahal pemasoknya
 * punya tagihan terbuka yang sisanya persis sebesar mutasi itu. "Ini pembayarannya" membuka form Bayar pemasok untuk tagihan itu dari mutasi yang
 * sama; "Tetap catat baru" mengirim lagi isian yang sudah diperiksa. Yang belum disahkan dan biaya masuk hanya disebut.
 */
import Button from "../../../components/Button";
import { formatCurrency, formatDate } from "../../../utils/formatters";

const BELUM = { draft: "masih draf, ajukan dulu", pending_approval: "menunggu disetujui", applied: "bayar dari Biaya Masuk, lalu cocokkan mutasinya" };

export default function TagihanMungkinDibayar({ mirip, busy = false, onBayar = null, onTetap }) {
  return (
    <div className="notice-bar warning flex-col !items-stretch gap-2" role="alert" data-testid="recon-tb-mirip">
      <p>{mirip.message}</p>
      {(mirip.mirip || []).map((x) => (
        <div key={x.id} className="flex flex-wrap items-center justify-between gap-2" data-testid={`recon-tb-mirip-${x.id}`}>
          <span><b>{x.nomor}</b>, {formatDate(x.tanggal)}, {formatCurrency(x.nilai)}{!x.bisa_dibayar && ` (${BELUM[x.status] || "belum bisa dibayar"})`}</span>
          {x.bisa_dibayar && onBayar && <Button jenis="utama" kecil disabled={busy} testId={`recon-tb-mirip-bayar-${x.id}`} onClick={() => onBayar(x)}>Ini pembayarannya</Button>}
        </div>
      ))}
      <div><Button kecil disabled={busy} testId="recon-tb-mirip-tetap" onClick={onTetap}>Tetap catat baru</Button></div>
    </div>
  );
}
