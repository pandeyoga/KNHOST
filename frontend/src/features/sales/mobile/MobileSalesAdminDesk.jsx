/**
 * MobileSalesAdminDesk — Meja Admin Sales di HP: layar yang sama dengan komputer (`SalesAdminDesk`, susunan Meja Peran), hanya tujuan "Buka layar
 * penuh"-nya layar HP yang menanganinya (pesanan, retur, permintaan internal, pesanan khusus); jenis lain dibuka sebagai tampilan penuh.
 */
import SalesAdminDesk from "../../sales_admin/SalesAdminDesk";
import { rowLink } from "../../sales_admin/workDeskApi";

const LAYAR_HP = { sales_return: "returns", internal_request: "internal", special_order: "special" };

export default function MobileSalesAdminDesk({ selectedEntity, onOpenOrder, onOpenSub, onOpenFull, onBuatPesanan, currentUser }) {
  function bukaBaris(row, queue) {
    const sub = LAYAR_HP[row.ref_type];
    if (sub) { onOpenSub?.(sub, row.ref_id); return; }
    if (row.ref_type === "sales_order" || row.order_id) { onOpenOrder?.(row.order_id || row.ref_id); return; }
    const link = rowLink(row, queue?.id, "sales_admin");
    onOpenFull?.(link.nav_id, link.view);
  }
  return (
    <div data-testid="m-sales-admin-desk">
      <SalesAdminDesk currentUser={currentUser} selectedEntity={selectedEntity} bukaBaris={bukaBaris} onBuatPesanan={onBuatPesanan} />
    </div>
  );
}
