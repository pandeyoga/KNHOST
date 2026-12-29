/** RincianLainnya — isi kolom "Lainnya" di Saldo Stok: barang yang ada di gudang tetapi tidak bisa dipesan langsung, dan sebabnya. */
import DetailPopup from "../../../components/DetailPopup";
import LencanaStok from "../../../components/LencanaStok";
import ResponsiveTable from "../../../components/ResponsiveTable";
import { formatQty } from "./inventoryConstants";

const SEBAB = [
  ["committed_qty", "Dialokasikan", "Terikat pesanan yang sudah dikonfirmasi"],
  ["picked_qty", "Sudah diambil", "Diambil dari rak untuk pesanan"],
  ["packed_qty", "Sudah dikemas", "Menunggu dikirim"],
  ["hold_qty", "Ditahan", "Disisihkan, atau sedang dipindah ke rak atau gudang lain"],
  ["quarantine_qty", "Karantina", "Menunggu hasil pemeriksaan"],
  ["pilih_roll_qty", "Di bawah grade kodenya", "Dipesan dengan memilih rollnya; kain BS lewat pesanan BS"],
  ["makloon_reserved_qty", "Untuk makloon", "Disisihkan untuk dikirim ke mitra"],
  ["blocked_qty", "Diblokir", "Tidak boleh dipakai sampai dibuka lagi"],
  ["damaged_qty", "Rusak", "Tidak layak jual"],
  ["wip_qty", "Diproses", "Sedang dikerjakan di gudang"],
];

/** Barang di gudang yang bukan Dipesan dan bukan Tersedia. */
export const lainnya = (b) => Math.max(0, (Number(b.on_hand_qty) || 0) - (Number(b.reserved_qty) || 0) - (Number(b.available_qty) || 0));

export default function RincianLainnya({ saldo: b, onClose }) {
  const satuan = b?.base_unit || "";
  const baris = b ? SEBAB.filter(([k]) => Number(b[k]) > 0.005).map(([k, label, arti]) => ({ id: k, label, arti, qty: Number(b[k]) })) : [];
  const sisa = b ? lainnya(b) - baris.reduce((t, r) => t + r.qty, 0) : 0;
  if (sisa > 0.01) baris.push({ id: "lain", label: "Lain-lain", arti: "Belum tersedia untuk pesanan", qty: sisa });
  return (
    <DetailPopup open={Boolean(b)} onClose={onClose} testId="saldo-lainnya" title={b?.product_name || ""} badges={b && <LencanaStok keadaan={b.state} />}
      subtitle={b ? `${formatQty(lainnya(b))} ${satuan} ada di gudang, di luar yang bisa dipesan langsung` : ""}>
      <ResponsiveTable testId="saldo-lainnya-tabel" rows={baris} what="rincian" empty="Tidak ada."
        columns={[
          { key: "label", header: "Keadaan", mobile: "title", render: (r) => <b>{r.label}</b> },
          { key: "arti", header: "Artinya", mobile: "subtitle", wrap: true },
          { key: "qty", header: "Jumlah", align: "right", mobile: "amount", render: (r) => `${formatQty(r.qty)} ${satuan}` },
        ]} />
      {b && Number(b.subcon_qty) > 0 && (
        <p className="mt-3 text-fs-13 text-kn-text-2">Selain itu {formatQty(b.subcon_qty)} {satuan} sedang di mitra makloon, di luar gudang ini.</p>
      )}
    </DetailPopup>
  );
}
