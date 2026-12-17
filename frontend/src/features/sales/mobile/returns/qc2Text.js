// RQC-T11 — teks bersama layar HP retur qc2 (spec §12: kata `kurang` persis; tanda terima; tautan WhatsApp).
import { formatDateTime, formatQty } from "../../../../utils/formatters";

/** Daftar kekurangan pemeriksaan awal satu roll (kata sama dengan `kurang` PERIKSA_AWAL_BELUM_LENGKAP). */
export function rollIssues(roll, minFoto) {
  const out = [];
  if (!roll.scan_method) out.push("belum dipindai atau dipilih");
  const n = (roll.photos || []).length;
  if (n < Number(minFoto || 0)) out.push(`foto kurang (ada ${n}, minimal ${minFoto})`);
  const est = Number(roll.est);
  if (roll.cut && !(roll.est !== "" && roll.est != null && est > 0)) out.push("perkiraan panjang sisa belum diisi");
  return out;
}

/** Pesan PERKIRAAN_DI_LUAR_BATAS (spec §12) bila perkiraan > panjang di Surat Jalan; "" bila wajar / belum diisi. */
export function estBatasText(roll) {
  const est = Number(roll.est);
  if (!roll.cut || roll.est === "" || roll.est == null || (est > 0 && est <= Number(roll.shipped_qty) + 1e-6)) return "";
  return `Perkiraan panjang ${roll.roll_no} harus lebih dari 0 dan tidak lebih dari ${formatQty(roll.shipped_qty)} ${roll.unit} (panjang di Surat Jalan).`;
}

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
