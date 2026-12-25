/**
 * POCompactPanel — tombol tindakan PO sesuai statusnya, dipasang di kaki jendela rincian PO.
 * Boleh menyetujui = jawaban server (izin + Aturan Persetujuan + aturan dua orang), bukan nama peran; sebelum jawabannya datang
 * tombolnya tidak tampil. Revisi, tutup, dan batal memakai izin mengubah PO.
 */
import { Ban, CheckCircle2, FileEdit, PackageCheck, Undo2 } from "lucide-react";
import Button from "../../../components/Button";
import { can } from "../../../config/roles";
import { useCanDecideMap } from "../../../hooks/useCanDecide";
import useReceivingMode from "../../../hooks/useReceivingMode";
import { ownBlocked, poDecideParams } from "./poDecide";
import { perluDilanjutkan } from "./POPenolakan";

export default function POCompactPanel({ po, currentUser, onApprove, onCancel, onCloseShort, onAmend, onLanjutkan, onOpenDocument }) {
  const { isGrn } = useReceivingMode();
  const dec = useCanDecideMap(po ? [po] : [], poDecideParams)[po?.id];
  if (!po) return null;
  const perms = currentUser?.permissions;
  const bolehSetuju = po.status === "waiting_approval" && !!dec?.allowed && !ownBlocked(po, currentUser, dec);
  const bolehUbah = can(perms, "purchase_order", "update");
  const menunggu = ["pending", "receiving", "partial"].includes(po.status);
  const bisaTerima = menunggu && can(perms, "wms", "view") && !!onOpenDocument;
  const bukaTerima = (tab) => onOpenDocument({ view: "goods-receipts", nav_id: "wms-operations", ...(tab ? { tab } : {}), focus_type: "purchase_order", focus_id: po.id });
  return (
    <>
      {bolehUbah && ["waiting_approval", "pending"].includes(po.status) && (
        <Button testId="cancel-po-button" onClick={() => onCancel(po.id)}>Batalkan PO</Button>)}
      {bolehUbah && menunggu && <Button icon={Ban} testId="close-po-button" onClick={() => onCloseShort(po.id)}>Tutup PO</Button>}
      {bolehUbah && (menunggu || po.status === "waiting_approval") && <Button icon={FileEdit} testId="amend-po-button" onClick={() => onAmend?.(po)}>Revisi</Button>}
      {bolehUbah && onLanjutkan && perluDilanjutkan(po) && <Button jenis="utama" icon={Undo2} testId="lanjutkan-ditolak-button" onClick={() => onLanjutkan(po)}>Lanjutkan PO ini</Button>}
      {bisaTerima && !isGrn(po.entity_id) && (
        <Button testId="receive-goods-legacy-button" title="Buka tugas barang masuk PO ini" onClick={() => bukaTerima("inbound")}>Barang Masuk</Button>)}
      {bisaTerima && <Button jenis="utama" icon={PackageCheck} testId="receive-goods-button"
        title="Buka Kedatangan Barang baru dengan pemasok dan PO ini sudah terisi" onClick={() => bukaTerima()}>Terima barang</Button>}
      {bolehSetuju && <Button jenis="utama" icon={CheckCircle2} testId="approve-po-button" onClick={() => onApprove(po.id)}>Setujui PO</Button>}
    </>
  );
}
