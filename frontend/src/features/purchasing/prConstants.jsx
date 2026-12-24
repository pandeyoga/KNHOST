/**
 * Shared constants & tiny presentational helpers untuk modul Purchase Requisition (Depth #2a).
 * Dipakai oleh PurchaseRequisitions.jsx (list/create) & PurchaseRequisitionDetail.jsx.
 */

import { roleLabel } from "../../config/roles";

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

/** G1-H — keadaan persetujuan PR per tingkat Aturan Persetujuan, dalam satu kalimat ("" bila hanya satu tingkat). */
export function tingkatPr(pr) {
  const rantai = Array.isArray(pr?.approval_chain) ? pr.approval_chain : [];
  if (rantai.length < 2) return "";
  return rantai.map((x) => {
    const nama = x.label || roleLabel(x.required_role) || `Tingkat ${x.level}`;
    return x.status === "approved" ? `${nama}: disetujui ${x.approved_by || ""}`.trim() : `${nama}: ${pr.status === "rejected" ? "tidak diputus" : "menunggu"}`;
  }).join(". ");
}

/** Kalimat di dialog Setujui: yang terjadi sesudah tombolnya ditekan. */
export function akibatSetujuPr(pr) {
  const tunggu = (Array.isArray(pr?.approval_chain) ? pr.approval_chain : []).filter((x) => x.status !== "approved");
  if (tunggu.length < 2) return "Sesudah disetujui, permintaan bisa dijadikan PO dan bahan untuk pesanan dicadangkan.";
  return `Permintaan baru bisa dijadikan PO sesudah semua tingkat menyetujui: ${tunggu.map((x) => x.label || roleLabel(x.required_role)).join(", lalu ")}.`;
}

/** Kalimat sesudah tombol Setujui: tingkat yang masih menunggu disebut, tidak dilaporkan "disetujui" begitu saja. */
export function kabarSetujuPr(pr) {
  const rantai = Array.isArray(pr?.approval_chain) ? pr.approval_chain : [];
  const berikut = pr?.status === "pending_approval" ? rantai.find((x) => x.status !== "approved") : null;
  if (!berikut) return `${pr?.number || "Permintaan"} disetujui.`;
  return `${pr.number} disetujui di tingkat ${rantai.filter((x) => x.status === "approved").length} dari ${rantai.length}. Masih menunggu ${berikut.label || roleLabel(berikut.required_role)}.`;
}
