/**
 * POPenolakan — keterangan PO yang pernah ditolak, beserta langkah berikutnya (G1-H).
 *  - Perubahannya ditolak: PO kembali ke isi yang terakhir disetujui dan berjalan lagi.
 *  - PO-nya ditolak padahal barangnya sudah datang: yang diterima tetap ditagih atau diretur, sisanya tidak diterima lagi.
 *  - PO lama yang berhenti di "Ditolak" dengan barang diterima: dilanjutkan lewat tombol di kaki jendela.
 */
import Button from "../../../components/Button";
import { can } from "../../../config/roles";
import { formatDate } from "../../../utils/formatters";

export const adaDiterima = (po) => (po?.items || []).some((i) => Number(i.received_qty || 0) > 0);
/** Ditolak menurut aturan lama padahal barangnya sudah diterima: masih perlu diselesaikan. */
export const perluDilanjutkan = (po) => po?.status === "rejected" && adaDiterima(po);
const ditolakDitutup = (po) => po?.status === "closed_short" && po.approval_status === "rejected";
export const pernahDitolak = (po) => po?.status === "rejected" || po?.approval_status === "rejected" || !!po?.perubahan_ditolak;

/** Akibat menolak PO ini, dibaca penyetuju sebelum menekan Tolak. */
export function akibatTolak(po) {
  const perubahan = !!po?.isi_berlaku || (po?.amendments || []).some((a) => a.snapshot_before?.status_before && a.snapshot_before.status_before !== "waiting_approval");
  if (perubahan) return { perubahan, teks: "PO kembali ke isi yang terakhir disetujui." };
  return { perubahan, teks: adaDiterima(po) ? "Barang yang sudah diterima tetap bisa ditagih atau diretur; sisanya tidak diterima lagi." : "" };
}

const siapa = (oleh, kapan) => [oleh && ` oleh ${oleh}`, kapan && ` pada ${formatDate(kapan)}`].filter(Boolean).join("");
const sebab = (alasan) => ` Alasan: ${alasan || "tidak dicatat"}.`;

export default function POPenolakan({ po, perms, onOpenDocument }) {
  if (po.perubahan_ditolak) {
    const t = po.perubahan_ditolak;
    return <p className="notice-bar warning" data-testid="po-perubahan-ditolak"><span>Perubahan terakhir ditolak{siapa(t.by, t.at)}.{sebab(t.reason)} PO berjalan
      dengan isi yang terakhir disetujui.</span></p>;
  }
  if (perluDilanjutkan(po)) {
    return <p className="notice-bar warning" data-testid="po-ditolak-ada-barang"><span>PO ini ditolak{siapa(po.rejected_by, po.rejected_at)}, tetapi barangnya sudah
      ada yang diterima.{sebab(po.rejection_reason)} {can(perms, "purchase_order", "update")
        ? "Tekan \"Lanjutkan PO ini\" supaya barang itu bisa ditagih atau diretur."
        : "Minta bagian Pembelian menekan \"Lanjutkan PO ini\" supaya barang itu bisa ditagih atau diretur."}</span></p>;
  }
  if (ditolakDitutup(po)) {
    const buka = (view, nav_id) => onOpenDocument({ view, nav_id });
    return (
      <div data-testid="po-ditolak-ditutup">
        <p className="notice-bar warning"><span>PO ini ditolak{siapa(po.rejected_by, po.rejected_at)}.{sebab(po.rejection_reason)} Barang yang sudah diterima tetap
          bisa ditagih atau diretur; sisanya tidak diterima lagi.</span></p>
        <div className="mt-2 flex flex-wrap gap-2 empty:hidden">
          {onOpenDocument && can(perms, "vendor_bill", "create") && <Button kecil testId="po-ditolak-tagih" onClick={() => buka("vendor-bills", "accounts-payable")}>Buka Tagihan Pemasok</Button>}
          {onOpenDocument && can(perms, "purchase_return", "create") && <Button kecil testId="po-ditolak-retur" onClick={() => buka("purchase-returns", "purchase-returns")}>Buka Retur Pembelian</Button>}
        </div>
      </div>
    );
  }
  if (po.status === "rejected") return <p className="notice-bar" data-testid="po-ditolak"><span>PO ini ditolak{siapa(po.rejected_by, po.rejected_at)}.{sebab(po.rejection_reason)}</span></p>;
  if (po.status === "closed_short") return <p className="notice-bar"><span>PO ditutup sebelum barang lengkap. Alasan: {po.close_reason || "tidak dicatat"}</span></p>;
  return null;
}
