/**
 * Shared constants & tiny presentational helpers untuk modul Purchase Requisition (Depth #2a).
 * Dipakai oleh PurchaseRequisitions.jsx (list/create) & PurchaseRequisitionDetail.jsx.
 */

export const STATUS_STYLE = {
  draft:            { cls: "pill-muted",   label: "Draf" },
  pending_approval: { cls: "pill-warning", label: "Menunggu Persetujuan" },
  approved:         { cls: "pill-success", label: "Disetujui" },
  converted:        { cls: "pill-info",    label: "Jadi PO" },
  rejected:         { cls: "pill-danger",  label: "Ditolak" },
  cancelled:        { cls: "pill-muted",   label: "Dibatalkan" },
};

export const SOURCE_LABEL = {
  manual: "Manual", reorder: "Saran beli", special_order: "Pesanan khusus",
  so_repeat: "Ulang dari SO", so: "Dari SO", rnd: "Hasil R&D",
};
