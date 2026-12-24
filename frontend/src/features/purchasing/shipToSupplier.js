/**
 * Cara barang retur sampai ke pemasok — SATU daftar untuk pop-up Kirim, rincian, pratinjau, dan unduhan.
 * Kunci & kata sama dengan server (`purchase_return_service.CARA_KIRIM`), termasuk yang tercetak di Nota Retur Beli.
 */
import { formatDate } from "../../utils/formatters";

export const SHIP_METHODS = [
  { value: "expedition", label: "Ekspedisi" },
  { value: "own_fleet", label: "Armada sendiri" },
  { value: "supplier_pickup", label: "Diambil pemasok" },
];

export const shipMethodLabel = (v) => SHIP_METHODS.find((m) => m.value === v)?.label || "";

/** Fakta kiriman yang terisi, untuk dirangkai layar: `[{ key, label, value }]`. Kosong bila barang belum dikirim. */
export function shipFacts(ret) {
  if (!ret?.shipped_at) return [];
  return [
    { key: "ship_method", label: "Cara kirim", value: shipMethodLabel(ret.ship_method) },
    { key: "carrier", label: "Kurir / pengantar", value: ret.carrier },
    { key: "tracking_no", label: "No. resi", value: ret.tracking_no },
    { key: "ship_date", label: "Tanggal kirim", value: formatDate(ret.ship_date || ret.shipped_at) },
    { key: "ship_notes", label: "Catatan kirim", value: ret.ship_notes },
  ].filter((f) => f.value);
}
