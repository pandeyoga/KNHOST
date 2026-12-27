/** PP-07 — harga beli satu barang dari satu pemasok, dibaca dari pencari yang sama dengan yang dipakai server saat PO disimpan. Dipakai form
    Buat PO, revisi PO, dan kontrak pembelian: tidak ada layar pembelian yang mengisi harganya sendiri dari data barang. */
import axios, { API } from "../../../services/apiClient";
import { parseDecimal } from "../../../utils/decimalInput";
import { formatCurrency, formatQty, isMasked } from "../../../utils/formatters";

export const cariHarga = ({ pemasok, barang, jumlah = 0, satuan = "", pt = "", perkiraan = 0 }) => axios.get(`${API}/purchase-orders/resolve-sourcing`, {
  params: { supplier_id: pemasok || "", product_id: barang, qty: Number(jumlah) || 0, unit: satuan || "", ...(perkiraan > 0 ? { perkiraan } : {}), ...(pt && pt !== "all" ? { entity_id: pt } : {}) },
}).then((r) => r.data || {});

/** Harga baris sudah ada: angkanya, atau penanda "tidak tampil untuk akun Anda" (server yang mengisinya saat PO disimpan). */
export const adaHarga = (v) => isMasked(v) || parseDecimal(v) > 0;

/** Kalimat asal harga; satuan aslinya disebut bila berbeda dari satuan pesanannya. */
export function kalimatHarga(h) {
  if (!h || !h.source) return h?.note || "";
  if (!adaHarga(h.price)) return h.note || "";
  const asal = { contract: `Harga kontrak ${h.contract_number}`, blanket: `Harga Kontrak Pembelian ${h.blanket_number}`, last_po: `Harga terakhir di ${h.source_ref}`,
    price_list: "Harga dari daftar harga pemasok", supplier_item: "Harga dari catatan lama di Barang Pemasok", pr_estimate: "Perkiraan di permintaannya, belum dari pemasok" }[h.source] || "Harga pemasok";
  const asli = h.source_unit && h.source_unit !== h.unit ? `, dihitung dari ${formatCurrency(h.source_price)} per ${h.source_unit}` : "";
  const sisa = h.source === "blanket" ? `. Sisa kontrak ${formatQty(h.blanket_remaining)} ${h.blanket_unit}` : "";
  return `${asal}: ${formatCurrency(h.price)} per ${h.unit}${asli}${sisa}.`;
}
