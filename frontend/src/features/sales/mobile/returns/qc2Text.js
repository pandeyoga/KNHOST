// RQC-T11 — teks bersama layar HP retur qc2 (spec §12: pemegang, tahap barang, tanda terima, tautan WhatsApp).
import { formatDateTime, formatQty } from "../../../../utils/formatters";

export const HOLDERS = [["sales", "Saya sendiri"], ["armada", "Armada KN"], ["ekspedisi", "Ekspedisi"]];

export const GOODS_STAGE_LABEL = {
  at_customer: "Barang masih di pelanggan", with_holder: "Barang dibawa pemegang", at_warehouse: "Barang di gudang",
  in_transit: "Barang dalam kiriman", at_qc: "Barang di QC", qc_done: "QC selesai", done: "Selesai",
  lost: "Barang hilang", returned_to_customer: "Dikembalikan ke pelanggan", not_returning: "Barang tidak kembali",
};

/** Isi tanda terima retur (dicetak dan dikirim lewat WhatsApp). */
export function receiptText(r) {
  const lines = [`Tanda terima retur ${r.receipt_no}`, `${r.customer_name}`];
  (r.rolls || []).forEach((x) => {
    lines.push(`Roll ${x.roll_no} · ${x.product_name} · ${formatQty(x.qty)} ${x.unit}${x.cut ? " (perkiraan, sudah dipotong)" : ""}`);
  });
  lines.push(`Diambil ${r.holder_label} · ${formatDateTime(r.taken_at)}`);
  return lines.join("\n");
}

/** https://wa.me/<62…>?text=… — 0812… → 62812…. */
export function waLink(phone, text) {
  let d = String(phone || "").replace(/\D/g, "");
  if (d.startsWith("0")) d = `62${d.slice(1)}`;
  return `https://wa.me/${d}?text=${encodeURIComponent(text)}`;
}
